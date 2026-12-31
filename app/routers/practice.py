"""PROP-02 Practice API: collocation / sentence / reading with evidence-after-submit.

Answer, evidence and explanation never appear in any pre-submission response; all responses
are built through ``practice_bank.serialize_item_public()`` whitelists.
"""
from __future__ import annotations

import hashlib
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import PracticeAttempt, PracticeItem, PracticeSession, User, now_utc
from app.schemas_practice import PracticeAnswerRequest, PracticeSessionCreateRequest
from app.services import events as events_service
from app.services import practice_bank as bank
from app.services import practice_grade as grader

router = APIRouter(tags=["practice"])


def _get_session(db: Session, session_id: str, user: User) -> PracticeSession:
    row = db.query(PracticeSession).filter(PracticeSession.id == session_id, PracticeSession.user_id == user.id).first()
    if row is None:
        raise HTTPException(404, "练习会话不存在或不属于当前用户")
    return row


def _item(db: Session, item_id: str) -> PracticeItem:
    row = db.get(PracticeItem, item_id)
    if row is None or row.status != "published":
        raise HTTPException(404, "题目不存在或已下线")
    return row


def _find_attempt(db: Session, session_id: str, item_id: str, idem: str | None) -> PracticeAttempt | None:
    if idem:
        row = db.query(PracticeAttempt).filter(PracticeAttempt.idem_key == idem).first()
        if row is not None:
            return row
    return (
        db.query(PracticeAttempt)
        .filter(PracticeAttempt.session_id == session_id, PracticeAttempt.item_id == item_id)
        .first()
    )


def _attempt_response(db: Session, session: PracticeSession, item: PracticeItem,
                      attempt: PracticeAttempt, *, idempotent: bool) -> dict:
    queue = list(session.queue or [])
    next_item = None
    for iid in queue:
        if db.query(PracticeAttempt).filter(
            PracticeAttempt.session_id == session.id, PracticeAttempt.item_id == iid
        ).first() is None:
            nxt = db.get(PracticeItem, iid)
            if nxt is not None and nxt.status == "published":
                next_item = bank.serialize_item_public(nxt)
                break
    answered = db.query(PracticeAttempt).filter(PracticeAttempt.session_id == session.id).count()
    correct = db.query(PracticeAttempt).filter(
        PracticeAttempt.session_id == session.id, PracticeAttempt.is_correct.is_(True)
    ).count()
    return {
        "attempt_id": attempt.id,
        "item_id": item.id,
        "correct": bool(attempt.is_correct),
        "score": float(attempt.score or 0.0),
        "method": (attempt.grade or {}).get("method", "rule"),
        "fallback": bool((attempt.grade or {}).get("fallback", False)),
        "feedback": (attempt.grade or {}).get("feedback", []),
        "answer": item.answer or {},
        "explanation": item.explanation or "",
        "evidence": item.evidence or {},
        "next": next_item,
        "session": {
            "answered_count": answered,
            "total": len(queue),
            "correct_count": correct,
            "status": session.status,
        },
        "completed": session.status == "completed" or answered >= len(queue),
        "idempotent": idempotent,
    }


def _session_payload(db: Session, session: PracticeSession) -> dict:
    queue = list(session.queue or [])
    answered_ids = {
        r[0] for r in db.query(PracticeAttempt.item_id)
        .filter(PracticeAttempt.session_id == session.id).all()
    }
    current = None
    for iid in queue:
        if iid not in answered_ids:
            item = db.get(PracticeItem, iid)
            if item is not None and item.status == "published":
                current = bank.serialize_item_public(item)
                break
    return {
        "session_id": session.id,
        "kind": session.kind,
        "status": session.status,
        "total": len(queue),
        "resumed": False,
        "current": current,
        "answered_count": len(answered_ids),
        "correct_count": db.query(PracticeAttempt).filter(
            PracticeAttempt.session_id == session.id, PracticeAttempt.is_correct.is_(True)
        ).count(),
    }


@router.get("/practice/meta")
def practice_meta(db: Session = Depends(get_db)) -> dict:
    counts = dict(db.query(PracticeItem.kind, func.count(PracticeItem.id))
                  .filter(PracticeItem.status == "published").group_by(PracticeItem.kind).all())
    settings = get_settings()
    return {
        "kinds": [
            {"key": k, "label": bank.KIND_LABELS[k], "desc": bank.KIND_DESC[k],
             "available_count": int(counts.get(k, 0))}
            for k in bank.KINDS
        ],
        "can_ai_grade": bool(settings.ai_enabled),
        "limits": {"max_per_session": bank.MAX_PER_SESSION, "max_text": bank.MAX_TEXT},
    }


@router.post("/practice/sessions")
def start_session(
    payload: PracticeSessionCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    kind = payload.kind
    if kind != "mixed" and kind not in bank.KINDS:
        raise HTTPException(422, "练习类型仅支持 collocation / sentence / reading / mixed")
    if not payload.restart:
        existing = (
            db.query(PracticeSession)
            .filter(PracticeSession.user_id == user.id, PracticeSession.kind == kind,
                    PracticeSession.status == "active")
            .order_by(PracticeSession.created_at.desc())
            .first()
        )
        if existing is not None:
            data = _session_payload(db, existing)
            data["resumed"] = True
            return data
    if kind == "mixed":
        queue: list[str] = []
        for k in bank.KINDS:
            queue.extend(bank.build_queue(db, user.id, k, limit=max(1, payload.limit // 3)))
        queue = queue[: payload.limit]
    else:
        queue = bank.build_queue(db, user.id, kind, limit=payload.limit, entry_ids=payload.entry_ids)
    if not queue:
        raise HTTPException(404, "题库准备中，暂未找到可练习的题目")
    session = PracticeSession(
        user_id=user.id, kind=kind, status="active",
        context={"limit": payload.limit, "content_id": payload.content_id,
                 "entry_ids": payload.entry_ids, "rule": "derive_from_wordbook"},
        queue=queue, answered={}, stats={"total": len(queue), "answered": 0, "correct": 0, "score_sum": 0.0},
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    events_service.safe_log(db, user.id, "practice_session_started", screen="practice",
                            props={"kind": kind, "total": len(queue)})
    return _session_payload(db, session)


@router.get("/practice/sessions/{session_id}")
def get_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _session_payload(db, _get_session(db, session_id, user))


@router.post("/practice/sessions/{session_id}/answers")
def submit_answer(
    session_id: str,
    payload: PracticeAnswerRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    session = _get_session(db, session_id, user)
    if session.status == "completed":
        raise HTTPException(409, "本轮练习已完成")
    if payload.item_id not in (session.queue or []):
        raise HTTPException(422, "该题目不属于本轮练习")
    item = _item(db, payload.item_id)
    idem = None
    if idempotency_key:
        idem = hashlib.sha256(f"{session_id}:{payload.item_id}:{idempotency_key}".encode()).hexdigest()[:48]
    existing = _find_attempt(db, session_id, payload.item_id, idem)
    if existing is not None:
        return _attempt_response(db, session, item, existing, idempotent=True)

    started = time.monotonic()
    answer_norm: dict = {}
    grade: dict = {}
    if item.kind in ("collocation", "reading"):
        choice = (payload.choice or "").strip().upper()
        options = [str(o.get("key") or "").upper() for o in (item.prompt or {}).get("options", []) if isinstance(o, dict)]
        if choice not in options:
            raise HTTPException(422, "请选择一个有效选项")
        answer_norm = {"choice": choice}
        score, ok = bank.grade_choice(item, choice)
        grade = {"method": "rule", "feedback": [item.explanation or ("答对了！" if ok else "再看一下搭配与语境。")],
                 "missing": [], "fallback": False}
    else:
        text = (payload.text or "").strip()
        if not text:
            raise HTTPException(422, "请填写仿写句子")
        if '"' in text or "<" in text or ">" in text:
            text = text.replace('"', "'").replace("<", "").replace(">", "")
        answer_norm = {"text": text}
        settings = get_settings()
        grade = grader.grade_sentence(text, {"prompt": item.prompt, "answer": item.answer}, settings,
                                      db=db, user_id=user.id, use_ai=payload.ai_grade)
        score = float(grade["score"])
        ok = score >= 0.6
    grade["latency_ms"] = int((time.monotonic() - started) * 1000)
    attempt = PracticeAttempt(
        user_id=user.id, session_id=session.id, item_id=item.id,
        answer=answer_norm, is_correct=ok, score=score, grade=grade, idem_key=idem,
        response_ms=payload.response_ms,
    )
    answered = dict(session.answered or {})
    answered[item.id] = {"attempt_id": 0, "correct": ok, "score": round(score, 3)}
    session.answered = answered
    total_answered = len(answered)
    stats = dict(session.stats or {})
    stats.update({"answered": total_answered,
                  "correct": sum(1 for v in answered.values() if v.get("correct")),
                  "score_sum": round(sum(float(v.get("score") or 0) for v in answered.values()), 3)})
    session.stats = stats
    if total_answered >= len(session.queue or []):
        session.status = "completed"
        session.completed_at = now_utc()
    try:
        db.add(attempt)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_attempt(db, session_id, payload.item_id, idem)
        if existing is None:
            raise HTTPException(409, "该题已提交，请刷新后再试")
        return _attempt_response(db, session, item, existing, idempotent=True)
    db.refresh(attempt)
    answered[item.id] = {"attempt_id": attempt.id, "correct": ok, "score": round(score, 3)}
    session.answered = answered
    db.commit()
    events_service.safe_log(db, user.id, "practice_answer", screen="practice",
                            props={"kind": item.kind, "correct": ok, "method": grade.get("method"),
                                   "fallback": grade.get("fallback", False)})
    return _attempt_response(db, session, item, attempt, idempotent=False)


@router.get("/practice/sessions/{session_id}/result")
def session_result(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_session(db, session_id, user)
    attempts = (
        db.query(PracticeAttempt)
        .filter(PracticeAttempt.session_id == session.id)
        .order_by(PracticeAttempt.created_at.asc(), PracticeAttempt.id.asc())
        .all()
    )
    items = []
    for a in attempts:
        item = db.get(PracticeItem, a.item_id)
        if item is None:
            continue
        items.append({
            "item_id": item.id,
            "kind": item.kind,
            "prompt_summary": {"stem": (item.prompt or {}).get("stem") or (item.prompt or {}).get("question") or (item.prompt or {}).get("pattern") or ""},
            "your_answer": a.answer or {},
            "correct": bool(a.is_correct),
            "score": float(a.score or 0.0),
            "method": (a.grade or {}).get("method", "rule"),
            "feedback": (a.grade or {}).get("feedback", []),
            "answer": item.answer or {},
            "explanation": item.explanation or "",
            "evidence": item.evidence or {},
        })
    return {"session_id": session.id, "kind": session.kind, "status": session.status,
            "stats": session.stats or {}, "items": items}


@router.get("/practice/stats")
def practice_stats(
    page: int = Query(default=1, ge=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    by_kind: dict[str, dict] = {}
    rows = (
        db.query(PracticeAttempt.item_id, PracticeAttempt.is_correct)
        .filter(PracticeAttempt.user_id == user.id)
        .all()
    )
    for item_id, correct in rows:
        item = db.get(PracticeItem, item_id)
        kind = item.kind if item else "unknown"
        bucket = by_kind.setdefault(kind, {"answered": 0, "correct": 0, "accuracy": 0.0})
        bucket["answered"] += 1
        bucket["correct"] += 1 if correct else 0
    for bucket in by_kind.values():
        bucket["accuracy"] = round(bucket["correct"] / bucket["answered"], 3) if bucket["answered"] else 0.0
    recent = (
        db.query(PracticeSession)
        .filter(PracticeSession.user_id == user.id)
        .order_by(PracticeSession.created_at.desc())
        .offset((page - 1) * 10).limit(10).all()
    )
    return {
        "by_kind": by_kind,
        "recent": [{"session_id": s.id, "kind": s.kind, "status": s.status,
                    "stats": s.stats or {}, "created_at": s.created_at.isoformat() if s.created_at else None}
                   for s in recent],
    }
