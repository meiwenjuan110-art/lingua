from __future__ import annotations

import json
import os

import pytest

from app.config import Settings, apply_ai_override
from app.services import ai_settings, rich_word
from app.services.ai import parse_json_object


def _settings(tmp_path, **overrides) -> Settings:
    values = dict(
        data_dir=str(tmp_path),
        ai_base_url="https://example.test/v1",
        ai_api_key="sk-test-1234567890abcdef",
        ai_model="qwen3.8-flash",
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


# --------------------------------------------------------------------------- AI admin settings
def test_ai_settings_save_masks_key_and_persists_override(tmp_path):
    s = _settings(tmp_path)
    pub = ai_settings.public_config(s)
    assert pub["enabled"] is True and pub["api_key_set"] is True
    assert "sk-test-1234567890abcdef" not in json.dumps(pub)
    assert pub["api_key_masked"].startswith("sk-test")
    assert [f["key"] for f in pub["features"]] == ["translation", "summary", "usage", "word_detail"]

    updated = ai_settings.save_config(s, model="qwen3.6-flash", enabled=False)
    assert updated["model"] == "qwen3.6-flash" and updated["enabled"] is False
    assert s.ai_model == "qwen3.6-flash" and s.ai_enabled is False
    cfg_path = tmp_path / "ai_config.json"
    assert cfg_path.exists()
    if os.name == "nt":
        # Windows has no POSIX mode bits: chmod only toggles the read-only attribute, so verify
        # the DACL was replaced with an owner-only ACE (icacls) instead of asserting 0600.
        import subprocess

        proc = subprocess.run(["icacls", str(cfg_path)], capture_output=True, timeout=15)
        acl = (proc.stdout or b"").decode("mbcs", errors="replace")
        assert proc.returncode == 0 and acl.strip(), acl
        acl_low = acl.lower()
        # One full-control ACE for the current user; no group/other principals (everyone / users /
        # authenticated users). The temp path itself contains "users", so inspect the ACE lines only.
        assert ":(f)" in acl_low, acl
        assert "everyone" not in acl_low and "authenticated users" not in acl_low, acl
        for line in acl.splitlines():
            principals = [part.strip().lower() for part in line.split(":") if part.strip()]
            assert not any(p in {"users", "everyone"} for p in principals), line
    else:
        assert oct(cfg_path.stat().st_mode & 0o777) == "0o600"
    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert saved["model"] == "qwen3.6-flash" and saved["enabled"] is False

    # Startup layer: a fresh Settings from env picks up the runtime override file.
    fresh = _settings(tmp_path, ai_model="env-model", ai_disabled=False)
    apply_ai_override(fresh)
    assert fresh.ai_model == "qwen3.6-flash"
    assert fresh.ai_enabled is False

    # Blank api_key keeps the existing key; model is required when enabling.
    ai_settings.save_config(s, api_key="", model="qwen3.8-flash", enabled=True)
    assert s.ai_api_key == "sk-test-1234567890abcdef" and s.ai_enabled is True
    with pytest.raises(ValueError):
        ai_settings.save_config(s, base_url="ftp://bad", enabled=True)
    with pytest.raises(ValueError):
        ai_settings.save_config(s, model="", enabled=True)


def test_ai_models_filter_and_fallback(tmp_path):
    assert ai_settings.is_chat_model("qwen3.8-flash")
    assert not ai_settings.is_chat_model("wan3.0-video")
    assert not ai_settings.is_chat_model("qwen-audio-3.0-tts-plus")
    s = _settings(tmp_path, ai_base_url="", ai_api_key="", ai_model="")
    models = ai_settings.fetch_models(s)
    assert models["source"] == "fallback"
    assert "qwen3.8-flash" in models["chat_models"]


def test_ai_test_connection_validates_inputs(tmp_path):
    s = _settings(tmp_path, ai_base_url="", ai_api_key="", ai_model="")
    result = ai_settings.test_connection(s)
    assert result["ok"] is False and "Base URL" in result["error"]


# --------------------------------------------------------------------------- rich word detail
def _fake_ai_payload(term: str) -> dict:
    return {
        "senses": [
            {"pos": "n.", "meaning_zh": "焦虑；忧虑"},
            {"pos": "n.", "meaning_zh": "渴望"},
        ],
        "style": {
            "register": "中性",
            "register_note": "口语和书面语都常用。",
            "tone": "消极",
            "tone_note": "多描述令人不适的紧张感。",
            "pragmatic": "anxiety to do sth 表示强烈的渴望。",
        },
        "usage_notes": ["anxiety about sth 对……感到焦虑。", "anxiety to do sth 渴望做某事。"],
        "patterns": [
            {"pattern": "anxiety about sth", "meaning_zh": "对……的焦虑", "example_en": "She felt anxiety about the exam.", "example_zh": "她对考试感到焦虑。"}
        ],
        "examples": [{"en": "His anxiety grew as the deadline approached.", "zh": "随着截止日期临近，他的焦虑加剧了。"}],
        "derivatives": [{"word": "anxious", "pos": "adj.", "meaning_zh": "焦虑的"}],
        "synonyms": [{"term": "worry", "meaning_zh": "担心", "common": True}, {"term": "unease", "meaning_zh": "不安", "common": False}],
        "antonyms": [{"term": "ease", "meaning_zh": "安心", "common": False}],
        "etymology": "anx-（焦虑）+ -iety 名词后缀。",
    }


def test_rich_word_ai_generation_parsing_and_cache(tmp_path, monkeypatch):
    calls = {"n": 0}

    def fake_chat(*args, **kwargs):
        calls["n"] += 1
        return "```json\n" + json.dumps(_fake_ai_payload("anxiety"), ensure_ascii=False) + "\n```"

    monkeypatch.setattr(rich_word, "chat_completion", fake_chat)
    s = _settings(tmp_path)
    detail = rich_word.get_detail("anxiety", "word", settings=s)
    assert detail["source"] == "ai" and detail["model"] == "qwen3.8-flash"
    assert detail["cached"] is False
    assert detail["senses"][0]["meaning_zh"].startswith("焦虑")
    assert detail["style"]["tone"] == "消极" and detail["style"]["register_note"]
    assert detail["synonyms"][0]["common"] is True and detail["synonyms"][1]["common"] is False
    assert detail["derivatives"][0]["word"] == "anxious"
    assert detail["patterns"][0]["pattern"] == "anxiety about sth"
    assert (tmp_path / "cache" / "word_details.json").exists()

    again = rich_word.get_detail("anxiety", "word", settings=s)
    assert again["cached"] is True and again["source"] == "ai"
    assert calls["n"] == 1

    refreshed = rich_word.get_detail("anxiety", "word", settings=s, force=True)
    assert calls["n"] == 2 and refreshed["cached"] is False


def test_rich_word_offline_fallback_without_ai(tmp_path):
    s = _settings(tmp_path, ai_base_url="", ai_api_key="", ai_model="")
    detail = rich_word.get_detail("anxiety", "word", settings=s)
    assert detail["source"] == "offline" and detail["cached"] is False
    assert len(detail["senses"]) >= 1 and "焦虑" in detail["senses"][0]["meaning_zh"]
    assert detail["style"]["register"]
    # Cache is reused and marked as cached.
    again = rich_word.get_detail("anxiety", "word", settings=s)
    assert again["cached"] is True

    phrase = rich_word.get_detail(
        "used to",
        "phrase",
        settings=s,
        base={"meaning_zh": "过去常常", "usage_pattern": "used to + do 过去常常做……"},
        contexts=[{"en": "I used to live here.", "zh": "我以前住在这里。"}],
    )
    assert phrase["item_type"] == "phrase"
    assert phrase["examples"] and phrase["examples"][0]["en"] == "I used to live here."
    assert phrase["usage_pattern"].startswith("used to + do")


def test_parse_json_object_tolerates_fences_and_prose():
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('结果如下：{"a": {"b": 2}} 完毕') == {"a": {"b": 2}}
    assert parse_json_object("not json") is None


def test_word_detail_api_offline(client, ready_video):
    resp = client.get("/api/v1/words/detail", params={"term": "architecture", "type": "word", "video_id": ready_video["video"]["id"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["term"] == "architecture" and data["item_type"] == "word"
    assert data["source"] == "offline"
    assert len(data["senses"]) >= 1
    assert data["audio_us_url"] and data["audio_uk_url"]
    assert "style" in data and "register" in data["style"]
    assert isinstance(data["patterns"], list) and isinstance(data["synonyms"], list)

    phrase = client.get("/api/v1/words/detail", params={"term": "used to", "type": "phrase"})
    assert phrase.status_code == 200, phrase.text
    pdata = phrase.json()
    assert pdata["item_type"] == "phrase" and pdata["term"] == "used to"


def test_ai_config_api_shape(client):
    resp = client.get("/api/v1/system/ai/config")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "config" in body and "models" in body
    assert body["config"]["enabled"] is False
    assert "sk-" not in json.dumps(body["config"])


# --------------------------------------------------------------------------- click-any-word quick card
def test_word_quick_covers_words_inflections_contractions_and_phrases(client, ready_video):
    vid = ready_video["video"]["id"]
    arch = client.get("/api/v1/words/quick", params={"term": "architecture", "type": "word", "video_id": vid}).json()
    assert arch["found"] is True and arch["ipa"]
    assert arch["meaning_zh"] and arch["senses"]
    assert arch["examples"], "real video sentence should be offered as an example"
    assert arch["in_wordbook"] is False
    assert arch["audio_us_url"].startswith("/api/v1/audio/word")

    # Inflected form resolves to its lemma but keeps the clicked pronunciation.
    archs = client.get("/api/v1/words/quick", params={"term": "architects", "type": "word"}).json()
    assert archs["found"] is True and archs["lemma"] == "architect"
    assert archs["ipa"] and "建筑" in archs["meaning_zh"]

    # Function words and contractions no longer fall through as "not found".
    frm = client.get("/api/v1/words/quick", params={"term": "from", "type": "word"}).json()
    assert frm["found"] is True and "从" in frm["meaning_zh"]
    whats = client.get("/api/v1/words/quick", params={"term": "what's", "type": "word"}).json()
    assert whats["found"] is True and "缩写" in whats["meaning_zh"]

    phrase = client.get("/api/v1/words/quick", params={"term": "used to", "type": "phrase"}).json()
    assert phrase["found"] is True and phrase["item_type"] == "phrase"
    assert phrase["meaning_zh"] or phrase["senses"]

    unknown = client.get("/api/v1/words/quick", params={"term": "zzzqxj", "type": "word"}).json()
    assert unknown["found"] is False


def test_word_quick_uses_cached_detail_style_and_examples(client, monkeypatch):
    # Cache a rich detail in the test data dir, then the quick card reads it without any AI call.
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "ai_base_url", "https://example.test/v1")
    monkeypatch.setattr(s, "ai_api_key", "sk-test-1234567890")
    monkeypatch.setattr(s, "ai_model", "fake-model")
    monkeypatch.setattr(s, "ai_disabled", False)
    from app.services import rich_word

    monkeypatch.setattr(rich_word, "chat_completion", lambda *a, **k: json.dumps(_fake_ai_payload("anxiety"), ensure_ascii=False))
    detail = rich_word.get_detail("anxiety", "word", settings=s)
    assert detail["source"] == "ai"
    quick = client.get("/api/v1/words/quick", params={"term": "anxiety", "type": "word"}).json()
    assert quick["detail_cached"] is True
    assert quick["style"] and quick["style"]["tone"] == "消极"
    assert any("deadline" in ex["en"] for ex in quick["examples"])
    # Related words inside an AI generated card carry IPA too.
    assert detail["derivatives"][0]["word"] == "anxious" and detail["derivatives"][0].get("ipa")
    assert detail["synonyms"][0].get("ipa") and detail["antonyms"][0].get("ipa")
    from app.services import confusables

    assert confusables.ipa_for_text("on purpose") and confusables.ipa_for_text("anxiety")


def test_generic_wordbook_add_is_idempotent_and_canonical(client, ready_video):
    vid = ready_video["video"]["id"]
    payload = {
        "term": "from",
        "item_type": "word",
        "meaning_zh": "prep. 从……；来自",
        "contexts": [{"text_en": "We learn from each other.", "text_zh": "我们互相学习。"}],
        "source_video_id": vid,
    }
    first = client.post("/api/v1/wordbook", json=payload)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["added"] == 1 and body["existing"] == 0
    entry = body["entry"]
    assert entry["term"] == "from" and entry["lemma_key"] == "from" and entry["ipa"]
    assert entry["source_title"] == ready_video["video"]["title"]
    assert entry["contexts"] and entry["contexts"][0]["text_en"].startswith("We learn")

    again = client.post("/api/v1/wordbook", json=payload).json()
    assert again["added"] == 0 and again["existing"] == 1 and again["entry"]["id"] == entry["id"]

    # Inflected word is stored under its base lemma, and phrases keep their phrase key.
    inflected = client.post("/api/v1/wordbook", json={"term": "architects", "item_type": "word"}).json()
    assert inflected["added"] == 1 and inflected["entry"]["term"] == "architect" and inflected["entry"]["lemma_key"] == "architect"
    phrase = client.post("/api/v1/wordbook", json={"term": "used to", "item_type": "phrase", "usage_pattern": "used to + do 过去常常做……"}).json()
    assert phrase["added"] == 1 and phrase["entry"]["item_type"] == "phrase" and phrase["entry"]["lemma_key"] == "used to"
    assert phrase["entry"]["usage_pattern"].startswith("used to + do")

    listing = client.get("/api/v1/wordbook").json()
    terms = {e["term"] for e in listing["items"]}
    assert {"from", "architect", "used to"}.issubset(terms)
    # Quick card / detail endpoint reflect wordbook membership immediately.
    quick = client.get("/api/v1/words/quick", params={"term": "architect", "type": "word"}).json()
    assert quick["in_wordbook"] is True
    detail = client.get("/api/v1/words/detail", params={"term": "architect", "type": "word"}).json()
    assert detail["in_wordbook"] is True
