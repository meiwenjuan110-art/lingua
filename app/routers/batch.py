from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import BatchJob, User
from app.schemas import BatchCreateRequest
from app.services import batch_service, serializers
from app.services.ingest import is_supported_url
from app.services.journey import LEVEL_MAP
from app.services.runner import run_job

router = APIRouter(tags=["batch"])


@router.post("/batch/jobs", status_code=status.HTTP_202_ACCEPTED)
def create_batch_job(payload: BatchCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if payload.level not in LEVEL_MAP:
        raise HTTPException(422, "默认等级无效")
    items: list[dict] = []
    seen: set[str] = set()
    for entry in payload.items:
        url = entry.url.strip()
        if url in seen:
            continue
        seen.add(url)
        ok, message = is_supported_url(url)
        if not ok:
            raise HTTPException(422, f"{url[:60]}：{message}")
        items.append({"url": url, "title": (entry.title or "").strip(), "status": "queued", "video_id": None, "error": None})
    if not items:
        raise HTTPException(422, "请至少提供一个有效的 B 站或 YouTube 视频链接")
    job = BatchJob(
        user_id=user.id,
        items=items,
        total=len(items),
        completed=0,
        failed=0,
        default_level=payload.level,
        status="queued",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    run_job(batch_service.process_batch_job, job.id)
    db.expire_all()
    job = db.get(BatchJob, job.id)
    return serializers.batch_to_dict(job)


@router.get("/batch/jobs")
def list_batch_jobs(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    jobs = db.query(BatchJob).filter(BatchJob.user_id == user.id).order_by(BatchJob.created_at.desc()).limit(30).all()
    return {"items": [serializers.batch_to_dict(j) for j in jobs]}


@router.get("/batch/jobs/{job_id}")
def get_batch_job(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    job = db.get(BatchJob, job_id)
    if job is None or (job.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "批量任务不存在")
    return serializers.batch_to_dict(job)
