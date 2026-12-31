"""PROP-03 Daily Digest pure-rule assembler (zero AI calls, zero outbound channels).

Fixed shape: 1 segment (3–5 min) + up to 3 words (with source) + 1 review card.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models import Content, ReviewState, Subscription, User, Video, VideoWord, WordbookEntry, now_utc
from app.services import subscriptions as sub_service

DEFAULT_TIMEZONE = sub_service.DEFAULT_TIMEZONE
MIN_READ_MINUTES = 3
MAX_READ_MINUTES = 5
MAX_WORDS = 3
MAX_RETRIES = 3


def _tz(name: str) -> tzinfo:
    """Resolve a timezone even on Windows hosts without the tzdata package."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, Exception):
        if name == DEFAULT_TIMEZONE or name in ("Asia/Chongqing", "Asia/Hong_Kong"):
            return timezone(timedelta(hours=8), name)
        return timezone.utc


def user_timezone(db: Session, user: User) -> tzinfo:
    sub = (
        db.query(Subscription)
        .filter(Subscription.user_id == user.id, Subscription.status == "active")
        .order_by(Subscription.created_at.desc())
        .first()
    )
    return _tz((sub.timezone if sub and sub.timezone else DEFAULT_TIMEZONE))


def user_local_date(db: Session, user: User, now: datetime | None = None) -> date:
    moment = now or now_utc()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(user_timezone(db, user)).date()


def digest_enabled(user: User) -> bool:
    prefs = user.prefs if isinstance(user.prefs, dict) else {}
    return prefs.get("digest_enabled") is not False


def set_digest_enabled(db: Session, user: User, enabled: bool) -> bool:
    prefs = dict(user.prefs or {})
    prefs["digest_enabled"] = bool(enabled)
    user.prefs = prefs
    db.commit()
    return bool(enabled)


def active_subscriptions(db: Session, user: User) -> list[Subscription]:
    return (
        db.query(Subscription)
        .filter(Subscription.user_id == user.id, Subscription.status == "active")
        .order_by(Subscription.created_at.desc())
        .all()
    )


def _subscription_terms(subs: list[Subscription]) -> set[str]:
    terms: set[str] = set()
    for s in subs:
        cond = s.conditions if isinstance(s.conditions, dict) else {}
        for key in ("topics", "keywords", "sources"):
            for val in (cond.get(key) or []):
                if isinstance(val, str) and val.strip():
                    terms.add(val.strip().lower())
        if s.value and s.value.strip():
            terms.add(s.value.strip().lower())
    return terms


def _pick_segment(db: Session, subs: list[Subscription]) -> dict | None:
    terms = _subscription_terms(subs)
    contents = db.query(Content).filter(Content.published_at.isnot(None)).order_by(Content.created_at.desc()).limit(120).all()
    in_range = [c for c in contents if MIN_READ_MINUTES <= int(c.reading_time or 0) <= MAX_READ_MINUTES]
    pool = in_range or [c for c in contents if int(c.reading_time or 0) > 0]

    def _content_score(c: Content) -> tuple:
        hay = f"{c.title} {c.topic} {c.summary} {c.source}".lower()
        hit = sum(1 for t in terms if t in hay)
        preferred = 1 if MIN_READ_MINUTES <= int(c.reading_time or 0) <= MAX_READ_MINUTES else 0
        return (hit, preferred, c.created_at or datetime.min.replace(tzinfo=timezone.utc))

    if pool:
        c = max(pool, key=_content_score)
        return {
            "kind": "content",
            "content_id": c.id,
            "video_id": None,
            "title": c.title,
            "url": c.url,
            "summary": c.summary,
            "reading_minutes": int(c.reading_time or 0),
            "topic": c.topic,
            "difficulty": c.difficulty,
            "source": c.source,
            "source_context": "contents",
        }
    videos = db.query(Video).filter(Video.status == "ready").order_by(Video.created_at.desc()).limit(60).all()
    minutes = lambda v: round(int(v.duration_ms or 0) / 60000)
    vpool = [v for v in videos if MIN_READ_MINUTES <= minutes(v) <= MAX_READ_MINUTES] or videos
    if not vpool:
        return None
    v = vpool[0]
    return {
        "kind": "video",
        "content_id": None,
        "video_id": v.id,
        "title": v.title,
        "url": None,
        "summary": (v.description or v.subtitle or "")[:240],
        "reading_minutes": max(1, minutes(v)),
        "topic": v.source_name or "精听课程",
        "difficulty": v.difficulty_level or "",
        "source": v.source_name or "LINGUA 精听课",
        "source_context": "videos",
    }


def _pick_words(db: Session, user: User, segment: dict | None) -> list[dict]:
    picked: list[dict] = []
    seen: set[str] = set()

    def _add(term: str, ipa: str | None, meaning: str, knowledge_type: str,
             source_video_id: str | None, source_title: str | None,
             contexts: list, audio_us: str | None, audio_uk: str | None):
        key = " ".join(term.lower().split())
        if not key or key in seen:
            return
        seen.add(key)
        ctx = ""
        for item in (contexts or []):
            if isinstance(item, dict):
                ctx = str(item.get("text_en") or item.get("sentence") or "")
                if ctx:
                    break
        picked.append({
            "term": term,
            "ipa": ipa or "",
            "meaning_zh": meaning or "",
            "knowledge_type": knowledge_type or "word",
            "source_video_id": source_video_id,
            "source_title": source_title,
            "context": ctx,
            "audio_us": audio_us,
            "audio_uk": audio_uk,
        })

    if segment and segment.get("video_id"):
        words = (
            db.query(VideoWord)
            .filter(VideoWord.video_id == segment["video_id"])
            .order_by(VideoWord.score.desc(), VideoWord.id.asc())
            .limit(12)
            .all()
        )
        for w in words:
            if len(picked) >= MAX_WORDS:
                break
            _add(w.term, w.ipa, w.meaning_zh, getattr(w, "item_type", "word") or "word",
                 segment["video_id"], segment["title"], w.contexts or [], w.audio_us, w.audio_uk)

    if len(picked) < MAX_WORDS:
        entries = (
            db.query(WordbookEntry)
            .filter(WordbookEntry.user_id == user.id, WordbookEntry.status.in_(("new", "learning")))
            .order_by(WordbookEntry.created_at.desc(), WordbookEntry.id.desc())
            .limit(20)
            .all()
        )
        for e in entries:
            if len(picked) >= MAX_WORDS:
                break
            _add(e.term, e.ipa, e.meaning_zh,
                 getattr(e, "knowledge_type", None) or ("word" if e.item_type == "word" else "phrase"),
                 e.source_video_id, e.source_title, e.contexts or [], e.audio_us, e.audio_uk)
    return picked[:MAX_WORDS]


def _pick_review_card(db: Session, user: User, now: datetime) -> dict | None:
    row = (
        db.query(ReviewState, WordbookEntry)
        .join(WordbookEntry, WordbookEntry.id == ReviewState.entry_id)
        .filter(ReviewState.user_id == user.id, ReviewState.next_due_at <= now)
        .order_by(ReviewState.next_due_at.asc())
        .first()
    )
    if row is not None:
        st, entry = row
        return {
            "mode": "due",
            "entry_id": entry.id,
            "term": entry.term,
            "due_label": "到期复习",
            "next_due_at": st.next_due_at.isoformat() if st.next_due_at else None,
        }
    entry = (
        db.query(WordbookEntry)
        .filter(WordbookEntry.user_id == user.id, WordbookEntry.status.in_(("new", "learning")))
        .order_by(WordbookEntry.created_at.desc(), WordbookEntry.id.desc())
        .first()
    )
    if entry is not None:
        return {"mode": "new", "entry_id": entry.id, "term": entry.term,
                "due_label": "建议新词", "next_due_at": None}
    return None


def assemble(db: Session, user: User, digest_date: date | None = None) -> dict:
    """Assemble today's digest snapshot; never writes or calls AI/external services."""
    subs = active_subscriptions(db, user)
    if not digest_enabled(user) or not subs:
        return {
            "status": "empty",
            "subscription_ids": [],
            "empty_reason": "还没有匹配的订阅或内容，去订阅中心设置后可收到每日精选",
            "payload": {},
        }
    segment = _pick_segment(db, subs)
    if segment is None:
        return {
            "status": "empty",
            "subscription_ids": [s.id for s in subs],
            "empty_reason": "今日暂无可推荐的片段与课程",
            "payload": {},
        }
    now = now_utc()
    words = _pick_words(db, user, segment)
    review_card = _pick_review_card(db, user, now)
    return {
        "status": "ready",
        "subscription_ids": [s.id for s in subs],
        "empty_reason": None,
        "payload": {
            "segment": segment,
            "words": words,
            "review_card": review_card,
            "generated_at": now.isoformat(),
            "generator": "rule",
        },
    }


def retry_due(retry_count: int, updated_at: datetime | None, now: datetime | None = None) -> bool:
    """Failed digests retry up to MAX_RETRIES times with 5/15/30-minute backoff."""
    if retry_count >= MAX_RETRIES or updated_at is None:
        return False
    backoff = (5, 15, 30)[min(retry_count, 2)]
    moment = now or now_utc()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    ref = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=timezone.utc)
    return moment >= ref + timedelta(minutes=backoff)
