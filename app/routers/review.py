"""Daily review / 背单词 (SRS) API.

Routes (all under /api/v1, authenticated by the existing session token):

- GET  /review/daily-plan           今日复习计划（到期数、过期数、建议新词、原因）
- GET  /review/settings             复习目标与偏好
- PUT  /review/settings             更新复习目标 / 每日新词目标 / 只复习 / 暂停新词
- POST /review/sessions             开始（或恢复）一轮复习，返回队列
- GET  /review/sessions/{id}        读取复习会话（继续上次进度）
- POST /review/sessions/{id}/attempts  提交一个词的评分（again/hard/good/easy + mode）
- GET  /review/schedule             未来到期日历（from / to）
- POST /review/attempts             直接复习单个词条（单词本/词卡用，不进会话）
- GET  /review/stats                复习统计（7 天趋势 / 状态分布 / 正确率）
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import ReviewAttempt, ReviewSession, ReviewState, User, WordbookEntry
from app.services import events as events_service
from app.schemas import ReviewAnswerRequest, ReviewGoalRequest, ReviewPrefsRequest, ReviewSessionStartRequest
from app.services import srs

router = APIRouter(tags=["review"])


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise HTTPException(422, "日期格式应为 YYYY-MM-DD")


@router.get("/review/daily-plan")
def get_daily_plan(
    plan_date: str | None = Query(default=None, description="本地日期 YYYY-MM-DD，默认今天"),
    refresh: bool = Query(default=True),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    target = _parse_date(plan_date)
    row = srs.get_or_create_daily_plan(db, user, target, refresh=refresh)
    plan = srs._compute_daily_plan(db, user, target or srs.today_in_tz())
    return {
        "plan_date": row.plan_date,
        "due_total": row.due_total,
        "overdue_count": row.overdue_count,
        "recommended_new_count": row.recommended_new_count,
        "new_available": plan["new_available"],
        "estimated_minutes": row.estimated_minutes,
        "review_limit": plan["review_limit"],
        "daily_new_target": plan["daily_new_target"],
        "new_word_policy": plan["new_word_policy"],
        "user_override": plan["user_override"],
        "reason": plan["reason"],
        "due_preview": _due_preview(db, row.due_ids or []),
        "active_session": _active_session(db, user),
    }


def _due_preview(db: Session, entry_ids: list[int], limit: int = 10) -> list[dict]:
    ids = [int(i) for i in entry_ids[:limit]]
    if not ids:
        return []
    entries = db.query(WordbookEntry).filter(WordbookEntry.id.in_(ids)).all()
    by_id = {e.id: e for e in entries}
    return [srs.entry_brief(by_id[i]) for i in ids if i in by_id]


def _active_session(db: Session, user: User) -> dict | None:
    session = (
        db.query(ReviewSession)
        .filter(ReviewSession.user_id == user.id, ReviewSession.status == "active")
        .order_by(ReviewSession.updated_at.desc())
        .first()
    )
    if session is None:
        return None
    return srs.serialize_session(db, session, include_items=False)


@router.get("/review/settings")
def get_review_settings(user: User = Depends(get_current_user)) -> dict:
    prefs = srs.review_prefs(user)
    tz = srs.resolve_tz(prefs.get("timezone"))
    plan_date = srs.today_in_tz(tz).isoformat()
    return {"prefs": prefs, "goal": srs.review_goal(user, plan_date), "plan_date": plan_date}


@router.put("/review/settings")
@router.post("/review/settings")
def put_review_settings(
    payload: ReviewPrefsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    prefs = srs.save_review_prefs(user, payload.model_dump(exclude_none=True))
    db.commit()
    tz = srs.resolve_tz(prefs.get("timezone"))
    plan_date = srs.today_in_tz(tz).isoformat()
    return {"prefs": prefs, "goal": srs.review_goal(user, plan_date), "plan_date": plan_date}


@router.put("/review/daily-plan/goal")
def put_daily_goal(
    payload: ReviewGoalRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    pref = srs.review_prefs(user)
    target = _parse_date(payload.date) or srs.today_in_tz(srs.resolve_tz(pref.get("timezone")))
    goal = srs.set_review_goal(user, target.isoformat(), payload.model_dump(exclude_none=True))
    db.commit()
    row = srs.get_or_create_daily_plan(db, user, target)
    plan = srs._compute_daily_plan(db, user, target)
    return {
        "plan_date": row.plan_date,
        "goal": goal,
        "due_total": row.due_total,
        "recommended_new_count": row.recommended_new_count,
        "estimated_minutes": row.estimated_minutes,
        "reason": plan["reason"],
    }


@router.post("/review/sessions")
def start_session(
    payload: ReviewSessionStartRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    payload = payload or ReviewSessionStartRequest()
    try:
        session = srs.create_session(
            db, user, payload.mode, limit=payload.limit, include_new=payload.include_new
        )
    except srs.SRSError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    events_service.safe_log(
        db,
        user.id,
        "review_session_started",
        screen="review",
        props={"session_id": session.id, "mode": session.mode, "total": len(session.queue or [])},
    )
    return srs.serialize_session(db, session, include_items=True)


@router.get("/review/sessions/{session_id}")
def get_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return srs.get_session(db, session_id, user)
    except srs.SRSError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/review/sessions/{session_id}/attempts")
def submit_attempt(
    session_id: str,
    payload: ReviewAnswerRequest,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    key = _idempotency_key(session_id, idempotency_key) if idempotency_key else None
    # Idempotency: a repeated Idempotency-Key returns the previously recorded attempt instead of
    # double-counting the same answer.
    if key:
        existing = (
            db.query(ReviewAttempt)
            .join(ReviewSession, ReviewSession.id == ReviewAttempt.session_id)
            .filter(
                ReviewSession.user_id == user.id,
                ReviewAttempt.session_id == session_id,
                ReviewAttempt.prompt_type == key,
            )
            .first()
        )
        if existing is not None:
            session = db.get(ReviewSession, session_id)
            entry = db.get(WordbookEntry, existing.entry_id)
            st = db.query(ReviewState).filter(ReviewState.entry_id == existing.entry_id).first()
            return {
                "session": srs.serialize_session(db, session, include_items=False) if session else None,
                "attempt": srs.attempt_payload(existing),
                "review_state": srs.state_payload(st, entry) if st else None,
                "completed": bool(session and session.status == "completed"),
                "idempotent": True,
            }
    try:
        result = srs.answer_session(
            db,
            session_id,
            user,
            entry_id=payload.entry_id,
            rating=payload.rating,
            mode=payload.mode,
            response_ms=payload.response_ms,
            audio_replays=payload.audio_replays,
            prompt_type=key,
        )
        events_service.safe_log(
            db,
            user.id,
            "review_attempt",
            screen="review",
            props={
                "session_id": session_id,
                "entry_id": payload.entry_id,
                "mode": payload.mode or "text",
                "rating": payload.rating,
                "completed": result.get("completed"),
            },
        )
        return result
    except srs.SRSError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


def _idempotency_key(session_id: str, raw: str) -> str:
    import hashlib

    return "idem:" + hashlib.sha256(f"{session_id}:{raw}".encode("utf-8")).hexdigest()[:40]


@router.post("/review/attempts")
def quick_attempt(
    payload: ReviewAnswerRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return srs.quick_review(
            db,
            user,
            entry_id=payload.entry_id,
            rating=payload.rating,
            mode=payload.mode or "text",
            response_ms=payload.response_ms,
            audio_replays=payload.audio_replays,
        )
    except srs.SRSError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.get("/review/schedule")
def get_schedule(
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    tz = srs.resolve_tz(srs.review_prefs(user).get("timezone"))
    today = srs.today_in_tz(tz)
    start = _parse_date(date_from) or today
    end = _parse_date(date_to) or (today + timedelta(days=14))
    if end < start:
        raise HTTPException(422, "结束日期不能早于开始日期")
    view = srs.schedule_view(db, user, date_from=start, date_to=end)
    # day buckets for the calendar UI
    buckets: dict[str, int] = {}
    for item in view["items"]:
        buckets[item["due_date"]] = buckets.get(item["due_date"], 0) + 1
    return {"from": view["from"], "to": view["to"], "days": [{"date": k, "count": v} for k, v in sorted(buckets.items())], "items": view["items"], "today": today.isoformat()}


@router.get("/review/stats")
def get_review_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return srs.review_stats(db, user)
