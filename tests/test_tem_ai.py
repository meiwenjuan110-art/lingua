from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.services import journey, vocab
from app.services.lexicon import get_lexicon, reset_lexicon


def _make_settings(tmp_path, **overrides) -> Settings:
    values = dict(
        data_dir=str(tmp_path),
        ai_base_url="https://llm.example.test/v1",
        ai_api_key="test-key",
        ai_model="test-chat-model",
        translate_timeout_seconds=2.0,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


class _W:
    _id = 0

    def __init__(self, term, tags, score=1.0, item_type="word"):
        _W._id += 1
        self.id = _W._id
        self.term = term
        self.term_key = term
        self.item_type = item_type
        self.cet_tags = tags
        self.score = score
        self.frequency = 1


# --------------------------------------------------------------------------- dictionary / levels
def test_dictionary_includes_tem_books_and_more_tags():
    reset_lexicon()
    lex = get_lexicon()
    perf = lex.lookup("perfunctory")
    assert perf is not None
    # Levels are mutually exclusive (差集): each word keeps only its lowest tag.
    assert lex.exam_tags(perf) == ["tem8"]
    assert lex.exam_tags(lex.lookup("ubiquitous")) == ["tem8"]
    # deliberate is both CET-4/CET-6/TEM-4/TEM-8/考研/托福/GRE → lowest is CET-4 only.
    assert lex.exam_tags(lex.lookup("deliberate")) == ["cet4"]
    # architecture is in the 高中 (gk) list, which is lower than its CET-4 / 托福 tags.
    assert lex.exam_tags(lex.lookup("architecture")) == ["gk"]
    assert lex.exam_tags(lex.lookup("student")) == ["zk"]
    assert lex.exam_tags(lex.lookup("abandon")) == ["gk"]
    assert lex.exam_tags(lex.lookup("sustainable")) == ["gk"]
    # Every tagged dictionary word carries at most one exam tag.
    assert all(len(lex.exam_tags(perf)) == 1 for perf in [lex.lookup("massive"), lex.lookup("follow"), lex.lookup("risk")])
    assert lex.display_ipa(perf)


def test_tag_labels_include_tem4_tem8():
    assert vocab.tag_labels(["cet4", "tem4", "tem8"]) == ["四级", "专四", "专八"]


def test_matches_level_and_priority_for_tem_levels():
    words = [
        _W("tem4_only", ["tem4"], 5),
        _W("both_tem", ["tem4", "tem8"], 8),
        _W("tem8_pure", ["tem8"], 4),
        _W("cet6_tem8", ["cet6", "tem8"], 9),
        _W("cet4_only", ["cet4"], 9),
        _W("phrase", ["tem4"], 99, item_type="phrase"),
    ]
    assert vocab.matches_level(["tem4"], "tem4") and vocab.matches_level(["tem8"], "tem8")
    assert not vocab.matches_level(["tem4"], "tem8")
    # Exclusive levels: 专四/专八 are not part of 进阶; 初中/高中 are first-class levels.
    assert not vocab.matches_level(["tem8"], "advanced")
    assert vocab.matches_level(["gre"], "advanced") and vocab.matches_level(["toefl"], "advanced")
    assert vocab.matches_level(["zk"], "zk") and not vocab.matches_level(["zk"], "gk")
    assert vocab.matches_level(["gk"], "gk") and not vocab.matches_level(["gk"], "cet4")

    selected, matched = vocab.select_words_for_level(words, "tem4", limit=2)
    assert matched == 2
    assert [w.term for w, _ in selected] == ["tem4_only", "both_tem"]  # 专四独有词优先

    selected8, matched8 = vocab.select_words_for_level(words, "tem8", limit=3)
    assert matched8 == 3
    assert selected8[0][0].term in {"both_tem", "tem8_pure"}  # 不含四六级标签的专八词优先
    assert selected8[-1][0].term == "cet6_tem8"
    assert all(is_ext is False for _, is_ext in selected8)

    # "advanced" only matches 考研 / 雅思 / 托福 / GRE words, never 专四专八-only words.
    words2 = [_W("tem8_only", ["tem8"], 9), _W("gre_word", ["gre"], 2)]
    sel_adv, matched_adv = vocab.select_words_for_level(words2, "advanced", limit=2)
    assert matched_adv == 1 and sel_adv[0][0].term == "gre_word"


def test_tem_journey_level_can_start(client, ready_video):
    video_id = ready_video["video"]["id"]
    r = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "tem4"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["level"] == "tem4" and state["level_info"]["label"] == "专四"
    assert state["total_words"] >= 1
    r8 = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "tem8"})
    assert r8.status_code == 200, r8.text
    assert r8.json()["level_info"]["label"] == "专八"
    bad = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "tem9"})
    assert bad.status_code == 422
    meta = client.get("/api/v1/meta").json()
    assert [lv["id"] for lv in meta["levels"]] == ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"]
    assert "专四" in meta["engines"]["dictionary"]["label"] and "专八" in meta["engines"]["dictionary"]["label"]


# --------------------------------------------------------------------------- AI summary grading
class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str | None = None):
        self.status_code = status_code
        self._payload = payload
        self.text = text or ""

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad status", request=httpx.Request("POST", "https://llm.example.test"), response=self)

    def json(self):
        return self._payload


class _FakeClient:
    calls: list[dict] = []
    responses: list[_FakeResponse] = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers=None, json=None):  # noqa: A002 - mimic httpx signature
        type(self).calls.append({"url": url, "headers": headers, "json": json})
        return type(self).responses.pop(0)


def _chat_response(content: str) -> _FakeResponse:
    return _FakeResponse(200, {"choices": [{"message": {"content": content}}]})


def _video_stub():
    class V:
        title = "AI 教父 Hinton：我最担心的风险"
        reference_summary = "Hinton warns that AI may bring serious risks."

    return V()


def test_ai_grade_summary_parses_fenced_json_and_sanitizes(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    fenced = '```json\n{"score": 92, "label": "超神", "comments": ["你抓住了主题。", "可以再补充一个例子。", "你抓住了主题。"]}\n```'
    _FakeClient.calls = []
    _FakeClient.responses = [_chat_response(fenced)]
    monkeypatch.setattr(journey.httpx, "Client", _FakeClient)

    result = journey.ai_grade_summary("Hinton says AI is risky.", _video_stub(), {"expected_concepts": ["risk", "unemployment"]}, settings)
    assert result is not None
    assert result["score"] == 92
    assert result["label"] == "表现出色"  # unknown label is derived from the score
    assert result["comments"] == ["你抓住了主题。", "可以再补充一个例子。"]
    assert result["model"] == "test-chat-model"
    call = _FakeClient.calls[0]
    assert call["url"] == "https://llm.example.test/v1/chat/completions"
    assert call["json"]["model"] == "test-chat-model"
    assert call["json"]["response_format"] == {"type": "json_object"}
    assert "risk" in call["json"]["messages"][1]["content"]  # key concepts are passed to the model


def test_ai_grade_summary_retries_without_response_format_and_clamps_score(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    _FakeClient.calls = []
    _FakeClient.responses = [
        _FakeResponse(400, {"error": "response_format not supported"}),
        _chat_response('{"score": 150, "label": "勇敢开口", "comments": ["你完成了复述，开口就是很好的开始。"]}'),
    ]
    monkeypatch.setattr(journey.httpx, "Client", _FakeClient)
    result = journey.ai_grade_summary("Some English retelling text.", _video_stub(), {}, settings)
    assert result is not None
    assert result["score"] == 100  # clamped
    assert result["label"] == "勇敢开口"  # valid label is kept even if it disagrees with the score
    assert len(_FakeClient.calls) == 2
    assert "response_format" in _FakeClient.calls[0]["json"]
    assert "response_format" not in _FakeClient.calls[1]["json"]


@pytest.mark.parametrize(
    "response",
    [
        _chat_response("not json at all"),
        _chat_response('{"score": "abc", "comments": ["x"]}'),
        _chat_response('{"score": 80, "label": "表现出色", "comments": []}'),
        _FakeResponse(500, {"error": "server error"}),
    ],
)
def test_ai_grade_summary_returns_none_on_bad_output(tmp_path, monkeypatch, response):
    settings = _make_settings(tmp_path)
    _FakeClient.calls = []
    _FakeClient.responses = [response]
    monkeypatch.setattr(journey.httpx, "Client", _FakeClient)
    assert journey.ai_grade_summary("Some English retelling text.", _video_stub(), {}, settings) is None


def test_ai_grade_summary_skipped_when_ai_not_configured(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path, ai_base_url="", ai_api_key="", ai_model="")
    _FakeClient.calls = []
    _FakeClient.responses = []
    monkeypatch.setattr(journey.httpx, "Client", _FakeClient)
    assert journey.ai_grade_summary("Some English retelling text.", _video_stub(), {}, settings) is None
    assert _FakeClient.calls == []


# --------------------------------------------------------------------------- AI grading via API
SUMMARY_TEXT = (
    "The talk is mainly about architecture and reliable energy. It explains how engineers analyze complex data "
    "to design sustainable systems, and why deliberate investment and global cooperation matter."
)


def _advance_to_summary(client, video_id: str, level: str = "cet4") -> str:
    resp = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": level})
    assert resp.status_code == 200, resp.text
    sid = resp.json()["session_id"]
    state = resp.json()
    for stage in ("listening",):
        guard = 0
        while state["stage"] == stage and guard < 80:
            guard += 1
            cur = state[stage]["current_word_id"]
            r = client.post(f"/api/v1/journey/{sid}/{stage}/answer", json={"word_id": cur, "passed": True})
            assert r.status_code == 200, r.text
            state = r.json()["state"]
        assert state["stage"] != stage, state["stage"]
    total = state["sentence_count"] if "sentence_count" in state else client.get(f"/api/v1/journey/{sid}").json()["sentence_count"]
    for idx in range(total):
        assert client.post(f"/api/v1/journey/{sid}/video/step", json={"step": "sentence", "sentence_index": idx}).status_code == 200
    # All sentences done -> straight to the spoken summary (no separate full-listen step).
    assert client.get(f"/api/v1/journey/{sid}").json()["stage"] == "summary"
    return sid


def test_submit_summary_uses_ai_when_configured(client, ready_video, tmp_path, monkeypatch):
    video_id = ready_video["video"]["id"]
    sid = _advance_to_summary(client, video_id)
    monkeypatch.setattr(journey, "get_settings", lambda: _make_settings(tmp_path))
    monkeypatch.setattr(
        journey, "ai_grade_summary",
        lambda text, video, heuristic, settings: {
            "score": 91, "label": "表现出色",
            "comments": ["你准确抓住了主题和两个关键风险。", "下次可以补一句你自己的想法。"],
            "model": "test-chat-model",
        },
    )
    done = client.post(f"/api/v1/journey/{sid}/summary", json={"text": SUMMARY_TEXT})
    assert done.status_code == 200, done.text
    final = done.json()
    assert final["status"] == "completed" and final["medal"]["tier"] == "gold"
    summary = final["summary"]
    assert summary["ai_enhanced"] is True and summary["grading_source"] == "ai"
    assert summary["grading_model"] == "test-chat-model"
    assert summary["score"] == 91 and summary["label"] == "表现出色"
    assert summary["comments"] == ["你准确抓住了主题和两个关键风险。", "下次可以补一句你自己的想法。"]
    # Heuristic details remain available as a reference.
    assert summary["word_count"] >= 10 and summary["expected_concepts"]


def test_submit_summary_falls_back_to_heuristic_when_ai_returns_nothing(client, ready_video, tmp_path, monkeypatch):
    video_id = ready_video["video"]["id"]
    sid = _advance_to_summary(client, video_id)
    monkeypatch.setattr(journey, "get_settings", lambda: _make_settings(tmp_path))
    monkeypatch.setattr(journey, "ai_grade_summary", lambda *a, **k: None)
    done = client.post(f"/api/v1/journey/{sid}/summary", json={"text": SUMMARY_TEXT})
    assert done.status_code == 200, done.text
    summary = done.json()["summary"]
    assert summary["ai_enhanced"] is False and summary["grading_source"] == "heuristic"
    assert summary["comments"] and 0 <= summary["score"] <= 100
