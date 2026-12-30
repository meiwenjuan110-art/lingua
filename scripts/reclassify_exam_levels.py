#!/usr/bin/env python3
"""Reclassify the offline dictionary into mutually exclusive exam levels (差集).

Rules:
  * 初中 (zk) / 高中 (gk) word lists come from resources/k12_wordlists.json.
  * Every word keeps ONLY its lowest level among
      zk < gk < cet4 < cet6 < tem4 < tem8 < ky < toefl < ielts < gre
    so the seven UI categories (初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶) never overlap:
    e.g. a word in both 高中 and 四级 becomes 高中; a word in 六级 + 专八 + 考研 + GRE becomes 六级.

After rewriting data/dict/ecdict.sqlite this script calls scripts/retag_vocab.py to refresh
video_words / wordbook_entries / seed lesson tags, levels and reasons.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services.lexicon import EXAM_TAG_ORDER  # noqa: E402


def load_k12() -> tuple[set[str], set[str]]:
    path = ROOT / "resources" / "k12_wordlists.json"
    if not path.exists():
        return set(), set()
    data = json.loads(path.read_text(encoding="utf-8"))
    zk = {str(w).strip().lower() for w in (data.get("zk") or []) if w}
    gk = {str(w).strip().lower() for w in (data.get("gk") or []) if w}
    return zk, gk


def exclusive_tag(word: str, raw_tags, zk: set[str], gk: set[str]) -> str:
    tags = {t for t in (raw_tags or []) if t in EXAM_TAG_ORDER}
    if word in zk:
        tags.add("zk")
    elif word in gk:
        tags.add("gk")
    for tag in EXAM_TAG_ORDER:
        if tag in tags:
            return tag
    return ""


def main() -> None:
    settings = get_settings()
    zk, gk = load_k12()
    db_path = settings.dict_sqlite_path
    conn = sqlite3.connect(str(db_path))
    before: Counter[str] = Counter()
    after: Counter[str] = Counter()
    changed = 0
    rows = conn.execute("SELECT word, tag FROM entries").fetchall()
    for word, raw in rows:
        raw_list = [t for t in (raw or "").split() if t in EXAM_TAG_ORDER]
        for t in raw_list:
            before[t] += 1
        new_tag = exclusive_tag(str(word).lower(), raw_list, zk, gk)
        after[new_tag or "(none)"] += 1
        if new_tag != (raw or ""):
            conn.execute("UPDATE entries SET tag = ? WHERE word = ?", (new_tag, word))
            changed += 1
    conn.commit()
    conn.close()
    print(f"k12 lists: zk={len(zk)} gk={len(gk)}")
    print("before (overlapping tags):", {t: before[t] for t in EXAM_TAG_ORDER})
    print("after  (exclusive levels):", {t: after[t] for t in EXAM_TAG_ORDER + ["(none)"]})
    print(f"dictionary rows updated: {changed} / {len(rows)}")

    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "retag_vocab.py")],
        cwd=str(ROOT),
        env=env,
    )
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)


if __name__ == "__main__":
    main()
