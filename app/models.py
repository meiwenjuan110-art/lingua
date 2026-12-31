from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str = "") -> str:
    token = uuid.uuid4().hex[:12]
    return f"{prefix}{token}" if prefix else token


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


class User(Base):
    """Application account (email / phone + password, or WeChat mini-program openid)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True, unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(300), nullable=True)
    nickname: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    avatar_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")  # user|admin
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active|disabled
    wechat_openid: Mapped[str | None] = mapped_column(String(120), nullable=True, unique=True, index=True)
    wechat_unionid: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Per-user learning preferences (levels / round_limit for 精听), synced across devices.
    prefs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthToken(Base):
    """Server-side session token (hashed) issued on login; supports logout/revoke."""

    __tablename__ = "auth_tokens"
    __table_args__ = (Index("ix_auth_tokens_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (Index("ix_videos_status_created", "status", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("v_"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(300), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="upload")  # demo|upload|url|batch
    input_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="en")  # bilingual|en|none|link
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")  # queued|processing|ready|failed
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage: Mapped[str] = mapped_column(String(120), nullable=False, default="排队中")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Media files are stored relative to <data_dir>/media.
    original_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    ingest_options: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    subtitle_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    translation_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    asr_provider: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_stage: Mapped[str | None] = mapped_column(String(60), nullable=True)

    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Sharing: uploader opts in with `is_shared` at upload time; an admin then decides with
    # `shared_approved` whether the lesson is visible to every signed-in user.
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shared_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 系列课程：同一系列的多集课程共享 series_id，按 series_order 排序展示。
    series_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    series_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    series_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 难度分级索引（由 scripts/build_difficulty_index.py 写入；0-100 分 + l1..l4）
    difficulty_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    difficulty_level: Mapped[str | None] = mapped_column(String(8), nullable=True)
    sentences_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    words_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    phrases_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cet4_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cet6_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Used to evaluate the learner's spoken summary without an LLM.
    key_concepts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reference_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    sentences: Mapped[list["Sentence"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True, order_by="Sentence.idx"
    )
    words: Mapped[list["VideoWord"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True, order_by="VideoWord.id"
    )


class Sentence(Base):
    __tablename__ = "sentences"
    __table_args__ = (UniqueConstraint("video_id", "idx", name="uq_sentence_video_idx"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    text_en: Mapped[str] = mapped_column(Text, nullable=False)
    text_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    clip_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # relative to data/media
    zh_source: Mapped[str | None] = mapped_column(String(40), nullable=True)

    video: Mapped[Video] = relationship(back_populates="sentences")


class VideoWord(Base):
    __tablename__ = "video_words"
    __table_args__ = (
        Index("ix_video_words_video_type", "video_id", "item_type"),
        UniqueConstraint("video_id", "item_type", "term_key", name="uq_video_word_term"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    term: Mapped[str] = mapped_column(String(160), nullable=False)
    term_key: Mapped[str] = mapped_column(String(180), nullable=False)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="word")  # word|phrase
    ipa: Mapped[str | None] = mapped_column(String(160), nullable=True)
    meaning_zh: Mapped[str] = mapped_column(Text, nullable=False, default="")
    en_def: Mapped[str | None] = mapped_column(Text, nullable=True)  # Merriam-Webster learner definition
    usage_pattern: Mapped[str | None] = mapped_column(Text, nullable=True)  # phrase usage, e.g. "be used to + doing"
    pos: Mapped[str | None] = mapped_column(String(40), nullable=True)
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="extended")  # cet4|cet6|advanced|basic
    cet_tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    frequency: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    audio_us: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_uk: Mapped[str | None] = mapped_column(Text, nullable=True)
    contexts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    video: Mapped[Video] = relationship(back_populates="words")


class WordbookEntry(Base):
    __tablename__ = "wordbook_entries"
    __table_args__ = (
        Index("ix_wordbook_status", "status"),
        UniqueConstraint("user_id", "lemma_key", "item_type", name="uq_wordbook_user_term"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    term: Mapped[str] = mapped_column(String(160), nullable=False)
    lemma: Mapped[str] = mapped_column(String(120), nullable=False)
    lemma_key: Mapped[str] = mapped_column(String(140), nullable=False)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="word")
    # 学习轴（与形式轴 item_type 正交）：六类语言知识 + 分类来源（PROP-01 v2）。
    knowledge_type: Mapped[str] = mapped_column(String(20), nullable=False, default="word")
    classify_source: Mapped[str] = mapped_column(String(12), nullable=False, default="auto")
    ipa: Mapped[str | None] = mapped_column(String(160), nullable=True)
    meaning_zh: Mapped[str] = mapped_column(Text, nullable=False, default="")
    en_def: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage_pattern: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="cet4")
    cet_tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    audio_us: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_uk: Mapped[str | None] = mapped_column(Text, nullable=True)
    contexts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_video_id: Mapped[str | None] = mapped_column(
        ForeignKey("videos.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")  # new|learning|mastered
    mastery: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    recordings: Mapped[list["WordRecording"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan", passive_deletes=True, order_by="WordRecording.id.desc()"
    )


class WordRecording(Base):
    __tablename__ = "word_recordings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("wordbook_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(Text, nullable=False)  # relative to data/media
    mime: Mapped[str] = mapped_column(String(80), nullable=False, default="audio/webm")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    entry: Mapped[WordbookEntry] = relationship(back_populates="recordings")


class JourneySession(Base):
    __tablename__ = "journey_sessions"
    __table_args__ = (Index("ix_journey_video_status", "video_id", "status"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("j_"))
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="cet4")  # first selected level (compat)
    levels: Mapped[list | None] = mapped_column(JSON, nullable=True)  # all selected categories, e.g. ["cet4","tem4"]
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active|completed
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default="listening")
    # listening | recognition | video | summary | done
    listening_queue: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recognition_queue: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    progress: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    total_words: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    video: Mapped[Video] = relationship()
    word_states: Mapped[list["JourneyWordState"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True, order_by="JourneyWordState.position"
    )


class JourneyWordState(Base):
    __tablename__ = "journey_word_states"
    __table_args__ = (UniqueConstraint("session_id", "word_id", name="uq_journey_word"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("journey_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    word_id: Mapped[int] = mapped_column(ForeignKey("video_words.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    listening_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending|failed|passed
    listening_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    listening_misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recognition_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    recognition_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recognition_misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_extension: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    session: Mapped[JourneySession] = relationship(back_populates="word_states")
    word: Mapped[VideoWord] = relationship()


class BatchJob(Base):
    __tablename__ = "batch_jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("b_"))
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")  # queued|processing|completed|partial|failed
    items: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    default_level: Mapped[str] = mapped_column(String(20), nullable=False, default="cet6")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class WordDetail(Base):
    """Persisted rich word / phrase detail (扩展页), shared across courses and survives restarts."""

    __tablename__ = "word_details"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)  # e.g. "word:anxiety"
    term: Mapped[str] = mapped_column(String(160), nullable=False)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="word")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="ai")  # ai|offline
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    generated_at: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ReviewState(Base):
    """One SRS scheduling state per (user, wordbook entry).

    Mirrors Notion「背单词功能设计」的 UserVocabularyState：下次复习时间、间隔、遗忘次数、模式掌握度。
    所有时间戳为 UTC；计划查询按用户时区（默认 Asia/Shanghai）折算到本地日期。
    """

    __tablename__ = "review_states"
    __table_args__ = (
        UniqueConstraint("user_id", "entry_id", name="uq_review_state_user_entry"),
        Index("ix_review_state_user_due", "user_id", "next_due_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("wordbook_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    learning_state: Mapped[str] = mapped_column(String(20), nullable=False, default="new")  # new|learning|reviewing|mastered
    introduced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ease_factor: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overall_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # Per-mode confidence: {"text": 0.8, "audio": 0.4, "sentence": 0.6}
    mode_confidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Per-mode next due: {"text": "2026-12-24T00:00:00+00:00", ...}
    mode_due: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    entry: Mapped["WordbookEntry"] = relationship(backref="review_state")


class ReviewAttempt(Base):
    """Append-only record of one review answer (self-rating + optional objective correctness)."""

    __tablename__ = "review_attempts"
    __table_args__ = (Index("ix_review_attempt_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("wordbook_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="text")  # text|audio|sentence
    prompt_type: Mapped[str] = mapped_column(String(30), nullable=False, default="word_to_meaning")
    rating: Mapped[str] = mapped_column(String(20), nullable=False)  # again|hard|good|easy
    quality: Mapped[int] = mapped_column(Integer, nullable=False, default=2)  # 0..3
    correctness: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0/1 if objective answer
    response_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_replays: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prev_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    entry: Mapped["WordbookEntry"] = relationship()


class ReviewSession(Base):
    """One run of the daily review (start -> submit items -> complete); resume supported by id."""

    __tablename__ = "review_sessions"
    __table_args__ = (Index("ix_review_session_user_status", "user_id", "status"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rs_"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active|completed|abandoned
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="text")  # default mode for the run
    plan_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")  # local YYYY-MM-DD
    queue: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    answered: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    stats: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class DailyPlan(Base):
    """Per-user, per-local-date snapshot of today's review/new-word plan (and optional user override)."""

    __tablename__ = "daily_plans"
    __table_args__ = (UniqueConstraint("user_id", "plan_date", name="uq_daily_plan_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_date: Mapped[str] = mapped_column(String(10), nullable=False)
    due_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    due_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overdue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    user_override: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class AppEvent(Base):
    """Lightweight product analytics events (active users, funnel steps, retention)."""

    __tablename__ = "app_events"
    __table_args__ = (Index("ix_app_event_name_created", "name", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    screen: Mapped[str | None] = mapped_column(String(40), nullable=True)
    props: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ChatSession(Base):
    """One multi-turn AI Q&A conversation (ask a word / sentence / get correction feedback)."""

    __tablename__ = "chat_sessions"
    __table_args__ = (Index("ix_chat_session_user_updated", "user_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("cs_"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ChatMessage(Base):
    """A single message inside a ChatSession (role = user | assistant)."""

    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_message_session", "session_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="general")  # word|sentence|general|refused
    refused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Memo(Base):
    """flomo-style memo: a phrase/sentence selected from an AI answer (or written manually)."""

    __tablename__ = "memos"
    __table_args__ = (
        Index("ix_memo_user_created", "user_id", "created_at"),
        Index("ix_memo_user_review", "user_id", "last_reviewed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="chat")  # chat|manual|wordbook
    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    source_session_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class MemoReview(Base):
    """flomo-style periodic recap: a batch of older memos resurfaced together for one user."""

    __tablename__ = "memo_reviews"
    __table_args__ = (Index("ix_memo_review_user_date", "user_id", "review_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    review_date: Mapped[str] = mapped_column(String(10), nullable=False)  # local YYYY-MM-DD
    memo_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    reviewed_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Subscription(Base):
    """Subscription Center（订阅中心）: topic / source / ai_prompt subscriptions per user.

    - ``type``: topic（主题）| source（来源/媒体）| ai_prompt（自然语言需求）
    - ``value``: 主题词 / 来源（名称或 URL）/ 原始自然语言需求
    - ``conditions``: 结构化条件（topics / keywords / sources / constraints + parse_source）
    - ``frequency``: realtime | hourly | daily | weekly；``push_time`` 为本地 HH:MM；
      ``push_weekday`` 仅 weekly 使用（周一=0 … 周日=6）；``timezone`` 默认 Asia/Shanghai
    - ``status``: active | paused（取消订阅 = DELETE 删除）
    """

    __tablename__ = "subscriptions"
    __table_args__ = (
        Index("ix_subscriptions_user_status", "user_id", "status"),
        Index("ix_subscriptions_user_type", "user_id", "type"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("sub_"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False, default="topic")  # topic|source|ai_prompt
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    conditions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False, default="daily")  # realtime|hourly|daily|weekly
    push_time: Mapped[str | None] = mapped_column(String(5), nullable=True)  # local HH:MM
    push_weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0=Mon .. 6=Sun (weekly only)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active|paused
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ConfusableCache(Base):
    """Persisted confusables payload (近似音 / 近似形 / 一词多音 / 一词多义) per lowercase word.

    The confusables are derived offline from bundled resources and never change at runtime, so a
    word only needs to be computed once: the result is cached in memory (LRU) and in this table,
    so a cold start / container restart does not have to recompute every word again.
    """

    __tablename__ = "confusable_cache"

    term_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class Content(Base):
    """AI Content Engine（智能内容引擎）内容库条目：网页文章 / RSS 条目 / 粘贴文本。

    - ``source_type``: text（粘贴文本）| url（网页抓取）| rss（RSS/Atom 条目）
    - ``url_key``: 规范化 URL（去 www / 默认端口 / fragment / 追踪参数，查询参数排序），用于 URL 去重
    - ``content_hash`` = sha256(规范化标题 + 正文)，``title_hash`` / ``body_hash`` 用于跨来源去重
    - ``topic`` / ``difficulty``（A2|B1|B2|C1）/ ``summary`` / ``reading_time``（分钟，约 200 词/分钟）
    - ``analysis``: 理解细节（难度指标 metrics、关键词 keywords、主题得分 topic_scores）
    - 内容库为共享内容池：读取公开，导入需登录并记录 ``user_id``（用户删除时置空）
    """

    __tablename__ = "contents"
    __table_args__ = (
        Index("ix_contents_url_key", "url_key"),
        Index("ix_contents_content_hash", "content_hash"),
        Index("ix_contents_topic_difficulty", "topic", "difficulty"),
        Index("ix_contents_created", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("cnt_"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    url_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="text")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    topic: Mapped[str] = mapped_column(String(40), nullable=False, default="general")
    difficulty: Mapped[str] = mapped_column(String(8), nullable=False, default="B1")  # A2|B1|B2|C1
    difficulty_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary_method: Mapped[str] = mapped_column(String(10), nullable=False, default="rules")  # rules|ai
    reading_time: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    title_hash: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    body_hash: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    analysis: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class DailyDigest(Base):
    """PROP-03 Daily Digest：固定形态「1 片段 + 3 词 + 1 复习卡」站内快照，同日幂等。

    payload 为生成时快照（不随订阅/内容/词库后续变动而改写），零 AI 外呼、零外发通道。
    """

    __tablename__ = "daily_digests"
    __table_args__ = (
        UniqueConstraint("user_id", "digest_date", name="uq_digest_user_date"),
        Index("ix_digest_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ddg_"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    digest_date: Mapped[object] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="ready")  # ready|empty|failed
    subscription_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    feedback: Mapped[str | None] = mapped_column(String(12), nullable=True)  # like|dislike|None
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class PracticeItem(Base):
    """PROP-02: published exercise item; prompt / answer / evidence are stored separately."""

    __tablename__ = "practice_items"
    __table_args__ = (
        Index("ix_practice_item_kind_status", "kind", "status"),
        Index("ix_practice_item_hash", "item_hash"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pi_"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # collocation|sentence|reading
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="curated")  # derived|curated|ai_draft
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="published")  # draft|published|retired
    prompt: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    answer: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payload_meta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    item_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    content_id: Mapped[str | None] = mapped_column(ForeignKey("contents.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class PracticeSession(Base):
    """PROP-02: one exercise run (<=20 items), user-scoped."""

    __tablename__ = "practice_sessions"
    __table_args__ = (Index("ix_practice_session_user_kind_status", "user_id", "kind", "status"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ps_"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="mixed")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")  # active|completed|abandoned
    context: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    queue: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    answered: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class PracticeAttempt(Base):
    """PROP-02: append-only answer record; one per (session, item)."""

    __tablename__ = "practice_attempts"
    __table_args__ = (
        UniqueConstraint("session_id", "item_id", name="uq_practice_attempt_session_item"),
        Index("ix_practice_attempt_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("practice_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[str] = mapped_column(
        ForeignKey("practice_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answer: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    grade: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    idem_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    response_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
