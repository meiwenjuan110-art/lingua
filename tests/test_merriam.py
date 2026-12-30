from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.config import Settings
from app.services import audio, merriam


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(
        data_dir=str(tmp_path),
        mw_learners_key="L-key",
        mw_collegiate_key="C-key",
        word_audio_source="auto",
        enable_online_audio=True,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


def test_clean_markup_strips_mw_tokens():
    raw = "{it}formal{/it} {bc} having {a_link|something} to do with {sx|take||} {ldquo}quoted{rdquo} words"
    assert merriam.clean_markup(raw) == "formal having something to do with take \u201cquoted\u201d words"
    assert merriam.clean_markup("{bc} seeming to be seen everywhere") == "seeming to be seen everywhere"


@pytest.mark.parametrize(
    "name, subdir",
    [
        ("ubiqui03", "u"),
        ("archit06", "a"),
        ("bix123", "bix"),
        ("gg001", "gg"),
        ("wav01", "wav"),
        ("3abc", "number"),
        ("_x1", "number"),
        ("", ""),
    ],
)
def test_audio_subdir_rules(name, subdir):
    assert merriam.audio_subdir(name) == subdir
    url = merriam.audio_url(name or None)
    if subdir:
        assert url == f"https://media.merriam-webster.com/audio/prons/en/us/mp3/{subdir}/{name}.mp3"
    else:
        assert url is None


def _item(identifier: str, stems: list[str] | None = None, ipa: str | None = "ˈwɜrd", audio: str | None = "word01"):
    return {
        "meta": {"id": identifier, "stems": stems or [identifier]},
        "hwi": {"hw": identifier, "prs": [{"ipa": ipa, "sound": {"audio": audio}}] if audio or ipa else []},
        "fl": "noun",
        "shortdef": [f"definition of {identifier}"],
    }


def test_compose_en_def_caps_length_and_senses():
    long_second = "x" * 200
    assert merriam.compose_en_def(["first sense", long_second, "third sense"]) == "first sense"
    joined = merriam.compose_en_def(["a" * 60, "b" * 60, "c" * 60, "d" * 60])
    assert joined == "a" * 60 + "; " + "b" * 60  # third would exceed 170 chars
    assert merriam.compose_en_def(["single " + "y" * 300]) == "single " + "y" * 300  # never drops the only sense
    assert merriam.compose_en_def([]) == ""


def test_select_candidate_rejects_different_multiword_headword():
    # Merriam-Webster answers "wipe out" with the unrelated noun "wipeout".
    assert merriam._select_candidate([_item("wipeout", stems=["wipeout", "wipeouts"])], "wipe out") is None
    # The Collegiate reference returns an exact "wipe out" entry, which is accepted.
    picked = merriam._select_candidate([_item("wipe out", stems=["wipe out"])], "wipe out")
    assert picked is not None and picked["meta"]["id"] == "wipe out"


def test_select_candidate_allows_single_word_inflection_redirect():
    items = [_item("electrify", stems=["electrify", "electrification"])]
    assert merriam._select_candidate(items, "electrification") is items[0]
    assert merriam._select_candidate(items, "unrelated") is None


def test_parse_item_builds_definition_ipa_and_audio_url():
    raw = {
        "meta": {"id": "ubiquitous", "stems": ["ubiquitous"]},
        "hwi": {
            "hw": "ubiq*ui*tous",
            "prs": [
                {"ipa": "juˈbɪkwətəs", "sound": {"audio": "ubiqui03"}},
                {"l": "British", "ipa": "juˈbɪkwɪtəs"},
            ],
        },
        "fl": "adjective",
        "shortdef": ["seeming to be seen everywhere", "{bc} existing everywhere", "seeming to be seen everywhere"],
    }
    entry = merriam._parse_item(raw, "Ubiquitous ", "learners")
    assert entry["headword"] == "ubiquitous"
    assert entry["ipa"] == "juˈbɪkwətəs"
    assert entry["audio"] == "ubiqui03"
    assert entry["audio_url"] == "https://media.merriam-webster.com/audio/prons/en/us/mp3/u/ubiqui03.mp3"
    assert entry["en_def"] == "seeming to be seen everywhere; existing everywhere"
    assert entry["pos_en"] == "adjective"


def test_lookup_falls_back_to_collegiate_and_caches(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    calls: list[tuple[str, str]] = []

    def fake_fetch(word, ref, key, timeout):
        calls.append((word, ref))
        if ref == "learners":
            return {"miss": True, "ts": int(time.time())}
        return {
            "ref": "collegiate", "term": word, "headword": "wipe out", "en_def": "to destroy completely",
            "shortdef": ["to destroy completely"], "ipa": None, "audio": None, "audio_url": None,
            "pos_en": "verb", "fetched_at": int(time.time()),
        }

    monkeypatch.setattr(merriam, "_fetch_reference", fake_fetch)
    entry = merriam.lookup("wipe out", settings)
    assert entry is not None and entry["ref"] == "collegiate"
    assert entry["en_def"] == "to destroy completely"
    assert calls == [("wipe out", "learners"), ("wipe out", "collegiate")]
    # Second lookup must be served from the on-disk cache (no extra HTTP calls).
    assert merriam.lookup("WIPE  OUT", settings)["en_def"] == "to destroy completely"
    assert len(calls) == 2
    assert list((tmp_path / "cache" / "mw" / "learners").glob("*.json"))


def test_lookup_caches_misses_and_handles_missing_keys(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    calls: list[str] = []

    def fake_fetch(word, ref, key, timeout):
        calls.append(ref)
        return {"miss": True, "ts": int(time.time()), "suggestions": ["suggestion"]}

    monkeypatch.setattr(merriam, "_fetch_reference", fake_fetch)
    assert merriam.lookup("chatbot", settings) is None
    assert merriam.lookup("chatbot", settings) is None
    assert calls == ["learners", "collegiate"]

    no_keys = make_settings(tmp_path, mw_learners_key="", mw_collegiate_key="")
    assert not no_keys.mw_enabled
    assert merriam.lookup("architecture", no_keys) is None
    assert merriam.attach_definitions([{"term": "architecture"}], no_keys) == 0


def test_attach_definitions_fills_en_def_and_missing_ipa(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    monkeypatch.setattr(
        merriam, "lookup",
        lambda term, s=None, refresh=False: {
            "en_def": f"english definition of {term}", "ipa": "ˈtɛst", "audio_url": None,
        },
    )
    items = [
        {"term": "architecture", "ipa": "/ˈɑːkɪtektʃə/", "item_type": "word"},
        {"term": "sustainable", "ipa": None, "item_type": "word"},
        {"term": "side effect", "ipa": None, "item_type": "phrase"},
    ]
    assert merriam.attach_definitions(items, settings, max_workers=2) == 3
    assert items[0]["en_def"] == "english definition of architecture"
    assert items[0]["ipa"] == "/ˈɑːkɪtektʃə/"  # existing IPA is kept
    assert items[1]["ipa"] == "/ˈtɛst/"       # missing IPA comes from Merriam-Webster
    assert items[2]["en_def"] == "english definition of side effect"


def _write_fake_audio(tag: str, calls: list[str], idx: int):
    def _fake(*args):
        calls.append(tag)
        dest: Path = args[idx]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"ID3" + tag.encode() * 300)
        return True

    return _fake


def test_us_audio_prefers_merriam_then_youdao_then_say(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(audio, "_download_merriam", _write_fake_audio("mw", calls, 1))
    monkeypatch.setattr(audio, "_download_youdao", _write_fake_audio("youdao", calls, 2))
    monkeypatch.setattr(audio, "_say_to_mp3", _write_fake_audio("say", calls, 2))

    rel = audio.word_audio_file("ubiquitous", "us", settings)
    assert rel == f"audio/words/{audio.audio_filename('ubiquitous', 'us')}"
    assert calls == ["mw"]
    # Cached file is reused on the next request.
    assert audio.word_audio_file("ubiquitous", "us", settings) == rel
    assert calls == ["mw"]


def test_us_audio_falls_back_to_youdao_when_merriam_fails(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(audio, "_download_merriam", _write_fake_audio("mw", calls, 1))
    monkeypatch.setattr(audio, "_download_youdao", _write_fake_audio("youdao", calls, 2))
    monkeypatch.setattr(audio, "_say_to_mp3", _write_fake_audio("say", calls, 2))
    monkeypatch.setattr(merriam, "lookup", lambda term, s=None, refresh=False: None)

    # Real _download_merriam returns False because lookup misses; then Youdao is used.
    settings2 = make_settings(tmp_path / "b")
    monkeypatch.setattr(audio, "_download_merriam", lambda text, dest, timeout, s: (calls.append("mw"), False)[1])
    rel = audio.word_audio_file("ubiquitous", "us", settings2)
    assert rel and calls == ["mw", "youdao"]


def test_uk_audio_skips_merriam(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(audio, "_download_merriam", _write_fake_audio("mw", calls, 1))
    monkeypatch.setattr(audio, "_download_youdao", _write_fake_audio("youdao", calls, 2))
    monkeypatch.setattr(audio, "_say_to_mp3", _write_fake_audio("say", calls, 2))
    # In the runtime image the edge-tts neural voice for UK is reachable (edge_tts_accents="uk");
    # this test is about the online fallbacks, so pin the local-only source list.
    monkeypatch.setattr(settings, "edge_tts_accents", "")
    rel = audio.word_audio_file("ubiquitous", "uk", settings)
    assert rel == f"audio/words/{audio.audio_filename('ubiquitous', 'uk')}"
    assert calls == ["youdao"]


def test_mw_source_only_skips_youdao_and_uses_say(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, word_audio_source="mw")
    calls: list[str] = []
    monkeypatch.setattr(audio, "_download_merriam", lambda text, dest, timeout, s: (calls.append("mw"), False)[1])
    monkeypatch.setattr(audio, "_download_youdao", _write_fake_audio("youdao", calls, 2))
    monkeypatch.setattr(audio, "_say_to_mp3", _write_fake_audio("say", calls, 2))
    rel = audio.word_audio_file("ubiquitous", "us", settings)
    assert rel and calls == ["mw", "say"]


def test_en_def_is_serialized_and_copied_to_wordbook(client, ready_video):
    from app.db import get_session_factory
    from app.models import VideoWord

    video_id = ready_video["video"]["id"]
    db = get_session_factory()()
    try:
        row = db.query(VideoWord).filter(VideoWord.video_id == video_id, VideoWord.item_type == "word").first()
        assert row is not None
        row.en_def = "the art or science of designing buildings"
        db.commit()
        wid = row.id
    finally:
        db.close()

    detail = client.get(f"/api/v1/videos/{video_id}").json()
    word = next(w for w in detail["words"] if w["id"] == wid)
    assert word["en_def"] == "the art or science of designing buildings"

    resp = client.post(f"/api/v1/videos/{video_id}/wordbook", json={"word_ids": [wid]})
    assert resp.status_code == 200, resp.text
    entry = next(e for e in resp.json()["entries"] if e["term"] == word["term"])
    assert entry["en_def"] == "the art or science of designing buildings"
    book = client.get("/api/v1/wordbook").json()
    saved = next(e for e in book["items"] if e["id"] == entry["id"])
    assert saved["en_def"] == "the art or science of designing buildings"


def test_meta_reports_merriam_when_keys_present(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    from app.routers import system

    monkeypatch.setattr(system, "get_settings", lambda: settings)
    payload = system.meta()
    assert payload["engines"]["word_audio"]["merriam"] is True
    assert "韦氏" in payload["engines"]["word_audio"]["label"]
    guide = payload["audio_library_guide"]
    active = [g for g in guide if g["recommended"]]
    assert len(active) == 1 and active[0]["name"].startswith("Merriam-Webster")
    assert "有道" in guide[1]["name"]
