from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import JourneySession, Sentence, User, Video, VideoWord, new_id
from app.schemas import JourneyStartRequest, UrlImportRequest, WordbookAddRequest
from app.services import (
    access,
    ingest,
    journey as journey_service,
    segments as segments_service,
    sentence_view,
    serializers,
    translator,
    wordbook_service,
)
from app.services.runner import run_job

router = APIRouter(tags=["videos"])

VIDEO_EXTS = ingest.VIDEO_EXTENSIONS
SUB_EXTS = ingest.SUBTITLE_EXTENSIONS
MAX_SUB_BYTES = 10 * 1024 * 1024


def _safe_stem(filename: str) -> str:
    stem = Path(filename or "video").stem
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem[:80] or "未命名精听课"


async def _save_upload(upload: UploadFile, dest: Path, allowed_exts: set[str], max_bytes: int, label: str) -> str:
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(422, f"{label}格式不支持，请上传 {' / '.join(sorted(allowed_exts))} 文件")
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with open(dest, "wb") as out:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(413, f"{label}超过大小限制（{max_bytes // (1024 * 1024)} MB）")
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()
    if total == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, f"{label}为空文件")
    return ext


def _relative_to_media(path: Path) -> str:
    return path.resolve().relative_to(get_settings().media_path.resolve()).as_posix()




def _can_view_video(video: Video, user: User) -> bool:
    return access.can_view_video(video, user)


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "on", "yes"}


def _can_manage_video(video: Video, user: User) -> bool:
    if (user.role or "user") == "admin":
        return True
    return video.owner_user_id == user.id


def _get_video_for_view(db: Session, video_id: str, user: User) -> Video:
    video = db.get(Video, video_id)
    if video is None or not _can_view_video(video, user):
        raise HTTPException(404, "视频不存在或已删除")
    return video


def _get_video_for_manage(db: Session, video_id: str, user: User) -> Video:
    video = db.get(Video, video_id)
    if video is None or not _can_manage_video(video, user):
        raise HTTPException(404, "视频不存在或已删除")
    return video


_LAST_SESSION_ID_CHUNK = 500


def _last_session_status_by_video(db: Session, user_id: int, video_ids: list[str]) -> dict[str, str]:
    """Latest journey session status per video for one user, in grouped queries (no N+1).

    Equivalent to ``db.query(JourneySession).filter(video_id == v.id, user_id == ...)
    .order_by(updated_at.desc()).first().status`` for every video id, but replaces one query per
    video with ``GROUP BY video_id MAX(updated_at)`` joined back for the status.
    """
    status_by_video: dict[str, str] = {}
    # SQLite caps the number of bound variables per statement; chunk large libraries.
    for start in range(0, len(video_ids), _LAST_SESSION_ID_CHUNK):
        chunk = video_ids[start : start + _LAST_SESSION_ID_CHUNK]
        if not chunk:
            continue
        latest = (
            db.query(
                JourneySession.video_id.label("video_id"),
                func.max(JourneySession.updated_at).label("last_updated_at"),
            )
            .filter(JourneySession.user_id == user_id, JourneySession.video_id.in_(chunk))
            .group_by(JourneySession.video_id)
            .subquery()
        )
        rows = (
            db.query(JourneySession.video_id, JourneySession.status)
            .join(
                latest,
                and_(
                    JourneySession.video_id == latest.c.video_id,
                    JourneySession.updated_at == latest.c.last_updated_at,
                    JourneySession.user_id == user_id,
                ),
            )
            .all()
        )
        for vid, status in rows:
            status_by_video.setdefault(vid, status)
    return status_by_video


@router.get("/videos")
def list_videos(
    q: str = Query(default="", max_length=80, description="搜索课程名 / 系列 / 来源"),
    level: str = Query(default="", description="难度筛选：l1/l2/l3/l4 或 入门/基础/进阶/高阶"),
    series: str = Query(default="", description="系列 id"),
    duration: str = Query(default="all", description="all|short|mid|long"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    from app.routers.analytics import _difficulty_for, _difficulty_index, _matches_duration, _matches_query

    videos = (
        db.query(Video)
        .filter(access.visible_videos_clause(user))
        .order_by(Video.created_at.desc())
        .all()
    )
    # Demo lessons first on the dashboard, otherwise newest first; the user's own uploads rank
    # above other users' shared lessons so personal courses stay easy to find.
    def _rank(v: Video) -> tuple:
        demo = 0 if v.is_demo and v.status == "ready" else 1
        own = 0 if (not v.is_demo and v.owner_user_id == user.id) else 1
        return (demo, own, -int(v.created_at.timestamp() * 1000))

    videos.sort(key=_rank)
    index = _difficulty_index() if (level or q) else {"levels": [], "items": {}}
    q_norm = (q or "").strip().lower()
    level_norm = (level or "").strip().lower()
    label_to_key = {str(lv.get("label", "")).lower(): lv.get("key") for lv in index.get("levels", [])}
    # 「已精听」徽标：cards 需要 last_session.status（一次分组查询取全量，替代逐视频 N+1）
    last_status = _last_session_status_by_video(db, user.id, [v.id for v in videos])
    filtered: list[dict] = []
    for v in videos:
        if series and v.series_id != series:
            continue
        if duration and duration != "all" and not _matches_duration(v, duration):
            continue
        if q_norm and not _matches_query(v, q_norm):
            continue
        if level_norm and level_norm != "all":
            diff = _difficulty_for(v, index)
            want = label_to_key.get(level_norm, level_norm)
            if not diff or str(diff.get("level", "")).lower() != want:
                continue
        item = serializers.video_to_summary(v)
        status = last_status.get(v.id)
        item["last_session"] = {"status": status} if status is not None else None
        filtered.append(item)
    return {"items": filtered}


@router.post("/videos/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_video(
    file: Annotated[UploadFile, File(description="视频文件")],
    subtitle_mode: Annotated[str, Form()] = "none",
    title: Annotated[str, Form()] = "",
    subtitles_en: Annotated[UploadFile | None, File()] = None,
    subtitles_zh: Annotated[UploadFile | None, File()] = None,
    subtitles_bilingual: Annotated[UploadFile | None, File()] = None,
    subtitle_offset_ms: Annotated[str, Form()] = "0",
    shared: Annotated[str, Form()] = "0",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    mode = (subtitle_mode or "none").strip().lower()
    try:
        offset_ms = int(float(subtitle_offset_ms or 0))
    except (TypeError, ValueError):
        offset_ms = 0
    offset_ms = max(-120000, min(120000, offset_ms))
    if mode not in {"bilingual", "en", "none"}:
        raise HTTPException(422, "字幕模式仅支持：中英字幕 / 英文字幕 / 无字幕")
    if subtitles_bilingual is not None and subtitles_bilingual.filename == "":
        subtitles_bilingual = None
    if subtitles_en is not None and subtitles_en.filename == "":
        subtitles_en = None
    if subtitles_zh is not None and subtitles_zh.filename == "":
        subtitles_zh = None

    if mode == "en" and subtitles_en is None and subtitles_bilingual is None:
        raise HTTPException(422, "「视频 + 英文字幕」需要上传英文字幕文件（.srt / .vtt / .ass / .ssa）")
    if mode == "bilingual" and subtitles_bilingual is None and (subtitles_en is None or subtitles_zh is None):
        raise HTTPException(422, "「视频 + 中英字幕」需要上传一个双语字幕文件（.srt / .vtt / .ass / .ssa），或同时上传英文与中文字幕文件")

    video_id = new_id("v_")
    upload_dir = settings.media_path / "uploads" / video_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    # Validate extension before streaming a large body.
    video_ext = Path(file.filename or "").suffix.lower()
    if video_ext not in VIDEO_EXTS:
        raise HTTPException(422, f"视频格式不支持，请上传 {' / '.join(sorted(VIDEO_EXTS))} 文件")
    try:
        saved_video = upload_dir / f"source{video_ext}"
        await _save_upload(file, saved_video, VIDEO_EXTS, settings.max_upload_mb * 1024 * 1024, "视频")
        options: dict = {"url": ""}
        if offset_ms:
            options["subtitle_offset_ms"] = offset_ms
        if mode in {"en", "bilingual"}:
            if subtitles_bilingual is not None:
                ext = await _save_upload(subtitles_bilingual, upload_dir / "bilingual_placeholder", SUB_EXTS, MAX_SUB_BYTES, "双语字幕")
                sub_path = upload_dir / f"bilingual{ext}"
                (upload_dir / "bilingual_placeholder").replace(sub_path) if (upload_dir / "bilingual_placeholder").exists() else None
                options["bilingual_sub_path"] = _relative_to_media(sub_path)
            if subtitles_en is not None:
                ext = await _save_upload(subtitles_en, upload_dir / "en_placeholder", SUB_EXTS, MAX_SUB_BYTES, "英文字幕")
                sub_path = upload_dir / f"en{ext}"
                if (upload_dir / "en_placeholder").exists():
                    (upload_dir / "en_placeholder").replace(sub_path)
                options["en_sub_path"] = _relative_to_media(sub_path)
            if subtitles_zh is not None:
                ext = await _save_upload(subtitles_zh, upload_dir / "zh_placeholder", SUB_EXTS, MAX_SUB_BYTES, "中文字幕")
                sub_path = upload_dir / f"zh{ext}"
                if (upload_dir / "zh_placeholder").exists():
                    (upload_dir / "zh_placeholder").replace(sub_path)
                options["zh_sub_path"] = _relative_to_media(sub_path)
    except HTTPException:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise

    display_title = (title or "").strip() or _safe_stem(file.filename or "未命名精听课")
    video = Video(
        id=video_id,
        owner_user_id=user.id,
        title=display_title[:290],
        source_type="upload",
        input_mode=mode,
        status="queued",
        stage="排队中",
        progress=0,
        is_shared=_truthy(shared),
        shared_approved=False,
        original_path=_relative_to_media(saved_video),
        ingest_options=options,
        subtitle_source="asr" if mode == "none" else ("provided_bilingual" if mode == "bilingual" else "provided_en"),
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    run_job(ingest.ingest_video, video.id)
    db.expire_all()
    video = db.get(Video, video_id)
    return {"video_id": video.id, "status": video.status, "video": serializers.video_to_dict(video)}


@router.post("/videos/from-url", status_code=status.HTTP_202_ACCEPTED)
def import_from_url(payload: UrlImportRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    if not settings.url_import_enabled:
        raise HTTPException(403, "视频链接导入已关闭，请改用本地上传视频")
    ok, message = ingest.is_supported_url(payload.url)
    if not ok:
        raise HTTPException(422, message)
    custom_title = (payload.title or "").strip()
    video = Video(
        owner_user_id=user.id,
        title=(custom_title or "链接导入")[:290],
        source_type="url",
        source_url=payload.url.strip(),
        input_mode="link",
        status="queued",
        stage="排队中",
        progress=0,
        is_shared=bool(payload.shared),
        shared_approved=False,
        ingest_options={"url": payload.url.strip(), "custom_title": custom_title},
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    run_job(ingest.ingest_video, video.id)
    db.expire_all()
    video = db.get(Video, video.id)
    return {"video_id": video.id, "status": video.status, "video": serializers.video_to_dict(video)}


@router.get("/videos/{video_id}")
def get_video(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    video = _get_video_for_view(db, video_id, user)
    from app.services import events as events_service

    events_service.safe_log(
        db, user.id, "video_opened", screen="video",
        props={"video_id": video.id, "is_demo": bool(video.is_demo), "owner_self": video.owner_user_id == user.id},
    )
    sentences = sorted(video.sentences, key=lambda s: s.idx)
    all_words = sorted(video.words, key=lambda w: (-(w.score or 0), w.term_key))
    words = [w for w in all_words if w.item_type == "word"]
    phrases = [w for w in all_words if w.item_type == "phrase"]
    in_book = sentence_view.wordbook_keys(db, user.id)

    active = journey_service.active_session_for_video(db, video.id, user.id)
    last = (
        db.query(JourneySession)
        .filter(JourneySession.video_id == video.id, JourneySession.user_id == user.id)
        .order_by(JourneySession.updated_at.desc())
        .first()
    )
    segment_list: list[dict] = []
    if video.status == "ready" and video.duration_ms > segments_service.SEGMENT_THRESHOLD_MS:
        payload = [{"idx": s.idx, "start_ms": s.start_ms, "end_ms": s.end_ms, "text_en": s.text_en} for s in sentences]
        stored = segments_service.segments_for_video(video, payload)
        if not stored:
            stored = segments_service.compute_segments(video.duration_ms, payload)
        segment_list = [segments_service.public_segment(seg) for seg in stored]
    active_payload = serializers.session_to_dict(active) if active else None
    if active_payload is not None:
        active_payload["levels"] = journey_service.session_levels(active)
        active_payload["level_labels"] = journey_service.level_info_for(active_payload["levels"])["label"]
    # Sentence annotations: contextual phrases (EN + ZH aligned highlight), hard words with IPA,
    # per-sentence term chips and phrase audio (shared with the journey sentence-by-sentence step).
    sentence_payloads = sentence_view.build_sentence_payloads(
        db, video, sentences, settings=settings, in_book=in_book
    )
    return {
        "video": serializers.video_to_dict(video),
        "sentences": sentence_payloads,
        "words": [serializers.word_to_dict(w, in_wordbook=w.term_key in in_book) for w in words],
        "phrases": [serializers.word_to_dict(w, in_wordbook=w.term_key in in_book) for w in phrases],
        "levels": journey_service.LEVELS,
        "segments": segment_list,
        "gloss_count": sum(1 for s in sentences if translator.is_gloss(s.text_zh)),
        "active_session": active_payload,
        "last_session": serializers.session_to_dict(last) if last else None,
    }


@router.post("/videos/{video_id}/retranslate")
def retranslate_video(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Retry machine translation for sentences that only have the offline keyword gloss."""
    video = _get_video_for_manage(db, video_id, user)
    if video.status != "ready":
        raise HTTPException(409, "课程尚未生成完成，请稍候")
    return ingest.retranslate_gloss_sentences(db, video, get_settings())


@router.post("/videos/{video_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_video(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    video = _get_video_for_manage(db, video_id, user)
    if video.status in {"processing", "queued"}:
        raise HTTPException(409, "视频正在处理中，请稍候")
    if video.source_type == "upload":
        if not video.original_path or not ingest.abs_media(video.original_path).exists():
            raise HTTPException(409, "原始视频文件已清理，请重新上传视频")
    if video.source_type not in {"upload", "url", "batch"}:
        raise HTTPException(409, "演示课程不支持重新生成")
    video.status = "queued"
    video.progress = 0
    video.stage = "排队中"
    video.error = None
    video.error_stage = None
    db.commit()
    run_job(ingest.ingest_video, video.id)
    db.expire_all()
    video = db.get(Video, video_id)
    return {"video_id": video.id, "status": video.status, "video": serializers.video_to_dict(video)}


@router.delete("/videos/{video_id}")
def delete_video(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    video = _get_video_for_manage(db, video_id, user)
    if video.is_demo:
        raise HTTPException(409, "演示课程不支持删除")
    settings = get_settings()
    db.delete(video)
    db.commit()
    shutil.rmtree(settings.media_path / "videos" / video_id, ignore_errors=True)
    shutil.rmtree(settings.media_path / "uploads" / video_id, ignore_errors=True)
    return {"ok": True, "deleted_id": video_id}


@router.post("/videos/{video_id}/journey")
def start_journey(video_id: str, payload: JourneyStartRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    video = _get_video_for_view(db, video_id, user)
    try:
        session = journey_service.create_session(
            db,
            video,
            payload.level,
            levels=payload.levels,
            restart=payload.restart,
            segment=payload.segment,
            limit=payload.limit,
            user_id=user.id,
        )
        from app.services import events as events_service

        events_service.safe_log(
            db, user.id, "journey_started", screen="journey",
            props={"video_id": video.id, "levels": payload.levels or [payload.level], "total_words": session.total_words},
        )
        return journey_service.serialize_state(db, session)
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/videos/{video_id}/wordbook")
def add_video_words_to_wordbook(video_id: str, payload: WordbookAddRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    video = _get_video_for_view(db, video_id, user)
    try:
        result = wordbook_service.add_words_to_wordbook(db, video, payload.word_ids, user.id)
    except wordbook_service.WordbookError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    return {
        "added": result["added"],
        "existing": result["existing"],
        "entries": [serializers.entry_to_dict(e, include_recordings=False) for e in result["entries"]],
    }
