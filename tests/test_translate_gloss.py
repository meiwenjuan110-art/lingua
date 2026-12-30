from __future__ import annotations

from app.config import Settings
from app.db import get_session_factory
from app.models import Sentence
from app.services import translator


def _settings(tmp_path, **overrides) -> Settings:
    values = dict(
        data_dir=str(tmp_path),
        translate_provider="auto",
        translate_timeout_seconds=1.5,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


def test_lexicon_gloss_is_readable_keyword_list():
    gloss = translator._lexicon_gloss(
        "Because anyone can update the map as spatial features change, "
        "the data is always fresh and ready to be used."
    )
    assert gloss is not None and gloss.startswith(translator.GLOSS_PREFIX)
    assert "（离线直译）" not in gloss and "；" not in gloss
    assert "update 更新" in gloss and " · " in gloss
    assert len(gloss[len(translator.GLOSS_PREFIX):].split(" · ")) <= translator.GLOSS_LIMIT
    # parenthetical dictionary notes such as "(datum的复数)" are stripped from meanings
    assert "（" not in gloss and "(" not in gloss
    assert translator.is_gloss(gloss)
    assert translator.is_gloss("（离线直译）旧的格式")
    assert not translator.is_gloss("这是正常翻译。")


def test_google_fallback_used_when_mymemory_quota_exhausted(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    monkeypatch.setattr(translator, "_mymemory_translate", lambda texts, s: [None] * len(texts))
    monkeypatch.setattr(translator, "_google_translate", lambda texts, s: ["谷歌译文" for _ in texts])
    texts = ["Space is important.", "Maps help us."]
    values, provider = translator.translate_texts(texts, settings)
    assert values == ["谷歌译文", "谷歌译文"] and provider == "google"
    # Cached: Google being unavailable afterwards still returns the stored translations.
    monkeypatch.setattr(translator, "_google_translate", lambda texts, s: [None] * len(texts))
    values2, provider2 = translator.translate_texts(texts, settings)
    assert values2 == ["谷歌译文", "谷歌译文"] and provider2 == "cache"


def test_google_fallback_not_used_when_provider_is_mymemory(tmp_path, monkeypatch):
    settings = _settings(tmp_path, translate_provider="mymemory")
    monkeypatch.setattr(translator, "_mymemory_translate", lambda texts, s: [None] * len(texts))
    called = []
    monkeypatch.setattr(translator, "_google_translate", lambda texts, s: called.append(1) or [None] * len(texts))
    values, provider = translator.translate_texts(["Space is important."], settings)
    assert called == []
    assert provider == "lexicon" and values[0].startswith("离线关键词：")


def test_gloss_fallback_is_labelled_and_not_cached(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    monkeypatch.setattr(translator, "_mymemory_translate", lambda texts, s: [None] * len(texts))
    monkeypatch.setattr(translator, "_google_translate", lambda texts, s: [None] * len(texts))
    text = "Space in all its forms is an integral part of our lives."
    values, provider = translator.translate_texts([text], settings)
    assert provider == "lexicon" and values[0].startswith("离线关键词：")
    cache = translator._load_cache(settings)
    assert translator._key(text) not in cache  # so the sentence can be retried later


def test_google_response_shapes():
    class _Resp:
        status_code = 200

        def __init__(self, data):
            self._data = data

        def json(self):
            return self._data

    class _Client:
        def __init__(self, data):
            self._data = data

        def get(self, *args, **kwargs):
            return _Resp(self._data)

    assert translator._google_one(_Client(["你好"]), "hello", 2) == "你好"
    assert translator._google_one(_Client([["世界", "en"]]), "world", 2) == "世界"
    assert translator._google_one(_Client(["hello"]), "hello", 2) is None  # unchanged echo is rejected
    assert translator._google_one(_Client({"unexpected": 1}), "hello", 2) is None


def test_retranslate_endpoint_replaces_gloss(client, ready_video, monkeypatch):
    video_id = ready_video["video"]["id"]
    db = get_session_factory()()
    try:
        row = db.query(Sentence).filter(Sentence.video_id == video_id).order_by(Sentence.idx).first()
        assert row is not None
        row.text_zh = "（离线直译）建筑；能源"
        row.zh_source = "mymemory"
        db.commit()
        row_id = row.id
    finally:
        db.close()

    detail = client.get(f"/api/v1/videos/{video_id}").json()
    assert detail["gloss_count"] == 1

    monkeypatch.setattr(
        translator, "translate_texts",
        lambda texts, settings=None: (["现代城市的建筑依赖可靠的能源。" for _ in texts], "ai"),
    )
    resp = client.post(f"/api/v1/videos/{video_id}/retranslate")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["updated"] == 1 and payload["remaining"] == 0 and payload["provider"] == "ai"

    detail2 = client.get(f"/api/v1/videos/{video_id}").json()
    assert detail2["gloss_count"] == 0
    sentence = next(s for s in detail2["sentences"] if s["id"] == row_id)
    assert sentence["text_zh"] == "现代城市的建筑依赖可靠的能源。"
    assert sentence["zh_source"] == "ai"
    assert detail2["video"]["translation_source"] == "ai"
    assert detail2["video"]["badges"]["translation"] == "AI 机器翻译"


def test_retranslate_without_provider_reformats_legacy_gloss(client, ready_video, monkeypatch):
    video_id = ready_video["video"]["id"]
    db = get_session_factory()()
    try:
        row = db.query(Sentence).filter(Sentence.video_id == video_id).order_by(Sentence.idx).first()
        row.text_zh = "（离线直译）建筑；能源"
        row.zh_source = "mymemory"
        db.commit()
        row_id = row.id
    finally:
        db.close()

    monkeypatch.setattr(translator, "translate_texts", lambda texts, settings=None: ([None] * len(texts), "failed"))
    resp = client.post(f"/api/v1/videos/{video_id}/retranslate")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["updated"] == 0 and payload["remaining"] == 1

    detail = client.get(f"/api/v1/videos/{video_id}").json()
    assert detail["gloss_count"] == 1
    sentence = next(s for s in detail["sentences"] if s["id"] == row_id)
    assert sentence["text_zh"].startswith("离线关键词：")
    assert sentence["zh_source"] == "lexicon"
    assert "architecture" in sentence["text_zh"].lower() or "建筑" in sentence["text_zh"]
