#!/usr/bin/env python3
"""Backfill Merriam-Webster data into existing lessons, database rows and the seed manifest.

For every word / phrase in data/seed/lessons.json plus VideoWord / WordbookEntry rows:
  * en_def  <- learner-friendly English definition (1-3 senses)
  * ipa     <- fill from Merriam-Webster when the bundled wordbook had none
  * US audio <- replace with Merriam-Webster official audio when available (hashed filename stays
                the same, so lessons and wordbook keep working); otherwise existing audio is kept.

Usage: .venv/bin/python scripts/enrich_merriam.py [--no-audio]
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import VideoWord, WordbookEntry  # noqa: E402
from app.services import audio, merriam  # noqa: E402


def process_term(term: str, settings, refresh_audio: bool) -> dict:
    """Look up one term and refresh US audio. Returns a small result summary."""
    result = {"term": term, "en_def": None, "ipa": None, "mw_audio": False, "lookup": False}
    try:
        entry = merriam.lookup(term, settings)
    except Exception as exc:  # pragma: no cover - network hiccup
        result["error"] = str(exc)
        return result
    if not entry:
        return result
    result["lookup"] = True
    result["en_def"] = entry.get("en_def") or None
    result["ipa"] = f"/{entry['ipa'].strip('/')}/" if entry.get("ipa") else None
    if refresh_audio and entry.get("audio_url"):
        dest = settings.audio_words_path / audio.audio_filename(term, "us")
        ok = audio._download_merriam(term, dest, settings.online_audio_timeout_seconds, settings)
        result["mw_audio"] = bool(ok)
    return result


def main() -> None:
    refresh_audio = "--no-audio" not in sys.argv
    settings = get_settings()
    if not settings.mw_enabled:
        print("MW_LEARNERS_KEY / MW_COLLEGIATE_KEY 未配置，退出。")
        return
    print(f"Merriam-Webster: learners={'on' if settings.mw_learners_key else 'off'} "
          f"collegiate={'on' if settings.mw_collegiate_key else 'off'} audio={'on' if refresh_audio else 'off'}")

    manifest_path = settings.data_path / "seed" / "lessons.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"videos": []}

    # ---- 1. terms from manifest + DB ------------------------------------------------
    terms: list[str] = []
    seen: set[str] = set()
    for lesson in manifest.get("videos") or []:
        for item in (lesson.get("words") or []) + (lesson.get("phrases") or []):
            key = merriam.normalize_term(item.get("term") or "")
            if key and key not in seen:
                seen.add(key)
                terms.append(item["term"])
        for starter in manifest.get("starter_wordbook") or []:
            key = merriam.normalize_term(starter.get("term") or "")
            if key and key not in seen:
                seen.add(key)
                terms.append(starter["term"])

    db = get_session_factory()()
    try:
        for (term,) in db.query(VideoWord.term).distinct().all():
            key = merriam.normalize_term(term or "")
            if key and key not in seen:
                seen.add(key)
                terms.append(term)
        for (term,) in db.query(WordbookEntry.term).distinct().all():
            key = merriam.normalize_term(term or "")
            if key and key not in seen:
                seen.add(key)
                terms.append(term)

        print(f"processing {len(terms)} unique terms...")
        results: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(process_term, t, settings, refresh_audio) for t in terms]
            for idx, fut in enumerate(as_completed(futures), start=1):
                res = fut.result()
                results[merriam.normalize_term(res["term"])] = res
                if idx % 10 == 0 or idx == len(futures):
                    done = sum(1 for r in results.values() if r["lookup"])
                    print(f"  {idx}/{len(terms)} done · mw hits={done}")

        hits = sum(1 for r in results.values() if r["lookup"])
        with_def = sum(1 for r in results.values() if r["en_def"])
        audio_ok = sum(1 for r in results.values() if r["mw_audio"])
        print(f"mw hits={hits} · definitions={with_def} · US audio refreshed={audio_ok}")

        # ---- 2. update manifest ------------------------------------------------------
        manifest_changed = 0

        def apply(item: dict) -> None:
            nonlocal manifest_changed
            res = results.get(merriam.normalize_term(item.get("term") or ""))
            if not res or not res["lookup"]:
                return
            if res["en_def"]:
                item["en_def"] = res["en_def"]
                manifest_changed += 1
            if not item.get("ipa") and res["ipa"]:
                item["ipa"] = res["ipa"]
            if res["mw_audio"]:
                item["audio_us"] = f"audio/words/{audio.audio_filename(item['term'], 'us')}"

        for lesson in manifest.get("videos") or []:
            for item in (lesson.get("words") or []) + (lesson.get("phrases") or []):
                apply(item)
        for starter in manifest.get("starter_wordbook") or []:
            apply(starter)
        if manifest_changed:
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"manifest updated for {manifest_changed} items -> {manifest_path}")

        # ---- 3. update database rows -------------------------------------------------
        vw_updated = 0
        for row in db.query(VideoWord).all():
            res = results.get(merriam.normalize_term(row.term or ""))
            if not res or not res["lookup"]:
                continue
            if res["en_def"] and row.en_def != res["en_def"]:
                row.en_def = res["en_def"]
                vw_updated += 1
            if not row.ipa and res["ipa"]:
                row.ipa = res["ipa"]
            if res["mw_audio"]:
                rel = f"audio/words/{audio.audio_filename(row.term, 'us')}"
                if row.audio_us != rel:
                    row.audio_us = rel
                    vw_updated += 1

        wb_updated = 0
        for entry in db.query(WordbookEntry).all():
            res = results.get(merriam.normalize_term(entry.term or ""))
            if not res or not res["lookup"]:
                continue
            if res["en_def"] and entry.en_def != res["en_def"]:
                entry.en_def = res["en_def"]
                wb_updated += 1
            if not entry.ipa and res["ipa"]:
                entry.ipa = res["ipa"]
            if res["mw_audio"]:
                rel = f"audio/words/{audio.audio_filename(entry.term, 'us')}"
                if entry.audio_us != rel:
                    entry.audio_us = rel
                    wb_updated += 1
        db.commit()
        print(f"database updated: video_words={vw_updated} wordbook_entries={wb_updated}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
