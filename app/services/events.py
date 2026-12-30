"""Lightweight product analytics: append-only AppEvent rows + funnel / active-user queries.

Recording is best-effort (``safe_log`` never raises into business code). Events live in the same
SQLite database, so the 冲刺周 data board can be queried with zero extra infrastructure.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import AppEvent, JourneySession, ReviewAttempt, User, Video, now_utc

# Canonical funnel for the 精听 flow (screen -> next screen). The 看板 reports counts per step and
# conversion between consecutive steps within the requested window.
FUNNEL_STEPS = [
    ("video_opened", "打开课程"),
    ("journey_started", "开始精听"),
    ("journey_stage_done", "完成听词认词"),
    ("journey_completed", "完成精听"),
    ("wordbook_added", "加入单词本"),
    ("review_started", "开始复习"),
    ("review_attempt", "复习答题"),
]

# Allowed event names (unknown names are still stored but flagged in props for cleanliness).
KNOWN_EVENTS = {
    "video_opened",
    "video_uploaded",
    "journey_started",
    "journey_stage_done",
    "journey_completed",
    "wordbook_added",
    "review_session_started",
    "review_attempt",
    "review_completed",
    "share_opened",
    "share_clicked",
    "search_used",
    "home_view",
    "page_view",
    "report_viewed",
}


def log_event(
    db: Session,
    user_id: int | None,
    name: str,
    *,
    screen: str | None = None,
    props: dict | None = None,
) -> AppEvent:
    event = AppEvent(
        user_id=user_id,
        name=(name or "unknown")[:60],
        screen=(screen or None),
        props=_sanitize(props),
        created_at=now_utc(),
    )
    db.add(event)
    db.commit()
    return event


def safe_log(
    db: Session,
    user_id: int | None,
    name: str,
    *,
    screen: str | None = None,
    props: dict | None = None,
) -> AppEvent | None:
    """Best-effort event logging: analytics failures must never break a learning request."""
    try:
        return log_event(db, user_id, name, screen=screen, props=props)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return None


def _sanitize(props: dict | None) -> dict:
    """Only keep JSON-safe primitives; drop anything that looks like free text > 200 chars."""
    if not isinstance(props, dict):
        return {}
    out: dict = {}
    for key, value in list(props.items())[:20]:
        key = str(key)[:40]
        if isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str):
                value = value[:200]
            out[key] = value
        elif isinstance(value, (list, tuple)):
            out[key] = [str(v)[:80] for v in list(value)[:10]]
    return out


# ------------------------------------------------------------------ queries


def _window_start(days: int) -> datetime:
    days = max(1, min(int(days or 1), 90))
    return now_utc() - timedelta(days=days)


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalise to aware UTC before any comparison."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _local_day(value: datetime, tz_name: str = "Asia/Shanghai") -> str:
    from app.services.srs import resolve_tz

    value = _as_utc(value) or now_utc()
    return value.astimezone(resolve_tz(tz_name)).date().isoformat()


def event_counts(db: Session, days: int = 7) -> dict:
    start = _window_start(days)
    rows = (
        db.query(AppEvent.name, func.count(AppEvent.id))
        .filter(AppEvent.created_at >= start)
        .group_by(AppEvent.name)
        .all()
    )
    return {name: int(count) for name, count in rows}


def active_users(db: Session, days: int = 7, tz_name: str = "Asia/Shanghai") -> dict:
    """Active users per local day = users with any event, journey completion, or review attempt."""
    start = _window_start(days)
    by_day: dict[str, set[int]] = {}

    def _add(user_id: int | None, when: datetime | None):
        if user_id is None or when is None:
            return
        aware = _as_utc(when)
        if aware is None or aware < start:
            return
        by_day.setdefault(_local_day(aware, tz_name), set()).add(int(user_id))

    for uid, when in db.query(AppEvent.user_id, AppEvent.created_at).filter(AppEvent.created_at >= start).all():
        _add(uid, when)
    for uid, when in (
        db.query(JourneySession.user_id, JourneySession.updated_at)
        .filter(JourneySession.updated_at >= start)
        .all()
    ):
        _add(uid, when)
    for uid, when in db.query(ReviewAttempt.user_id, ReviewAttempt.created_at).filter(ReviewAttempt.created_at >= start).all():
        _add(uid, when)

    today = _local_day(now_utc(), tz_name)
    days_out = []
    tz_today = datetime.now(timezone.utc)
    for offset in range(days - 1, -1, -1):
        from app.services.srs import resolve_tz

        day = (tz_today.astimezone(resolve_tz(tz_name)) - timedelta(days=offset)).date().isoformat()
        users = by_day.get(day, set())
        days_out.append({"date": day, "active_users": len(users), "is_today": day == today})
    return {"days": days_out, "total_active_users": len({u for s in by_day.values() for u in s})}


def funnel(db: Session, days: int = 7) -> dict:
    """Counts per funnel step + step-to-step conversion within the window."""
    start = _window_start(days)
    counts: dict[str, int] = {}
    for name, _label in FUNNEL_STEPS:
        if name == "journey_started":
            # journey sessions created in the window (also derived from the JourneySession table)
            ev = db.query(func.count(func.distinct(AppEvent.user_id))).filter(
                AppEvent.name == name, AppEvent.created_at >= start
            ).scalar() or 0
            table = db.query(func.count(func.distinct(JourneySession.user_id))).filter(
                JourneySession.started_at >= start
            ).scalar() or 0
            counts[name] = int(max(ev, table))
        elif name == "journey_completed":
            ev = db.query(func.count(func.distinct(AppEvent.user_id))).filter(
                AppEvent.name == name, AppEvent.created_at >= start
            ).scalar() or 0
            table = db.query(func.count(func.distinct(JourneySession.user_id))).filter(
                JourneySession.completed_at >= start, JourneySession.status == "completed"
            ).scalar() or 0
            counts[name] = int(max(ev, table))
        elif name == "review_started":
            ev = db.query(func.count(func.distinct(AppEvent.user_id))).filter(
                AppEvent.name.in_(["review_session_started", "review_started"]), AppEvent.created_at >= start
            ).scalar() or 0
            table = db.query(func.count(func.distinct(ReviewAttempt.user_id))).filter(
                ReviewAttempt.created_at >= start
            ).scalar() or 0
            counts[name] = int(max(ev, table))
        elif name == "review_attempt":
            table = db.query(func.count(func.distinct(ReviewAttempt.user_id))).filter(
                ReviewAttempt.created_at >= start
            ).scalar() or 0
            ev = db.query(func.count(func.distinct(AppEvent.user_id))).filter(
                AppEvent.name == name, AppEvent.created_at >= start
            ).scalar() or 0
            counts[name] = int(max(ev, table))
        else:
            counts[name] = int(
                db.query(func.count(func.distinct(AppEvent.user_id)))
                .filter(AppEvent.name == name, AppEvent.created_at >= start)
                .scalar()
                or 0
            )
    steps = []
    prev: int | None = None
    for name, label in FUNNEL_STEPS:
        value = counts.get(name, 0)
        conversion = round(value / prev, 3) if prev else None
        steps.append({"step": name, "label": label, "users": value, "conversion_from_prev": conversion})
        prev = value
    return {"days": days, "steps": steps}


def summary(db: Session, days: int = 7) -> dict:
    """Dashboard payload: overview, daily activity, funnel, event counts, recent signals."""
    start = _window_start(days)
    users_total = db.query(func.count(User.id)).scalar() or 0
    users_new = db.query(func.count(User.id)).filter(User.created_at >= start).scalar() or 0
    videos_ready = db.query(func.count(Video.id)).filter(Video.status == "ready").scalar() or 0
    journey_completed = db.query(func.count(JourneySession.id)).filter(
        JourneySession.status == "completed", JourneySession.completed_at >= start
    ).scalar() or 0
    attempts = db.query(func.count(ReviewAttempt.id)).filter(ReviewAttempt.created_at >= start).scalar() or 0
    from app.models import WordbookEntry

    wordbook_total = db.query(func.count(WordbookEntry.id)).scalar() or 0
    return {
        "window_days": days,
        "overview": {
            "users_total": int(users_total),
            "users_new": int(users_new),
            "videos_ready": int(videos_ready),
            "journeys_completed": int(journey_completed),
            "review_attempts": int(attempts),
            "wordbook_total": int(wordbook_total),
        },
        "active": active_users(db, days),
        "funnel": funnel(db, days),
        "events": event_counts(db, days),
    }


def weekly_report(db: Session, user_id: int, *, today: datetime | None = None, tz_name: str = "Asia/Shanghai") -> dict:
    """Personal 7-day learning report for one user (学习周报雏形)."""
    from app.services.srs import resolve_tz

    tz = resolve_tz(tz_name)
    now = today or now_utc()
    local_today = now.astimezone(tz).date()
    start_local = local_today - timedelta(days=6)
    start_utc = datetime(start_local.year, start_local.month, start_local.day, tzinfo=tz).astimezone(timezone.utc)

    sessions = (
        db.query(JourneySession)
        .filter(JourneySession.user_id == user_id, JourneySession.updated_at >= start_utc)
        .all()
    )
    completed_sessions = [
        s for s in sessions if s.status == "completed" and _as_utc(s.completed_at) and _as_utc(s.completed_at) >= start_utc
    ]
    attempts = db.query(ReviewAttempt).filter(ReviewAttempt.user_id == user_id, ReviewAttempt.created_at >= start_utc).all()
    from app.models import WordbookEntry

    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user_id).all()
    added_entries = [e for e in entries if _as_utc(e.created_at) and _as_utc(e.created_at) >= start_utc]

    day_labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    by_day: dict[str, dict] = {}
    for offset in range(6, -1, -1):
        day = local_today - timedelta(days=offset)
        by_day[day.isoformat()] = {"date": day.isoformat(), "weekday": day_labels[day.weekday()], "journeys": 0, "reviews": 0, "minutes": 0.0}

    video_minutes: dict[str, float] = {}
    for s in completed_sessions:
        done_at = _as_utc(s.completed_at)
        if done_at is None:
            continue
        day = done_at.astimezone(tz).date().isoformat()
        if day in by_day:
            by_day[day]["journeys"] += 1
            if s.video_id not in video_minutes:
                v = db.get(Video, s.video_id)
                video_minutes[s.video_id] = (v.duration_ms if v else 0) / 60000.0
            by_day[day]["minutes"] += video_minutes[s.video_id]
    for a in attempts:
        created_at = _as_utc(a.created_at)
        if created_at is None:
            continue
        day = created_at.astimezone(tz).date().isoformat()
        if day in by_day:
            by_day[day]["reviews"] += 1

    days = [by_day[k] for k in sorted(by_day)]
    active_days = sum(1 for d in days if d["journeys"] or d["reviews"])
    review_good = sum(1 for a in attempts if a.rating in {"good", "easy"})
    review_by_mode: dict[str, int] = {}
    for a in attempts:
        review_by_mode[a.mode] = review_by_mode.get(a.mode, 0) + 1
    return {
        "week_start": start_local.isoformat(),
        "week_end": local_today.isoformat(),
        "summary": {
            "active_days": active_days,
            "journeys_completed": len(completed_sessions),
            "minutes_listened": round(sum(video_minutes.values()), 1),
            "review_attempts": len(attempts),
            "review_accuracy": round(review_good / len(attempts), 3) if attempts else 0.0,
            "words_added": len(added_entries),
            "wordbook_total": len(entries),
        },
        "days": days,
        "review_by_mode": review_by_mode,
        "wordbook": {
            "total": len(entries),
            "mastered": sum(1 for e in entries if e.status == "mastered"),
            "learning": sum(1 for e in entries if e.status == "learning"),
            "new": sum(1 for e in entries if e.status == "new"),
        },
    }
