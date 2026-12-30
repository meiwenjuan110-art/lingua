from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import AnswerRequest, JourneyPrefsRequest, SkipStageRequest, SummaryRequest, VideoStepRequest
from app.services import journey as journey_service

router = APIRouter(tags=["journey"])


@router.get("/journey/active")
def get_active_journey(
    video_id: str = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = journey_service.active_session_for_video(db, video_id, user.id)
    if session is None:
        return {"session": None}
    return {"session": journey_service.serialize_state(db, session)}


@router.get("/journey/prefs")
def get_journey_prefs(user: User = Depends(get_current_user)) -> dict:
    """Per-user learning preferences (selected levels + round size), synced across devices."""
    prefs = user.prefs if isinstance(user.prefs, dict) else {}
    return {"levels": prefs.get("levels") or None, "round_limit": prefs.get("round_limit") or None}


@router.put("/journey/prefs")
@router.post("/journey/prefs")
def save_journey_prefs(
    payload: JourneyPrefsRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    prefs = dict(user.prefs or {}) if isinstance(user.prefs, dict) else {}
    if payload.levels is not None:
        levels = journey_service.normalize_levels(payload.levels)
        if levels:
            prefs["levels"] = levels
    if payload.round_limit is not None:
        marker, _ = journey_service.normalize_round_limit(payload.round_limit)
        prefs["round_limit"] = marker
    user.prefs = prefs
    db.commit()
    return {"levels": prefs.get("levels") or None, "round_limit": prefs.get("round_limit") or None}


@router.get("/journey/{session_id}")
def get_journey(session_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    try:
        return journey_service.get_state(db, session_id, user.id)
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/journey/{session_id}/listening/answer")
def answer_listening(
    session_id: str,
    payload: AnswerRequest,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return journey_service.answer_listening(
            db, session_id, payload.word_id, payload.passed, user.id,
            heard=payload.heard, seen=payload.seen,
            client_id=(payload.client_id or idempotency_key or None),
        )
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/journey/{session_id}/recognition/answer")
def answer_recognition(
    session_id: str, payload: AnswerRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    try:
        return journey_service.answer_recognition(db, session_id, payload.word_id, payload.passed, user.id)
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/journey/{session_id}/video/step")
def video_step(
    session_id: str, payload: VideoStepRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    try:
        return journey_service.update_video_step(
            db,
            session_id,
            payload.step,
            skipped=payload.skipped,
            sentence_index=payload.sentence_index,
            skip_remaining=payload.skip_remaining,
            user_id=user.id,
        )
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/journey/{session_id}/summary")
def submit_summary(
    session_id: str, payload: SummaryRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    try:
        return journey_service.submit_summary(
            db, session_id, text=payload.text, used_voice=payload.used_voice, transcript=payload.transcript,
            user_id=user.id,
        )
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/journey/{session_id}/skip")
def skip_stage(
    session_id: str, payload: SkipStageRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    try:
        return journey_service.skip_stage(db, session_id, payload.stage, user.id)
    except journey_service.JourneyError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
