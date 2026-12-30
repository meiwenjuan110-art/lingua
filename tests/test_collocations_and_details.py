from __future__ import annotations

from app.config import Settings
from app.services import collocations, detail_prewarm, rich_word
from app.services.lexicon import get_lexicon
from app.services.vocab import select_words_for_level, select_words_for_levels


SENT_EN = (
    "I am a computational cognitive scientist, and the question that I ask in my research is, "
    "how does language work in the human mind?"
)
SENT_ZH = "我是一位计算认知科学家，我的研究在探讨的问题是：在人类心智中，语言是怎么运作的？"
SENT_WORDS = [
    {"term": "computational", "ipa": "/ˌkɑːmpjuˈteɪʃənl/", "level": "advanced", "cet_tags": ["tem4", "tem8", "ielts", "gre"], "item_type": "word"},
    {"term": "cognitive", "ipa": "/ˈkɑːɡnətɪv/", "level": "cet6", "cet_tags": ["cet6"], "item_type": "word"},
    {"term": "language", "ipa": "/ˈlæŋɡwɪdʒ/", "level": "cet4", "cet_tags": ["cet4"], "item_type": "word"},
]


def test_collocations_annotate_and_extract_target_phrase():
    lexicon = get_lexicon()
    ann = collocations.sentence_annotations(SENT_EN, SENT_ZH, SENT_WORDS, [], lexicon)
    phrase = next(p for p in ann["phrases"] if p["term"] == "computational cognitive scientist")
    assert SENT_EN[phrase["start"]:phrase["end"]] == "computational cognitive scientist"
    assert phrase["zh"] == "计算认知科学家"
    assert SENT_ZH[phrase["zh_start"]:phrase["zh_end"]] == "计算认知科学家"
    assert phrase["ipa"].startswith("/") and "scientist" in phrase["ipa"] or phrase["ipa"].count("/") == 2
    assert "computational" in phrase["key_word"]

    # Words outside the phrase are marked as hard words with IPA.
    assert any(h["word"] == "language" and h["ipa"] for h in ann["hard_words"])
    # Words without IPA are simply not annotated.
    no_ipa = [{"term": "zzzqxj", "ipa": "", "level": "cet4", "cet_tags": ["cet4"]}]
    ann2 = collocations.sentence_annotations("Zzzqxj works.", "", no_ipa, [], lexicon)
    assert ann2["hard_words"] == []

    items = collocations.extract_contextual_phrases(
        [{"idx": 3, "start_ms": 1000, "end_ms": 4000, "text_en": SENT_EN, "text_zh": SENT_ZH}],
        SENT_WORDS,
        lexicon,
        limit=6,
    )
    target = next(it for it in items if it["term"] == "computational cognitive scientist")
    assert target["item_type"] == "phrase" and target["meaning_zh"] == "计算认知科学家"
    assert target["ipa"] and target["contexts"][0]["sentence_idx"] == 3
    assert target["reason"].startswith("语境词组")
    # Every mined phrase has a Chinese equivalent aligned in the sentence translation.
    assert all(" " in it["term"] and any(c.get("phrase_zh") for c in it["contexts"]) for it in items)


def test_contextual_phrases_enter_listening_selection():
    class _W:
        def __init__(self, term, kind="word", tags=None, score=5.0, reason=""):
            self.id = abs(hash(term)) % 100000
            self.term = term
            self.term_key = term
            self.item_type = kind
            self.cet_tags = tags or ["cet6"]
            self.score = score
            self.frequency = 1
            self.level = "cet6"
            self.reason = reason

    words = [_W(f"word{i}", tags=["cet6"], score=10 - i) for i in range(5)]
    phrase = _W(
        "computational cognitive scientist",
        kind="phrase",
        tags=["cet6", "tem4", "tem8"],
        score=23.0,
        reason="语境词组 · 围绕重点词的搭配",
    )
    pool = words + [phrase]
    single, _ = select_words_for_level(pool, "cet6", limit=6)
    assert any(w.item_type == "phrase" and w.term == phrase.term for w, _ in single)
    assert len(single) <= 6
    multi, _ = select_words_for_levels(pool, ["cet6", "tem4"], limit=6)
    assert any(w.item_type == "phrase" and w.term == phrase.term for w, _ in multi)
    assert len(multi) <= 6
    # Word-only pools behave exactly as before.
    only_words, _ = select_words_for_level(words, "cet6", limit=6)
    assert all(w.item_type == "word" for w, _ in only_words)


def test_word_detail_is_persisted_to_sqlite_and_served_from_db(client):
    from app.config import get_settings
    from app.db import get_session_factory
    from app.models import WordDetail

    settings = get_settings()
    resp = client.get("/api/v1/words/detail", params={"term": "architecture", "type": "word"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["in_wordbook"] is False
    db = get_session_factory()()
    try:
        row = db.query(WordDetail).filter(WordDetail.term_key == "word:architecture").first()
        assert row is not None and row.source == data["source"] and row.payload["term"] == "architecture"
    finally:
        db.close()
    # Even if the JSON cache disappears, the DB row serves the rich card (quick card sees it cached).
    cache_file = settings.data_path / "cache" / "word_details.json"
    if cache_file.exists():
        cache_file.unlink()
    quick = client.get("/api/v1/words/quick", params={"term": "architecture", "type": "word"}).json()
    assert quick["detail_cached"] is True and quick["senses"]


def test_video_detail_sentences_have_annotations(client, ready_video):
    detail = client.get(f"/api/v1/videos/{ready_video['video']['id']}").json()
    assert detail["sentences"]
    for s in detail["sentences"]:
        assert "annotations" in s
        ann = s["annotations"]
        assert isinstance(ann.get("phrases"), list) and isinstance(ann.get("hard_words"), list)
        for hw in ann["hard_words"]:
            assert hw["ipa"] and s["text_en"][hw["start"]:hw["end"]] == hw["word"]
        for p in ann["phrases"]:
            assert s["text_en"][p["start"]:p["end"]] == p["en"]
    # At least one vocabulary item in the sample is annotated with IPA inline.
    assert any(hw for s in detail["sentences"] for hw in s["annotations"]["hard_words"]) or any(
        p for s in detail["sentences"] for p in s["annotations"]["phrases"]
    )


def test_detail_prewarm_skips_when_ai_disabled(tmp_path):
    s = Settings(data_dir=str(tmp_path), ai_base_url="", ai_api_key="", ai_model="", _env_file=None)
    items = [{"term": "anxiety", "item_type": "word", "meaning_zh": "焦虑"}]
    assert detail_prewarm.schedule_items(items, s) == 0
