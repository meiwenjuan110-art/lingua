"""PROP-03 Daily Digest offline scheduler: 15-minute scan, push_time buckets, idempotent.

Zero external delivery (no email / SMS / push): daily digests are站内 only.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_session_factory
from app.models import DailyDigest, Subscription, User, now_utc
from app.services import digest_assembler as assembler

logger = logging.getLogger("lingua.digest")
SCAN_INTERVAL_SECONDS = 15 * 60
MAX_USERS_PER_SCAN = 200


def _push_window_ok(subs: list[Subscription], local_now: datetime) -> bool:
    """At least one active subscription's local push_time window has been reached."""
    weekday = local_now.weekday()  # Mon=0..Sun=6
    hhmm = local_now.strftime("%H:%M")
    for sub in subs:
        freq = sub.frequency or "daily"
        if freq == "weekly" and sub.push_weekday is not None and int(sub.push_weekday) != weekday:
            continue
        push = sub.push_time or "08:00"
        # realtime / hourly are folded into the daily digest per Q4; daily/weekly respect push_time.
        if hhmm >= push and (datetime.strptime(hhmm, "%H:%M") - datetime.strptime(push, "%H:%M")).total_seconds() <= 60 * 60 * 12:
            return True
    return False


def run_once(db: Session | None = None, now: datetime | None = None) -> dict:
    """Generate due digests; returns counts. Safe to call repeatedly and concurrently."""
    own_session = db is None
    session = db or get_session_factory()()
    moment = now or now_utc()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    stats = {"scanned": 0, "created": 0, "retries": 0, "skipped": 0}
    try:
        user_ids = [
            r[0] for r in session.query(Subscription.user_id)
            .filter(Subscription.status == "active")
            .distinct()
            .limit(MAX_USERS_PER_SCAN)
            .all()
        ]
        for uid in user_ids:
            user = session.get(User, uid)
            if user is None or not assembler.digest_enabled(user):
                continue
            subs = assembler.active_subscriptions(session, user)
            if not subs:
                continue
            tz = assembler.user_timezone(session, user)
            local_now = moment.astimezone(tz)
            if not _push_window_ok(subs, local_now):
                continue
            day = local_now.date()
            stats["scanned"] += 1
            row = (
                session.query(DailyDigest)
                .filter(DailyDigest.user_id == user.id, DailyDigest.digest_date == day)
                .first()
            )
            if row is not None and row.status in ("ready", "empty"):
                stats["skipped"] += 1
                continue
            if row is not None and row.status == "failed":
                if not assembler.retry_due(int(row.retry_count or 0), row.updated_at, moment):
                    stats["skipped"] += 1
                    continue
                row.retry_count = int(row.retry_count or 0) + 1
            result = assembler.assemble(session, user, day)
            try:
                if row is None:
                    session.add(DailyDigest(
                        user_id=user.id,
                        digest_date=day,
                        status=result["status"],
                        subscription_ids=result["subscription_ids"],
                        payload=result["payload"],
                        retry_count=0,
                    ))
                else:
                    row.status = result["status"]
                    row.subscription_ids = result["subscription_ids"]
                    row.payload = result["payload"]
                session.commit()
                stats["created" if row is None else "retries"] += 1
            except IntegrityError:
                session.rollback()
                stats["skipped"] += 1
            except Exception:
                session.rollback()
                logger.exception("digest generation failed for user %s", uid)
                try:
                    existing = (
                        session.query(DailyDigest)
                        .filter(DailyDigest.user_id == uid, DailyDigest.digest_date == day)
                        .first()
                    )
                    if existing is None:
                        session.add(DailyDigest(
                            user_id=uid, digest_date=day, status="failed",
                            subscription_ids=[s.id for s in subs],
                            payload={"empty_reason": "今日精选生成失败，稍后会自动重试"},
                            retry_count=0,
                        ))
                    else:
                        existing.status = "failed"
                        existing.retry_count = int(existing.retry_count or 0) + 1
                    session.commit()
                except Exception:
                    session.rollback()
        return stats
    finally:
        if own_session:
            session.close()


def scheduler_loop(stop_event: threading.Event | None = None) -> None:
    stop = stop_event or threading.Event()
    while not stop.is_set():
        try:
            run_once()
        except Exception:
            logger.exception("digest scheduler scan failed")
        stop.wait(SCAN_INTERVAL_SECONDS)


def start_digest_scheduler() -> threading.Thread:
    thread = threading.Thread(target=scheduler_loop, name="lingua-digest-scheduler", daemon=True)
    thread.start()
    return thread
