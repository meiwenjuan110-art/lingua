"""Batch generation of listening lessons from multiple Bilibili / YouTube links."""
from __future__ import annotations

import logging

from app.config import get_settings
from app.db import get_session_factory
from app.models import BatchJob, Video, now_utc
from app.services.ingest import IngestError, ingest_video, is_supported_url

logger = logging.getLogger("lingua.batch")


def process_batch_job(job_id: str) -> None:
    settings = get_settings()
    db = get_session_factory()()
    job = db.get(BatchJob, job_id)
    if job is None:
        db.close()
        return
    try:
        job.status = "processing"
        job.updated_at = now_utc()
        db.commit()
        items = [dict(item) for item in (job.items or [])]
        # Re-derive counters so a resumed (interrupted) job does not double-count anything.
        job.completed = sum(1 for it in items if it.get("status") == "done")
        job.failed = sum(1 for it in items if it.get("status") == "failed")
        db.commit()
        for index, item in enumerate(items):
            if item.get("status") in {"done", "failed"}:
                continue
            item["status"] = "processing"
            item["error"] = None
            job.items = [dict(it) for it in items]
            db.commit()
            url = item.get("url", "")
            ok, message = is_supported_url(url)
            video: Video | None = None
            try:
                if not ok:
                    raise IngestError(message, "url")
                custom_title = (item.get("title") or "").strip()
                # Resume on the same Video row when this item was interrupted mid-processing.
                existing_id = item.get("video_id")
                if existing_id:
                    video = db.get(Video, existing_id)
                if video is not None and video.status == "ready":
                    # The previous run finished the video but crashed before updating the job row.
                    item["status"] = "done"
                    item["title"] = video.title
                    job.completed += 1
                    job.items = [dict(it) for it in items]
                    job.updated_at = now_utc()
                    db.commit()
                    continue
                if video is None:
                    # Older interrupted runs may not have stored video_id on the item; adopt the
                    # orphaned video created for the same URL instead of creating a duplicate.
                    orphan = (
                        db.query(Video)
                        .filter(
                            Video.source_type == "batch",
                            Video.source_url == url,
                            Video.owner_user_id == job.user_id,
                            Video.status.in_(["queued", "processing"]),
                        )
                        .order_by(Video.created_at.desc())
                        .first()
                    )
                    if orphan is not None:
                        video = orphan
                if video is not None:
                    # Resuming an existing video row (interrupted earlier or adopted orphan).
                    video.status = "queued"
                    video.stage = "服务重启后继续处理"
                    video.progress = 0
                    video.error = None
                    video.error_stage = None
                    video.updated_at = now_utc()
                    db.commit()
                else:
                    video = Video(
                        owner_user_id=job.user_id,
                        title=(custom_title or "链接导入")[:290],
                        source_type="batch",
                        source_url=url,
                        input_mode="link",
                        status="queued",
                        stage="排队中",
                        ingest_options={"url": url, "custom_title": custom_title},
                    )
                    db.add(video)
                    db.commit()
                    db.refresh(video)
                item["video_id"] = video.id
                item["title"] = custom_title or video.title
                job.items = [dict(it) for it in items]
                db.commit()

                ingest_video(video.id, settings)

                db.expire_all()
                video = db.get(Video, video.id)
                if video is not None and video.status == "ready":
                    item["status"] = "done"
                    item["title"] = video.title
                    item["video_id"] = video.id
                    job.completed += 1
                else:
                    item["status"] = "failed"
                    item["error"] = (video.error if video is not None else None) or "生成失败"
                    if video is not None:
                        item["video_id"] = video.id
                    job.failed += 1
            except IngestError as exc:
                item["status"] = "failed"
                item["error"] = exc.message
                if video is not None:
                    video.status = "failed"
                    video.error = exc.message
                    video.stage = "处理失败"
                job.failed += 1
            except Exception as exc:  # noqa: BLE001
                logger.exception("batch item failed: %s", url)
                item["status"] = "failed"
                item["error"] = str(exc)[:180]
                job.failed += 1
            job.items = [dict(it) for it in items]
            job.updated_at = now_utc()
            db.commit()

        if job.failed == 0 and job.completed == job.total:
            job.status = "completed"
        elif job.completed > 0:
            job.status = "partial"
        else:
            job.status = "failed"
        job.updated_at = now_utc()
        db.commit()
    except Exception:  # noqa: BLE001 - worker boundary
        logger.exception("batch job crashed: %s", job_id)
        try:
            db.rollback()
            job = db.get(BatchJob, job_id)
            if job is not None:
                job.status = "failed"
                job.updated_at = now_utc()
                db.commit()
        except Exception:
            pass
    finally:
        db.close()
