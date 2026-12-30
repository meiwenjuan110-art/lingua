"""Re-slice existing videos with silence-snapped, overlapping sentence bounds.

Usage (inside the container):
    python scripts/reslice_sentences.py --all
    python scripts/reslice_sentences.py --video-id v_81e0e97c67b7
    python scripts/reslice_sentences.py --all --limit 5 --workers 4

Silence is detected once per video, then each sentence clip is expanded around its
subtitle window (allowing overlap with neighbours) and snapped to nearby silence so
speech stays intact while excess leading/trailing padding is trimmed.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.models import Sentence, Video  # noqa: E402
from app.services import media  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="re-slice all ready videos")
    ap.add_argument("--video-id", help="re-slice a single video")
    ap.add_argument("--limit", type=int, default=0, help="process at most N videos")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--pad-before", type=int, default=media.CLIP_PAD_BEFORE_MS)
    ap.add_argument("--pad-after", type=int, default=media.CLIP_PAD_AFTER_MS)
    args = ap.parse_args()
    if not args.all and not args.video_id:
        ap.error("specify --all or --video-id")

    settings = get_settings()
    db = get_session_factory()()
    query = db.query(Video).filter(Video.status == "ready", Video.video_path.isnot(None))
    if args.video_id:
        query = query.filter(Video.id == args.video_id)
    videos = query.all()
    if args.limit:
        videos = videos[: args.limit]
    print(f"videos={len(videos)} pad=({args.pad_before},{args.pad_after})", flush=True)

    t0 = time.time()
    ok = fail = 0
    try:
        for vi, video in enumerate(videos, 1):
            src = settings.media_path / str(video.video_path).lstrip("/")
            if not src.exists():
                fail += 1
                print(f"[{vi}/{len(videos)}] MISSING {video.id}: {src}", flush=True)
                continue
            rows = db.query(Sentence).filter(Sentence.video_id == video.id).order_by(Sentence.idx).all()
            if not rows:
                continue
            existing = next((r.clip_path for r in rows if r.clip_path), None)
            clips_dir_rel = PurePosixPath(existing).parent.as_posix() if existing else f"videos/{video.id}/clips"
            sentences = [{"idx": r.idx, "start_ms": r.start_ms, "end_ms": r.end_ms} for r in rows]
            silences = media.detect_silences(src)
            clips = media.slice_sentences(
                src,
                settings.media_path / clips_dir_rel,
                clips_dir_rel,
                sentences,
                max_height=480,
                workers=args.workers,
                pad_before_ms=args.pad_before,
                pad_after_ms=args.pad_after,
                silences=silences,
            )
            for row in rows:
                row.clip_path = clips.get(row.idx)
            db.commit()
            done = sum(1 for v in clips.values() if v)
            if done < len(rows):
                fail += 1
            else:
                ok += 1
            print(
                f"[{vi}/{len(videos)}] {video.id} clips={done}/{len(rows)} "
                f"silences={len(silences)} {time.time() - t0:.1f}s",
                flush=True,
            )
    finally:
        db.close()
    print(f"done ok={ok} fail={fail} elapsed={time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
