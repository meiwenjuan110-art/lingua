from __future__ import annotations

import json

from app.config import Settings
from app.db import get_session_factory
from app.models import BatchJob, JourneySession, Sentence, Video, WordbookEntry
from app.services import confusables, usage
from app.services import segments as segments_service
from app.services.journey import LEVELS
from app.services.lexicon import reset_lexicon
from app.services.vocab import select_words_for_levels


class _W:
    _id = 0

    def __init__(self, term, tags, score=1.0):
        _W._id += 1
        self.id = _W._id
        self.term = term
        self.term_key = term
        self.item_type = "word"
        self.cet_tags = tags
        self.score = score
        self.frequency = 1


# --------------------------------------------------------------------------- multi-level selection
def test_select_words_for_levels_merges_and_orders_categories():
    words = [
        _W("cet4_only", ["cet4"], 3),
        _W("tem4_only", ["tem4"], 4),
        _W("cet4_and_tem4", ["cet4", "tem4"], 9),
        _W("cet6_only", ["cet6"], 9),
    ]
    selected, matched = select_words_for_levels(words, ["cet4", "tem4"], limit=10)
    assert matched == 3
    matched_terms = {w.term for w, is_ext in selected if not is_ext}
    assert matched_terms == {"cet4_only", "tem4_only", "cet4_and_tem4"}
    # Same best tier -> ordered by score (9, 4, 3).
    assert [w.term for w, is_ext in selected if not is_ext] == ["cet4_and_tem4", "tem4_only", "cet4_only"]
    # Fewer than 6 matched words -> unmatched words are appended as top-up extensions.
    extras = [w.term for w, is_ext in selected if is_ext]
    assert extras == ["cet6_only"]

    single, matched_single = select_words_for_levels(words, ["cet4"], limit=10)
    assert matched_single == 2
    assert [w.term for w, is_ext in single if not is_ext] == ["cet4_and_tem4", "cet4_only"]


def test_start_journey_with_multiple_levels(client, ready_video):
    video_id = ready_video["video"]["id"]
    r = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4", "tem4"]})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["levels"] == ["cet4", "tem4"]  # normalized to LEVELS order
    assert state["level"] == "cet4"
    assert state["level_info"]["label"] == "四级+专四"
    assert state["level_info"]["id"] == "cet4+tem4"
    assert state["total_words"] >= 1
    assert all(
        set(w["cet_tags"]) & {"cet4", "tem4"}
        for w in state["words"]
        if w["item_type"] == "word" and not w.get("is_extension")
    )
    sid = state["session_id"]

    # Same set in a different order resumes the same active session.
    again = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["tem4", "cet4"]})
    assert again.status_code == 200 and again.json()["session_id"] == sid

    # Empty or unknown levels are rejected.
    assert client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": []}).status_code == 422
    assert client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet9"]}).status_code == 422

    # Restart abandons the matching active session and creates a new one.
    restarted = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4", "tem4"], "restart": True})
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["session_id"] != sid
    db = get_session_factory()()
    try:
        assert db.get(JourneySession, sid).status == "abandoned"
    finally:
        db.close()
    assert [lv["id"] for lv in LEVELS] == ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"]


# --------------------------------------------------------------------------- skip stages
def test_skip_every_stage_and_finish_with_medal(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4"]}).json()
    sid = state["session_id"]
    total = state["total_words"]

    # Skip the listening quiz (listening + word judging is one merged stage).
    r = client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "listening"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["stage"] == "video"
    assert state["listening"]["skipped"] == total and state["listening"]["passed"] == 0
    assert state["listening"]["queue"] == []
    assert state["video_substep"] == "sentence"
    # Wrong stage is rejected
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "listening"}).status_code == 409
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "nope"}).status_code == 422

    # Skip the whole video stage
    r = client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "video"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["stage"] == "summary"
    vp = state["video_progress"]
    assert vp["blind_1x"]["skipped"] and vp["blind_075x"]["skipped"] and vp["full_1x"]["skipped"]
    assert vp["sentence"]["done"] and vp["sentence"]["skipped"]
    assert vp["sentence"]["completed"] == list(range(state["sentence_count"]))
    assert "video" in vp["skipped_stages"]

    # Skip summary -> completed with a medal, no AI call needed
    r = client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "summary"})
    assert r.status_code == 200, r.text
    final = r.json()
    assert final["stage"] == "done" and final["status"] == "completed"
    assert final["summary"]["skipped"] is True and final["summary"]["score"] == 0
    assert final["summary"]["grading_source"] == "skipped" and final["summary"]["label"] == "已跳过复述"
    assert final["evaluation"]["skipped"] is True
    assert final["medal"]["earned"] is True and final["medal"]["tier"] == "bronze"
    assert final["completed_at"]
    # Completed session cannot be skipped again
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "summary"}).status_code == 409


# --------------------------------------------------------------------------- auto add to wordbook on fail
def test_unknown_word_is_auto_added_to_wordbook(client, ready_video):
    video_id = ready_video["video"]["id"]
    state = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4"]}).json()
    sid = state["session_id"]
    cur = state["listening"]["current_word_id"]
    r = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": False})
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["auto_added_to_wordbook"] is True
    assert payload["revealed_word"]["in_wordbook"] is True
    state = payload["state"]
    word_state = next(w for w in state["words"] if w["id"] == cur)
    assert word_state["in_wordbook"] is True

    book = client.get("/api/v1/wordbook").json()
    entry = next(e for e in book["items"] if e["term"] == payload["revealed_word"]["term"])
    assert entry["item_type"] == "word"

    # The fail was requeued at the end; passing the other words eventually brings it back.
    guard = 0
    while state["listening"]["current_word_id"] != cur and guard < 60:
        guard += 1
        other = state["listening"]["current_word_id"]
        rr = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": other, "passed": True})
        assert rr.status_code == 200, rr.text
        state = rr.json()["state"]
    assert state["listening"]["current_word_id"] == cur
    r2 = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": cur, "passed": False})
    payload2 = r2.json()
    assert payload2["auto_added_to_wordbook"] is False  # already in wordbook
    assert payload2["revealed_word"]["in_wordbook"] is True
    db = get_session_factory()()
    try:
        assert db.query(WordbookEntry).filter(WordbookEntry.term == entry["term"], WordbookEntry.item_type == "word").count() == 1
    finally:
        db.close()

    # A fresh session reuses the wordbook entry: a miss on an already-saved word is not duplicated.
    other_state = client.post(
        f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4"], "restart": True}
    ).json()
    sid2 = other_state["session_id"]
    cur2 = other_state["listening"]["current_word_id"]
    rr = client.post(f"/api/v1/journey/{sid2}/listening/answer", json={"word_id": cur2, "passed": False})
    assert rr.status_code == 200, rr.text
    payload3 = rr.json()
    assert payload3["requeued"] is True and payload3["revealed_word"] is not None
    db = get_session_factory()()
    try:
        assert db.query(WordbookEntry).filter(WordbookEntry.lemma_key == entry["lemma_key"]).count() == 1
    finally:
        db.close()


# --------------------------------------------------------------------------- confusables
def test_confusables_sounds_and_forms():
    reset_lexicon()
    whole = confusables.for_word("whole")
    assert whole and whole["sounds"]
    hole = next(h for h in whole["sounds"] if h["term"] == "hole")
    assert hole["kind"] == "exact" and hole["meaning_zh"] and "整个" in hole["note"] and "洞" in hole["note"]
    site_sounds = confusables.for_word("site")["sounds"]
    assert {"sight", "cite"}.issubset({h["term"] for h in site_sounds if h["kind"] == "exact"})
    weak_sounds = confusables.for_word("weak")["sounds"]
    week = next(h for h in weak_sounds if h["term"] == "week")
    assert week["kind"] == "exact" and week["common"] is True

    # 近似音：近音词（只差一个音素），如 want / won't、quiet / quite。
    want = confusables.for_word("want")
    want_sound = next(h for h in want["sounds"] if h["term"] == "won't")
    assert want_sound["kind"] == "near" and "will not" in want_sound["note"]
    assert "want" in {h["term"] for h in confusables.for_word("won't")["sounds"]}
    quiet_sounds = confusables.for_word("quiet")["sounds"]
    assert "quite" in {h["term"] for h in quiet_sounds if h["kind"] == "near"}
    assert next(h for h in quiet_sounds if h["term"] == "quite")["common"] is True

    # 近似形：拼写相近，如 deliberate / delicate。
    deliberate = confusables.for_word("deliberate")
    assert deliberate["forms"][0]["term"] == "delicate"
    assert deliberate["forms"][0]["kind"] == "near_form"
    assert deliberate["forms"][0]["common"] is True
    assert "deliberate" in {h["term"] for h in confusables.for_word("delicate")["forms"]}
    assert all(h["term"] != "delicate" for h in confusables.for_word("deliberate").get("sounds", []))

    lead = confusables.for_word("lead")
    assert lead and lead["heteronyms"][0]["ipa"] == ["/liːd/", "/led/"]
    assert lead["heteronyms"][0]["source"] == "curated"
    assert len(lead["heteronyms"][0]["variants"]) == 2
    assert confusables.for_word("present")["heteronyms"][0]["source"] == "curated"
    assert len(confusables.for_word("record")["heteronyms"][0]["variants"]) == 2

    arch = confusables.for_word("architecture")
    assert arch and len(arch["senses"]) >= 2
    assert confusables.for_word("wipe out", "phrase") is None
    assert confusables.for_word("") is None
    assert confusables.for_word("123") is None


def test_video_detail_words_expose_confusables_and_usage(client, ready_video):
    detail = client.get(f"/api/v1/videos/{ready_video['video']['id']}").json()
    assert detail["segments"] == []  # short video is not segmented
    for w in detail["words"] + detail["phrases"]:
        assert "confusables" in w and "usage_pattern" in w
    assert all(w["confusables"] is None for w in detail["phrases"])
    # Phrases extracted from the sample should receive a usage pattern when covered by the curated table.
    phrase_terms = {p["term"] for p in detail["phrases"]}
    if "be based on" in phrase_terms or "based on" in phrase_terms:
        p = next(p for p in detail["phrases"] if p["term"] in {"be based on", "based on"})
        assert p["usage_pattern"]


# --------------------------------------------------------------------------- usage patterns
def _settings(tmp_path, **overrides) -> Settings:
    values = dict(
        data_dir=str(tmp_path),
        ai_base_url="",
        ai_api_key="",
        ai_model="",
        translate_timeout_seconds=1.0,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


def test_curated_phrase_usage_enrichment(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    items = [
        {"term": "be used to", "item_type": "phrase"},
        {"term": "Look  Forward To", "item_type": "phrase"},
        {"term": "architecture", "item_type": "word"},
        {"term": "doodle around", "item_type": "phrase"},
    ]
    filled = usage.enrich_usage(items, settings)
    assert filled == 2
    assert "doing" in items[0]["usage_pattern"]
    assert "doing" in items[1]["usage_pattern"]
    assert items[2].get("usage_pattern") is None
    assert items[3].get("usage_pattern") is None
    assert usage.curated_usage("take over") and "take over from sb" in usage.curated_usage("take over")


def test_ai_usage_generation_is_cached_and_reused(tmp_path, monkeypatch):
    settings = _settings(
        tmp_path,
        ai_base_url="https://llm.example.test/v1",
        ai_api_key="k",
        ai_model="test-model",
    )
    calls: list[list[str]] = []

    def fake_ai(terms, s):
        calls.append(list(terms))
        return {usage.normalize_key(t): f"{t} + doing 做……（测试生成）" for t in terms}

    monkeypatch.setattr(usage, "ai_generate_usage", fake_ai)
    items = [{"term": "doodle around", "item_type": "phrase"}, {"term": "be used to", "item_type": "phrase"}]
    filled = usage.enrich_usage(items, settings)
    assert filled == 2
    assert calls == [["doodle around"]]  # curated phrase never sent to the model
    assert items[0]["usage_pattern"].startswith("doodle around + doing")
    cache_file = tmp_path / "cache" / "usage_patterns.json"
    assert cache_file.exists()

    # With AI disabled the cached value is still used and no request is made.
    offline = _settings(tmp_path)
    monkeypatch.setattr(usage, "ai_generate_usage", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not call AI")))
    items2 = [{"term": "Doodle Around", "item_type": "phrase"}]
    assert usage.enrich_usage(items2, offline) == 1
    assert items2[0]["usage_pattern"].startswith("doodle around + doing")
    assert usage.lookup_cached_usage("doodle around", offline).startswith("doodle around + doing")


def test_clean_usage_strips_prefix_and_limits_length():
    assert usage._clean_usage("用法：be used to + doing 习惯于……") == "be used to + doing 习惯于……"
    long = usage._clean_usage("x" * 300)
    assert len(long) == usage.MAX_USAGE_CHARS
    assert usage._clean_usage("  ") is None and usage._clean_usage(123) is None


# --------------------------------------------------------------------------- long-video segments
def test_compute_segments_rules():
    sentences = [{"idx": i, "start_ms": i * 5000, "end_ms": i * 5000 + 4500, "text_en": "x"} for i in range(134)]
    assert segments_service.compute_segments(300000, sentences) == []  # exactly 5 min -> no segments
    segs = segments_service.compute_segments(668362, sentences)  # ~11.1 min -> 3 segments
    assert len(segs) == 3
    assert [s["index"] for s in segs] == [0, 1, 2]
    assert segs[0]["start_ms"] == 0 and segs[-1]["end_ms"] == 668362
    assert all(segments_service.MIN_SEGMENT_MS <= s["duration_ms"] <= segments_service.MAX_SEGMENT_MS for s in segs)
    for a, b in zip(segs, segs[1:]):
        assert a["end_ms"] == b["start_ms"]  # contiguous
    assert sum(s["sentence_count"] for s in segs) == 134
    assert segs[0]["first_sentence_idx"] == 0 and segs[-1]["last_sentence_idx"] == 133
    # Boundaries are snapped to sentence starts (multiples of 5s here).
    assert all(s["start_ms"] % 5000 == 0 for s in segs)
    # Just over 5 minutes still splits into two valid parts.
    two = segments_service.compute_segments(300001, sentences)
    assert len(two) == 2 and all(120000 <= s["duration_ms"] <= 300000 for s in two)


def test_long_video_segments_api_and_segment_scoped_journey(client, ready_video, monkeypatch):
    video_id = ready_video["video"]["id"]
    db = get_session_factory()()
    try:
        video = db.get(Video, video_id)
        video.duration_ms = 630000  # 10.5 min
        rows = db.query(Sentence).filter(Sentence.video_id == video_id).order_by(Sentence.idx).all()
        assert len(rows) == 3
        for row, (start, end) in zip(rows, [(0, 30000), (300000, 330000), (600000, 630000)]):
            row.start_ms, row.end_ms = start, end
        video.sentences_count = len(rows)
        db.commit()
    finally:
        db.close()

    detail = client.get(f"/api/v1/videos/{video_id}").json()
    segs = detail["segments"]
    assert len(segs) == 3
    assert all(120000 <= s["duration_ms"] <= 300000 for s in segs)
    assert [s["label"] for s in segs] == ["第 1 段", "第 2 段", "第 3 段"]
    assert segs[0]["start_ms"] == 0 and segs[-1]["end_ms"] == 630000
    assert segs[0]["sentence_count"] == 1 and segs[1]["sentence_count"] == 1

    # Cutting the clip uses ffmpeg; stub it so the test stays fast and deterministic.
    def fake_cut(src, dest, start_ms, end_ms):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"0" * 20000)
        return True

    monkeypatch.setattr(segments_service, "cut_segment_clip", fake_cut)
    r = client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4"], "segment": 1})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["segment"]["index"] == 1 and state["segment"]["label"] == "第 2 段"
    assert state["sentence_count"] == 1
    assert len(state["sentences"]) == 1 and state["sentences"][0]["source_idx"] == 1
    assert state["playback"]["is_segment"] is True
    assert "segments/seg_1.mp4" in state["playback"]["video_url"]
    assert state["playback"]["duration_ms"] == state["segment"]["duration_ms"]
    assert state["total_words"] >= 1
    # Words are scoped to the segment: no word that only appears in another sentence is selected.
    seg_text = state["sentences"][0]["text_en"].lower()
    for w in state["words"]:
        assert w["term"].lower().split()[0] in seg_text or any(
            form in seg_text for form in (w["term"].lower(), w["term"].lower().rstrip("s"))
        )

    # Re-requesting a segment on a short video is rejected, and unknown segments return 404.
    assert client.post(f"/api/v1/videos/{video_id}/journey", json={"levels": ["cet4"], "segment": 9}).status_code == 404

    # Wordbook copy keeps usage_pattern: add a phrase from the video detail and check payload key.
    phrase = detail["phrases"][0]
    resp = client.post(f"/api/v1/videos/{video_id}/wordbook", json={"word_ids": [phrase["id"]]})
    assert resp.status_code == 200, resp.text
    entry = next(e for e in resp.json()["entries"] if e["term"] == phrase["term"])
    assert "usage_pattern" in entry and "confusables" in entry
