"""Long-video segmentation: split videos longer than 5 minutes into 2–5 minute study segments.

Rules (per product requirement):
  * Videos of 5 minutes or shorter are not segmented.
  * Every segment is at least 2 minutes and at most 5 minutes long.
  * Segment boundaries snap to the nearest sentence start (within the allowed window) so a
    sentence is never played in the middle across two segments.

Segment definitions are stored in Video.ingest_options["segments"]; the actual MP4 slices are cut
lazily with stream copy (`ffmpeg -c copy`) into data/media/videos/<id>/segments/seg_<n>.mp4.
"""
from __future__ import annotations

import logging
import math
import shutil
import subprocess
from pathlib import Path

from app.config import Settings, get_settings

logger = logging.getLogger("lingua.segments")

MIN_SEGMENT_MS = 2 * 60 * 1000
MAX_SEGMENT_MS = 5 * 60 * 1000
SEGMENT_THRESHOLD_MS = MAX_SEGMENT_MS


def _fmt(ms: int) -> str:
    total = max(0, int(ms) // 1000)
    return f"{total // 60:02d}:{total % 60:02d}"


def compute_segments(duration_ms: int, sentences: list[dict]) -> list[dict]:
    """Return [] when the video is short, otherwise 2–5 minute segments tied to sentence starts."""
    duration_ms = int(duration_ms or 0)
    if duration_ms <= SEGMENT_THRESHOLD_MS:
        return []
    ordered = sorted(
        [s for s in sentences if s.get("text_en")],
        key=lambda s: (int(s.get("start_ms") or 0), int(s.get("end_ms") or 0)),
    )
    if not ordered:
        # No sentence data: still split evenly so long videos remain usable.
        ordered = [{"idx": 0, "start_ms": 0, "end_ms": duration_ms}]
    k = max(2, math.ceil(duration_ms / MAX_SEGMENT_MS))
    # More segments are only needed if an even split would exceed the max length.
    while k > 2 and duration_ms / k < MIN_SEGMENT_MS:
        k -= 1
    ideal_step = duration_ms / k
    boundaries = [0]
    for i in range(1, k):
        ideal = int(round(ideal_step * i))
        prev = boundaries[-1]
        remaining = k - i  # segments still to place after this boundary
        low = max(prev + MIN_SEGMENT_MS, duration_ms - remaining * MAX_SEGMENT_MS)
        high = min(prev + MAX_SEGMENT_MS, duration_ms - remaining * MIN_SEGMENT_MS)
        candidates = [int(s.get("start_ms") or 0) for s in ordered if low <= int(s.get("start_ms") or 0) <= high]
        if candidates:
            best = min(candidates, key=lambda b: abs(b - ideal))
        else:
            best = max(prev + 1, min(ideal, duration_ms - 1))
        if not (low <= best <= high):
            best = max(low, min(ideal, high))
        boundaries.append(best)
    boundaries.append(duration_ms)

    segments: list[dict] = []
    for i in range(len(boundaries) - 1):
        start, end = boundaries[i], boundaries[i + 1]
        # Assign every sentence whose start falls inside [start, end); first segment also gets
        # sentences starting slightly before 0 (none) and the last segment gets the tail.
        member_positions = [
            pos
            for pos, s in enumerate(ordered)
            if (int(s.get("start_ms") or 0) >= start or (i == 0 and pos == 0))
            and (int(s.get("start_ms") or 0) < end or i == len(boundaries) - 2)
        ]
        if not member_positions:
            # Subtitle coverage is sparse (or missing timestamps): keep the time segment and anchor
            # it to the nearest sentence so segments still cover the whole video.
            later = [pos for pos, s in enumerate(ordered) if int(s.get("start_ms") or 0) >= start]
            anchor = later[0] if later else len(ordered) - 1
            member_positions = [anchor]
        start_ms = min(start, int(ordered[member_positions[0]].get("start_ms") or 0)) if i == 0 else start
        first_pos, last_pos = member_positions[0], member_positions[-1]
        segments.append(
            {
                "index": len(segments),
                "start_ms": int(start_ms),
                "end_ms": int(end),
                "duration_ms": int(end - start_ms),
                "first_sentence_idx": int(ordered[first_pos].get("idx", first_pos)),
                "last_sentence_idx": int(ordered[last_pos].get("idx", last_pos)),
                "first_pos": first_pos,
                "last_pos": last_pos,
                "sentence_count": len(member_positions),
                "label": f"第 {len(segments) + 1} 段",
                "range_label": f"{_fmt(start_ms)} – {_fmt(end)}",
                "clip_path": None,
            }
        )
    return segments


def segment_clip_rel(video_id: str, index: int) -> str:
    return f"videos/{video_id}/segments/seg_{index}.mp4"


def cut_segment_clip(src: str | Path, dest: str | Path, start_ms: int, end_ms: int) -> bool:
    """Copy the [start, end] range into a standalone MP4 without re-encoding."""
    ffmpeg = shutil.which("ffmpeg")
    src, dest = Path(src), Path(dest)
    if not ffmpeg or not src.exists():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.5, (end_ms - start_ms) / 1000.0)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-ss", f"{max(0, start_ms) / 1000.0:.3f}", "-i", str(src),
        "-t", f"{duration:.3f}", "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(dest),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        return proc.returncode == 0 and dest.exists() and dest.stat().st_size > 10_000
    except Exception:
        logger.exception("cut_segment_clip failed for %s", dest)
        return False


def attach_segments(video, settings: Settings | None = None, *, sentences: list[dict] | None = None, cut: bool = True) -> list[dict]:
    """Compute (and optionally cut) segments for a Video ORM object; stores definitions in ingest_options."""
    settings = settings or get_settings()
    options = dict(video.ingest_options or {})
    segments = compute_segments(video.duration_ms, sentences or [])
    if not segments:
        if options.pop("segments", None) is not None:
            video.ingest_options = options
        return []
    if cut and video.video_path:
        src = settings.media_path / video.video_path
        for seg in segments:
            rel = segment_clip_rel(video.id, seg["index"])
            dest = settings.media_path / rel
            if dest.exists() and dest.stat().st_size > 10_000:
                seg["clip_path"] = rel
            elif cut_segment_clip(src, dest, seg["start_ms"], seg["end_ms"]):
                seg["clip_path"] = rel
    options["segments"] = segments
    video.ingest_options = options
    return segments


def segments_for_video(video, sentences: list[dict]) -> list[dict]:
    """Read stored segments; compute on the fly for older rows that predate segmentation."""
    stored = (video.ingest_options or {}).get("segments")
    if stored:
        return list(stored)
    return compute_segments(video.duration_ms, sentences or [])


def public_segment(seg: dict) -> dict:
    clip = seg.get("clip_path")
    return {
        "index": seg["index"],
        "label": seg.get("label") or f"第 {seg['index'] + 1} 段",
        "range_label": seg.get("range_label") or f"{_fmt(seg['start_ms'])} – {_fmt(seg['end_ms'])}",
        "start_ms": int(seg["start_ms"]),
        "end_ms": int(seg["end_ms"]),
        "duration_ms": int(seg["duration_ms"]),
        "first_sentence_idx": int(seg.get("first_sentence_idx") or 0),
        "last_sentence_idx": int(seg.get("last_sentence_idx") or 0),
        "sentence_count": int(seg.get("sentence_count") or 0),
        "clip_url": ("/media/" + clip.lstrip("/")) if clip else None,
    }
