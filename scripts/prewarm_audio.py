#!/usr/bin/env python3
"""Pre-download US + UK audio for all existing videos, wordbook entries and cached rich details.

Terms covered: every target word / phrase, every 近似音 / 近似形 / 一词多音 related term, and the
derivatives / synonyms / antonyms of stored word details. Existing local audio files are reused
immediately; results are recorded in data/cache/word_audio_index.json for the whole app.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import Video, VideoWord, WordDetail, WordbookEntry  # noqa: E402
from app.services import audio_prewarm  # noqa: E402


def run() -> None:
    settings = get_settings()
    db = get_session_factory()()
    try:
        terms: list[str] = []
        video_count = 0
        for video in db.query(Video).filter(Video.status == "ready").all():
            items = [
                {"term": w.term, "item_type": w.item_type}
                for w in db.query(VideoWord).filter(VideoWord.video_id == video.id).all()
            ]
            terms.extend(audio_prewarm.terms_for_items(items))
            video_count += 1
        wb_terms = [e.term for e in db.query(WordbookEntry).all()]
        terms.extend(audio_prewarm.terms_for_items([{"term": t, "item_type": "word"} for t in wb_terms]))
        detail_count = 0
        for row in db.query(WordDetail).all():
            if isinstance(row.payload, dict):
                terms.extend(audio_prewarm.terms_for_detail(row.payload))
                detail_count += 1
        unique = {audio_prewarm._norm(t): t for t in terms if audio_prewarm._norm(t)}
        queued = audio_prewarm.ensure_terms(list(unique.values()), settings)
        print(f"videos={video_count} wordbook={len(wb_terms)} details={detail_count} terms={len(unique)} queued={queued}")
        remaining = audio_prewarm.wait_pending(timeout=420.0)
        print(f"done; still pending after wait: {remaining}")
        info = audio_prewarm.audio.audio_info("architecture", settings)
        print("index sample architecture:", {k: info[k]["avail"] for k in ("us", "uk")})
    finally:
        db.close()


if __name__ == "__main__":
    run()
