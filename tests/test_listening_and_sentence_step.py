from __future__ import annotations

from app.services import subtitles


def _start_journey(client, video_id: str, **body) -> dict:
    payload = {"level": "cet4", "limit": 6}
    payload.update(body)
    resp = client.post(f"/api/v1/videos/{video_id}/journey", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_listening_miss_adds_wordbook_and_loops_twice(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = _start_journey(client, video_id, limit=1)
    sid = state["session_id"]
    assert state["total_words"] == 1
    cur = state["listening"]["current_word_id"]
    term = state["listening"]["current"]["term"]
    assert state["listening"]["repeat_cycles"] == 2

    # 没听对: default add to wordbook, requeued with two more cycles required.
    miss = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": False}).json()
    assert miss["correct"] is False and miss["passed"] is False
    assert miss["requeued"] is True and miss["repeat_remaining"] == 2
    assert miss["auto_added_to_wordbook"] is True
    assert miss["stage_changed"] is False
    assert miss["revealed_word"]["id"] == cur and miss["revealed_word"]["meaning_zh"]
    assert miss["state"]["listening"]["queue"] == [cur]
    assert miss["state"]["listening"]["current"]["listening"]["repeat_remaining"] == 2

    book = client.get("/api/v1/wordbook").json()
    assert any(item["term"].lower() == term.lower() or item["lemma_key"] == term.lower() for item in book["items"])

    # First correct repeat: still needs one more correct hearing.
    first_ok = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": True}).json()
    assert first_ok["correct"] is True and first_ok["passed"] is False
    assert first_ok["requeued"] is True and first_ok["repeat_remaining"] == 1
    assert first_ok["state"]["listening"]["queue"] == [cur]

    # Second correct repeat: graduates and moves straight on to the sentence-by-sentence stage
    # (the old separate 'recognition' stage was merged into the listening stage).
    second_ok = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": True}).json()
    assert second_ok["correct"] is True and second_ok["passed"] is True
    assert second_ok["requeued"] is False and second_ok["repeat_remaining"] == 0
    assert second_ok["stage_changed"] is True
    assert second_ok["state"]["stage"] == "video"
    assert second_ok["state"]["listening"]["passed"] == 1
    assert second_ok["state"]["listening"]["first_try"] == 0


def test_listening_correct_first_try_passes_immediately(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = _start_journey(client, video_id, limit=1)
    sid = state["session_id"]
    cur = state["listening"]["current_word_id"]
    resp = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": True}).json()
    assert resp["passed"] is True and resp["requeued"] is False
    assert resp["auto_added_to_wordbook"] is False
    # Listening + word judging are one merged stage; finishing it goes straight to video.
    assert resp["state"]["stage"] == "video"


def test_journey_sentence_payload_has_translation_terms_and_annotations(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = _start_journey(client, video_id, limit=1)
    sid = state["session_id"]
    st = client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "listening"}).json()
    assert st["stage"] == "video"
    sents = st["sentences"]
    assert len(sents) == 3
    # Every sentence carries its Chinese translation so 逐句精听 can show 原文 + 翻译.
    assert all((s.get("text_zh") or "").strip() for s in sents)
    assert sents[0]["text_zh"].startswith("现代城市")
    # Keyword / phrase annotation + per-sentence term chips are included for highlighting.
    all_terms = [t for s in sents for t in s.get("terms") or []]
    assert any(t["term"] == "architecture" for t in all_terms)
    assert any(t.get("ipa") for t in all_terms)
    has_annotation = any(
        (s.get("annotations") or {}).get("hard_words") or (s.get("annotations") or {}).get("phrases")
        for s in sents
    )
    assert has_annotation


def test_upload_subtitle_offset_and_sync_metadata(client, sample_media):
    resp = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "bilingual", "title": "字幕偏移测试", "subtitle_offset_ms": "300"},
        files={
            "file": ("sample.mp4", sample_media["video"].read_bytes(), "video/mp4"),
            "subtitles_bilingual": ("bilingual.srt", sample_media["srt"], "text/plain"),
        },
    )
    assert resp.status_code == 202, resp.text
    video_id = resp.json()["video_id"]
    detail = client.get(f"/api/v1/videos/{video_id}").json()
    assert detail["video"]["status"] == "ready", detail["video"]
    assert detail["video"]["subtitle_offset_ms"] == 300
    sync = detail["video"]["subtitle_sync"] or {}
    assert sync.get("sentences") == 3
    assert sync.get("zh_matched_sentences") == 3
    first = detail["sentences"][0]
    assert first["start_ms"] >= 350  # original cue start 100 ms + manual offset 300 ms
    assert all(s["end_ms"] <= detail["video"]["duration_ms"] + 5 for s in detail["sentences"])


def test_meta_exposes_upload_limit(client):
    meta = client.get("/api/v1/meta").json()
    up = meta["upload"]
    assert up["max_video_mb"] >= 2048
    assert ".srt" in up["subtitle_exts"] and ".vtt" in up["subtitle_exts"]


# ---------- subtitle timing alignment unit tests ----------

def test_timing_transform_constant_shift_and_fps_drift():
    en = [
        subtitles.Cue(1000, 2500, "One."),
        subtitles.Cue(3000, 4500, "Two."),
        subtitles.Cue(5000, 6500, "Three."),
    ]
    zh_shifted = [
        subtitles.Cue(7000, 8500, "一。"),
        subtitles.Cue(9000, 10500, "二。"),
        subtitles.Cue(11000, 12500, "三。"),
    ]
    scale, shift = subtitles.estimate_timing_transform(en, zh_shifted)
    assert abs(scale - 1.0) < 0.01
    assert abs(shift + 6000) <= 120

    # fps drift: Chinese track is stretched ~4% relative to English.
    en_long = [
        subtitles.Cue(1000, 3000, "First sentence."),
        subtitles.Cue(61000, 63000, "Second sentence."),
        subtitles.Cue(121000, 123000, "Third sentence."),
        subtitles.Cue(181000, 183000, "Fourth sentence."),
    ]
    zh_drift = [
        subtitles.Cue(round(c.start_ms / 1.04), round(c.end_ms / 1.04), f"第{i + 1}句。")
        for i, c in enumerate(en_long)
    ]
    scale2, shift2 = subtitles.estimate_timing_transform(en_long, zh_drift)
    assert abs(scale2 - 1.04) < 0.015
    assert abs(shift2) <= 600


def test_reconstruct_sentences_aligns_shifted_chinese_track():
    en = [
        subtitles.Cue(1000, 2500, "Engineers analyze complex data."),
        subtitles.Cue(3000, 4500, "They design sustainable systems."),
        subtitles.Cue(5000, 6500, "The transition requires investment."),
    ]
    zh = [
        subtitles.Cue(6020, 7520, "工程师分析复杂数据。"),
        subtitles.Cue(8020, 9520, "他们设计可持续的系统。"),
        subtitles.Cue(10020, 11520, "这一转型需要投资。"),
    ]
    stats: dict = {}
    sents = subtitles.reconstruct_sentences(en, zh, stats=stats)
    assert len(sents) == 3
    assert sents[0]["text_zh"] == "工程师分析复杂数据。"
    assert sents[1]["text_zh"] == "他们设计可持续的系统。"
    assert sents[2]["text_zh"] == "这一转型需要投资。"
    assert stats.get("zh_matched_sentences") == 3
    assert abs(stats.get("zh_shift_ms", 0) + 5000) <= 120


def test_clamp_cues_drops_and_clips_out_of_range_cues():
    cues = [
        subtitles.Cue(-500, -100, "before video"),
        subtitles.Cue(-200, 900, "starts before zero"),
        subtitles.Cue(1000, 5200, "runs past the end"),
        subtitles.Cue(9800, 10500, "starts after video ends"),
    ]
    out = subtitles.clamp_cues(cues, duration_ms=5000)
    assert [c.text for c in out] == ["starts before zero", "runs past the end"]
    assert out[0].start_ms == 0 and out[0].end_ms == 900
    assert out[1].end_ms == 5000


def test_upload_accepts_ass_bilingual_subtitles(client, sample_media):
    ass = """[Script Info]
Title: sample

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.10,0:00:01.25,Default,,0,0,0,,The architecture of modern cities depends on reliable energy.\\N现代城市的建筑依赖可靠的能源。
Dialogue: 0,0:00:01.40,0:00:02.60,Default,,0,0,0,,Engineers analyze complex data to design sustainable systems.\\N工程师分析复杂数据来设计可持续的系统。
Dialogue: 0,0:00:02.75,0:00:03.90,Default,,0,0,0,,This transition requires deliberate investment and global cooperation.\\N这一转型需要深思熟虑的投资与全球合作。
"""
    resp = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "bilingual", "title": "ASS 字幕测试"},
        files={
            "file": ("sample.mp4", sample_media["video"].read_bytes(), "video/mp4"),
            "subtitles_bilingual": ("bilingual.ass", ass.encode("utf-8"), "text/plain"),
        },
    )
    assert resp.status_code == 202, resp.text
    detail = client.get(f"/api/v1/videos/{resp.json()['video_id']}").json()
    assert detail["video"]["status"] == "ready", detail["video"]["error"]
    assert len(detail["sentences"]) == 3
    assert detail["sentences"][0]["text_zh"].startswith("现代城市")


def test_meta_exposes_subtitle_formats(client):
    up = client.get("/api/v1/meta").json()["upload"]
    assert {".srt", ".vtt", ".ass", ".ssa"} <= set(up["subtitle_exts"])
    assert up["max_subtitle_mb"] >= 10


def test_youdao_insert_entry_keeps_single_lowest_tag(tmp_path):
    import sqlite3

    from app.services import youdao

    db = tmp_path / "dict.sqlite"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE entries (word TEXT PRIMARY KEY, phonetic TEXT, translation TEXT, pos TEXT, "
        "collins INTEGER, oxford INTEGER, tag TEXT, bnc INTEGER, frq INTEGER, exchange TEXT)"
    )
    conn.commit()
    conn.close()

    assert youdao.insert_entry(db, {
        "word": "Agents", "phonetic": "ˈeɪdʒənts", "translation": "代理人", "tags": ["gre", "cet6", "cet4", "gk"],
    })
    assert youdao.insert_entry(db, {
        "word": "freshword", "phonetic": "", "translation": "新词", "tags": ["toefl", "ielts", "zk"],
    })
    conn = sqlite3.connect(db)
    rows = dict(conn.execute("SELECT word, tag FROM entries").fetchall())
    conn.close()
    assert rows["agents"] == "gk"
    assert rows["freshword"] == "zk"
