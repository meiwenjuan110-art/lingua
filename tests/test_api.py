from __future__ import annotations

import importlib

from app.db import get_session_factory
from app.models import Video


def _complete_listening(client, sid, *, fail_first=True):
    state = client.get(f"/api/v1/journey/{sid}").json()
    failed_once = False
    guard = 0
    while state["stage"] == "listening" and guard < 800:
        guard += 1
        cur = state["listening"]["current_word_id"]
        passed = not (fail_first and not failed_once)
        resp = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": passed})
        assert resp.status_code == 200, resp.text
        payload = resp.json()
        state = payload["state"]
        if not passed:
            failed_once = True
            assert payload["requeued"] is True
            assert payload["revealed_word"] is not None
            assert payload["revealed_word"]["id"] == cur
            assert payload["repeat_remaining"] == 2
            assert state["listening"]["queue"][-1] == cur
        elif payload["requeued"]:
            # A missed word loops until it has been heard correctly twice more.
            assert payload["passed"] is False and payload["stage_changed"] is False
            assert payload["repeat_remaining"] >= 1
            assert cur in state["listening"]["queue"]
        elif not payload["stage_changed"]:
            assert payload["passed"] is True
            assert cur not in state["listening"]["queue"]
    assert guard < 800, "listening exam did not finish"
    assert failed_once or not fail_first
    return state


def _complete_recognition(client, sid, *, fail_first=True):
    state = client.get(f"/api/v1/journey/{sid}").json()
    failed_once = False
    guard = 0
    while state["stage"] == "recognition" and guard < 80:
        guard += 1
        cur = state["recognition"]["current_word_id"]
        passed = not (fail_first and not failed_once)
        resp = client.post(f"/api/v1/journey/{sid}/recognition/answer", json={"word_id": cur, "passed": passed})
        assert resp.status_code == 200, resp.text
        payload = resp.json()
        state = payload["state"]
        if not passed:
            failed_once = True
            assert payload["requeued"] is True and payload["revealed_word"]["id"] == cur
            assert state["recognition"]["queue"][-1] == cur
        elif not payload["stage_changed"]:
            assert cur not in state["recognition"]["queue"]
    return state


def test_upload_bilingual_pipeline_and_detail(client, ready_video):
    detail = ready_video
    video = detail["video"]
    assert video["status"] == "ready"
    assert video["progress"] == 100
    assert video["input_mode"] == "bilingual"
    assert video["translation_source"] == "provided"
    assert video["subtitle_source"] == "provided_bilingual"
    assert video["video_url"].endswith(".mp4")
    assert video["thumbnail_url"]
    assert len(detail["sentences"]) == 3
    assert detail["sentences"][0]["text_zh"].startswith("现代城市")
    assert detail["sentences"][1]["clip_url"] and detail["sentences"][1]["clip_url"].endswith("s002.mp4")
    for sent in detail["sentences"]:
        assert sent["clip_url"], f"missing clip for sentence {sent['idx']}"
        media_resp = client.get(sent["clip_url"])
        assert media_resp.status_code == 200 and len(media_resp.content) > 500
    terms = {w["term"] for w in detail["words"]}
    assert {"architecture", "sustainable", "deliberate"}.issubset(terms)
    assert len(detail["words"]) >= 10
    assert len(detail["phrases"]) >= 1
    arch = next(w for w in detail["words"] if w["term"] == "architecture")
    # Exclusive (差集) level tags: a word keeps only its lowest exam level (architecture → 高中 gk).
    assert arch["ipa"] and arch["meaning_zh"] and arch["cet_tags"] == ["gk"]
    assert all(len(w["cet_tags"]) <= 1 for w in detail["words"] if w["item_type"] == "word")
    # sentence cards carry clickable term metadata
    assert any(t["term"] == "architecture" for t in detail["sentences"][0]["terms"])
    level_ids = [lv["id"] for lv in detail["levels"]]
    assert level_ids == ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"], level_ids
    # stats & meta endpoints reflect the new lesson
    stats = client.get("/api/v1/stats").json()
    assert stats["videos"] == 1 and stats["sentences"] == 3
    assert stats["continue_video"]["id"] == video["id"]
    meta = client.get("/api/v1/meta").json()
    assert meta["engines"]["dictionary"]["ready"] is True
    assert any(g["recommended"] for g in meta["audio_library_guide"])
    homepage = client.get("/")
    assert homepage.status_code == 200 and "LINGUA" in homepage.text


def test_upload_validation_errors(client, sample_media):
    video_bytes = sample_media["video"].read_bytes()
    srt = sample_media["srt"]
    # English-subtitle mode without any subtitle file
    r = client.post("/api/v1/videos/upload", data={"subtitle_mode": "en"}, files={"file": ("a.mp4", video_bytes, "video/mp4")})
    assert r.status_code == 422 and "英文字幕" in r.json()["detail"]
    # Bilingual mode with only English subtitles
    r = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "bilingual"},
        files={"file": ("a.mp4", video_bytes, "video/mp4"), "subtitles_en": ("en.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHello.\n", "text/plain")},
    )
    assert r.status_code == 422 and "双语字幕" in r.json()["detail"]
    # Unsupported video extension
    r = client.post("/api/v1/videos/upload", data={"subtitle_mode": "none"}, files={"file": ("a.txt", b"not a video", "text/plain")})
    assert r.status_code == 422 and "视频格式" in r.json()["detail"]
    # Unsupported subtitle extension
    r = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "en"},
        files={"file": ("a.mp4", video_bytes, "video/mp4"), "subtitles_en": ("en.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 422
    assert client.get("/api/v1/videos").json()["items"] == []


def test_no_subtitle_uses_asr_mock_and_lexicon_translation(client, sample_media, monkeypatch):
    import app.services.asr as asr_service

    def fake_transcribe(audio_path, *, language="en", settings=None):
        return {
            "text": "The architecture is reliable. Engineers analyze complex data.",
            "provider": "mock-whisper",
            "duration_ms": 3500,
            "segments": [
                {"start_ms": 100, "end_ms": 1700, "text": "The architecture is reliable."},
                {"start_ms": 1800, "end_ms": 3400, "text": "Engineers analyze complex data."},
            ],
        }

    monkeypatch.setattr(asr_service, "transcribe", fake_transcribe)
    r = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "none", "title": "无字幕测试"},
        files={"file": ("nosub.mp4", sample_media["video"].read_bytes(), "video/mp4")},
    )
    assert r.status_code == 202, r.text
    detail = client.get(f"/api/v1/videos/{r.json()['video_id']}").json()
    video = detail["video"]
    assert video["status"] == "ready", video
    assert video["asr_provider"] == "mock-whisper"
    assert video["subtitle_source"] == "asr"
    assert video["translation_source"] == "lexicon"
    assert len(detail["sentences"]) == 2
    assert detail["sentences"][0]["text_zh"].startswith("离线关键词：")
    assert detail["sentences"][0]["zh_source"] == "lexicon"
    assert detail["gloss_count"] >= 1
    assert all(s["clip_url"] for s in detail["sentences"])


def test_url_import_and_batch_jobs(client, monkeypatch):
    # URL validation: only Bilibili / YouTube hosts are accepted.
    r = client.post("/api/v1/videos/from-url", json={"url": "https://example.com/video/123"})
    assert r.status_code == 422
    videos_router = importlib.import_module("app.routers.videos")
    calls = []
    monkeypatch.setattr(videos_router, "run_job", lambda fn, *a, **kw: calls.append((fn.__name__, a)))
    r = client.post("/api/v1/videos/from-url", json={"url": "https://www.bilibili.com/video/BV1xx411c7mD", "title": "B 站测试"})
    assert r.status_code == 202
    body = r.json()
    assert body["video"]["status"] == "queued" and body["video"]["input_mode"] == "link"
    assert calls and calls[0][0] == "ingest_video"

    # Invalid batch payload
    r = client.post("/api/v1/batch/jobs", json={"items": [{"url": "https://example.com/x"}], "level": "cet6"})
    assert r.status_code == 422
    # Batch job state machine with a stubbed ingestion step (no external network).
    batch_service = importlib.import_module("app.services.batch_service")

    def fake_ingest(video_id, settings=None):
        db = get_session_factory()()
        try:
            video = db.get(Video, video_id)
            video.status = "ready"
            video.progress = 100
            video.stage = "精听课程已生成"
            video.title = "生成好的精听视频"
            video.sentences_count = 2
            db.commit()
        finally:
            db.close()

    monkeypatch.setattr(batch_service, "ingest_video", fake_ingest)
    r = client.post(
        "/api/v1/batch/jobs",
        json={
            "items": [
                {"url": "https://www.bilibili.com/video/BV1aaaaaaaa"},
                {"url": "https://www.bilibili.com/video/BV1aaaaaaaa"},  # duplicate collapsed
                {"url": "https://youtu.be/dQw4w9WgXcQ"},
            ],
            "level": "cet6",
        },
    )
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["total"] == 2 and job["completed"] == 2 and job["failed"] == 0 and job["status"] == "completed"
    assert all(item["status"] == "done" and item["video_id"] for item in job["items"])
    jobs = client.get("/api/v1/batch/jobs").json()["items"]
    assert len(jobs) == 1 and jobs[0]["id"] == job["id"]
    listed = client.get("/api/v1/videos").json()["items"]
    assert sum(1 for v in listed if v["source_type"] == "batch" and v["status"] == "ready") == 2


def test_journey_full_flow_with_requeue_summary_and_medal(client, ready_video):
    video_id = ready_video["video"]["id"]
    r = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "cet4"})
    assert r.status_code == 200, r.text
    state = r.json()
    sid = state["session_id"]
    assert state["stage"] == "listening" and state["total_words"] >= 6
    assert len(state["listening"]["queue"]) == state["total_words"]
    # Out-of-order answers are accepted now (backend orders by word_id); no ordering 409.
    # (covered in test_listening_answers_any_order_and_idempotent below)
    # Listening round: fail the first word -> it is requeued; pass everything afterwards.
    first_id = state["listening"]["current_word_id"]
    r = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": first_id, "passed": False})
    data = r.json()
    assert data["passed"] is False and data["requeued"] is True
    assert data["stage_changed"] is False
    assert data["state"]["listening"]["queue"][-1] == first_id
    assert data["state"]["listening"]["remaining"] == state["total_words"]
    assert data["revealed_word"]["term"]
    state = _complete_listening(client, sid, fail_first=False)
    # Listening + word judging are a single merged stage; completion goes straight to video.
    assert state["stage"] == "video" and state["video_substep"] == "sentence"
    assert state["listening"]["remaining"] == 0
    assert state["listening"]["passed"] == state["total_words"]
    assert state["listening"]["first_try"] == state["total_words"] - 1
    # Video stage now goes straight to sentence-by-sentence listening; finishing all sentences
    # moves to the spoken summary (legacy blind/full steps are accepted and ignored).
    total_sentences = state["sentence_count"]
    assert total_sentences == 3
    # Summary is rejected before the sentence round completes and when too short / not English.
    early = client.post(f"/api/v1/journey/{sid}/summary", json={"text": "This lesson is mainly about architecture and energy."})
    assert early.status_code == 409
    for idx in range(total_sentences):
        r = client.post(f"/api/v1/journey/{sid}/video/step", json={"step": "sentence", "sentence_index": idx})
        st = r.json()
    assert st["video_progress"]["sentence"]["done"] is True
    assert st["video_progress"]["sentence"]["completed"] == [0, 1, 2]
    st = client.get(f"/api/v1/journey/{sid}").json()
    assert st["stage"] == "summary" and st["video_substep"] is None
    short = client.post(f"/api/v1/journey/{sid}/summary", json={"text": "Too short"})
    assert short.status_code == 422
    chinese = client.post(f"/api/v1/journey/{sid}/summary", json={"text": "这节课主要讲了建筑和能源还有可持续发展以及投资合作。"})
    assert chinese.status_code == 422
    summary_text = (
        "The talk is mainly about architecture and reliable energy. It explains how engineers analyze complex data "
        "to design sustainable systems, and why deliberate investment and global cooperation matter."
    )
    done = client.post(f"/api/v1/journey/{sid}/summary", json={"text": summary_text, "used_voice": False})
    assert done.status_code == 200, done.text
    final = done.json()
    assert final["status"] == "completed" and final["stage"] == "done"
    assert final["medal"]["earned"] is True and final["medal"]["tier"] in {"gold", "silver", "bronze"}
    evaluation = final["summary"]
    assert 0 <= evaluation["score"] <= 100 and evaluation["label"]
    assert evaluation["word_count"] >= 10
    assert evaluation["matched_concepts"], evaluation
    assert evaluation["comments"]
    assert final["completed_at"]
    assert all("in_wordbook" in w for w in final["words"])
    # Completed sessions cannot be submitted twice; a fresh session can be started (restart).
    again = client.post(f"/api/v1/journey/{sid}/summary", json={"text": summary_text})
    assert again.status_code == 409
    r = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "cet4", "restart": True})
    new_state = r.json()
    assert new_state["session_id"] != sid and new_state["stage"] == "listening"
    active = client.get("/api/v1/journey/active", params={"video_id": video_id}).json()["session"]
    assert active["session_id"] == new_state["session_id"]


def test_wordbook_add_status_recordings_and_delete(client, ready_video, sample_media):
    video_id = ready_video["video"]["id"]
    word_ids = [w["id"] for w in ready_video["words"][:2]]
    r = client.post(f"/api/v1/videos/{video_id}/wordbook", json={"word_ids": word_ids})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["added"] == 2 and body["existing"] == 0 and len(body["entries"]) == 2
    entry = body["entries"][0]
    assert entry["source_video_id"] == video_id and entry["status"] == "new"
    # Adding the same words again does not duplicate them.
    r2 = client.post(f"/api/v1/videos/{video_id}/wordbook", json={"word_ids": word_ids})
    assert r2.json()["added"] == 0 and r2.json()["existing"] == 2
    wb = client.get("/api/v1/wordbook").json()
    assert wb["counts"]["total"] == 2 and wb["counts"]["new"] == 2
    # Update status / mastery.
    r = client.patch(f"/api/v1/wordbook/{entry['id']}", json={"status": "learning"})
    assert r.json()["entry"]["status"] == "learning"
    r = client.patch(f"/api/v1/wordbook/{entry['id']}", json={"mastery": 95})
    assert r.json()["entry"]["status"] == "mastered" and r.json()["entry"]["mastery"] == 95
    assert client.patch(f"/api/v1/wordbook/{entry['id']}", json={"status": "bogus"}).status_code == 422
    # Pronunciation recording upload, list and delete.
    audio_bytes = sample_media["audio_webm"].read_bytes()
    r = client.post(
        f"/api/v1/wordbook/{entry['id']}/recordings",
        data={"duration_ms": "1200"},
        files={"file": ("pronunciation.webm", audio_bytes, "audio/webm")},
    )
    assert r.status_code == 200, r.text
    rec = r.json()["recording"]
    assert rec["url"].startswith("/media/recordings/") and rec["size_bytes"] == len(audio_bytes)
    assert len(r.json()["entry"]["recordings"]) == 1
    assert client.get(rec["url"]).status_code == 200
    # Invalid recording type is rejected.
    bad = client.post(f"/api/v1/wordbook/{entry['id']}/recordings", files={"file": ("evil.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 422
    listed = client.get("/api/v1/wordbook", params={"q": entry["term"]}).json()
    assert listed["items"] and listed["items"][0]["recordings"][0]["id"] == rec["id"]
    assert listed["counts"]["recordings"] == 1
    r = client.delete(f"/api/v1/wordbook/recordings/{rec['id']}")
    assert r.status_code == 200 and r.json()["entry"]["recordings"] == []
    assert client.delete(f"/api/v1/wordbook/{entry['id']}").status_code == 200
    assert client.get("/api/v1/wordbook").json()["counts"]["total"] == 1
    # Deleting the source video keeps wordbook entries but clears their source reference.
    r = client.delete(f"/api/v1/videos/{video_id}")
    assert r.status_code == 200
    assert client.get(f"/api/v1/videos/{video_id}").status_code == 404
    remaining = client.get("/api/v1/wordbook").json()["items"]
    assert len(remaining) == 1 and remaining[0]["source_video_id"] is None


def test_speech_transcribe_endpoint_and_word_audio_route(client, sample_media, monkeypatch):
    audio_router = importlib.import_module("app.routers.audio")

    def fake_transcribe(audio_path, *, language="en", settings=None):
        return {"text": "Listening is a powerful skill.", "provider": "mock-whisper", "duration_ms": 1200, "segments": []}

    monkeypatch.setattr(audio_router.asr, "transcribe", fake_transcribe)
    r = client.post(
        "/api/v1/speech/transcribe",
        data={"duration_ms": "1200", "language": "en"},
        files={"file": ("summary.wav", sample_media["wav"].read_bytes(), "audio/wav")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == "Listening is a powerful skill." and body["provider"] == "mock-whisper"
    # Wrong file type
    bad = client.post("/api/v1/speech/transcribe", files={"file": ("x.txt", b"hello", "text/plain")})
    assert bad.status_code == 422
    # Word audio endpoint is disabled in tests (WORD_AUDIO_SOURCE=none) -> 404, never fabricated.
    r = client.get("/api/v1/audio/word", params={"text": "architecture", "accent": "us"})
    assert r.status_code == 404


def test_listening_answers_any_order_and_idempotent(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "cet4"}).json()
    sid = state["session_id"]
    q = list(state["listening"]["queue"])
    assert len(q) >= 3
    w1, w2, w3 = q[0], q[1], q[2]

    # Submit out of order: w2 before w1 -> both accepted, queue shrinks accordingly.
    r2 = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": w2, "passed": True})
    assert r2.status_code == 200, r2.text
    st = r2.json()["state"]
    assert w2 not in st["listening"]["queue"] and st["listening"]["queue"][0] == w1
    r1 = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": w1, "passed": True})
    assert r1.status_code == 200, r1.text
    st = r1.json()["state"]
    assert st["listening"]["queue"][0] == w3
    assert w1 not in st["listening"]["queue"] and w2 not in st["listening"]["queue"]

    # Idempotency: same client_id replayed -> no double counting; state unchanged.
    attempts_before = sum(w["listening"]["attempts"] for w in st["words"])
    r_idem = client.post(
        f"/api/v1/journey/{sid}/listening/answer",
        json={"word_id": w3, "passed": True, "client_id": "abc-123"},
    )
    assert r_idem.status_code == 200 and r_idem.json().get("idempotent") is not True
    st2 = r_idem.json()["state"]
    attempts_after = sum(w["listening"]["attempts"] for w in st2["words"])
    assert attempts_after == attempts_before + 1
    r_again = client.post(
        f"/api/v1/journey/{sid}/listening/answer",
        json={"word_id": w3, "passed": True, "client_id": "abc-123"},
    )
    assert r_again.status_code == 200 and r_again.json().get("idempotent") is True
    st3 = r_again.json()["state"]
    assert sum(w["listening"]["attempts"] for w in st3["words"]) == attempts_after
    # already-answered word (no client_id): idempotent no-op, not 409
    r_already = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": w3, "passed": True})
    assert r_already.status_code == 200 and r_already.json().get("already_answered") is True
