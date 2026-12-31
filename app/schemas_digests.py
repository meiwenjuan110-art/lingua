"""Request schemas for Daily Digest endpoints (PROP-03 v2)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class DigestFeedbackRequest(BaseModel):
    feedback: str | None = Field(default=None, pattern="^(like|dislike)$")


class DigestPreferencesRequest(BaseModel):
    enabled: bool
