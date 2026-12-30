"""Ownership checks for private media files served under /media."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import User, Video, WordbookEntry
from app.services.access import can_view_video


def is_public_media(path: str) -> bool:
    clean = (path or "").lstrip("/")
    # Bundled demo lessons and the shared dictionary audio library are public assets.
    return clean.startswith("seed/") or clean.startswith("audio/")


def can_access_media(db: Session, user: User | None, path: str) -> bool:
    clean = (path or "").lstrip("/")
    if is_public_media(clean):
        return True
    if user is None or (user.status or "active") != "active":
        return False
    if (user.role or "user") == "admin":
        return True
    parts = clean.split("/")
    if len(parts) >= 2 and parts[0] in {"videos", "uploads"}:
        video = db.get(Video, parts[1])
        return can_view_video(video, user)
    if len(parts) >= 2 and parts[0] == "recordings":
        try:
            entry_id = int(parts[1])
        except (TypeError, ValueError):
            return False
        entry = db.get(WordbookEntry, entry_id)
        return bool(entry is not None and entry.user_id == user.id)
    return False
