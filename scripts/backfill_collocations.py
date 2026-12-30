#!/usr/bin/env python3
"""Backfill contextual phrases (e.g. "computational cognitive scientist") for existing videos."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import Sentence, Video, VideoWord  # noqa: E402
from app.services import collocations, usage as usage_service  # noqa: E402
from app.services.lexicon import get_lexicon  # noqa: E402


def run() -> None:
    settings = get_settings()
    lexicon = get_lexicon(settings)
    db = get_session_factory()()
    total = 0
    try:
        videos = db.query(Video).filter(Video.status == "ready").all()
        for video in videos:
            sentences = [
                {
                    "idx": s.idx,
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "text_en": s.text_en,
                    "text_zh": s.text_zh or "",
                }
                for s in db.query(Sentence).filter(Sentence.video_id == video.id).order_by(Sentence.idx).all()
            ]
            all_words = db.query(VideoWord).filter(VideoWord.video_id == video.id).all()
            words = [
                {
                    "term": w.term,
                    "ipa": w.ipa or "",
                    "level": w.level,
                    "cet_tags": list(w.cet_tags or []),
                    "item_type": "word",
                }
                for w in all_words
                if w.item_type == "word"
            ]
            existing = {w.term_key for w in all_words if w.item_type == "phrase"}
            extras = collocations.extract_contextual_phrases(sentences, words, lexicon, limit=6, exclude_keys=existing)
            added = 0
            for item in extras:
                key = item["term_key"]
                if db.query(VideoWord).filter(
                    VideoWord.video_id == video.id,
                    VideoWord.item_type == "phrase",
                    VideoWord.term_key == key,
                ).first():
                    continue
                usage_pattern = usage_service.lookup_cached_usage(item["term"], settings) or usage_service.curated_usage(item["term"])
                db.add(
                    VideoWord(
                        video_id=video.id,
                        term=item["term"],
                        term_key=key,
                        item_type="phrase",
                        ipa=item.get("ipa"),
                        meaning_zh=item.get("meaning_zh") or "",
                        usage_pattern=usage_pattern,
                        pos="phrase",
                        level=item.get("level") or "cet6",
                        cet_tags=item.get("cet_tags") or [],
                        frequency=int(item.get("frequency") or 1),
                        score=float(item.get("score") or 0.0),
                        reason=item.get("reason") or "语境词组 · 围绕重点词的搭配",
                        contexts=item.get("contexts") or [],
                    )
                )
                added += 1
            if added:
                db.flush()
                video.phrases_count = db.query(VideoWord).filter(
                    VideoWord.video_id == video.id, VideoWord.item_type == "phrase"
                ).count()
                print(f"{video.id}: +{added} -> {[e['term'] for e in extras][:added]}")
            total += added
        db.commit()
        print(f"done, added {total} contextual phrases")
    finally:
        db.close()


if __name__ == "__main__":
    run()
