"""Build audio-only twins (.m4a) for every existing sentence clip.

Usage (inside the container):
    python scripts/build_clip_audio.py            # add --workers 6 to change parallelism
Idempotent: clips that already have a clips_audio/sXXX.m4a are skipped.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services.media import make_clip_audio  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    media = Path(get_settings().media_path)
    clips = sorted(media.glob("*/*/clips/*.mp4"))
    jobs: list[tuple[Path, Path]] = []
    skipped = 0
    for clip in clips:
        audio_dir = clip.parent.parent / "clips_audio"
        dest = audio_dir / f"{clip.stem}.m4a"
        if dest.exists() and dest.stat().st_size > 300:
            skipped += 1
            continue
        jobs.append((clip, dest))

    print(f"clips total={len(clips)} existing_audio={skipped} todo={len(jobs)}", flush=True)
    if not jobs:
        return

    ok = fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(make_clip_audio, c, d): (c, d) for c, d in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                good = fut.result()
            except Exception:
                good = False
            if good:
                ok += 1
            else:
                fail += 1
            if i % 300 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)} ok={ok} fail={fail} {time.time() - t0:.1f}s", flush=True)
    print(f"done ok={ok} fail={fail} elapsed={time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
