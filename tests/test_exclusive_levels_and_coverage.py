from __future__ import annotations

from app.services.lexicon import EXAM_TAG_ORDER, get_lexicon, lowest_exam_tag
from app.services.vocab import is_unlimited_advanced, matches_level


def test_lowest_exam_tag_priority_and_k12():
    assert lowest_exam_tag(["gre", "cet6", "cet4", "tem8"]) == "cet4"
    assert lowest_exam_tag(["zk", "gk", "cet4"]) == "zk"
    assert lowest_exam_tag(["gk", "cet4", "ky"]) == "gk"
    assert lowest_exam_tag(["tem8", "toefl", "gre"]) == "tem8"
    assert lowest_exam_tag(["toefl", "gre"]) == "toefl"
    assert lowest_exam_tag(["bogus"]) is None
    assert is_unlimited_advanced(["tem8"]) and is_unlimited_advanced(["tem4"])
    assert is_unlimited_advanced(["toefl"]) and is_unlimited_advanced(["gre"])
    # 初中 / 高中 / 四级 / 六级 / 考研 / 雅思 words are not in the unlimited set.
    for tag in ("zk", "gk", "cet4", "cet6", "ky", "ielts"):
        assert not is_unlimited_advanced([tag]), tag


def test_dictionary_word_levels_are_exclusive_with_junior_senior():
    import sqlite3
    from app.config import get_settings

    settings = get_settings()
    conn = sqlite3.connect(str(settings.dict_sqlite_path))
    rows = conn.execute("SELECT word, tag FROM entries").fetchall()
    conn.close()
    tag_counts: dict[str, int] = {}
    for word, tag in rows:
        parts = [t for t in str(tag or "").replace(",", " ").split() if t]
        # Online lookups may add words with several source tags; the effective level is always the
        # single lowest exam tag (差集 no overlap).
        assert all(t in EXAM_TAG_ORDER for t in parts), (word, parts)
        if parts:
            low = lowest_exam_tag(parts)
            assert low in EXAM_TAG_ORDER
            tag_counts[low] = tag_counts.get(low, 0) + 1
    assert tag_counts.get("zk", 0) > 1000, "初中 words should be tagged from the junior-high list"
    assert tag_counts.get("gk", 0) > 1000, "高中 words should be tagged from the senior-high list"
    for key in tag_counts:
        assert key in EXAM_TAG_ORDER

    lex = get_lexicon()
    # Single lowest tag examples.
    assert lex.exam_tags(lex.lookup("deliberate")) == ["cet4"]
    assert lex.exam_tags(lex.lookup("student")) == ["zk"]
    assert lex.exam_tags(lex.lookup("architecture")) == ["gk"]
    assert lex.exam_tags(lex.lookup("ubiquitous")) == ["tem8"]
    # Exclusive matching: a 高中 word never matches 四级 / 六级 etc.
    assert matches_level(["gk"], "gk") and not matches_level(["gk"], "cet4")
    assert matches_level(["toefl"], "advanced") and not matches_level(["toefl"], "tem8")


def test_video_level_counts_are_disjoint_and_sum_to_union(client, ready_video):
    detail = client.get(f"/api/v1/videos/{ready_video['video']['id']}").json()
    video_words = [w for w in detail["words"] if w["item_type"] == "word"]
    levels = ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"]
    counts = {lv: sum(1 for w in video_words if matches_level(w["cet_tags"], lv)) for lv in levels}
    assert sum(counts.values()) == len(video_words), counts
    # each word belongs to exactly one level
    for w in video_words:
        assert sum(1 for lv in levels if matches_level(w["cet_tags"], lv)) == 1, (w["term"], w["cet_tags"])
    assert [lv["id"] for lv in detail["levels"]] == levels


def test_journey_can_start_with_junior_or_senior_level(client, ready_video):
    vid = ready_video["video"]["id"]
    r = client.post(f"/api/v1/videos/{vid}/journey", json={"level": "zk", "limit": 5})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["level"] == "zk" and state["level_info"]["label"] == "初中"
    assert state["total_words"] >= 1
    assert all(w["cet_tags"] == ["zk"] for w in state["words"] if w["item_type"] == "word" and not w["is_extension"])
    r2 = client.post(f"/api/v1/videos/{vid}/journey", json={"level": "gk", "limit": 5})
    assert r2.status_code == 200, r2.text
    assert r2.json()["level_info"]["label"] == "高中"
    meta = client.get("/api/v1/meta").json()
    assert [lv["label"] for lv in meta["levels"]] == ["初中", "高中", "四级", "六级", "专四", "专八", "进阶"]


def test_audio_coverage_endpoint_reports_missing_accents(client):
    resp = client.get("/api/v1/audio/coverage")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    s = data["summary"]
    # Core wordbooks have 19,235 entries; online lookups may add a few extra words over time.
    assert s["total_words"] >= 19235
    assert s["complete"] + s["missing_uk"] + s["missing_us"] + s["missing_both"] == s["total_words"]
    # Tests run in an isolated DATA_DIR with no audio files cached -> everything missing both.
    assert s["missing_both"] == s["total_words"] and s["complete"] == 0
    assert set(data["by_level"]) >= {"zk", "gk", "cet4", "cet6", "tem4", "tem8"}
    assert sum(v["total"] for v in data["by_level"].values()) == s["total_words"]

    listed_us = client.get("/api/v1/audio/coverage", params={"list": "missing_us"}).json()
    assert listed_us["count"] == 0 and listed_us["words"] == []
    listed = client.get("/api/v1/audio/coverage", params={"list": "missing_uk"}).json()
    assert listed["count"] == 0
    # Invalid list key just returns the summary without words.
    bad = client.get("/api/v1/audio/coverage", params={"list": "bogus"}).json()
    assert bad["list_key"] == "" and "words" not in bad


def test_audio_preload_status_endpoint_idle_and_stale(client):
    import json
    from app.config import get_settings

    r = client.get("/api/v1/audio/preload/status")
    assert r.status_code == 200, r.text
    idle = r.json()
    assert idle["status"] == "idle" and idle["levels"] == []

    settings = get_settings()
    path = settings.data_path / "reports" / "audio_preload_status.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"status": "running", "pid": 99999999, "total_words": 10, "done_words": 3, "levels": []}),
        encoding="utf-8",
    )
    try:
        stale = client.get("/api/v1/audio/preload/status").json()
        # A "running" status whose process is gone is reported as stopped (so the UI can offer resume).
        assert stale["status"] == "stopped" and stale.get("stale_process") is True
    finally:
        path.unlink(missing_ok=True)
