#!/usr/bin/env python3
"""Pre-compute and persist confusables payloads for every word used by courses / wordbook.

Each word's 近似音 / 近似形 / 一词多音 / 一词多义 payload is derived offline from bundled
resources (cmudict + ECDICT) and stored in the ``confusable_cache`` table. Warm the table once
after deploying / adding courses, so opening a journey or the wordbook never has to compute a
word's confusables on demand (and container restarts stay fast).

Usage (inside the container or the local venv):
    python scripts/prewarm_confusables.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import get_session_factory  # noqa: E402
from app.models import VideoWord, WordbookEntry  # noqa: E402
from app.services import confusables  # noqa: E402


def run() -> None:
    db = get_session_factory()()
    try:
        terms: set[str] = set()
        for model in (VideoWord, WordbookEntry):
            for (term, item_type) in db.query(model.term, model.item_type).all():
                if item_type != "word" or not term:
                    continue
                key = term.strip().lower().replace("’", "'")
                if key and key.replace("-", "").replace("'", "").isalpha():
                    terms.add(key)
    finally:
        db.close()

    ordered = sorted(terms)
    total = len(ordered)
    print(f"[prewarm-confusables] {total} distinct words to prepare", flush=True)
    started = time.time()
    for idx, term in enumerate(ordered, 1):
        try:
            confusables.for_word(term, "word")
        except Exception as exc:  # keep going; a single bad word should not abort the batch
            print(f"[prewarm-confusables] skip {term}: {exc}", flush=True)
        if idx % 100 == 0 or idx == total:
            elapsed = time.time() - started
            print(f"[prewarm-confusables] {idx}/{total} done in {elapsed:.0f}s", flush=True)
    print("[prewarm-confusables] finished", flush=True)


if __name__ == "__main__":
    run()
