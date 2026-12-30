"""Local pronunciation audio coverage statistics for the whole offline dictionary."""
from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

from app.config import Settings, get_settings
from app.services.audio import audio_filename
from app.services.lexicon import EXAM_LABELS, EXAM_TAG_ORDER, lowest_exam_tag

STATUS_KEYS = ("complete", "missing_uk", "missing_us", "missing_both")


def build_coverage(settings: Settings | None = None, *, include_words: bool = True) -> dict:
    """Check every dictionary word for local US / UK audio files (no network).

    Status meanings:
      complete    — 本地美音 + 英音都有
      missing_uk  — 有美音，缺英音
      missing_us  — 有英音，缺美音
      missing_both — 美音、英音都没有
    """
    settings = settings or get_settings()
    conn = sqlite3.connect(str(settings.dict_sqlite_path))
    try:
        rows = conn.execute("SELECT word, tag FROM entries ORDER BY word").fetchall()
    finally:
        conn.close()
    wdir = settings.audio_words_path
    existing = set(os.listdir(wdir)) if wdir.exists() else set()

    counts = {key: 0 for key in STATUS_KEYS}
    by_level: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "complete": 0, "missing_uk": 0, "missing_us": 0, "missing_both": 0}
    )
    words: list[dict] = []
    for word, tag in rows:
        us = audio_filename(word, "us") in existing
        uk = audio_filename(word, "uk") in existing
        if us and uk:
            status = "complete"
        elif us:
            status = "missing_uk"
        elif uk:
            status = "missing_us"
        else:
            status = "missing_both"
        counts[status] += 1
        # Collapse any legacy multi-tag row to its single lowest exam level (差集规则).
        parts = [x for x in str(tag or "").replace(",", " ").split() if x]
        level = lowest_exam_tag(parts) or "untagged"
        bucket = by_level[level]
        bucket["total"] += 1
        bucket[status] += 1
        if include_words:
            words.append(
                {
                    "word": word,
                    "level": level,
                    "level_label": EXAM_LABELS.get(level, "未分级" if level == "untagged" else level),
                    "us": us,
                    "uk": uk,
                    "status": status,
                }
            )

    total = len(rows)
    summary = {
        "total_words": total,
        "complete": counts["complete"],
        "missing_uk": counts["missing_uk"],
        "missing_us": counts["missing_us"],
        "missing_both": counts["missing_both"],
        "missing_any": total - counts["complete"],
        "audio_files": len([n for n in existing if n.endswith(".mp3")]),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    ordered: dict[str, dict] = {}
    for tag in EXAM_TAG_ORDER + ["untagged"]:
        if tag in by_level:
            item = dict(by_level[tag])
            item["label"] = EXAM_LABELS.get(tag, "未分级" if tag == "untagged" else tag)
            ordered[tag] = item
    data: dict = {"summary": summary, "by_level": ordered}
    if include_words:
        data["words"] = words
    return data


def coverage_list(settings: Settings | None = None, key: str = "") -> dict:
    """Summary + one filtered word list: key in complete / missing_uk / missing_us / missing_both."""
    key = key if key in STATUS_KEYS else ""
    full = build_coverage(settings, include_words=True)
    data: dict = {"summary": full["summary"], "by_level": full["by_level"], "list_key": key}
    if key:
        data["words"] = [
            {
                "word": w["word"],
                "level": w["level"],
                "level_label": w["level_label"],
                "us": w["us"],
                "uk": w["uk"],
            }
            for w in full["words"]
            if w["status"] == key
        ]
        data["count"] = len(data["words"])
    return data
