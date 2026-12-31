from __future__ import annotations

import shutil
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import User, WordRecording, WordbookEntry, now_utc
from app.schemas import WordbookUpdateRequest
from app.services import knowledge, media, serializers, srs, wordbook_service

router = APIRouter(tags=["wordbook"])

AUDIO_EXTS = {".webm", ".m4a", ".mp4", ".mp3", ".wav", ".ogg", ".aac", ".caf"}
VALID_STATUS = {"new", "learning", "mastered"}


def _get_entry(db: Session, entry_id: int, user: User) -> WordbookEntry:
    entry = (
        db.query(WordbookEntry)
        .options(selectinload(WordbookEntry.recordings))
        .filter(WordbookEntry.id == entry_id, WordbookEntry.user_id == user.id)
        .first()
    )
    if entry is None:
        raise HTTPException(404, "单词本条目不存在或已删除")
    return entry


@router.get("/wordbook")
def list_wordbook(
    q: str = Query(default="", max_length=80),
    item_type: str = Query(default="", alias="type"),
    knowledge_type: str = Query(
        default="",
        pattern="^(word|phrase|collocation|pattern|expression|phrasal_verb)$",
        description="六类语言知识筛选",
    ),
    status: str = Query(default=""),
    limit: int = Query(default=0, ge=0, le=500, description="分页大小（0 = 返回全部，兼容旧调用）"),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    entries = (
        db.query(WordbookEntry)
        .options(selectinload(WordbookEntry.recordings))
        .filter(WordbookEntry.user_id == user.id)
        .order_by(WordbookEntry.created_at.desc(), WordbookEntry.id.desc())
        .all()
    )
    total_recordings = sum(len(e.recordings or []) for e in entries)
    states = {s.entry_id: s for s in srs.ensure_state_for_entries(db, entries)} if entries else {}
    if states:
        db.commit()
    now = now_utc()
    due_count = sum(1 for e in entries if (states.get(e.id) and srs.is_due(states[e.id], now)))
    knowledge_counts = {code: 0 for code in knowledge.KNOWLEDGE_TYPES}
    for e in entries:
        code = getattr(e, "knowledge_type", None) or ("word" if e.item_type == "word" else "phrase")
        knowledge_counts[code] = knowledge_counts.get(code, 0) + 1
    counts = {
        "total": len(entries),
        "words": sum(1 for e in entries if e.item_type == "word"),
        "phrases": sum(1 for e in entries if e.item_type == "phrase"),
        "new": sum(1 for e in entries if e.status == "new"),
        "learning": sum(1 for e in entries if e.status == "learning"),
        "mastered": sum(1 for e in entries if e.status == "mastered"),
        "recordings": total_recordings,
        "due": due_count,
        "knowledge": knowledge_counts,
    }
    query = q.strip().lower()
    matched = []
    for e in entries:
        if query and query not in e.term.lower() and query not in (e.meaning_zh or "").lower():
            continue
        if item_type and e.item_type != item_type:
            continue
        if knowledge_type:
            code = getattr(e, "knowledge_type", None) or ("word" if e.item_type == "word" else "phrase")
            if code != knowledge_type:
                continue
        if status and e.status != status:
            continue
        matched.append(e)
    # 分页：counts 永远按全部词统计（筛选栏显示「全部 124」），items 只回当前页（默认不分页时会全部返回）。
    filtered_total = len(matched)
    page = matched
    if limit and limit > 0:
        page = matched[offset: offset + limit]
    filtered = []
    for e in page:
        item = serializers.entry_to_dict(e)
        st = states.get(e.id)
        if st is not None:
            item["review"] = srs.state_payload(st)
        filtered.append(item)
    return {
        "items": filtered,
        "counts": counts,
        "knowledge_types": knowledge.meta_list(),
        "total": filtered_total,
        "limit": limit,
        "offset": offset,
        "has_more": bool(limit) and (offset + len(filtered) < filtered_total),
    }


@router.post("/wordbook")
def add_wordbook_term(payload: dict = Body(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Quick-add any clicked word / phrase (not only vocabulary pre-extracted from a video)."""
    term = str(payload.get("term") or "").strip()
    if not term:
        raise HTTPException(422, "缺少要加入单词本的单词或短语")
    item_type = str(payload.get("item_type") or "word")
    contexts = payload.get("contexts") if isinstance(payload.get("contexts"), list) else []
    cet_tags = payload.get("cet_tags") if isinstance(payload.get("cet_tags"), list) else []
    try:
        entry, added = wordbook_service.add_term_to_wordbook(
            db,
            term,
            user_id=user.id,
            item_type=item_type,
            ipa=str(payload.get("ipa") or ""),
            meaning_zh=str(payload.get("meaning_zh") or ""),
            en_def=str(payload.get("en_def") or ""),
            usage_pattern=str(payload.get("usage_pattern") or ""),
            level=str(payload.get("level") or ""),
            cet_tags=[str(x) for x in cet_tags][:12],
            contexts=[c for c in contexts if isinstance(c, dict)][:6],
            source_video_id=str(payload.get("source_video_id") or "") or None,
            source_title=str(payload.get("source_title") or "") or None,
            knowledge_type=payload.get("knowledge_type"),
        )
    except wordbook_service.WordbookError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    result = serializers.entry_to_dict(entry)
    result["review"] = srs.state_payload(srs.state_for_entry(db, entry))
    return {"added": 1 if added else 0, "existing": 0 if added else 1, "term": entry.term, "entry": result}


@router.patch("/wordbook/{entry_id}")
def update_wordbook_entry(entry_id: int, payload: WordbookUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    entry = _get_entry(db, entry_id, user)
    if payload.knowledge_type is not None:
        if entry.item_type == "word":
            if payload.knowledge_type != "word":
                raise HTTPException(422, "单词类条目不支持修改类型")
        elif not knowledge.is_compatible(entry.item_type, payload.knowledge_type):
            raise HTTPException(422, "该类型与条目形式（单词/短语）不匹配")
        entry.knowledge_type = payload.knowledge_type
        entry.classify_source = "user"
    if payload.status is not None:
        if payload.status not in VALID_STATUS:
            raise HTTPException(422, "状态仅支持 new / learning / mastered")
        entry.status = payload.status
    if payload.mastery is not None:
        entry.mastery = int(payload.mastery)
        if payload.status is None:
            if entry.mastery >= 90:
                entry.status = "mastered"
            elif entry.mastery > 0:
                entry.status = "learning"
    elif payload.status == "mastered":
        entry.mastery = max(entry.mastery, 100)
    elif payload.status == "new":
        entry.mastery = 0
    entry.updated_at = now_utc()
    # Mirror an explicit status change into the SRS state so the review plan stays consistent.
    # A pure knowledge_type change must never touch SRS / status / mastery.
    if payload.status is not None or payload.mastery is not None:
        st = srs.state_for_entry(db, entry)
        if payload.status == "mastered":
            st.learning_state = "mastered"
            st.next_due_at = now_utc() + timedelta(days=srs.MASTERED_INTERVAL_DAYS)
        elif payload.status in {"new", "learning"} and st.learning_state == "mastered":
            st.learning_state = "learning"
            st.next_due_at = now_utc()
    db.commit()

    def _reload_entry():
        # Re-query after commit: the mirror update above may have expired ``entry``; never
        # lazily load through an expired instance (can raise ObjectDeletedError in edge cases).
        return (
            db.query(WordbookEntry)
            .options(selectinload(WordbookEntry.recordings))
            .filter(WordbookEntry.id == entry_id, WordbookEntry.user_id == user.id)
            .first()
        )

    fresh = _reload_entry()
    item = serializers.entry_to_dict(fresh)
    item["review"] = srs.state_payload(srs.state_for_entry(db, fresh))
    return {"entry": item}


@router.delete("/wordbook/{entry_id}")
def delete_wordbook_entry(entry_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    entry = _get_entry(db, entry_id, user)
    settings = get_settings()
    # SQLite does not enforce ON DELETE CASCADE by default and the ORM nulls out child FKs
    # when the relationship is loaded (review_states.entry_id is NOT NULL per user+entry).
    # Remove dependent rows explicitly before deleting the wordbook entry.
    from app.models import ReviewAttempt, ReviewState

    db.query(ReviewState).filter(ReviewState.entry_id == entry_id).delete(synchronize_session=False)
    db.query(ReviewAttempt).filter(ReviewAttempt.entry_id == entry_id).delete(synchronize_session=False)
    db.delete(entry)
    db.commit()
    shutil.rmtree(settings.recordings_path / str(entry_id), ignore_errors=True)
    return {"ok": True, "deleted_id": entry_id}


@router.post("/wordbook/{entry_id}/recordings")
async def upload_recording(
    entry_id: int,
    file: Annotated[UploadFile, File(description="发音录音")],
    duration_ms: Annotated[int | None, Form()] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    entry = _get_entry(db, entry_id, user)
    settings = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXTS:
        # MediaRecorder sometimes sends a blob without extension; guess from content type.
        ctype = (file.content_type or "").lower()
        ext = ".webm" if "webm" in ctype else ".mp4" if "mp4" in ctype else ".ogg" if "ogg" in ctype else ""
    if ext not in AUDIO_EXTS:
        raise HTTPException(422, "录音格式不支持，请使用浏览器录音（webm / mp4 / ogg / wav / mp3）")
    max_bytes = 15 * 1024 * 1024
    data = await file.read(max_bytes + 1)
    await file.close()
    if not data:
        raise HTTPException(422, "录音为空，请重新录制")
    if len(data) > max_bytes:
        raise HTTPException(413, "录音文件过大（上限 15 MB）")
    dest_dir = settings.recordings_path / str(entry_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex[:12]}{ext}"
    dest = dest_dir / filename
    dest.write_bytes(data)
    rel = f"recordings/{entry_id}/{filename}"
    duration = duration_ms
    if duration is None or duration <= 0:
        try:
            duration = media.audio_duration_ms(dest) or None
        except Exception:
            duration = None
    recording = WordRecording(
        entry_id=entry.id,
        file_path=rel,
        mime=file.content_type or "audio/webm",
        duration_ms=duration,
        size_bytes=len(data),
    )
    db.add(recording)
    entry.updated_at = now_utc()
    db.commit()
    db.refresh(recording)
    db.refresh(entry)
    return {"recording": serializers.recording_to_dict(recording), "entry": serializers.entry_to_dict(entry)}


@router.delete("/wordbook/recordings/{recording_id}")
def delete_recording(recording_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    recording = db.get(WordRecording, recording_id)
    if recording is None:
        raise HTTPException(404, "录音不存在或已删除")
    entry = _get_entry(db, recording.entry_id, user)
    rel = recording.file_path
    entry_id = recording.entry_id
    db.delete(recording)
    db.commit()
    db.expire_all()
    try:
        (settings.media_path / rel).unlink(missing_ok=True)
    except Exception:
        pass
    entry = _get_entry(db, entry_id, user)
    return {"ok": True, "deleted_id": recording_id, "entry": serializers.entry_to_dict(entry)}
