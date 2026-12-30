"""Resume background work that was interrupted by a server restart.

Video ingestion and batch jobs run in an in-process thread pool, so a restart (deploy, crash, or
closing the laptop lid) silently drops them and leaves rows stuck in "queued"/"processing" while
the UI polls forever. On startup we re-enqueue:

  * BatchJob rows in queued/processing — process_batch_job resumes unfinished items on their
    existing Video rows (no duplicates, counters re-derived from item statuses).
  * Standalone Video rows in queued/processing that do not belong to an active batch job
    (uploads and single URL imports).

The resumed pipeline starts from the beginning of ingestion for the interrupted video; already
downloaded media in data/media/videos/<id>/ is simply overwritten.
"""
from __future__ import annotations

import logging

from app.config import Settings, get_settings
from app.db import get_session_factory
from app.models import BatchJob, Video, now_utc
from app.services.batch_service import process_batch_job
from app.services.ingest import ingest_video
from app.services.runner import run_job

logger = logging.getLogger("lingua.recovery")

ACTIVE_BATCH_STATUSES = ("queued", "processing")
UNFINISHED_VIDEO_STATUSES = ("queued", "processing")
RECOVERABLE_VIDEO_SOURCES = {"upload", "url", "batch"}


def recover_pending_jobs(settings: Settings | None = None) -> dict:
    """Re-enqueue unfinished batch jobs and videos. Returns a small summary for logs/tests."""
    settings = settings or get_settings()
    db = get_session_factory()()
    try:
        batches = (
            db.query(BatchJob)
            .filter(BatchJob.status.in_(ACTIVE_BATCH_STATUSES))
            .order_by(BatchJob.created_at)
            .all()
        )
        claimed_video_ids: set[str] = set()
        claimed_urls: set[str] = set()
        resumed_batches = 0
        for job in batches:
            items = job.items or []
            pending = sum(1 for it in items if it.get("status") not in {"done", "failed"})
            for item in items:
                if item.get("video_id"):
                    claimed_video_ids.add(item["video_id"])
                if item.get("status") not in {"done", "failed"} and item.get("url"):
                    claimed_urls.add(str(item["url"]).strip())
            if pending == 0:
                # Every item already finished; process_batch_job will just finalize the status.
                logger.info("finalizing batch job %s (no pending items)", job.id)
            else:
                logger.info("resuming batch job %s (%s pending items)", job.id, pending)
            job.updated_at = now_utc()
            db.commit()
            run_job(process_batch_job, job.id)
            resumed_batches += 1

        resumed_videos = 0
        videos = (
            db.query(Video)
            .filter(Video.status.in_(UNFINISHED_VIDEO_STATUSES))
            .order_by(Video.created_at)
            .all()
        )
        for video in videos:
            if video.id in claimed_video_ids or video.source_type not in RECOVERABLE_VIDEO_SOURCES:
                continue
            if video.source_type == "batch" and (video.source_url or "").strip() in claimed_urls:
                # Older rows may not have recorded video_id on the batch item; the batch job will
                # adopt this video (see process_batch_job) instead of running it a second time.
                logger.info("skip standalone resume of %s: owned by an active batch item", video.id)
                continue
            if video.source_type == "upload" and not video.original_path:
                continue
            logger.info("resuming video %s (was stuck at %s%%: %s)", video.id, video.progress, video.stage)
            video.status = "queued"
            video.stage = "服务重启后继续处理"
            video.progress = 0
            video.error = None
            video.error_stage = None
            video.updated_at = now_utc()
            db.commit()
            run_job(ingest_video, video.id, settings)
            resumed_videos += 1
        return {"batches": resumed_batches, "videos": resumed_videos}
    finally:
        db.close()
