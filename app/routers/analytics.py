"""Analytics, 学习周报, 首页聚合, 课程搜索筛选, 系列与 H5 分享追踪."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, get_optional_user, require_admin
from app.models import AppEvent, JourneySession, Video, User
from app.schemas import EventBatchRequest, ShareTrackRequest
from app.services import access, events as events_service, journey as journey_service, serializers, srs

router = APIRouter(tags=["learning"])

# ---------------------------------------------------------------- 课程搜索 / 难度分级 / 分类筛选

SERIES_SEARCH_ALIAS = {
    "crash-course-geography": "地理 地理学",
    "crash-course-psychology": "心理学",
    "crash-course-study-skills": "学习方法 学习技巧",
    "bbc-6-minute-english": "BBC 英语 6分钟 六分钟",
    "discovering-psychology": "探索心理学 心理学 津巴多",
    "crash-course-cs": "计算机 计算机科学",
}


def _difficulty_index() -> dict:
    """Read the per-course difficulty index (score 0-100 + l1..l4) generated offline."""
    path = get_settings().web_path / "assets" / "data" / "difficulty.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"levels": [], "items": {}}
    return {"levels": data.get("levels") or [], "items": data.get("items") or {}}


def _difficulty_for(video: Video, index: dict) -> dict | None:
    item = index.get("items", {}).get(video.id)
    if item:
        return item
    if getattr(video, "difficulty_score", None) is not None:
        level = getattr(video, "difficulty_level", None) or "l1"
        return {"score": video.difficulty_score, "level": level, "label": level}
    return None


def _matches_query(video: Video, q: str) -> bool:
    if not q:
        return True
    hay = " ".join(
        str(x or "")
        for x in (
            video.title,
            video.subtitle,
            video.description,
            video.series_title,
            video.source_name,
            SERIES_SEARCH_ALIAS.get(video.series_id or "", ""),
        )
    ).lower()
    return q in hay


def _matches_duration(video: Video, bucket: str) -> bool:
    if not bucket or bucket == "all":
        return True
    minutes = (video.duration_ms or 0) / 60000.0
    if bucket == "short":
        return minutes <= 10
    if bucket == "mid":
        return 10 < minutes <= 20
    if bucket == "long":
        return minutes > 20
    return True


@router.get("/videos/search")
def search_videos(
    q: str = Query(default="", max_length=80),
    level: str = Query(default="", description="难度档：l1/l2/l3/l4 或 入门/基础/进阶/高阶"),
    series: str = Query(default="", description="系列 id"),
    duration: str = Query(default="all", description="all|short|mid|long"),
    sort: str = Query(default="default", description="default|newest|difficulty_asc|difficulty_desc"),
    cursor: str | None = Query(default=None, description="上一页最后一条的排序键（游标分页）"),
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """课程搜索 + 难度分级 + 系列分类 + 时长筛选 + 游标分页（首页/课程库共用）。"""
    index = _difficulty_index()
    query = db.query(Video).filter(Video.status == "ready", access.visible_videos_clause(user))
    if series:
        query = query.filter(Video.series_id == series)
    videos = query.all()
    q_norm = (q or "").strip().lower()
    level_norm = (level or "").strip().lower()
    label_to_key = {str(lv.get("label", "")).lower(): lv.get("key") for lv in index.get("levels", [])}

    enriched = []
    for v in videos:
        diff = _difficulty_for(v, index)
        if q_norm and not _matches_query(v, q_norm):
            continue
        if level_norm and level_norm != "all":
            want = label_to_key.get(level_norm, level_norm)
            if not diff or str(diff.get("level", "")).lower() != want:
                continue
        if not _matches_duration(v, duration):
            continue
        enriched.append({"video": v, "diff": diff})

    def _created(v: Video):
        return v.created_at or datetime.min.replace(tzinfo=timezone.utc)

    def _score(e):
        return int((e["diff"] or {}).get("score") or 0)

    if sort == "newest":
        enriched.sort(key=lambda e: (_created(e["video"]), e["video"].id))
    elif sort == "difficulty_asc":
        enriched.sort(key=lambda e: (_score(e), e["video"].id))
    elif sort == "difficulty_desc":
        enriched.sort(key=lambda e: (-_score(e), e["video"].id))
    else:
        def _rank(e):
            v = e["video"]
            demo = 0 if v.is_demo else 1
            own = 0 if (not v.is_demo and v.owner_user_id == user.id) else 1
            return (demo, own, -int(_created(v).timestamp() * 1000), v.id)

        enriched.sort(key=_rank)

    # Cursor pagination: the cursor is the sort value of the last item returned (opaque string).
    start = 0
    if cursor:
        try:
            start = int(cursor)
        except ValueError:
            start = 0
    page = enriched[max(0, start): max(0, start) + limit]
    next_cursor = str(start + len(page)) if start + len(page) < len(enriched) else None

    items = []
    for e in page:
        v = e["video"]
        payload = serializers.video_to_dict(v)
        payload["difficulty"] = e["diff"]
        items.append(payload)

    # Facets: difficulty distribution + series list for the filter UI.
    dist: dict[str, int] = {}
    all_for_facets = videos
    for v in all_for_facets:
        diff = _difficulty_for(v, index)
        if diff:
            key = str(diff.get("level", ""))
            dist[key] = dist.get(key, 0) + 1
    series_map: dict[str, dict] = {}
    for v in all_for_facets:
        if not v.series_id:
            continue
        s = series_map.setdefault(v.series_id, {"id": v.series_id, "title": v.series_title or v.series_id, "count": 0})
        s["count"] += 1
    if q_norm:
        events_service.safe_log(db, user.id, "search_used", screen="library", props={"q": q_norm[:60], "level": level_norm, "series": series})

    return {
        "items": items,
        "total": len(enriched),
        "next_cursor": next_cursor,
        "facets": {
            "levels": index.get("levels", []),
            "difficulty": dist,
            "series": sorted(series_map.values(), key=lambda x: (-x["count"], x["title"])),
        },
    }


@router.get("/series")
def list_series(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """系列课程聚合（按系列分组，含集数、就绪数、首集与总时长）。"""
    videos = (
        db.query(Video)
        .filter(Video.status == "ready", access.visible_videos_clause(user))
        .all()
    )
    index = _difficulty_index()
    groups: dict[str, dict] = {}
    for v in videos:
        if not v.series_id:
            continue
        g = groups.setdefault(v.series_id, {
            "id": v.series_id, "title": v.series_title or v.series_id,
            "episodes": [], "ready_count": 0, "total_duration_ms": 0, "cover": None,
        })
        g["episodes"].append(v)
        g["ready_count"] += 1
        g["total_duration_ms"] += int(v.duration_ms or 0)
    out = []
    for g in groups.values():
        eps = sorted(g["episodes"], key=lambda x: (x.series_order if x.series_order is not None else 10**9, x.created_at))
        diff = _difficulty_for(eps[0], index) if eps else None
        out.append({
            "id": g["id"], "title": g["title"], "episode_count": len(eps), "ready_count": g["ready_count"],
            "total_duration_ms": g["total_duration_ms"],
            "cover": serializers.media_url(eps[0].thumbnail_path) if eps else None,
            "first_episode_id": eps[0].id if eps else None,
            "difficulty": diff,
            "episodes": [
                {
                    "id": e.id, "title": e.title, "series_order": e.series_order,
                    "duration_ms": e.duration_ms, "thumbnail_url": serializers.media_url(e.thumbnail_path),
                    "difficulty": _difficulty_for(e, index),
                }
                for e in eps
            ],
        })
    out.sort(key=lambda x: (-x["episode_count"], x["title"]))
    return {"items": out, "total": len(out)}


# ---------------------------------------------------------------- 首页聚合（继续学习 / 今日复习）


@router.get("/home/summary")
def home_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """One call for the home page: continue-learning target + today's review + quick stats."""
    # Continue learning: latest active journey session (else latest started lesson).
    active = (
        db.query(JourneySession)
        .filter(JourneySession.user_id == user.id, JourneySession.status == "active")
        .order_by(JourneySession.updated_at.desc())
        .first()
    )
    continue_video = None
    continue_session = None
    if active is not None:
        v = db.get(Video, active.video_id)
        if v is not None:
            continue_video = serializers.video_to_dict(v)
            continue_session = serializers.session_to_dict(active)
    if continue_video is None:
        recent = (
            db.query(JourneySession)
            .filter(JourneySession.user_id == user.id)
            .order_by(JourneySession.updated_at.desc())
            .first()
        )
        if recent is not None:
            v = db.get(Video, recent.video_id)
            if v is not None and recent.status != "completed":
                continue_video = serializers.video_to_dict(v)
                continue_session = serializers.session_to_dict(recent)
    plan = srs.short_plan(db, user)
    # 首页「单词本速览」只需要前 3 条（词 / 音标 / 释义 / 状态）；随 summary 一并返回，
    # 首页就不用再拉整本 /wordbook（实测 62KB）。
    from app.models import WordbookEntry

    preview_entries = (
        db.query(WordbookEntry)
        .filter(WordbookEntry.user_id == user.id)
        .order_by(WordbookEntry.created_at.desc(), WordbookEntry.id.desc())
        .limit(3)
        .all()
    )
    wordbook_preview = [
        {
            "id": e.id,
            "term": e.term,
            "ipa": e.ipa or "",
            "meaning_zh": e.meaning_zh or "",
            "status": e.status or "new",
            "item_type": e.item_type or "word",
            "knowledge_type": getattr(e, "knowledge_type", "word") or "word",
        }
        for e in preview_entries
    ]
    return {
        "continue_learning": {
            "video": continue_video,
            "session": continue_session,
            "label": "继续学习" if continue_session else ("开始这一节" if continue_video else "去课程库挑一节"),
        },
        "today_review": plan,
        "wordbook_preview": wordbook_preview,
        "review_cta": {
            # 有到期复习或建议新词都算「今日复习」，避免新用户学完一节后首页看不到复习入口
            "label": "今日复习" if plan.get("today_total", plan["due_total"] + plan["recommended_new_count"]) else "暂无待复习",
            "href": "#/review",
            "due_total": plan["due_total"],
            "overdue_count": plan["overdue_count"],
            "recommended_new_count": plan["recommended_new_count"],
            "today_total": plan.get("today_total", plan["due_total"] + plan["recommended_new_count"]),
            "has_tasks": plan.get("has_tasks", bool(plan["due_total"] + plan["recommended_new_count"])),
            "estimated_minutes": plan["estimated_minutes"],
        },
    }


# ---------------------------------------------------------------- 学习周报


@router.get("/reports/weekly")
def weekly_report(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    plan = srs.short_plan(db, user)
    report = events_service.weekly_report(db, user.id, tz_name=srs.review_prefs(user).get("timezone"))
    report["today_review"] = plan
    events_service.safe_log(db, user.id, "report_viewed", screen="report")
    return report


# ---------------------------------------------------------------- 埋点 / 数据看板


@router.post("/events")
def log_events(
    payload: EventBatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Batch-log client events (page_view / share_clicked / search_used ...)."""
    accepted = 0
    for raw in payload.events:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        props = raw.get("props") if isinstance(raw.get("props"), dict) else {}
        try:
            events_service.log_event(db, user.id, name, screen=str(raw.get("screen") or "")[:40] or None, props=props)
            accepted += 1
        except Exception:
            db.rollback()
    return {"accepted": accepted}


@router.get("/events/summary")
def events_summary(
    days: int = Query(default=7, ge=1, le=90),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Admin data board: overview + active users + funnel + event counts."""
    return events_service.summary(db, days)


# ---------------------------------------------------------------- H5 分享页 / 扫码追踪


@router.get("/share/lesson/{video_id}")
def share_lesson(
    video_id: str,
    db: Session = Depends(get_db),
) -> dict:
    """Public landing payload for a share link (no login required).

    Returns only public/demo metadata; leaves are private and never exposed here.
    """
    video = db.get(Video, video_id)
    if video is None or video.status != "ready":
        raise HTTPException(404, "课程不存在或尚未就绪")
    if not (video.is_demo or video.shared_approved or video.is_shared):
        raise HTTPException(404, "该课程暂未公开分享")
    return {
        "video": {
            "id": video.id,
            "title": video.title,
            "subtitle": video.subtitle,
            "description": video.description,
            "duration_ms": video.duration_ms,
            "thumbnail_url": serializers.media_url(video.thumbnail_path),
            "series_title": video.series_title,
            "series_id": video.series_id,
            "sentences_count": video.sentences_count,
            "words_count": video.words_count,
            "phrases_count": video.phrases_count,
            "cet4_count": video.cet4_count,
            "cet6_count": video.cet6_count,
            "is_demo": video.is_demo,
        },
        "share_url": f"/s/{video.id}",
        "app_url": "/#/home",
    }


@router.post("/share/track")
def track_share(
    payload: ShareTrackRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> dict:
    """Record a share-page open. Anonymous visitors are allowed (``user_id`` stays NULL)."""
    events_service.safe_log(
        db,
        user.id if user else None,
        "share_opened",
        screen="share",
        props={"channel": payload.channel, "target": payload.target, "referrer": payload.referrer},
    )
    return {"ok": True}
