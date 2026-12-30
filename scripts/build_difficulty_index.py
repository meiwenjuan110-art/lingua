"""Compute a per-course difficulty index (0-100 + 4 levels) and write web/assets/data/difficulty.json.

Signals (all derived from the lesson itself, no manual tagging):
  - speech rate (words per minute): faster narration -> harder
  - average sentence length (words per sentence): longer sentences -> harder
  - long-word ratio (words with >= 7 letters): denser vocabulary -> harder

Run inside the container:
    python scripts/build_difficulty_index.py
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")

LEVELS = [
    {"key": "l1", "label": "入门", "min": 0, "max": 40, "hint": "语速较慢、句子短，适合入门"},
    {"key": "l2", "label": "基础", "min": 40, "max": 52, "hint": "常速偏慢，面向四级左右水平"},
    {"key": "l3", "label": "进阶", "min": 52, "max": 66, "hint": "常速讲解，六级/考研水平较合适"},
    {"key": "l4", "label": "高阶", "min": 66, "max": 101, "hint": "语速快、长句多，适合冲刺高阶听力"},
]


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def level_for(score: int) -> dict:
    for lv in LEVELS:
        if lv["min"] <= score < lv["max"]:
            return lv
    return LEVELS[-1]


def compute_one(duration_ms: int, sentences: list[str]) -> dict | None:
    if not duration_ms or not sentences:
        return None
    words = WORD_RE.findall(" ".join(sentences))
    n_words = len(words)
    if n_words < 20:
        return None
    minutes = duration_ms / 60000.0
    wpm = n_words / minutes
    avg_len = n_words / max(1, len(sentences))
    long_ratio = sum(1 for w in words if len(w) >= 7) / n_words
    c_wpm = _clamp((wpm - 90) / 120.0)
    c_len = _clamp((avg_len - 8) / 16.0)
    c_lex = _clamp((long_ratio - 0.12) / 0.18)
    score = int(round((0.45 * c_wpm + 0.30 * c_len + 0.25 * c_lex) * 100))
    lv = level_for(score)
    return {
        "score": score,
        "level": lv["key"],
        "label": lv["label"],
        "wpm": round(wpm, 1),
        "sentence_len": round(avg_len, 1),
        "long_ratio": round(long_ratio, 3),
        "words": n_words,
    }


def main() -> None:
    settings = get_settings()
    db_path = settings.db_path
    out_path = settings.web_path / "assets" / "data" / "difficulty.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    videos = conn.execute(
        "select id, title, duration_ms, series_id from videos where status='ready' and duration_ms > 0"
    ).fetchall()
    items: dict[str, dict] = {}
    for vid, title, duration_ms, series_id in videos:
        rows = conn.execute(
            "select text_en from sentences where video_id=? order by idx", (vid,)
        ).fetchall()
        sents = [r[0] for r in rows if r[0]]
        res = compute_one(int(duration_ms or 0), sents)
        if res:
            items[vid] = res
    # Mirror the snapshot into the videos table so SQL filters/sorts can use it directly.
    for vid, info in items.items():
        conn.execute(
            "update videos set difficulty_score=?, difficulty_level=? where id=?",
            (int(info["score"]), info["level"], vid),
        )
    conn.commit()
    conn.close()

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "algo": "v1 (0.45*wpm + 0.30*sentence_len + 0.25*long_word_ratio)",
        "levels": LEVELS,
        "count": len(items),
        "items": items,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    from collections import Counter

    dist = Counter(v["label"] for v in items.values())
    print(f"wrote {out_path} ({len(items)} videos) distribution={dict(dist)}")


if __name__ == "__main__":
    main()
