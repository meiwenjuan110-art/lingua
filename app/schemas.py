from __future__ import annotations

from pydantic import BaseModel, Field


class UrlImportRequest(BaseModel):
    url: str = Field(min_length=8, max_length=1000)
    title: str | None = Field(default=None, max_length=200)
    shared: bool = False


class AdminVideoVisibilityRequest(BaseModel):
    """Admin decision: make a lesson visible to all users (or hide it again)."""

    visible: bool


class JourneyPrefsRequest(BaseModel):
    levels: list[str] | None = None
    round_limit: int | str | None = None


class JourneyStartRequest(BaseModel):
    level: str = "cet4"
    levels: list[str] | None = None
    segment: int | None = None
    restart: bool = False
    # Round size: 12 (default), any positive int, or "all" (练习本类别 / 本段全部单词).
    limit: int | str | None = None


class SkipStageRequest(BaseModel):
    stage: str


class AnswerRequest(BaseModel):
    word_id: int
    passed: bool
    # Merged "听词 + 认词" stage: two judgements sent together. When provided they decide `passed`
    # (heard AND seen); the legacy single `passed` flag still works for old clients.
    heard: bool | None = None
    seen: bool | None = None
    # 幂等键：同一个 client_id 重复提交（双击 / 重试 / 断线重发）只计一次。
    client_id: str | None = Field(default=None, max_length=80)


class VideoStepRequest(BaseModel):
    step: str
    skipped: bool = False
    sentence_index: int | None = None
    skip_remaining: bool = False


class SummaryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    used_voice: bool = False
    transcript: str | None = Field(default=None, max_length=4000)


class WordbookAddRequest(BaseModel):
    word_ids: list[int] = Field(default_factory=list, max_length=200)


class WordbookUpdateRequest(BaseModel):
    status: str | None = None
    mastery: int | None = Field(default=None, ge=0, le=100)
    knowledge_type: str | None = Field(
        default=None,
        pattern="^(word|phrase|collocation|pattern|expression|phrasal_verb)$",
    )


class BatchItemRequest(BaseModel):
    url: str
    title: str | None = None


class BatchCreateRequest(BaseModel):
    items: list[BatchItemRequest] = Field(min_length=1, max_length=10)
    level: str = "cet6"


# ---------- accounts / auth ----------

class RegisterRequest(BaseModel):
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    password: str = Field(min_length=1, max_length=128)
    nickname: str | None = Field(default=None, max_length=40)


class LoginRequest(BaseModel):
    identifier: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class WechatLoginRequest(BaseModel):
    code: str = Field(min_length=1, max_length=300)
    nickname: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = Field(default=None, max_length=500)


class ChangePasswordRequest(BaseModel):
    old_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class ProfileUpdateRequest(BaseModel):
    nickname: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = Field(default=None, max_length=500)


class AdminUserUpdateRequest(BaseModel):
    role: str | None = None
    status: str | None = None
    nickname: str | None = Field(default=None, max_length=40)
    refuse_non_english: bool | None = None


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=6, max_length=128)


# ---------- review / SRS (背单词) ----------

class ReviewPrefsRequest(BaseModel):
    daily_new_target: int | None = Field(default=None, ge=0, le=200)
    daily_review_limit: int | None = Field(default=None, ge=0, le=1000)
    new_word_policy: str | None = Field(default=None, pattern="^(review_first|review_only|pause_new)$")
    reminder_time: str | None = Field(default=None, max_length=5)
    timezone: str | None = Field(default=None, max_length=64)


class ReviewGoalRequest(BaseModel):
    date: str | None = Field(default=None, max_length=10)
    daily_new_target: int | None = Field(default=None, ge=0, le=200)
    daily_review_limit: int | None = Field(default=None, ge=0, le=1000)
    new_word_policy: str | None = Field(default=None, pattern="^(review_first|review_only|pause_new)$")
    reset: bool = False


class ReviewSessionStartRequest(BaseModel):
    mode: str = Field(default="text", pattern="^(text|audio|sentence)$")
    limit: int | None = Field(default=None, ge=1, le=500)
    include_new: bool = True


class ReviewAnswerRequest(BaseModel):
    entry_id: int
    rating: str = Field(pattern="^(again|hard|good|easy)$")
    mode: str | None = Field(default=None, pattern="^(text|audio|sentence)$")
    response_ms: int | None = Field(default=None, ge=0, le=600000)
    audio_replays: int = Field(default=0, ge=0, le=50)


# ---------- analytics / events ----------

class EventBatchRequest(BaseModel):
    events: list[dict] = Field(default_factory=list, max_length=50)


class ShareTrackRequest(BaseModel):
    channel: str = Field(default="link", max_length=30)
    target: str | None = Field(default=None, max_length=120)
    referrer: str | None = Field(default=None, max_length=300)


# ---------- AI tutor chat / memos / daily recap / refuse switch ----------

class ChatSessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=80)


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=40)


class MemoCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    note: str | None = Field(default=None, max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=8)
    source_message_id: int | None = None
    source_session_id: str | None = Field(default=None, max_length=40)
    source: str | None = Field(default=None, max_length=20)


class MemoUpdateRequest(BaseModel):
    content: str | None = Field(default=None, max_length=4000)
    note: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = None


class AIAssistantPrefsRequest(BaseModel):
    refuse_non_english: bool | None = None
