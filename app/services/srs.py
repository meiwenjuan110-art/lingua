"""Spaced-repetition (SRS) scheduling + daily plan for the wordbook / 背单词 feature.

Database columns on ``WordbookEntry`` (``status`` / ``mastery``) stay untouched for backward
compatibility with the wordbook UI & existing clients; this module layers a full review state on
top (``ReviewState``), mirroring Notion「背单词功能设计｜文字·语音·句子」:

- 3 practice modes: ``text`` (看文字), ``audio`` (看语音), ``sentence`` (看句子)
- 4 self ratings: ``again`` (忘记了) / ``hard`` (有点熟) / ``good`` (记住了) / ``easy`` (太简单)
- deterministic schedule (no ML): again → <1 天(round 内重来), hard → 1 天, good/easy → 1/3/7/14/30 天
- daily plan = overdue + due today + suggested new words; all persisted so it survives restarts
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import (
    DailyPlan,
    ReviewAttempt,
    ReviewSession,
    ReviewState,
    User,
    WordbookEntry,
    iso,
    now_utc,
)

# ---------------------------------------------------------------- constants

MODES = ("text", "audio", "sentence")
MODE_LABELS = {"text": "看文字", "audio": "看语音", "sentence": "看句子"}
MODE_PROMPTS = {
    "text": ("word_to_meaning", "看单词回忆释义 / 拼写"),
    "audio": ("audio_to_word", "听后回忆单词"),
    "sentence": ("sentence_cloze", "根据原句补全目标词"),
}
RATINGS = ("again", "hard", "good", "easy")
RATING_QUALITY = {"again": 0, "hard": 1, "good": 2, "easy": 3}
QUALITY_TO_RATING = {0: "again", 1: "hard", 2: "good", 3: "easy"}
RATING_LABELS = {"again": "忘记了", "hard": "有点熟", "good": "记住了", "easy": "太简单"}

# Candidate intervals (days) for a successful review. Easiness adjusts them; user data can
# re-calibrate these constants later. Notion states these are candidates, not promises.
GOOD_INTERVALS = [1, 3, 7, 14, 30]
EASY_FACTOR = 1.25
HARD_FACTOR = 0.6
MASTERED_INTERVAL_DAYS = 60  # interval >= 60d and rating good/easy → learning_state = mastered
NEW_INTRO_INTERVAL_DAYS = 1  # first successful study → come back tomorrow
EAST_FACTOR_MIN, EAST_FACTOR_MAX = 1.3, 2.8

DEFAULT_PREFS = {
    "daily_new_target": 10,
    "daily_review_limit": 100,
    "new_word_policy": "review_first",  # review_first | review_only | pause_new
    "reminder_time": "20:00",
    "timezone": "Asia/Shanghai",
}

# New words are scheduled by due_at, so all new entries default to "now" (immediately eligible).
SESSION_MIN = 1
SESSION_MAX = 500


class SRSError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


# ---------------------------------------------------------------- time helpers


_TZ_FALLBACK_OFFSET = {"Asia/Shanghai": 8, "Asia/Chongqing": 8, "Asia/Hong_Kong": 8, "UTC": 0, "Etc/UTC": 0}


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def resolve_tz(name: str | None):
    key = (name or "Asia/Shanghai").strip() or "Asia/Shanghai"
    try:
        return ZoneInfo(key)
    except Exception:
        return timezone(timedelta(hours=_TZ_FALLBACK_OFFSET.get(key, 8)), key)


def today_in_tz(tz: ZoneInfo | None = None) -> date:
    return datetime.now(timezone.utc).astimezone(tz or resolve_tz("Asia/Shanghai")).date()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# ---------------------------------------------------------------- prefs


def review_prefs(user: User) -> dict:
    """Effective SRS preferences for a user (stored under users.prefs['review'])."""
    raw = user.prefs if isinstance(user.prefs, dict) else {}
    stored = raw.get("review") if isinstance(raw.get("review"), dict) else {}
    prefs = dict(DEFAULT_PREFS)
    for key in DEFAULT_PREFS:
        if key in stored and stored[key] is not None:
            prefs[key] = stored[key]
    # sanity clamp
    try:
        prefs["daily_new_target"] = max(0, min(200, int(prefs["daily_new_target"])))
    except (TypeError, ValueError):
        prefs["daily_new_target"] = DEFAULT_PREFS["daily_new_target"]
    try:
        prefs["daily_review_limit"] = max(0, min(1000, int(prefs["daily_review_limit"])))
    except (TypeError, ValueError):
        prefs["daily_review_limit"] = DEFAULT_PREFS["daily_review_limit"]
    if prefs.get("new_word_policy") not in {"review_first", "review_only", "pause_new"}:
        prefs["new_word_policy"] = "review_first"
    return prefs


def save_review_prefs(user: User, payload: dict) -> dict:
    raw = dict(user.prefs or {}) if isinstance(user.prefs, dict) else {}
    stored = dict(raw.get("review") or {}) if isinstance(raw.get("review"), dict) else {}
    for key in DEFAULT_PREFS:
        if key in payload and payload[key] is not None:
            stored[key] = payload[key]
    prefs = dict(DEFAULT_PREFS)
    prefs.update({k: v for k, v in stored.items() if v is not None})
    try:
        prefs["daily_new_target"] = max(0, min(200, int(prefs["daily_new_target"])))
    except (TypeError, ValueError):
        prefs["daily_new_target"] = DEFAULT_PREFS["daily_new_target"]
    try:
        prefs["daily_review_limit"] = max(0, min(1000, int(prefs["daily_review_limit"])))
    except (TypeError, ValueError):
        prefs["daily_review_limit"] = DEFAULT_PREFS["daily_review_limit"]
    if prefs.get("new_word_policy") not in {"review_first", "review_only", "pause_new"}:
        prefs["new_word_policy"] = "review_first"
    raw["review"] = prefs
    user.prefs = raw
    return prefs


def review_goal(user: User, plan_date: str) -> dict:
    raw = user.prefs if isinstance(user.prefs, dict) else {}
    goals = raw.get("review_goals") if isinstance(raw.get("review_goals"), dict) else {}
    return {
        "date": plan_date,
        "daily_new_target": goals.get("daily_new_target"),
        "daily_review_limit": goals.get("daily_review_limit"),
        "new_word_policy": goals.get("new_word_policy"),
    }


def set_review_goal(user: User, plan_date: str, payload: dict) -> dict:
    raw = dict(user.prefs or {}) if isinstance(user.prefs, dict) else {}
    goals = dict(raw.get("review_goals") or {}) if isinstance(raw.get("review_goals"), dict) else {}
    for key in ("daily_new_target", "daily_review_limit", "new_word_policy"):
        if payload.get(key) is None:
            goals.pop(key, None)
        else:
            goals[key] = payload[key]
    if goals:
        goals["date"] = plan_date
        raw["review_goals"] = goals
    else:
        raw.pop("review_goals", None)
    user.prefs = raw
    return review_goal(user, plan_date)


# ---------------------------------------------------------------- state


def state_for_entry(db: Session, entry: WordbookEntry) -> ReviewState:
    st = db.query(ReviewState).filter(ReviewState.entry_id == entry.id).first()
    if st is None:
        st = ReviewState(user_id=entry.user_id or 0, entry_id=entry.id)
        db.add(st)
        db.flush()
    return st


def ensure_state_for_entries(db: Session, entries: list[WordbookEntry]) -> list[ReviewState]:
    if not entries:
        return []
    ids = [e.id for e in entries]
    existing = {s.entry_id: s for s in db.query(ReviewState).filter(ReviewState.entry_id.in_(ids)).all()}
    out: list[ReviewState] = []
    for e in entries:
        st = existing.get(e.id)
        if st is None:
            st = ReviewState(user_id=e.user_id or 0, entry_id=e.id)
            db.add(st)
            out.append(st)
        else:
            out.append(st)
    if out:
        db.flush()
    return out


def ensure_all_states(db: Session, user_id: int) -> None:
    """Create ReviewState rows for any wordbook entries the user added before SRS existed."""
    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user_id).all()
    if not entries:
        return
    ids = [e.id for e in entries]
    have = {row[0] for row in db.query(ReviewState.entry_id).filter(ReviewState.entry_id.in_(ids)).all()}
    missing = [e for e in entries if e.id not in have]
    if missing:
        for e in missing:
            db.add(ReviewState(user_id=user_id, entry_id=e.id))
        db.commit()


def state_payload(st: ReviewState, entry: WordbookEntry | None = None) -> dict:
    data = {
        "id": st.id,
        "entry_id": st.entry_id,
        "learning_state": st.learning_state,
        "introduced_at": iso(st.introduced_at),
        "last_reviewed_at": iso(st.last_reviewed_at),
        "next_due_at": iso(st.next_due_at),
        "interval_days": st.interval_days,
        "ease_factor": round(float(st.ease_factor or 2.5), 2),
        "repetitions": st.repetitions,
        "lapses": st.lapses,
        "overall_confidence": round(float(st.overall_confidence or 0), 2),
        "mode_confidence": st.mode_confidence or {},
        "mode_due": st.mode_due or {},
        "is_due": is_due(st),
    }
    if entry is not None:
        data["entry"] = entry_brief(entry)
    return data


def entry_brief(entry: WordbookEntry) -> dict:
    return {
        "id": entry.id,
        "term": entry.term,
        "lemma": entry.lemma,
        "lemma_key": entry.lemma_key,
        "item_type": entry.item_type,
        "knowledge_type": getattr(entry, "knowledge_type", "word") or "word",
        "ipa": entry.ipa,
        "meaning_zh": entry.meaning_zh,
        "en_def": entry.en_def,
        "usage_pattern": entry.usage_pattern,
        "level": entry.level,
        "cet_tags": entry.cet_tags or [],
        "contexts": entry.contexts or [],
        "audio_us": entry.audio_us,
        "audio_uk": entry.audio_uk,
        "source_video_id": entry.source_video_id,
        "source_title": entry.source_title,
        "status": entry.status,
        "mastery": entry.mastery,
    }


def is_due(st: ReviewState, now: datetime | None = None) -> bool:
    due = _as_utc(st.next_due_at)
    return due is None or due <= (now or now_utc())


# ---------------------------------------------------------------- scheduling


def _next_interval_good(prev_interval: int, prev_reps: int, ease: float, quality: int) -> int:
    """Deterministic interval for a successful review (good/easy)."""
    if prev_reps <= 0:
        base = GOOD_INTERVALS[0]  # first successful study → 1 day
    elif prev_interval <= 0:
        base = GOOD_INTERVALS[0]
    elif prev_reps >= len(GOOD_INTERVALS):
        base = int(round(prev_interval * max(ease, 1.5)))
    else:
        base = GOOD_INTERVALS[min(prev_reps, len(GOOD_INTERVALS) - 1)]
    if quality >= 3:  # easy
        base = int(round(base * EASY_FACTOR))
    return max(1, base)


def apply_review(
    db: Session,
    *,
    st: ReviewState,
    rating: str,
    mode: str = "text",
    response_ms: int | None = None,
    audio_replays: int = 0,
    correctness: int | None = None,
    session_id: str | None = None,
    entry: WordbookEntry | None = None,
    now: datetime | None = None,
    prompt_type: str | None = None,
) -> tuple[ReviewState, ReviewAttempt]:
    """Update the SRS state for one review and append a ReviewAttempt (caller commits).

    SM-2 style deterministic update:
      again → lapse: reset repetitions, halve ease (min 1.3), interval 0 (due later today),
              learning_state back to `learning`, confidence down.
      hard  → lapses untouched; reps += 1; interval = max(1, prev*0.6) (or 1 if new);
              ease -= 0.15 (min 1.3); confidence slightly down.
      good  → reps += 1; ease unchanged; interval from the candidate ladder;
              confidence up.
      easy  → reps += 1; ease += 0.15 (max 2.8); interval ladder * 1.25; confidence up more.
    The mode confidence (text/audio/sentence) is updated independently, so a word that is only
    weak in listening keeps appearing in audio mode.
    """
    rating = (rating or "").strip().lower()
    if rating not in RATINGS:
        raise SRSError("评分仅支持 again / hard / good / easy", 422)
    mode = (mode or "text").strip().lower()
    if mode not in MODES:
        raise SRSError("练习模式仅支持 text / audio / sentence", 422)

    now = now or now_utc()
    quality = RATING_QUALITY[rating]
    prev_interval = int(st.interval_days or 0)
    prev_reps = int(st.repetitions or 0)
    ease = float(st.ease_factor or 2.5)
    confidence = float(st.overall_confidence or 0.0)
    modes_conf = dict(st.mode_confidence or {})
    mode_due = dict(st.mode_due or {})

    if rating == "again":
        ease = max(EAST_FACTOR_MIN, ease - 0.3)
        st.repetitions = 0
        st.lapses = int(st.lapses or 0) + 1
        new_interval = 0
        st.next_due_at = now + timedelta(minutes=10)  # "本轮稍后重现" — same-day re-review
        st.learning_state = "learning"
        confidence = max(0.0, confidence - 0.35)
        mode_conf_value = max(0.0, float(modes_conf.get(mode, 0.0)) - 0.4)
    elif rating == "hard":
        new_interval = max(1, int(round(prev_interval * HARD_FACTOR))) if prev_interval > 0 else 1
        ease = max(EAST_FACTOR_MIN, ease - 0.15)
        st.repetitions = prev_reps + 1
        st.next_due_at = now + timedelta(days=new_interval)
        st.learning_state = "learning"
        confidence = max(0.0, confidence - 0.08)
        mode_conf_value = max(0.0, float(modes_conf.get(mode, 0.0)) - 0.12)
    elif rating == "good":
        new_interval = _next_interval_good(prev_interval, prev_reps, ease, 2)
        st.repetitions = prev_reps + 1
        st.next_due_at = now + timedelta(days=new_interval)
        st.learning_state = "mastered" if new_interval >= MASTERED_INTERVAL_DAYS else "reviewing"
        confidence = min(1.0, confidence + 0.12)
        mode_conf_value = min(1.0, float(modes_conf.get(mode, 0.0)) + 0.15)
    else:  # easy
        ease = min(EAST_FACTOR_MAX, ease + 0.15)
        new_interval = _next_interval_good(prev_interval, prev_reps, ease, 3)
        st.repetitions = prev_reps + 1
        st.next_due_at = now + timedelta(days=new_interval)
        st.learning_state = "mastered" if new_interval >= MASTERED_INTERVAL_DAYS else "reviewing"
        confidence = min(1.0, confidence + 0.2)
        mode_conf_value = min(1.0, float(modes_conf.get(mode, 0.0)) + 0.25)

    st.ease_factor = round(ease, 3)
    st.interval_days = new_interval
    st.overall_confidence = round(confidence, 3)
    st.last_reviewed_at = now
    if st.introduced_at is None:
        st.introduced_at = now
    modes_conf[mode] = round(mode_conf_value, 3)
    st.mode_confidence = modes_conf
    # per-mode next due: the mode just practised gets the new due time; other modes keep theirs.
    mode_due[mode] = iso(st.next_due_at)
    st.mode_due = mode_due
    st.updated_at = now

    attempt = ReviewAttempt(
        user_id=st.user_id,
        entry_id=st.entry_id,
        session_id=session_id,
        mode=mode,
        prompt_type=prompt_type or MODE_PROMPTS[mode][0],
        rating=rating,
        quality=quality,
        correctness=correctness,
        response_ms=response_ms,
        audio_replays=max(0, int(audio_replays or 0)),
        prev_interval_days=prev_interval,
        new_interval_days=new_interval,
        created_at=now,
    )
    db.add(attempt)

    # Keep the wordbook status/mastery mirror in sync for existing UI filters.
    if entry is not None:
        entry.status = "mastered" if st.learning_state == "mastered" else (
            "learning" if st.learning_state in {"learning", "reviewing"} else entry.status
        )
        entry.mastery = int(round(min(1.0, max(0.0, confidence)) * 100))
        entry.updated_at = now
    db.flush()
    return st, attempt


# ---------------------------------------------------------------- daily plan


def _clamp_minutes(count: int, per_item_seconds: float = 12.0) -> int:
    if count <= 0:
        return 0
    return max(1, int(round(count * per_item_seconds / 60.0)))


def _compute_daily_plan(
    db: Session,
    user: User,
    plan_date: date,
    *,
    now: datetime | None = None,
) -> dict:
    """Build today's SRS task snapshot (overdue + due today + suggested new words)."""
    now = now or now_utc()
    tz = resolve_tz(review_prefs(user).get("timezone"))
    ensure_all_states(db, user.id)

    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user.id).all()
    entry_by_id = {e.id: e for e in entries}
    states = db.query(ReviewState).filter(ReviewState.user_id == user.id).all()
    states = [s for s in states if s.entry_id in entry_by_id]

    local_today_start_utc = datetime(plan_date.year, plan_date.month, plan_date.day, tzinfo=tz).astimezone(timezone.utc)
    local_today_end_utc = (datetime(plan_date.year, plan_date.month, plan_date.day, tzinfo=tz) + timedelta(days=1)).astimezone(timezone.utc)

    due_items: list[ReviewState] = []
    overdue = 0
    new_states: list[ReviewState] = []
    for st in states:
        due = _as_utc(st.next_due_at) or now
        if st.learning_state in {"new"} and st.last_reviewed_at is None:
            new_states.append(st)
            continue
        if due <= now:
            due_items.append(st)
            if due < local_today_start_utc:
                overdue += 1
        elif due < local_today_end_utc:
            due_items.append(st)

    # Ordering: most overdue first, then entries with more lapses, then lower confidence.
    due_items.sort(key=lambda s: (
        _as_utc(s.next_due_at) or now,
        -int(s.lapses or 0),
        float(s.overall_confidence or 0),
    ))
    new_states.sort(key=lambda s: ((entry_by_id[s.entry_id].created_at or now), s.entry_id))

    prefs = review_prefs(user)
    goal = review_goal(user, plan_date.isoformat())

    def _goal(key: str, default_key: str) -> int:
        value = goal.get(key)
        if value is None:
            value = prefs.get(default_key)
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return int(prefs.get(default_key) or 0)

    review_limit = _goal("daily_review_limit", "daily_review_limit")
    new_target = _goal("daily_new_target", "daily_new_target")
    policy = goal.get("new_word_policy") or prefs.get("new_word_policy") or "review_first"

    due_ids = [s.entry_id for s in due_items[:review_limit]] if review_limit > 0 else []
    due_total = len(due_items)
    overdue_total = overdue

    # Suggested new words: shrink automatically when review load is high.
    if policy == "pause_new" or policy == "review_only":
        recommended_new = 0
    else:
        recommended_new = new_target
        if due_total > 0:
            backlog_ratio = min(1.0, due_total / 40.0)
            recommended_new = int(round(new_target * (1.0 - 0.7 * backlog_ratio)))
        if overdue_total >= max(1, new_target):
            recommended_new = min(recommended_new, max(0, new_target // 2))
        recommended_new = max(0, min(recommended_new, len(new_states)))
    new_ids = [s.entry_id for s in new_states[:recommended_new]]

    estimated = _clamp_minutes(len(due_ids) + len(new_ids))
    plan = {
        "plan_date": plan_date.isoformat(),
        "due_ids": due_ids,
        "due_total": due_total,
        "overdue_count": overdue_total,
        "new_ids": new_ids,
        "recommended_new_count": recommended_new,
        "new_available": len(new_states),
        "estimated_minutes": estimated,
        "user_override": goal,
        "review_limit": review_limit,
        "daily_new_target": new_target,
        "new_word_policy": policy,
        "reason": _plan_reason(due_total, overdue_total, recommended_new, new_target, policy),
    }
    return plan


def _plan_reason(due_total: int, overdue: int, recommended_new: int, new_target: int, policy: str) -> str:
    if policy in {"pause_new", "review_only"}:
        return f"今天有 {due_total} 个到期词（含 {overdue} 个过期），已暂停新词，先复习完。"
    if due_total == 0 and recommended_new == 0:
        return "今天没有到期复习，也没有可学的新词，去单词本加词吧。"
    if recommended_new == 0 and new_target > 0:
        return f"复习负荷较高（到期 {due_total} 个，过期 {overdue} 个），今天建议只复习、不学新词。"
    if due_total > 0:
        return f"今天有 {due_total} 个到期词（过期 {overdue} 个），建议先完成复习，再学 {recommended_new} 个新词。"
    return f"今天没有到期复习，建议学习 {recommended_new} 个新词。"


def get_or_create_daily_plan(db: Session, user: User, plan_date: date | None = None, *, refresh: bool = True) -> DailyPlan:
    tz = resolve_tz(review_prefs(user).get("timezone"))
    plan_date = plan_date or today_in_tz(tz)
    row = (
        db.query(DailyPlan)
        .filter(DailyPlan.user_id == user.id, DailyPlan.plan_date == plan_date.isoformat())
        .first()
    )
    if row is not None and not refresh:
        return row
    computed = _compute_daily_plan(db, user, plan_date)
    if row is None:
        row = DailyPlan(
            user_id=user.id,
            plan_date=plan_date.isoformat(),
            due_ids=computed["due_ids"],
            due_total=computed["due_total"],
            overdue_count=computed["overdue_count"],
            new_ids=computed["new_ids"],
            recommended_new_count=computed["recommended_new_count"],
            user_override={k: v for k, v in computed["user_override"].items() if v is not None},
            estimated_minutes=computed["estimated_minutes"],
        )
        db.add(row)
    else:
        row.due_ids = computed["due_ids"]
        row.due_total = computed["due_total"]
        row.overdue_count = computed["overdue_count"]
        row.new_ids = computed["new_ids"]
        row.recommended_new_count = computed["recommended_new_count"]
        row.user_override = {k: v for k, v in computed["user_override"].items() if v is not None}
        row.estimated_minutes = computed["estimated_minutes"]
        row.updated_at = now_utc()
    db.commit()
    db.refresh(row)
    return row


def short_plan(db: Session, user: User, plan_date: date | None = None) -> dict:
    """Compact daily plan summary for the home page / 今日复习 entry.

    ``due_total`` only counts scheduled SRS reviews (words already studied before and due/overdue
    today); freshly-added words that were never reviewed are counted in ``recommended_new_count``.
    A learner who has just finished a lesson therefore has ``due_total == 0`` but still has cards
    to study today — ``today_total`` / ``has_tasks`` cover both kinds so the home entry shows
    「今日复习」 whenever there is anything to do, not only when a past review is due.
    """
    row = get_or_create_daily_plan(db, user, plan_date)
    today_total = int(row.due_total or 0) + int(row.recommended_new_count or 0)
    return {
        "plan_date": row.plan_date,
        "due_total": row.due_total,
        "overdue_count": row.overdue_count,
        "recommended_new_count": row.recommended_new_count,
        "today_total": today_total,
        "estimated_minutes": row.estimated_minutes,
        "new_word_policy": review_prefs(user).get("new_word_policy"),
        "has_due": row.due_total > 0,
        "has_tasks": today_total > 0,
    }


# ---------------------------------------------------------------- sessions


def create_session(
    db: Session,
    user: User,
    mode: str = "text",
    *,
    limit: int | None = None,
    include_new: bool = True,
    now: datetime | None = None,
) -> ReviewSession:
    """Start (or resume) a review session from today's plan.

    - Only due/overdue items for the current plan; new words follow after review items.
    - If an active session already exists for the same mode & plan date, it is resumed and any
      newly-due items are appended so progress is never lost.
    """
    mode = (mode or "text").strip().lower()
    if mode not in MODES:
        raise SRSError("练习模式仅支持 text / audio / sentence", 422)
    now = now or now_utc()
    tz = resolve_tz(review_prefs(user).get("timezone"))
    plan_date = today_in_tz(tz).isoformat()
    plan = get_or_create_daily_plan(db, user)

    active = (
        db.query(ReviewSession)
        .filter(
            ReviewSession.user_id == user.id,
            ReviewSession.status == "active",
            ReviewSession.plan_date == plan_date,
        )
        .order_by(ReviewSession.updated_at.desc())
        .first()
    )
    queue_ids: list[int] = list(plan.due_ids) if include_new else list(plan.due_ids)
    if include_new:
        queue_ids += [eid for eid in plan.new_ids if eid not in queue_ids]

    if active is not None:
        # Resume: keep remaining order, append newly due items not yet queued/answered.
        already = set(active.queue or []) | {a.get("entry_id") for a in (active.answered or [])}
        for eid in queue_ids:
            if eid not in already:
                active.queue = list(active.queue or []) + [eid]
        active.mode = mode
        active.updated_at = now
        db.commit()
        db.refresh(active)
        return active

    queue_ids = list(dict.fromkeys([int(i) for i in queue_ids]))
    if limit and limit > 0:
        queue_ids = queue_ids[: max(SESSION_MIN, min(int(limit), SESSION_MAX))]
    if not queue_ids:
        raise SRSError("今天没有到期复习或新词，先去单词本加一些词吧", 409)
    session = ReviewSession(
        user_id=user.id,
        status="active",
        mode=mode,
        plan_date=plan_date,
        queue=queue_ids,
        answered=[],
        stats={},
        started_at=now,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def _get_owned_session(db: Session, session_id: str, user: User) -> ReviewSession:
    session = db.get(ReviewSession, session_id)
    if session is None or session.user_id != user.id:
        raise SRSError("复习会话不存在或已结束", 404)
    return session


def serialize_session(db: Session, session: ReviewSession, *, include_items: bool = True) -> dict:
    entries = db.query(WordbookEntry).filter(WordbookEntry.id.in_(list(session.queue or []) + [a.get("entry_id") for a in (session.answered or [])])).all()
    entry_by_id = {e.id: e for e in entries}
    answered_ids = {a.get("entry_id") for a in (session.answered or [])}
    current_id = next((eid for eid in (session.queue or []) if eid not in answered_ids), None)
    current = None
    if current_id is not None and current_id in entry_by_id:
        entry = entry_by_id[current_id]
        current = {
            "entry": entry_brief(entry),
            "prompt_type": MODE_PROMPTS[session.mode][0],
            "mode": session.mode,
        }
    items = []
    if include_items:
        for idx, eid in enumerate(session.queue or []):
            entry = entry_by_id.get(eid)
            if entry is None:
                continue
            items.append({
                "position": idx,
                "entry": entry_brief(entry),
                "answered": eid in answered_ids,
                "is_current": eid == current_id,
            })
    total = len(session.queue or [])
    return {
        "session_id": session.id,
        "status": session.status,
        "mode": session.mode,
        "mode_label": MODE_LABELS.get(session.mode, session.mode),
        "plan_date": session.plan_date,
        "total": total,
        "answered_count": len(session.answered or []),
        "remaining": max(0, total - len(session.answered or [])),
        "current": current,
        "items": items,
        "stats": session.stats or {},
        "started_at": iso(session.started_at),
        "completed_at": iso(session.completed_at),
        "updated_at": iso(session.updated_at),
    }


def get_session(db: Session, session_id: str, user: User) -> dict:
    session = _get_owned_session(db, session_id, user)
    return serialize_session(db, session)


def answer_session(
    db: Session,
    session_id: str,
    user: User,
    *,
    entry_id: int,
    rating: str,
    mode: str | None = None,
    response_ms: int | None = None,
    audio_replays: int = 0,
    prompt_type: str | None = None,
) -> dict:
    session = _get_owned_session(db, session_id, user)
    if session.status != "active":
        raise SRSError("该复习会话已结束，请开始新的复习", 409)
    queue = list(session.queue or [])
    answered_ids = {a.get("entry_id") for a in (session.answered or [])}
    if entry_id not in queue:
        raise SRSError("该单词不在当前复习队列中", 422)
    if entry_id in answered_ids:
        # 已经答过（重复提交 / 重试 / 乱序到达）：幂等返回，不再重复计分。
        prev = next((a for a in (session.answered or []) if a.get("entry_id") == entry_id), None)
        attempt = db.get(ReviewAttempt, int(prev.get("attempt_id"))) if prev and prev.get("attempt_id") else None
        entry = db.get(WordbookEntry, entry_id)
        st = state_for_entry(db, entry) if entry is not None else None
        return {
            "session": serialize_session(db, session, include_items=False),
            "attempt": attempt_payload(attempt) if attempt is not None else None,
            "review_state": state_payload(st, entry) if st is not None and entry is not None else None,
            "completed": session.status == "completed",
            "already_answered": True,
        }
    entry = db.get(WordbookEntry, entry_id)
    if entry is None or entry.user_id != user.id:
        raise SRSError("单词不存在", 404)
    st = state_for_entry(db, entry)
    now = now_utc()
    mode = (mode or session.mode or "text").strip().lower()
    st, attempt = apply_review(
        db,
        st=st,
        rating=rating,
        mode=mode,
        response_ms=response_ms,
        audio_replays=audio_replays,
        session_id=session.id,
        entry=entry,
        now=now,
        prompt_type=prompt_type,
    )
    session.answered = list(session.answered or []) + [{
        "entry_id": entry_id,
        "rating": rating,
        "mode": mode,
        "attempt_id": attempt.id,
        "next_due_at": iso(st.next_due_at),
        "answered_at": iso(now),
    }]
    stats = dict(session.stats or {})
    stats["total"] = stats.get("total", 0) + 1
    stats[rating] = stats.get(rating, 0) + 1
    stats.setdefault("by_mode", {})
    stats["by_mode"][mode] = stats["by_mode"].get(mode, 0) + 1
    session.stats = stats
    remaining = [eid for eid in queue if eid not in {a.get("entry_id") for a in session.answered}]
    if not remaining:
        session.status = "completed"
        session.completed_at = now
    session.updated_at = now
    db.commit()
    db.refresh(session)
    db.refresh(entry)
    return {
        "session": serialize_session(db, session, include_items=False),
        "attempt": attempt_payload(attempt),
        "review_state": state_payload(st, entry),
        "completed": session.status == "completed",
    }


def attempt_payload(attempt: ReviewAttempt) -> dict:
    return {
        "id": attempt.id,
        "entry_id": attempt.entry_id,
        "session_id": attempt.session_id,
        "mode": attempt.mode,
        "prompt_type": attempt.prompt_type,
        "rating": attempt.rating,
        "quality": attempt.quality,
        "correctness": attempt.correctness,
        "response_ms": attempt.response_ms,
        "audio_replays": attempt.audio_replays,
        "prev_interval_days": attempt.prev_interval_days,
        "new_interval_days": attempt.new_interval_days,
        "created_at": iso(attempt.created_at),
    }


def quick_review(
    db: Session,
    user: User,
    *,
    entry_id: int,
    rating: str,
    mode: str = "text",
    response_ms: int | None = None,
    audio_replays: int = 0,
) -> dict:
    """Review one word outside a session (used by 单词本 / 词卡的直接复习)."""
    entry = db.get(WordbookEntry, entry_id)
    if entry is None or entry.user_id != user.id:
        raise SRSError("单词不存在", 404)
    st = state_for_entry(db, entry)
    st, attempt = apply_review(
        db, st=st, rating=rating, mode=mode, response_ms=response_ms,
        audio_replays=audio_replays, entry=entry,
    )
    db.commit()
    db.refresh(entry)
    db.refresh(st)
    return {"attempt": attempt_payload(attempt), "review_state": state_payload(st, entry)}


def schedule_view(db: Session, user: User, *, date_from: date, date_to: date) -> dict:
    """Upcoming due counts grouped by local date (今天 / 未来 7 天 / 全部)."""
    ensure_all_states(db, user.id)
    tz = resolve_tz(review_prefs(user).get("timezone"))
    now = now_utc()
    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user.id).all()
    entry_by_id = {e.id: e for e in entries}
    states = [s for s in db.query(ReviewState).filter(ReviewState.user_id == user.id).all() if s.entry_id in entry_by_id]
    items: list[dict] = []
    for st in states:
        due = _as_utc(st.next_due_at) or now
        local_day = due.astimezone(tz).date()
        if local_day < date_from or local_day > date_to:
            continue
        items.append({"entry": entry_brief(entry_by_id[st.entry_id]), "state": state_payload(st, None), "due_date": local_day.isoformat()})
    items.sort(key=lambda x: (x["due_date"], x["state"]["next_due_at"] or ""))
    return {"from": date_from.isoformat(), "to": date_to.isoformat(), "items": items}


def review_stats(db: Session, user: User) -> dict:
    """Aggregate review counts used on the 背词主页 and 周报."""
    ensure_all_states(db, user.id)
    now = now_utc()
    today = today_in_tz(resolve_tz(review_prefs(user).get("timezone")))
    week_start = today - timedelta(days=6)
    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user.id).all()
    states = db.query(ReviewState).filter(ReviewState.user_id == user.id).all()
    attempts = db.query(ReviewAttempt).filter(ReviewAttempt.user_id == user.id).all()
    by_day: dict[str, int] = {}
    correct = total = 0
    for a in attempts:
        created = _as_utc(a.created_at) or now
        day = created.astimezone(resolve_tz(review_prefs(user).get("timezone"))).date()
        if day >= week_start:
            by_day[day.isoformat()] = by_day.get(day.isoformat(), 0) + 1
        if a.rating in {"good", "easy"}:
            correct += 1
        total += 1
    days = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        days.append({"date": d.isoformat(), "count": by_day.get(d.isoformat(), 0)})
    return {
        "entries_total": len(entries),
        "states": {
            "new": sum(1 for s in states if s.learning_state == "new"),
            "learning": sum(1 for s in states if s.learning_state == "learning"),
            "reviewing": sum(1 for s in states if s.learning_state == "reviewing"),
            "mastered": sum(1 for s in states if s.learning_state == "mastered"),
        },
        "attempts_total": total,
        "accuracy_recent": round(correct / total, 3) if total else 0.0,
        "weekly": days,
    }
