from __future__ import annotations

from app.config import Settings
from app.services import audio, audio_prewarm, vocab
from app.services.lexicon import get_lexicon
from app.services.vocab import extract_key_words, select_words_for_levels


GRE_ONLY_WORDS = [
    "ubiquitous", "ephemeral", "obfuscate", "laconic", "garrulous", "perspicacious",
    "recalcitrant", "intransigent", "pusillanimous", "obsequious", "truculent", "munificent",
    "equanimity", "fastidious", "iconoclast", "inchoate", "obdurate", "parsimonious",
    "sanctimonious", "vituperate",
]
LIMITED_WORDS = ["seal", "sensible", "property", "carpenter", "federal", "bargain", "wrap", "battery"]


def _sentences(words: list[str]) -> list[dict]:
    return [
        {"idx": i, "start_ms": i * 1000, "end_ms": i * 1000 + 800, "text_en": f"The {w} appears here.", "text_zh": f"这里出现 {w}。"}
        for i, w in enumerate(words)
    ]


def test_tem4_tem8_toefl_gre_only_words_are_extracted_without_limit():
    lexicon = get_lexicon()
    words = extract_key_words(_sentences(GRE_ONLY_WORDS), lexicon, max_words=4, allow_online=False)
    terms = {w["term"] for w in words}
    # Every 专四 / 专八 / 托福 / GRE-only word is kept even though max_words is only 4.
    missing = [w for w in GRE_ONLY_WORDS if w not in terms]
    assert missing == [], missing
    assert len(words) >= len(GRE_ONLY_WORDS)
    for w in words:
        if w["term"] in GRE_ONLY_WORDS:
            assert vocab.is_unlimited_advanced(w["cet_tags"])

    # Words that are also CET-4 / CET-6 / 考研 (or not advanced-only) still respect max_words.
    limited = extract_key_words(_sentences(LIMITED_WORDS), lexicon, max_words=3, allow_online=False)
    limited_only = [w for w in limited if not vocab.is_unlimited_advanced(w["cet_tags"])]
    assert len(limited_only) == 3
    assert all(w["term"] not in GRE_ONLY_WORDS for w in limited)


def test_select_words_supports_unlimited_round_size():
    class _W:
        def __init__(self, i, tags):
            self.id = i
            self.term = f"w{i}"
            self.term_key = f"w{i}"
            self.item_type = "word"
            self.cet_tags = tags
            self.score = 10.0 - i
            self.frequency = 1
            self.level = "cet6"
            self.reason = ""

    pool = [_W(i, ["cet6"]) for i in range(25)]
    pool.append(_W(99, ["cet6"]))  # unused fixture check
    picked, _ = select_words_for_levels(pool[:-1], ["cet6"], limit=12)
    assert len(picked) == 12
    all_picked, _ = select_words_for_levels(pool[:-1], ["cet6"], limit=None)
    assert len(all_picked) == 25
    small, _ = select_words_for_levels(pool[:-1], ["cet6"], limit=3)
    assert len(small) == 3


def test_journey_round_limit_parameter_and_all_words(client, ready_video):
    from app.services.journey import normalize_round_limit
    from app.db import get_session_factory
    from app.models import JourneySession

    assert normalize_round_limit(None) == (12, 12)
    assert normalize_round_limit("all") == ("all", None)
    assert normalize_round_limit(30) == (30, 30)
    assert normalize_round_limit(0) == ("all", None)
    assert normalize_round_limit("bogus") == (12, 12)

    vid = ready_video["video"]["id"]
    payload = {"levels": ["cet4", "cet6"], "limit": 2}
    r = client.post(f"/api/v1/videos/{vid}/journey", json=payload)
    assert r.status_code == 200, r.text
    small = r.json()
    assert small["total_words"] <= 2 and len(small["words"]) == small["total_words"]
    assert small["round_limit"] == 2

    # Different round size does not silently reuse the 2-word session.
    all_resp = client.post(f"/api/v1/videos/{vid}/journey", json={"levels": ["cet4", "cet6"], "limit": "all"})
    assert all_resp.status_code == 200, all_resp.text
    full = all_resp.json()
    assert full["session_id"] != small["session_id"]
    assert full["round_limit"] == "all"
    assert full["total_words"] > small["total_words"]
    assert len(full["words"]) == full["total_words"]

    # Server exposes the round_limit on the state; session progress stores "all".
    assert full["listening"]["total"] == full["total_words"]
    db = get_session_factory()()
    try:
        sess = db.get(JourneySession, full["session_id"])
        assert sess is not None and sess.progress.get("round_limit") == "all"
    finally:
        db.close()


def _offline_settings(tmp_path, **overrides):
    values = dict(
        data_dir=str(tmp_path),
        word_audio_source="auto",
        enable_online_audio=False,
        enable_dictionaryapi_audio=False,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


def test_audio_availability_marks_missing_accent_and_is_cached(tmp_path, monkeypatch):
    settings = _offline_settings(tmp_path)
    calls: list[str] = []

    def fake_say(text, accent, dest):
        calls.append(accent)
        if accent != "us":
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"ID3" + b"\x00" * 2000)
        return True

    monkeypatch.setattr(audio, "_say_to_mp3", fake_say)
    info = audio.serialize_audio("isolated", settings=settings, ensure=True)
    assert info["audio_us_avail"] is True and info["audio_uk_avail"] is False
    assert info["audio_us_url"].startswith("/media/audio/words/")
    assert "/api/v1/audio/word" in info["audio_uk_url"]  # URL kept for compat, button is disabled by *_avail
    assert calls == ["us", "uk"]
    # The missing UK accent is remembered, so repeat calls do not hammer TTS sources again.
    info2 = audio.serialize_audio("isolated", settings=settings, ensure=True)
    assert info2["audio_uk_avail"] is False and calls == ["us", "uk"]

    # Existing local audio is detected immediately without generating anything.
    cached = audio.serialize_audio("isolated", settings=settings)
    assert cached["audio_us_avail"] is True and cached["audio_uk_avail"] is False

    # Disabled audio source marks both accents unavailable (unless a cached file exists).
    disabled = _offline_settings(tmp_path / "disabled", word_audio_source="none")
    none_info = audio.serialize_audio("somethingelse", settings=disabled)
    assert none_info["audio_us_avail"] is False and none_info["audio_uk_avail"] is False


def test_confusables_and_video_payloads_carry_audio_availability(client, ready_video):
    detail = client.get(f"/api/v1/videos/{ready_video['video']['id']}").json()
    assert detail["words"]
    checked_chip = False
    for w in detail["words"]:
        assert isinstance(w["audio_us_avail"], bool) and isinstance(w["audio_uk_avail"], bool)
        conf = w.get("confusables") or {}
        for key in ("sounds", "forms"):
            for entry in conf.get(key) or []:
                assert "audio_us_avail" in entry and "audio_uk_avail" in entry
                assert "audio_us_url" in entry and "audio_uk_url" in entry
                checked_chip = True
        for group in conf.get("heteronyms") or []:
            assert "audio_us_avail" in group
    # At least one related-word chip exists in the fixture vocabulary (or in another word of the same dictionary).
    if not checked_chip:
        from app.services import confusables

        c = audio.attach_confusable_audio(confusables.for_word("deliberate", "word"))
        assert any("audio_us_avail" in e for e in (c.get("forms") or []) + (c.get("sounds") or []))
    phrases = [p for s in detail["sentences"] for p in (s.get("annotations") or {}).get("phrases") or []]
    for p in phrases:
        assert "audio_us_avail" in p and "audio_uk_avail" in p and "audio_us_url" in p and "audio_uk_url" in p


def test_audio_prewarm_queues_words_and_confusables_and_skips_cached(tmp_path, monkeypatch):
    settings = _offline_settings(tmp_path)
    seen: list[tuple[str, str]] = []

    def fake_audio_file(text, accent="us", settings=None):
        seen.append((text, accent))
        return None

    monkeypatch.setattr(audio, "word_audio_file", fake_audio_file)
    items = [
        {"term": "deliberate", "item_type": "word"},
        {"term": "computational cognitive scientist", "item_type": "phrase"},
    ]
    terms = audio_prewarm.terms_for_items(items)
    assert "deliberate" in terms and "computational cognitive scientist" in terms
    # 近似音 / 近似形 terms of "deliberate" are included (e.g. delicate).
    assert any("delicate" in t for t in terms)
    queued = audio_prewarm.schedule_items(items, settings)
    assert queued >= 2
    assert audio_prewarm.wait_pending(timeout=5.0) == 0
    pair_terms = {t for t, _ in seen}
    assert "deliberate" in pair_terms and "delicate" in pair_terms
    # Both accents are requested for every queued term.
    for term in ("deliberate", "delicate"):
        accents = {a for t, a in seen if t == term}
        assert accents == {"us", "uk"}

    # A detail's related words (derivatives / synonyms / antonyms) are also covered.
    detail = {
        "term": "anxiety",
        "derivatives": [{"word": "anxious"}],
        "synonyms": [{"term": "worry"}],
        "antonyms": [{"term": "calm"}],
    }
    assert set(audio_prewarm.terms_for_detail(detail)) == {"anxiety", "anxious", "worry", "calm"}
