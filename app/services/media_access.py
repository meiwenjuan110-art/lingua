"""Ownership checks for private media files served under /media."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import User, Video, WordbookEntry
from app.services.access import can_view_video


def _normalize_media_path(path: str) -> str:
    """Normalize a media sub-path for ownership checks only.

    On Windows, Starlette's StaticFiles hands ``get_response`` a filesystem-style
    relative path with backslashes (e.g. ``videos\\v_xxx\\video.mp4``), while the
    stored DB keys and public prefixes all use forward slashes. Normalize here so
    both forms resolve identically; the original ``path`` is still what gets passed
    to ``super().get_response`` by the caller.
    """
    return str(path or "").replace("\\", "/").lstrip("/")


def is_public_media(path: str) -> bool:
    clean = _normalize_media_path(path)
    # Bundled demo lessons and the shared dictionary audio library are public assets.
    return clean.startswith("seed/") or clean.startswith("audio/")


def is_public_share_cover(db: Session, path: str) -> bool:
    """Whether ``path`` is the cover image of a publicly shareable lesson (BUG-03).

    Only ``videos/{id}/cover.jpg`` qualifies, and only when the lesson is ready and exposed by the
    public share endpoint (``is_demo`` / ``is_shared`` / ``shared_approved``). Everything else under
    the lesson folder (video, clips, subtitles) stays behind the login + ownership guard.
    """
    clean = _normalize_media_path(path)
    parts = clean.split("/")
    if len(parts) != 3 or parts[0] != "videos" or parts[2].lower() != "cover.jpg":
        return False
    video = db.get(Video, parts[1])
    if video is None or video.status != "ready":
        return False
    return bool(video.is_demo or video.is_shared or video.shared_approved)


def can_access_media(db: Session, user: User | None, path: str) -> bool:
    clean = _normalize_media_path(path)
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
