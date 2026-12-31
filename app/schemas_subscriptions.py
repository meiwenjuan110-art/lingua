"""Pydantic request models for the Subscription Center（订阅中心）API."""
from __future__ import annotations

from pydantic import BaseModel, Field


class SubscriptionCreateRequest(BaseModel):
    type: str = Field(default="topic", max_length=20, description="topic | source | ai_prompt")
    name: str | None = Field(default=None, max_length=120)
    # topic: 主题词；source: 来源名称或 URL；ai_prompt: 自然语言需求（也可用 prompt 字段）
    value: str | None = Field(default=None, max_length=2000)
    prompt: str | None = Field(default=None, max_length=2000)
    frequency: str | None = Field(default=None, max_length=20, description="realtime | hourly | daily | weekly")
    push_time: str | None = Field(default=None, max_length=10, description="本地推送时间 HH:MM")
    push_weekday: int | str | None = Field(default=None, description="仅 weekly：0-6（周一=0）或 周一…周日 / monday…sunday")
    timezone: str | None = Field(default=None, max_length=64)
    conditions: dict | None = Field(default=None, description="附加结构化条件（写入 constraints）")
    status: str | None = Field(default="active", max_length=20)
    use_ai: bool = Field(default=True, description="ai_prompt 解析时是否优先调用大模型（失败自动回退规则解析）")


class SubscriptionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    value: str | None = Field(default=None, max_length=2000)
    prompt: str | None = Field(default=None, max_length=2000)
    frequency: str | None = Field(default=None, max_length=20)
    push_time: str | None = Field(default=None, max_length=10)
    push_weekday: int | str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    conditions: dict | None = None
    status: str | None = Field(default=None, max_length=20, description="active | paused")
    reparse: bool = Field(default=True, description="ai_prompt 描述变化时是否重新解析结构化条件")
    use_ai: bool = Field(default=True)


class PromptParseRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    use_ai: bool = Field(default=True)
