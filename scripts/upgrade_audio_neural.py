"""Regenerate word pronunciation audio with Microsoft Edge neural voices (edge-tts).

Usage (inside the container):
    python scripts/upgrade_audio_neural.py --accents uk --workers 5
    python scripts/upgrade_audio_neural.py --accents uk --terms wavelength   # single-word test

Behaviour
  * Idempotent: words whose index entry already has src="edge" are skipped.
  * Safe: the existing audio file is only replaced after the new clip passes validation.
    If synthesis fails for a word, the previous (Youdao) audio stays untouched.
  * Writes back the same content-hash filename, so DB references stay valid; the public URL
    carries ?v=<AUDIO_URL_VERSION> (see app/services/audio.py) to bust browser/CDN caches.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services import audio  # noqa: E402


def collect_terms(db_path: Path, include_phrases: bool) -> list[str]:
    conn = sqlite3.connect(str(db_path))
    try:
        if include_phrases:
            q1 = "select distinct term from video_words where item_type in ('word','phrase')"
            q2 = "select distinct term from wordbook_entries where item_type in ('word','phrase')"
        else:
            q1 = "select distinct term from video_words where item_type = 'word'"
            q2 = "select distinct term from wordbook_entries where item_type = 'word'"
        terms: set[str] = set()
        for sql in (q1, q2):
            for (t,) in conn.execute(sql):
                if t and str(t).strip():
                    terms.add(str(t).strip())
    finally:
        conn.close()
    return sorted(terms, key=str.lower)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--accents", default="uk")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--include-phrases", action="store_true")
    ap.add_argument("--terms", default="", help="comma separated subset (for testing)")
    args = ap.parse_args()

    settings = get_settings()
    accents = [a.strip().lower() for a in args.accents.split(",") if a.strip().lower() in {"us", "uk"}]
    if not accents:
        print("no valid accents")
        return
    if args.terms:
        terms = [t.strip() for t in args.terms.split(",") if t.strip()]
    else:
        terms = collect_terms(settings.data_path / "lingua_video.db", args.include_phrases)

    index = audio._load_index(settings)
    jobs: list[tuple[str, str]] = []
    skipped = 0
    for accent in accents:
        for term in terms:
            key = audio._norm_key(term)
            entry = (index.get(key) or {}).get(accent) or {}
            existing = settings.audio_words_path / audio.audio_filename(term, accent)
            if entry.get("src") == "edge" and audio._file_ready(existing):
                skipped += 1
                continue
            jobs.append((term, accent))

    print(f"terms={len(terms)} accents={accents} todo={len(jobs)} skipped={skipped}", flush=True)
    if not jobs:
        return

    def task(job: tuple[str, str]) -> tuple[str, str, bool]:
        term, accent = job
        name = audio.audio_filename(term, accent)
        dest = settings.audio_words_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        ok = False
        for attempt in range(2):
            ok = audio._download_edge_tts(term, accent, dest, settings.edge_tts_timeout_seconds, settings)
            if ok:
                break
            time.sleep(0.5 + attempt)
        if ok:
            audio._index_set_source(term, accent, name, "edge", settings)
        return term, accent, ok

    ok = fail = 0
    fails: list[str] = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(task, j) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                term, accent, good = fut.result()
            except Exception:
                term, accent, good = "?", "?", False
            if good:
                ok += 1
            else:
                fail += 1
                if len(fails) < 40:
                    fails.append(f"{term}/{accent}")
            if i % 100 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)} ok={ok} fail={fail} {time.time() - t0:.0f}s", flush=True)
    audio.flush_index(settings)
    print(f"done ok={ok} fail={fail} elapsed={time.time() - t0:.0f}s", flush=True)
    if fails:
        print("failed sample:", fails, flush=True)


if __name__ == "__main__":
    main()
