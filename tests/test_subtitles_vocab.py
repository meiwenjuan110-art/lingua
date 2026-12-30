from __future__ import annotations

from app.services import subtitles
from app.services.lexicon import get_lexicon
from app.services.vocab import extract_vocabulary, select_words_for_level


def test_parse_bilingual_srt_splits_en_zh_inline():
    cues = subtitles.parse_subtitle(
        b"1\n00:00:00,500 --> 00:00:02,000\nThe architecture is reliable.\n\xe5\xbb\xba\xe7\xad\x91\xe5\xbe\x88\xe5\x8f\xaf\xe9\x9d\xa0\xe3\x80\x82\n",
        "bilingual.srt",
    )
    assert len(cues) == 1
    assert cues[0].text == "The architecture is reliable."
    assert cues[0].zh_text == "建筑很可靠。"


def test_vtt_rolling_duplicates_and_inline_timestamps_are_cleaned():
    vtt = """WEBVTT

00:00:01.000 --> 00:00:03.000
We can make progress
00:00:01.000 --> 00:00:03.000
We can make progress

00:00:03.100 --> 00:00:05.000
<00:00:03.100> step by step.
"""
    cues = subtitles.parse_subtitle(vtt.encode("utf-8"), "sample.vtt")
    assert [c.text for c in cues] == ["We can make progress", "step by step."]


def test_separate_cue_dp_alignment_handles_time_shift():
    # Chinese cues are shifted earlier and split differently than English cues.
    en = [
        subtitles.Cue(138, 3478, "Geoff, it's such a pleasure to be on stage with you."),
        subtitles.Cue(3498, 4678, "How are you?"),
        subtitles.Cue(4698, 8078, "I'm fine, it's a pleasure to be on stage with you, too."),
    ]
    zh = [
        subtitles.Cue(138, 2858, "杰弗里，很高兴与你同台。"),
        subtitles.Cue(2858, 4038, "你怎么样？"),
        subtitles.Cue(4038, 7278, "我很好，也很高兴与你同台。"),
    ]
    sents = subtitles.reconstruct_sentences(en, zh)
    assert len(sents) == 3
    assert sents[1]["text_en"] == "How are you?"
    assert sents[1]["text_zh"] == "你怎么样？"
    assert "杰弗里" in sents[0]["text_zh"]
    assert "我很好" in sents[2]["text_zh"]


def test_asr_segments_reconstruct_and_dedupe():
    segments = [
        {"start_ms": 0, "end_ms": 1800, "text": "Listening is a powerful skill."},
        {"start_ms": 1900, "end_ms": 4200, "text": "Practice every day and you will make real progress."},
        {"start_ms": 4300, "end_ms": 5000, "text": "Practice every day and you will make real progress."},
    ]
    sents = subtitles.reconstruct_sentences(subtitles.cues_from_asr(segments))
    assert len(sents) == 2
    assert sents[1]["text_en"].startswith("Practice every day")
    assert sents[1]["end_ms"] >= 4200


def test_lemmatization_and_concision():
    lex = get_lexicon()
    assert lex.lemmatize("started") == "start"
    assert lex.lemmatize("wiped") == "wipe"
    assert lex.lemmatize("studies") == "study"
    assert lex.lemmatize("running") == "run"
    assert lex.lemmatize("presciently") == "prescient"
    assert lex.lemmatize("massively") == "massive"
    assert lex.lemmatize("controlled") == "controlled"  # participial adjective kept
    entry = lex.lookup("architecture")
    assert entry is not None
    ipa = lex.display_ipa(entry)
    assert ipa and ipa.startswith("/") and ipa.endswith("/") and not ipa.startswith("/,")
    assert lex.concise_meaning(entry.translation)


def test_vocab_extraction_and_level_selection_offline():
    lex = get_lexicon()
    sentences = [
        {"idx": 0, "start_ms": 0, "end_ms": 2500, "text_en": "The architecture of modern cities depends on reliable energy."},
        {"idx": 1, "start_ms": 2600, "end_ms": 5000, "text_en": "Engineers analyze complex data to design sustainable systems."},
        {"idx": 2, "start_ms": 5100, "end_ms": 8000, "text_en": "This transition requires deliberate investment and global cooperation."},
    ]
    vocab = extract_vocabulary(sentences, lex, max_words=36, max_phrases=12, allow_online=False)
    terms = {w["term"] for w in vocab["words"]}
    assert "architecture" in terms
    assert "sustainable" in terms
    assert "deliberate" in terms
    # Inflected words should be normalized to base forms, not duplicated.
    assert not any(t.endswith("ed") and t != "controlled" for t in terms if t in {"started", "required", "depends"})
    # Every word carries a dictionary meaning and phonetic when available.
    arch = next(w for w in vocab["words"] if w["term"] == "architecture")
    assert arch["meaning_zh"]
    assert arch["ipa"]
    # Exclusive lowest-level tag: architecture belongs to 高中 (gk) only.
    assert arch["cet_tags"] == ["gk"]


def test_select_words_for_level_priority_and_fallback():
    class W:
        _id = 0

        def __init__(self, term, tags, score, item_type="word"):
            W._id += 1
            self.id = W._id
            self.term = term
            self.term_key = term
            self.item_type = item_type
            self.cet_tags = tags
            self.score = score
            self.frequency = 1

    # Exclusive levels: each word carries exactly one tag (初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶).
    words = [
        W("zk_only", ["zk"], 2),
        W("gk_only", ["gk"], 3),
        W("cet4only", ["cet4"], 5),
        W("cet6only", ["cet6"], 4),
        W("advanced_only", ["gre"], 3),
        W("phrase", ["cet4"], 99, item_type="phrase"),
    ]
    selected, matched = select_words_for_level(words, "cet4", limit=2)
    assert matched == 1
    assert selected[0][0].term == "cet4only" and selected[0][1] is False
    assert all(w.item_type == "word" for w, _ in selected)

    selected6, matched6 = select_words_for_level(words, "cet6", limit=2)
    assert matched6 == 1 and selected6[0][0].term == "cet6only"

    # Levels never overlap: a GRE word only belongs to 进阶, a 初中 word only to 初中, etc.
    selected_adv, matched_adv = select_words_for_level(words, "advanced", limit=8)
    assert matched_adv == 1
    assert selected_adv[0][0].term == "advanced_only" and selected_adv[0][1] is False
    assert any(is_ext for _, is_ext in selected_adv[1:])

    selected_zk, matched_zk = select_words_for_level(words, "zk", limit=2)
    assert matched_zk == 1 and selected_zk[0][0].term == "zk_only"
    selected_gk, matched_gk = select_words_for_level(words, "gk", limit=2)
    assert matched_gk == 1 and selected_gk[0][0].term == "gk_only"
    for lv in ("zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"):
        _sel, m = select_words_for_level([W("x_gre", ["gre"], 1)], lv)
        assert m == (1 if lv == "advanced" else 0), lv


def test_parse_ass_and_ssa_bilingual_subtitles():
    ass = """[Script Info]
Title: sample

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.10,0:00:01.25,Default,,0,0,0,,{\\an8}The architecture of modern cities depends on reliable energy.\\N现代城市的建筑依赖可靠的能源。
Dialogue: 0,0:00:01.40,0:00:02.60,Default,,0,0,0,,Engineers analyze complex data.\\N{\\i1}工程师分析复杂数据。{\\i0}
"""
    cues = subtitles.parse_subtitle(ass.encode("utf-8"), "sample.ass")
    assert len(cues) == 2
    assert cues[0].text == "The architecture of modern cities depends on reliable energy."
    assert cues[0].zh_text == "现代城市的建筑依赖可靠的能源。"
    assert cues[0].start_ms == 100 and cues[0].end_ms == 1250
    assert cues[1].text == "Engineers analyze complex data."
    assert cues[1].zh_text == "工程师分析复杂数据。"
    sents = subtitles.reconstruct_sentences(cues)
    assert len(sents) == 2 and sents[0]["text_zh"] == "现代城市的建筑依赖可靠的能源。"

    # UTF-16 BOM ASS files (common on Windows) are decoded correctly too.
    cues16 = subtitles.parse_subtitle(ass.encode("utf-16"), "sample.ssa")
    assert len(cues16) == 2 and cues16[0].zh_text.startswith("现代城市")
