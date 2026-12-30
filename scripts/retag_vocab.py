#!/usr/bin/env python3
"""Refresh exam tags on existing data from the current offline dictionary.

Run after rebuilding data/dict/ecdict.sqlite with new wordbooks (e.g. 专四 / 专八 / TOEFL / GRE).
It updates, for single words only (phrases keep their curated level):
  * video_words.cet_tags / level / reason
  * wordbook_entries.cet_tags / level
  * data/seed/lessons.json words + starter_wordbook
Word IDs, contexts, audio, journey sessions and recordings are untouched.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import Video, VideoWord, WordbookEntry  # noqa: E402
from app.services.lexicon import EXAM_LABEL_KEYS, get_lexicon  # noqa: E402
from app.services.vocab import EXAM_CORE_TAGS, _reason_for  # noqa: E402


def refresh_tags(lex, term: str, item_type: str) -> tuple[list[str], str, str] | None:
    """Return (tags, level, reason) for a dictionary word, or None when it should be left alone."""
    if item_type != "word" or not term:
        return None
    entry = lex.lookup(term.lower()) or lex.lookup(lex.lemmatize(term.lower()))
    if entry is None:
        return None
    tags = [t for t in lex.exam_tags(entry) if t in EXAM_CORE_TAGS]
    level = lex.level_of(entry)
    reason = _reason_for(tags, 1, level).split(" · ")[0] if tags else None
    return tags, level, reason


def main() -> None:
    settings = get_settings()
    lex = get_lexicon(settings)
    manifest_path = settings.data_path / "seed" / "lessons.json"

    db = get_session_factory()()
    changed_vw = 0
    changed_wb = 0
    try:
        for row in db.query(VideoWord).all():
            info = refresh_tags(lex, row.term_key, row.item_type)
            if info is None:
                continue
            tags, level, reason_head = info
            if list(row.cet_tags or []) != tags:
                row.cet_tags = tags
                changed_vw += 1
            if row.level != level:
                row.level = level
            if reason_head and row.reason and "出现" in row.reason:
                freq_part = row.reason.split("出现", 1)[1]
                new_reason = f"{reason_head}出现{freq_part}"
                if new_reason != row.reason:
                    row.reason = new_reason
        for entry in db.query(WordbookEntry).all():
            info = refresh_tags(lex, entry.lemma_key, entry.item_type)
            if info is None:
                continue
            tags, level, _ = info
            if list(entry.cet_tags or []) != tags:
                entry.cet_tags = tags
                changed_wb += 1
            if entry.level != level:
                entry.level = level
        db.commit()

        # Per-video level coverage for a quick sanity report.
        from app.services.vocab import matches_level
        print("per-video matched words by level:")
        for video in db.query(Video).filter(Video.status == "ready").all():
            words = list(video.words)
            counts = {lv: sum(1 for w in words if w.item_type == "word" and matches_level(w.cet_tags, lv))
                      for lv in ("zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced")}
            print(f"  {video.id} {video.title[:26]:<28} {counts}")
    finally:
        db.close()

    # ---- manifest -------------------------------------------------------------------------
    manifest_changed = 0
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for lesson in manifest.get("videos") or []:
            for item in lesson.get("words") or []:
                info = refresh_tags(lex, item.get("term_key") or item.get("term") or "", "word")
                if info is None:
                    continue
                tags, level, reason_head = info
                if item.get("cet_tags") != tags:
                    item["cet_tags"] = tags
                    manifest_changed += 1
                item["level"] = level
                if reason_head and item.get("reason") and "出现" in item["reason"]:
                    item["reason"] = f"{reason_head}出现{item['reason'].split('出现', 1)[1]}"
        for starter in manifest.get("starter_wordbook") or []:
            info = refresh_tags(lex, starter.get("term_key") or starter.get("term") or "", starter.get("item_type") or "word")
            if info is None:
                continue
            tags, level, _ = info
            if starter.get("cet_tags") != tags:
                starter["cet_tags"] = tags
                manifest_changed += 1
            starter["level"] = level
        if manifest_changed:
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"database updated: video_words={changed_vw} wordbook_entries={changed_wb}; manifest items={manifest_changed}")
    # Overall tag distribution in the rebuilt dictionary for reference.
    tag_counter: Counter[str] = Counter()
    for item in manifest.get("videos", []) if manifest_path.exists() else []:
        for w in item.get("words") or []:
            for t in w.get("cet_tags") or []:
                tag_counter[t] += 1
    if tag_counter:
        print("seed manifest word tag distribution:", dict(tag_counter))


if __name__ == "__main__":
    main()
