from __future__ import annotations

from app.db import get_session_factory
from app.models import BatchJob, Video
from app.services import batch_service, recovery


def test_recover_pending_jobs_requeues_batches_and_standalone_videos(client, monkeypatch):
    db = get_session_factory()()
    try:
        stuck_url = Video(
            title="卡住的单条导入", source_type="url", source_url="https://www.bilibili.com/video/BV1xx",
            input_mode="link", status="processing", progress=30, stage="AI 语音识别中（Whisper 本地模型）",
        )
        stuck_batch = Video(title="批量里的视频", source_type="batch", status="processing", progress=30)
        done = Video(title="已完成的", source_type="url", status="ready", progress=100)
        db.add_all([stuck_url, stuck_batch, done])
        db.commit()
        job = BatchJob(
            items=[
                {"url": "https://www.bilibili.com/video/BV1a", "status": "done", "video_id": done.id, "error": None},
                {"url": "https://www.bilibili.com/video/BV1b", "status": "processing", "video_id": stuck_batch.id, "error": None},
            ],
            total=2, completed=1, failed=0, status="processing", default_level="cet6",
        )
        db.add(job)
        db.commit()
        job_id, url_id, batch_vid = job.id, stuck_url.id, stuck_batch.id
    finally:
        db.close()

    calls = {"batch": [], "video": []}
    monkeypatch.setattr(recovery, "process_batch_job", lambda jid: calls["batch"].append(jid))
    monkeypatch.setattr(recovery, "ingest_video", lambda vid, settings=None: calls["video"].append(vid))

    summary = recovery.recover_pending_jobs()
    assert summary == {"batches": 1, "videos": 1}
    assert calls["batch"] == [job_id]
    assert calls["video"] == [url_id]  # the batch-owned video is left to its job (no double run)

    db = get_session_factory()()
    try:
        resumed = db.get(Video, url_id)
        assert resumed.status == "queued" and resumed.stage == "服务重启后继续处理"
        assert resumed.progress == 0 and resumed.error is None
        assert db.get(Video, batch_vid).status == "processing"
    finally:
        db.close()


def test_recover_pending_jobs_is_noop_when_nothing_pending(client, monkeypatch):
    called = []
    monkeypatch.setattr(recovery, "process_batch_job", lambda jid: called.append(("batch", jid)))
    monkeypatch.setattr(recovery, "ingest_video", lambda vid, settings=None: called.append(("video", vid)))
    assert recovery.recover_pending_jobs() == {"batches": 0, "videos": 0}
    assert called == []


def test_batch_job_resumes_interrupted_item_without_duplicates(client, monkeypatch):
    db = get_session_factory()()
    try:
        interrupted = Video(
            title="链接导入", source_type="batch", source_url="https://www.bilibili.com/video/BV1LfRWBYExe/?p=5",
            input_mode="link", status="processing", progress=30, stage="AI 语音识别中（Whisper 本地模型）",
        )
        already_ready = Video(title="重启前已生成", source_type="batch", status="ready", progress=100)
        failed_before = Video(title="之前失败的", source_type="batch", status="failed", error="boom")
        db.add_all([interrupted, already_ready, failed_before])
        db.commit()
        job = BatchJob(
            status="processing", default_level="cet6", total=4, completed=0, failed=0,
            items=[
                {"url": "https://www.bilibili.com/video/BV1LfRWBYExe/?p=4", "title": "", "status": "done", "video_id": None, "error": None},
                {"url": "https://www.bilibili.com/video/BV1LfRWBYExe/?p=5", "title": "", "status": "processing", "video_id": interrupted.id, "error": None},
                {"url": "https://www.bilibili.com/video/BV1LfRWBYExe/?p=6", "title": "", "status": "processing", "video_id": already_ready.id, "error": None},
                {"url": "https://www.bilibili.com/video/BV1LfRWBYExe/?p=7", "title": "", "status": "failed", "video_id": failed_before.id, "error": "网络错误"},
            ],
        )
        db.add(job)
        db.commit()
        job_id, interrupted_id, failed_id = job.id, interrupted.id, failed_before.id
    finally:
        db.close()

    processed: list[str] = []

    def fake_ingest(video_id, settings=None):
        processed.append(video_id)
        session = get_session_factory()()
        try:
            video = session.get(Video, video_id)
            video.status = "ready"
            video.progress = 100
            video.stage = "精听课程已生成"
            video.title = "第4集，什么是自然地理？"
            video.sentences_count = 12
            video.words_count = 20
            video.phrases_count = 5
            session.commit()
        finally:
            session.close()

    monkeypatch.setattr(batch_service, "ingest_video", fake_ingest)
    batch_service.process_batch_job(job_id)

    assert processed == [interrupted_id]  # only the interrupted item runs; done / failed / ready item skipped
    db = get_session_factory()()
    try:
        job = db.get(BatchJob, job_id)
        assert job.completed == 3 and job.failed == 1  # re-derived from item statuses, no double count
        assert job.status == "partial"
        items = job.items
        assert items[1]["status"] == "done" and items[1]["video_id"] == interrupted_id
        assert items[1]["title"] == "第4集，什么是自然地理？"
        assert items[2]["status"] == "done" and items[2]["video_id"] == already_ready.id
        assert items[3]["status"] == "failed" and items[3]["video_id"] == failed_id
        # Resumed on the existing video row: no duplicate batch Video records were created.
        assert db.query(Video).filter(Video.source_type == "batch").count() == 3
    finally:
        db.close()


def test_recover_skips_batch_video_whose_url_belongs_to_active_job(client, monkeypatch):
    db = get_session_factory()()
    try:
        url = "https://www.bilibili.com/video/BV1LfRWBYExe/?p=5"
        orphan = Video(title="p05 旧视频", source_type="batch", source_url=url, status="processing", progress=30)
        db.add(orphan)
        db.commit()
        job = BatchJob(
            status="processing", default_level="cet6", total=1, completed=0, failed=0,
            items=[{"url": url, "title": "", "status": "queued", "video_id": None, "error": None}],
        )
        db.add(job)
        db.commit()
        orphan_id, job_id = orphan.id, job.id
    finally:
        db.close()

    calls = {"batch": [], "video": []}
    monkeypatch.setattr(recovery, "process_batch_job", lambda jid: calls["batch"].append(jid))
    monkeypatch.setattr(recovery, "ingest_video", lambda vid, settings=None: calls["video"].append(vid))
    summary = recovery.recover_pending_jobs()
    assert summary == {"batches": 1, "videos": 0}
    assert calls == {"batch": [job_id], "video": []}
    db = get_session_factory()()
    try:
        assert db.get(Video, orphan_id).status == "processing"  # left for the batch job to adopt
    finally:
        db.close()


def test_batch_job_adopts_orphan_video_without_duplicate(client, monkeypatch):
    db = get_session_factory()()
    try:
        url = "https://www.bilibili.com/video/BV1LfRWBYExe/?p=5"
        orphan = Video(
            title="链接导入", source_type="batch", source_url=url, input_mode="link",
            status="processing", progress=30, stage="AI 语音识别中（Whisper 本地模型）",
        )
        db.add(orphan)
        db.commit()
        job = BatchJob(
            status="processing", default_level="cet6", total=1, completed=0, failed=0,
            items=[{"url": url, "title": "", "status": "queued", "video_id": None, "error": None}],
        )
        db.add(job)
        db.commit()
        orphan_id, job_id = orphan.id, job.id
    finally:
        db.close()

    seen: list[str] = []

    def fake_ingest(video_id, settings=None):
        seen.append(video_id)
        session = get_session_factory()()
        try:
            video = session.get(Video, video_id)
            video.status = "ready"
            video.title = "第4集，什么是自然地理？"
            video.progress = 100
            session.commit()
        finally:
            session.close()

    monkeypatch.setattr(batch_service, "ingest_video", fake_ingest)
    batch_service.process_batch_job(job_id)

    assert seen == [orphan_id]
    db = get_session_factory()()
    try:
        assert db.query(Video).filter(Video.source_type == "batch").count() == 1
        job = db.get(BatchJob, job_id)
        assert job.status == "completed" and job.completed == 1
        assert job.items[0]["status"] == "done" and job.items[0]["video_id"] == orphan_id
        assert job.items[0]["title"] == "第4集，什么是自然地理？"
    finally:
        db.close()
