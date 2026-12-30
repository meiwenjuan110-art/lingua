"""Video visibility rules shared by every read path (library, stats, word lookup, media).

A lesson is visible to a signed-in user when any of these holds:
  * it is a bundled demo lesson (or legacy data without an owner);
  * the user owns it;
  * the user is an admin (admins can see every user's uploads);
  * the uploader opted in to sharing (``is_shared``) AND an admin approved it (``shared_approved``).
"""
from __future__ import annotations

from sqlalchemy import and_, or_, true

from app.models import User, Video


def is_admin(user: User | None) -> bool:
    return bool(user is not None and (user.role or "user") == "admin")


def can_view_video(video: Video | None, user: User | None) -> bool:
    if video is None or user is None:
        return False
    if video.is_demo or video.owner_user_id is None:
        return True
    if video.owner_user_id == user.id:
        return True
    if is_admin(user):
        return True
    return bool(video.is_shared and video.shared_approved)


def visible_videos_clause(user: User):
    """SQLAlchemy filter matching ``can_view_video`` for ``Video`` queries."""
    if is_admin(user):
        return true()
    return or_(
        Video.is_demo.is_(True),
        Video.owner_user_id.is_(None),
        Video.owner_user_id == user.id,
        and_(Video.is_shared.is_(True), Video.shared_approved.is_(True)),
    )
