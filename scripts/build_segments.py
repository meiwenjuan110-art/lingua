#!/usr/bin/env python3
"""Backfill 2–5 minute segments (and cut their MP4 files) for ready videos longer than 5 minutes."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory, init_db  # noqa: E402
from app.models import Sentence, Video  # noqa: E402
from app.services import segments as segments_service  # noqa: E402


def main() -> int:
    init_db()
    settings = get_settings()
    db = get_session_factory()()
    try:
        videos = (
            db.query(Video)
            .filter(Video.status == "ready", Video.duration_ms > segments_service.SEGMENT_THRESHOLD_MS)
            .all()
        )
        for video in videos:
            rows = db.query(Sentence).filter(Sentence.video_id == video.id).order_by(Sentence.idx).all()
            payload = [{"idx": r.idx, "start_ms": r.start_ms, "end_ms": r.end_ms, "text_en": r.text_en} for r in rows]
            segs = segments_service.attach_segments(video, settings, sentences=payload, cut=True)
            db.commit()
            summary = ", ".join(f"{s['label']} {s['range_label']}" for s in segs)
            print(f"{video.id} ({video.duration_ms / 60000:.1f} min): {len(segs)} segments -> {summary}")
        if not videos:
            print("no long videos found (all <= 5 min)")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
