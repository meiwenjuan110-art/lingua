#!/usr/bin/env python3
"""Backfill phrase usage patterns (用法搭配) for existing courses, wordbook and seed manifest.

Usage notes come from the curated offline table first, then from the configured LLM (if any) and
its local cache. Safe to run repeatedly: only empty usage_pattern fields are filled.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory, init_db  # noqa: E402
from app.models import VideoWord, WordbookEntry  # noqa: E402
from app.services import usage  # noqa: E402


def main() -> int:
    init_db()
    settings = get_settings()
    db = get_session_factory()()
    try:
        word_rows = db.query(VideoWord).filter(VideoWord.item_type == "phrase").all()
        entry_rows = db.query(WordbookEntry).filter(WordbookEntry.item_type == "phrase").all()
        unique: dict[str, dict] = {}
        for row in list(word_rows) + list(entry_rows):
            key = usage.normalize_key(row.term)
            if not key:
                continue
            item = unique.setdefault(key, {"term": row.term, "item_type": "phrase", "usage_pattern": None, "keys": []})
            item["keys"].append(key)
            if row.usage_pattern and not item["usage_pattern"]:
                item["usage_pattern"] = row.usage_pattern
        items = [{"term": v["term"], "item_type": "phrase", "usage_pattern": v["usage_pattern"]} for v in unique.values()]
        missing_before = sum(1 for it in items if not it.get("usage_pattern"))
        filled = usage.enrich_usage(items, settings, allow_ai=True)
        by_key = {}
        for key, item in zip(unique.keys(), items):
            if item.get("usage_pattern"):
                by_key[key] = item["usage_pattern"]
        updated = 0
        for row in list(word_rows) + list(entry_rows):
            value = by_key.get(usage.normalize_key(row.term))
            if value and not row.usage_pattern:
                row.usage_pattern = value
                updated += 1
        if updated:
            db.commit()

        # Keep the bundled seed manifest in sync (used when bootstrapping a fresh database).
        manifest_path = settings.data_path / "seed" / "lessons.json"
        manifest_updated = 0
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for lesson in manifest.get("videos") or []:
                    for item in (lesson.get("words") or []) + (lesson.get("phrases") or []):
                        if item.get("item_type") != "phrase" and " " not in str(item.get("term", "")):
                            continue
                        value = by_key.get(usage.normalize_key(item.get("term")))
                        if value and not item.get("usage_pattern"):
                            item["usage_pattern"] = value
                            manifest_updated += 1
                for starter in manifest.get("starter_wordbook") or []:
                    if starter.get("item_type") != "phrase":
                        continue
                    value = by_key.get(usage.normalize_key(starter.get("term")))
                    if value and not starter.get("usage_pattern"):
                        starter["usage_pattern"] = value
                        manifest_updated += 1
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as exc:
                print(f"skip manifest update: {exc}")

        print(
            f"phrases: {len(items)} unique | missing before: {missing_before} | "
            f"rows updated: {updated} | manifest updated: {manifest_updated} | ai_enabled: {settings.ai_enabled}"
        )
        remaining = sum(1 for it in items if not it.get("usage_pattern"))
        if remaining:
            print(f"still missing usage (configure AI_MODEL to generate): {remaining}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
