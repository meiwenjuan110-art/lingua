"""Request schemas for PROP-02 practice endpoints."""
from __future__ import annotations

from pydantic import BaseModel, Field


class PracticeSessionCreateRequest(BaseModel):
    kind: str = Field(default="mixed", pattern="^(collocation|sentence|reading|mixed)$")
    limit: int = Field(default=5, ge=1, le=20)
    content_id: str | None = None
    entry_ids: list[int] = Field(default_factory=list, max_length=50)
    restart: bool = False


class PracticeAnswerRequest(BaseModel):
    item_id: str = Field(min_length=3, max_length=40)
    choice: str | None = Field(default=None, max_length=2)
    text: str | None = Field(default=None, max_length=600)
    ai_grade: bool = True
    response_ms: int | None = Field(default=None, ge=0, le=600000)
