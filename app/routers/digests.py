"""Daily Digest API (PROP-03 v2): today / history / detail / feedback / preferences.

All endpoints require login and are scoped to the caller's own ``user_id``; resources of other
users return 404. No AI calls and no outbound channels.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import DailyDigest, Subscription, User, now_utc
from app.schemas_digests import DigestFeedbackRequest, DigestPreferencesRequest
from app.services import digest_assembler as assembler

router = APIRouter(tags=["digests"])


def _get_own_digest(db: Session, digest_id: str, user: User) -> DailyDigest:
    row = db.query(DailyDigest).filter(DailyDigest.id == digest_id, DailyDigest.user_id == user.id).first()
    if row is None:
        raise HTTPException(404, "每日精选不存在或不属于当前用户")
    return row


def _ensure_today(db: Session, user: User, day: date) -> DailyDigest:
    row = db.query(DailyDigest).filter(DailyDigest.user_id == user.id, DailyDigest.digest_date == day).first()
    if row is not None:
        return row
    result = assembler.assemble(db, user, day)
    row = DailyDigest(
        user_id=user.id,
        digest_date=day,
        status=result["status"],
        subscription_ids=result["subscription_ids"],
        payload=result["payload"],
        feedback=None,
        read_at=None,
        retry_count=0,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(DailyDigest).filter(DailyDigest.user_id == user.id, DailyDigest.digest_date == day).first()
        if existing is None:
            raise HTTPException(409, "今日精选正在生成，请稍后重试")
        return existing
    db.refresh(row)
    return row


def _title_of(row: DailyDigest) -> str:
    segment = (row.payload or {}).get("segment") or {}
    return segment.get("title") or ("今日精选暂无内容" if row.status == "empty" else "今日精选")


@router.get("/digests/today")
def digest_today(
    day: Annotated[str | None, Query(alias="date", pattern="^\\d{4}-\\d{2}-\\d{2}$")] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    target = date.fromisoformat(day) if day else assembler.user_local_date(db, user)
    row = _ensure_today(db, user, target)
    subs = assembler.active_subscriptions(db, user)
    return {
        "date": target.isoformat(),
        "enabled": assembler.digest_enabled(user),
        "status": row.status,
        "id": row.id,
        "digest": row.payload if row.status == "ready" else None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "feedback": row.feedback,
        "has_active_subscription": bool(subs),
        "empty_reason": (row.payload or {}).get("empty_reason") or "还没有匹配的订阅或内容",
    }


@router.get("/digests")
def digest_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(DailyDigest).filter(DailyDigest.user_id == user.id)
    total = q.count()
    rows = q.order_by(DailyDigest.digest_date.desc(), DailyDigest.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [
            {
                "id": r.id,
                "date": r.digest_date.isoformat() if isinstance(r.digest_date, date) else str(r.digest_date),
                "status": r.status,
                "title": _title_of(r),
                "read_at": r.read_at.isoformat() if r.read_at else None,
                "feedback": r.feedback,
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "has_more": page * page_size < total,
    }


@router.get("/digests/{digest_id}")
def digest_detail(
    digest_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = _get_own_digest(db, digest_id, user)
    if row.read_at is None:
        row.read_at = now_utc()
        db.commit()
    return {
        "id": row.id,
        "date": row.digest_date.isoformat() if isinstance(row.digest_date, date) else str(row.digest_date),
        "status": row.status,
        "digest": row.payload if row.status == "ready" else None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "feedback": row.feedback,
        "empty_reason": (row.payload or {}).get("empty_reason"),
    }


@router.post("/digests/{digest_id}/feedback")
def digest_feedback(
    digest_id: str,
    payload: DigestFeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = _get_own_digest(db, digest_id, user)
    row.feedback = payload.feedback
    db.commit()
    return {"id": row.id, "feedback": row.feedback}


@router.post("/digests/preferences")
def digest_preferences(
    payload: DigestPreferencesRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    enabled = assembler.set_digest_enabled(db, user, payload.enabled)
    return {"enabled": enabled}
