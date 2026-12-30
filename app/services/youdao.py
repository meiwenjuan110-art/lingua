"""Youdao public dictionary lookup used to enrich words missing from the bundled wordbooks."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

import httpx

_EXAM_MAP = {
    "CET4": "cet4", "CET6": "cet6", "考研": "ky", "TOEFL": "toefl", "IELTS": "ielts",
    "GRE": "gre", "高考": "gk", "高中": "gk", "中考": "zk",
}
_LOCK = threading.Lock()


def _meaning_from_trs(trs: list) -> list[str]:
    lines: list[str] = []
    for group in trs or []:
        for tr in group.get("tr", []) if isinstance(group, dict) else []:
            items = tr.get("l", {}).get("i", []) if isinstance(tr, dict) else []
            for item in items:
                if isinstance(item, str) and item.strip():
                    lines.append(re.sub(r"\s+", " ", item).strip())
    return lines


def fetch_youdao_entry(word: str, timeout: float = 8.0) -> dict | None:
    """Fetch phonetic, translation and exam tags from Youdao's public dictionary page API."""
    word = word.strip()
    if not word:
        return None
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get("https://dict.youdao.com/jsonapi", params={"q": word})
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None
    ec = data.get("ec") if isinstance(data, dict) else None
    if not isinstance(ec, dict):
        return None
    words = ec.get("word") or []
    if not words or not isinstance(words, list):
        return None
    w = words[0] if isinstance(words[0], dict) else {}
    translation_lines = _meaning_from_trs(w.get("trs") or [])
    if not translation_lines:
        return None
    phonetic = (w.get("usphone") or w.get("ukphone") or "").strip().strip("'")
    exam_types = ec.get("exam_type") or []
    tags = []
    for label in exam_types:
        mapped = _EXAM_MAP.get(str(label))
        if mapped and mapped not in tags:
            tags.append(mapped)
    return {
        "word": word.lower(),
        "phonetic": phonetic,
        "translation": "\n".join(translation_lines),
        "pos": "",
        "tags": tags,
    }


def insert_entry(db_path: Path, entry: dict) -> bool:
    if not db_path.exists():
        return False
    # Keep the dictionary's "single lowest exam tag" invariant (差集等级) for online-added words too.
    from app.services.lexicon import lowest_exam_tag

    low = lowest_exam_tag(entry.get("tags") or [])
    tags = low or ""
    with _LOCK:
        try:
            conn = sqlite3.connect(str(db_path), timeout=10)
            try:
                conn.execute(
                    "INSERT INTO entries(word, phonetic, translation, pos, collins, oxford, tag, bnc, frq, exchange) "
                    "VALUES (?, ?, ?, ?, 0, 0, ?, 0, 0, '') "
                    "ON CONFLICT(word) DO UPDATE SET "
                    "phonetic=excluded.phonetic, translation=excluded.translation, "
                    "tag=CASE WHEN excluded.tag != '' THEN excluded.tag ELSE entries.tag END",
                    (
                        entry["word"].lower(),
                        entry.get("phonetic", ""),
                        entry.get("translation", ""),
                        entry.get("pos", ""),
                        tags,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
            return True
        except sqlite3.Error:
            return False


def fetch_and_store(word: str, db_path: Path, timeout: float = 8.0) -> dict | None:
    time.sleep(0.05)
    entry = fetch_youdao_entry(word, timeout=timeout)
    if entry:
        insert_entry(db_path, entry)
    return entry
