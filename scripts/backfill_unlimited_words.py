#!/usr/bin/env python3
"""Add missing TEM-4 / TEM-8 / TOEFL / GRE-only words to existing ready videos.

New videos already extract every such word without a quota (`vocab.is_unlimited_advanced`). This
script brings existing courses in line with that rule by adding only the missing unlimited words
(existing limited words and phrases are left untouched), then pre-downloads their US + UK audio
(including 近似音 / 近似形 terms) in parallel.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import Sentence, Video, VideoWord  # noqa: E402
from app.services import audio_prewarm  # noqa: E402
from app.services.lexicon import get_lexicon  # noqa: E402
from app.services.vocab import extract_key_words, is_unlimited_advanced  # noqa: E402


def run() -> None:
    settings = get_settings()
    lexicon = get_lexicon(settings)
    db = get_session_factory()()
    all_items: list[dict] = []
    try:
        for video in db.query(Video).filter(Video.status == "ready").all():
            sentences = [
                {
                    "idx": s.idx,
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "text_en": s.text_en,
                }
                for s in db.query(Sentence).filter(Sentence.video_id == video.id).order_by(Sentence.idx).all()
            ]
            existing_rows = db.query(VideoWord).filter(VideoWord.video_id == video.id).all()
            existing = {w.term.lower() for w in existing_rows}
            existing_keys = {w.term_key.lower() for w in existing_rows}
            extracted = extract_key_words(sentences, lexicon, max_words=36, allow_online=False)
            added = 0
            for item in extracted:
                term = item["term"]
                if term in existing or term in existing_keys:
                    continue
                if not is_unlimited_advanced(item.get("cet_tags") or []):
                    continue
                db.add(
                    VideoWord(
                        video_id=video.id,
                        term=term,
                        term_key=item["term_key"],
                        item_type="word",
                        ipa=item.get("ipa"),
                        meaning_zh=item.get("meaning_zh") or "",
                        en_def=None,
                        usage_pattern=None,
                        pos=item.get("pos"),
                        level=item.get("level") or "advanced",
                        cet_tags=item.get("cet_tags") or [],
                        frequency=int(item.get("frequency") or 1),
                        score=float(item.get("score") or 0.0),
                        reason=item.get("reason"),
                        audio_us=None,
                        audio_uk=None,
                        contexts=item.get("contexts") or [],
                    )
                )
                all_items.append({"term": term, "item_type": "word"})
                existing.add(term)
                existing_keys.add(item["term_key"].lower())
                added += 1
            if added:
                db.flush()
                words = db.query(VideoWord).filter(VideoWord.video_id == video.id, VideoWord.item_type == "word").all()
                video.words_count = len(words)
                video.cet4_count = sum(1 for w in words if "cet4" in (w.cet_tags or []))
                video.cet6_count = sum(1 for w in words if "cet6" in (w.cet_tags or []))
                print(f"{video.id}: +{added} unlimited advanced words")
            else:
                print(f"{video.id}: no new words")
        db.commit()
        print(f"added {len(all_items)} words in total; scheduling audio prewarm")
        terms = audio_prewarm.terms_for_items(all_items)
        queued = audio_prewarm.ensure_terms(terms, settings)
        print(f"audio terms={len(terms)} queued={queued}")
        remaining = audio_prewarm.wait_pending(timeout=360.0)
        print(f"audio prewarm done; still pending: {remaining}")
    finally:
        db.close()


if __name__ == "__main__":
    run()
