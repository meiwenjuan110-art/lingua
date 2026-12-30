"""课程难度分级：把离线脚本生成的 difficulty.json 快照同步进 videos 表（便于 SQL 筛选/排序）。"""
from __future__ import annotations

import json

from app.config import get_settings
from app.db import get_session_factory
from app.models import Video


def sync_difficulty_columns() -> int:
    """Copy ``difficulty_score`` / ``difficulty_level`` from web/assets/data/difficulty.json into
    the videos table. Returns the number of rows updated. Never raises on a missing file."""
    path = get_settings().web_path / "assets" / "data" / "difficulty.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("items") or {}
    except Exception:
        return 0
    if not items:
        return 0
    db = get_session_factory()()
    updated = 0
    try:
        for vid, info in items.items():
            video = db.get(Video, vid)
            if video is None:
                continue
            score = info.get("score")
            level = info.get("level")
            if video.difficulty_score == score and video.difficulty_level == level:
                continue
            video.difficulty_score = int(score) if score is not None else None
            video.difficulty_level = str(level) if level else None
            updated += 1
        if updated:
            db.commit()
    finally:
        db.close()
    return updated
