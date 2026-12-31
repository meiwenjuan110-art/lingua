from __future__ import annotations

import json

from app.config import get_settings
from app.services import subscriptions as sub_service


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, **payload):
    payload.setdefault("password", "secret123")
    return client.post("/api/v1/auth/register", json=payload)


def _admin_token(client) -> str:
    s = get_settings()
    resp = client.post("/api/v1/auth/login", json={"identifier": s.admin_email, "password": s.admin_password})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


# ---------------------------------------------------------------------------
# 规则解析（离线兜底）单元测试
# ---------------------------------------------------------------------------


def test_rule_parser_chinese_prompt():
    parsed = sub_service.parse_prompt_rules("每天早上7点半推送关于机器人和芯片的英文文章，不要广告，最多5篇，初级水平")
    assert parsed["parse_source"] == "rules"
    assert parsed["frequency"] == "daily"
    assert parsed["push_time"] == "07:30"
    assert parsed["push_weekday"] is None
    assert "robotics" in parsed["topics"]
    assert "芯片" in parsed["keywords"]
    cons = parsed["constraints"]
    assert cons["levels"] == ["beginner"]
    assert cons["max_items"] == 5
    assert "广告" in cons["exclude"]
    assert "article" in cons["content_types"]
    assert cons["language"] == "en"


def test_rule_parser_english_prompt_and_schedule():
    parsed = sub_service.parse_prompt_rules(
        "Every Monday at 7:30am send me articles about large language models and startups, CET-6, max 3 items, exclude ads"
    )
    assert parsed["frequency"] == "weekly"
    assert parsed["push_weekday"] == 0
    assert parsed["push_time"] == "07:30"
    assert "ai" in parsed["topics"] and "business" in parsed["topics"]
    assert "models" in [k.lower() for k in parsed["keywords"]]
    cons = parsed["constraints"]
    assert cons["levels"] == ["cet6"]
    assert cons["max_items"] == 3
    assert "ads" in cons["exclude"]
    assert "article" in cons["content_types"]

    realtime = sub_service.parse_prompt_rules("实时推送关于 AI 的快讯")
    assert realtime["frequency"] == "realtime"
    assert realtime["push_time"] is None
    assert "ai" in realtime["topics"]

    weekly = sub_service.parse_prompt_rules("每周一晚上9点半发关于气候变化的播客，英音，排除广告")
    assert weekly["frequency"] == "weekly" and weekly["push_weekday"] == 0
    assert weekly["push_time"] == "21:30"
    assert "climate" in weekly["topics"]
    assert weekly["constraints"]["accent"] == "uk"
    assert "广告" in weekly["constraints"]["exclude"]
    assert "podcast" in weekly["constraints"]["content_types"]

    # 默认值：daily → 08:00；weekly → 09:00 + 周一
    plain = sub_service.parse_prompt_rules("每天推送科学新闻")
    assert plain["frequency"] == "daily" and plain["push_time"] == "08:00"
    weekly_default = sub_service.parse_prompt_rules("每周推送太空探索内容")
    assert weekly_default["frequency"] == "weekly"
    assert weekly_default["push_time"] == "09:00" and weekly_default["push_weekday"] == 0


def test_normalizers():
    assert sub_service.normalize_push_time("8:00") == "08:00"
    assert sub_service.normalize_push_time("8点半") == "08:30"
    assert sub_service.normalize_push_time("晚上9点") == "21:00"
    assert sub_service.normalize_push_time("下午6:05") == "18:05"
    assert sub_service.normalize_push_time("8pm") == "20:00"
    assert sub_service.normalize_push_time("12am") == "00:00"
    assert sub_service.normalize_push_time("") is None
    for bad in ("25:00", "abc", "12:75"):
        try:
            sub_service.normalize_push_time(bad)
        except ValueError:
            pass
        else:  # pragma: no cover - assertion helper
            raise AssertionError(f"expected ValueError for {bad}")
    assert sub_service.normalize_frequency("每天") == "daily"
    assert sub_service.normalize_frequency("Weekly") == "weekly"
    assert sub_service.normalize_frequency("monthly") is None
    assert sub_service.normalize_weekday("周三") == 2
    assert sub_service.normalize_weekday("friday") == 4
    assert sub_service.normalize_weekday(6) == 6
    assert sub_service.normalize_weekday("") is None


# ---------------------------------------------------------------------------
# CRUD + 暂停/恢复 + 取消
# ---------------------------------------------------------------------------


def test_topic_and_source_subscription_crud(client):
    token = _admin_token(client)
    headers = _auth(token)

    # --- topic ---
    created = client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI"}, headers=headers)
    assert created.status_code == 201, created.text
    topic = created.json()
    assert topic["type"] == "topic" and topic["value"] == "AI"
    assert topic["name"] == "主题：AI"
    assert topic["frequency"] == "daily" and topic["push_time"] == "08:00" and topic["push_weekday"] is None
    assert topic["timezone"] == "Asia/Shanghai" and topic["status"] == "active"
    assert topic["conditions"]["topics"] == ["AI"] and topic["conditions"]["keywords"] == ["AI"]
    topic_id = topic["id"]

    got = client.get(f"/api/v1/subscriptions/{topic_id}", headers=headers)
    assert got.status_code == 200 and got.json()["id"] == topic_id

    # --- source (realtime, no push time) ---
    src = client.post(
        "/api/v1/subscriptions",
        json={"type": "source", "value": "https://www.bbc.co.uk/learningenglish", "name": "BBC Learning English", "frequency": "realtime"},
        headers=headers,
    )
    assert src.status_code == 201, src.text
    source = src.json()
    assert source["type"] == "source" and source["name"] == "BBC Learning English"
    assert source["frequency"] == "realtime" and source["push_time"] is None
    assert source["conditions"]["sources"] == ["https://www.bbc.co.uk/learningenglish"]
    source_id = source["id"]

    src2 = client.post("/api/v1/subscriptions", json={"type": "source", "value": "TED Talks"}, headers=headers)
    assert src2.status_code == 201 and src2.json()["name"] == "来源：TED Talks"

    # --- list / filters ---
    listing = client.get("/api/v1/subscriptions", headers=headers).json()
    assert listing["total"] == 3
    assert listing["counts"]["topic"] == 1 and listing["counts"]["source"] == 2
    assert listing["counts"]["active"] == 3 and listing["counts"]["paused"] == 0
    only_sources = client.get("/api/v1/subscriptions", params={"type": "source"}, headers=headers).json()
    assert only_sources["total"] == 2 and all(i["type"] == "source" for i in only_sources["items"])
    searched = client.get("/api/v1/subscriptions", params={"q": "bbc"}, headers=headers).json()
    assert searched["total"] == 1 and searched["items"][0]["id"] == source_id

    # --- update: schedule + name + value ---
    patched = client.patch(
        f"/api/v1/subscriptions/{topic_id}",
        json={"frequency": "weekly", "push_weekday": "三", "push_time": "9:30", "name": "AI 周报", "value": "人工智能"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["name"] == "AI 周报" and body["value"] == "人工智能"
    assert body["frequency"] == "weekly" and body["push_weekday"] == 2 and body["push_time"] == "09:30"
    assert body["conditions"]["topics"] == ["人工智能"]

    # 每周默认周一时间；realtime 清空时间与星期
    patched2 = client.patch(f"/api/v1/subscriptions/{topic_id}", json={"frequency": "realtime"}, headers=headers)
    assert patched2.status_code == 200
    assert patched2.json()["push_time"] is None and patched2.json()["push_weekday"] is None
    patched3 = client.patch(f"/api/v1/subscriptions/{topic_id}", json={"frequency": "weekly"}, headers=headers)
    assert patched3.json()["push_time"] == "09:00" and patched3.json()["push_weekday"] == 0

    # --- pause / resume ---
    paused = client.post(f"/api/v1/subscriptions/{topic_id}/pause", headers=headers)
    assert paused.status_code == 200 and paused.json()["status"] == "paused" and paused.json()["paused_at"]
    again = client.post(f"/api/v1/subscriptions/{topic_id}/pause", headers=headers)
    assert again.status_code == 200 and again.json()["status"] == "paused"
    assert client.get("/api/v1/subscriptions", params={"status": "paused"}, headers=headers).json()["total"] == 1

    resumed = client.post(f"/api/v1/subscriptions/{topic_id}/resume", headers=headers)
    assert resumed.status_code == 200 and resumed.json()["status"] == "active" and resumed.json()["paused_at"] is None
    assert client.get("/api/v1/subscriptions", params={"status": "active"}, headers=headers).json()["total"] == 3

    # PATCH status also works
    assert client.patch(f"/api/v1/subscriptions/{topic_id}", json={"status": "paused"}, headers=headers).json()["status"] == "paused"
    assert client.patch(f"/api/v1/subscriptions/{topic_id}", json={"status": "active"}, headers=headers).json()["status"] == "active"

    # --- cancel (delete) ---
    deleted = client.delete(f"/api/v1/subscriptions/{topic_id}", headers=headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True and deleted.json()["cancelled"] is True
    assert client.get(f"/api/v1/subscriptions/{topic_id}", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/subscriptions/{topic_id}", headers=headers).status_code == 404
    assert client.get("/api/v1/subscriptions", headers=headers).json()["total"] == 2

    # --- validation errors ---
    assert client.post("/api/v1/subscriptions", json={"type": "invalid", "value": "x"}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "  "}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "source", "value": ""}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "source", "value": "ftp://example.com/x"}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI", "frequency": "monthly"}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI", "push_time": "25:00"}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI", "push_weekday": 9}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI", "status": "cancelled"}, headers=headers).status_code == 422
    assert client.patch(f"/api/v1/subscriptions/{source_id}", json={"status": "cancelled"}, headers=headers).status_code == 422
    assert client.patch(f"/api/v1/subscriptions/{source_id}", json={"frequency": "yearly"}, headers=headers).status_code == 422

    # meta
    meta = client.get("/api/v1/subscriptions/meta", headers=headers).json()
    assert meta["types"] == ["topic", "source", "ai_prompt"]
    assert "weekly" in meta["frequencies"] and meta["default_push_time"]["daily"] == "08:00"


# ---------------------------------------------------------------------------
# AI Prompt：规则回退 + 大模型解析
# ---------------------------------------------------------------------------


def test_ai_prompt_subscription_rule_fallback(client):
    token = _admin_token(client)
    headers = _auth(token)
    prompt = "每天早上8点推送关于人工智能和机器人的英文文章，六级难度，最多3篇"

    preview = client.post("/api/v1/subscriptions/parse-prompt", json={"prompt": prompt}, headers=headers)
    assert preview.status_code == 200, preview.text
    pv = preview.json()
    assert pv["parse_source"] == "rules" and pv["parse_model"] == ""
    assert pv["frequency"] == "daily" and pv["push_time"] == "08:00"
    assert "ai" in pv["topics"] and "robotics" in pv["topics"]
    assert pv["constraints"]["levels"] == ["cet6"] and pv["constraints"]["max_items"] == 3
    assert "article" in pv["constraints"]["content_types"]

    created = client.post("/api/v1/subscriptions", json={"type": "ai_prompt", "prompt": prompt}, headers=headers)
    assert created.status_code == 201, created.text
    sub = created.json()
    assert sub["type"] == "ai_prompt" and sub["value"] == prompt
    assert sub["status"] == "active"
    assert sub["parse_source"] == "rules"
    assert sub["frequency"] == "daily" and sub["push_time"] == "08:00" and sub["push_weekday"] is None
    assert "ai" in sub["topics"] and "robotics" in sub["topics"]
    assert sub["constraints"]["levels"] == ["cet6"]
    assert sub["constraints"]["max_items"] == 3
    assert sub["name"] and len(sub["name"]) <= 120
    sub_id = sub["id"]

    # 显式 frequency / push_time / push_weekday 覆盖解析结果
    weekly = client.post(
        "/api/v1/subscriptions",
        json={
            "type": "ai_prompt",
            "value": "每周推送太空探索的视频",
            "frequency": "weekly",
            "push_time": "20:00",
            "push_weekday": 4,
        },
        headers=headers,
    )
    assert weekly.status_code == 201, weekly.text
    w = weekly.json()
    assert w["frequency"] == "weekly" and w["push_time"] == "20:00" and w["push_weekday"] == 4
    assert "space" in w["topics"] and "video" in w["constraints"]["content_types"]

    # 修改自然语言描述 → 重新解析结构化条件
    changed_prompt = "每周五晚上8点半推送关于太空探索的视频，只要英音"
    upd = client.patch(f"/api/v1/subscriptions/{sub_id}", json={"prompt": changed_prompt}, headers=headers)
    assert upd.status_code == 200, upd.text
    u = upd.json()
    assert u["value"] == changed_prompt
    assert u["frequency"] == "weekly" and u["push_weekday"] == 4 and u["push_time"] == "20:30"
    assert "space" in u["topics"]
    assert u["constraints"]["accent"] == "uk"

    # 仅改名称不触发重解析；手动改 conditions 生效
    renamed = client.patch(f"/api/v1/subscriptions/{sub_id}", json={"name": "太空视频"}, headers=headers).json()
    assert renamed["name"] == "太空视频" and renamed["value"] == changed_prompt
    manual = client.patch(
        f"/api/v1/subscriptions/{sub_id}",
        json={"conditions": {"keywords": ["Mars", "NASA"], "constraints": {"max_items": 2}}},
        headers=headers,
    ).json()
    assert manual["keywords"] == ["Mars", "NASA"] and manual["constraints"]["max_items"] == 2

    # 空描述 / 超长描述被拒绝
    assert client.post("/api/v1/subscriptions", json={"type": "ai_prompt", "prompt": "   "}, headers=headers).status_code == 422
    assert client.post("/api/v1/subscriptions", json={"type": "ai_prompt", "prompt": "a" * 2001}, headers=headers).status_code == 422
    assert client.patch(f"/api/v1/subscriptions/{sub_id}", json={"prompt": "  "}, headers=headers).status_code == 422


def test_ai_prompt_prefers_llm_and_falls_back(client, monkeypatch):
    token = _admin_token(client)
    headers = _auth(token)
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_base_url", "https://mock.local/v1")
    monkeypatch.setattr(settings, "ai_api_key", "test-key")
    monkeypatch.setattr(settings, "ai_model", "mock-model")
    monkeypatch.setattr(settings, "ai_disabled", False)

    calls: list[dict] = []
    reply = {
        "title": "AI 周报",
        "topics": ["AI", "robotics", "AI"],
        "keywords": ["large language models", "芯片"],
        "sources": ["MIT Technology Review"],
        "frequency": "weekly",
        "push_time": "7pm",
        "push_weekday": 2,
        "constraints": {"levels": ["cet6"], "max_items": 4, "exclude": ["广告"], "bad key": "x"},
    }

    def fake_chat_completion(_settings, messages, **kwargs):
        calls.append({"messages": messages, "kwargs": kwargs})
        return json.dumps(reply, ensure_ascii=False)

    monkeypatch.setattr(sub_service, "chat_completion", fake_chat_completion)

    preview = client.post(
        "/api/v1/subscriptions/parse-prompt",
        json={"prompt": "每周三晚上推送关于人工智能和机器人的文章，最多四篇，六级，不要广告"},
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    pv = preview.json()
    assert len(calls) == 1 and calls[0]["kwargs"].get("json_mode") is True
    assert pv["parse_source"] == "ai" and pv["parse_model"] == "mock-model"
    assert pv["title"] == "AI 周报"
    assert pv["topics"] == ["ai", "robotics"]
    assert pv["keywords"] == ["large language models", "芯片"]
    assert pv["sources"] == ["MIT Technology Review"]
    assert pv["frequency"] == "weekly" and pv["push_time"] == "19:00" and pv["push_weekday"] == 2
    assert pv["constraints"]["max_items"] == 4 and pv["constraints"]["levels"] == ["cet6"]
    assert "广告" in pv["constraints"]["exclude"]

    created = client.post(
        "/api/v1/subscriptions",
        json={"type": "ai_prompt", "prompt": "每周三晚上推送关于人工智能和机器人的文章"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    sub = created.json()
    assert sub["parse_source"] == "ai" and sub["parse_model"] == "mock-model"
    assert sub["name"] == "AI 周报" and sub["frequency"] == "weekly"
    assert sub["push_time"] == "19:00" and sub["push_weekday"] == 2
    assert sub["sources"] == ["MIT Technology Review"] and "robotics" in sub["topics"]

    # 模型返回非 JSON / 调用失败 → 自动回退规则解析
    monkeypatch.setattr(sub_service, "chat_completion", lambda *a, **k: "not json at all")
    fallback = client.post(
        "/api/v1/subscriptions/parse-prompt",
        json={"prompt": "每天推送 AI 新闻", "use_ai": True},
        headers=headers,
    )
    assert fallback.status_code == 200
    assert fallback.json()["parse_source"] == "rules"
    assert fallback.json()["frequency"] == "daily" and fallback.json()["push_time"] == "08:00"

    # use_ai=False 强制走规则解析（不调用模型）
    called = {"n": 0}

    def counting_chat(*_a, **_k):
        called["n"] += 1
        return json.dumps(reply)

    monkeypatch.setattr(sub_service, "chat_completion", counting_chat)
    forced = client.post(
        "/api/v1/subscriptions/parse-prompt",
        json={"prompt": "每天推送 AI 新闻", "use_ai": False},
        headers=headers,
    )
    assert forced.json()["parse_source"] == "rules" and called["n"] == 0


# ---------------------------------------------------------------------------
# 鉴权与用户隔离
# ---------------------------------------------------------------------------


def test_subscriptions_require_auth_and_are_isolated_per_user(client):
    # 未登录：所有接口 401
    client.cookies.clear()
    assert client.get("/api/v1/subscriptions").status_code == 401
    assert client.post("/api/v1/subscriptions", json={"type": "topic", "value": "AI"}).status_code == 401
    assert client.post("/api/v1/subscriptions/parse-prompt", json={"prompt": "每天推送 AI"}).status_code == 401
    assert client.get("/api/v1/subscriptions/sub_missing").status_code == 401
    assert client.get("/api/v1/subscriptions/meta").status_code == 200

    ra = _register(client, email="sub_a@example.com", nickname="Sub A")
    rb = _register(client, email="sub_b@example.com", nickname="Sub B")
    assert ra.status_code == 200 and rb.status_code == 200
    ta, tb = ra.json()["token"], rb.json()["token"]
    admin = _admin_token(client)

    created = client.post(
        "/api/v1/subscriptions",
        json={"type": "topic", "value": "climate"},
        headers=_auth(ta),
    )
    assert created.status_code == 201, created.text
    sub_id = created.json()["id"]
    prompt_sub = client.post(
        "/api/v1/subscriptions",
        json={"type": "ai_prompt", "prompt": "每天推送关于气候变化的文章"},
        headers=_auth(ta),
    )
    assert prompt_sub.status_code == 201
    prompt_id = prompt_sub.json()["id"]

    # A 能看到自己的两条订阅
    a_list = client.get("/api/v1/subscriptions", headers=_auth(ta)).json()
    assert a_list["total"] == 2 and {i["id"] for i in a_list["items"]} == {sub_id, prompt_id}

    # B 看不到、改不了、删不掉、暂停/恢复不了 A 的订阅（一律 404）
    b_list = client.get("/api/v1/subscriptions", headers=_auth(tb)).json()
    assert b_list["total"] == 0 and b_list["counts"]["total"] == 0
    for sid in (sub_id, prompt_id):
        assert client.get(f"/api/v1/subscriptions/{sid}", headers=_auth(tb)).status_code == 404
        assert client.patch(f"/api/v1/subscriptions/{sid}", json={"name": "hacked"}, headers=_auth(tb)).status_code == 404
        assert client.delete(f"/api/v1/subscriptions/{sid}", headers=_auth(tb)).status_code == 404
        assert client.post(f"/api/v1/subscriptions/{sid}/pause", headers=_auth(tb)).status_code == 404
        assert client.post(f"/api/v1/subscriptions/{sid}/resume", headers=_auth(tb)).status_code == 404

    # 管理员（默认登录态）也看不到普通用户的订阅
    admin_list = client.get("/api/v1/subscriptions", headers=_auth(admin)).json()
    assert admin_list["total"] == 0

    # B 自己创建一条，互不影响
    b_sub = client.post("/api/v1/subscriptions", json={"type": "source", "value": "TED Talks"}, headers=_auth(tb))
    assert b_sub.status_code == 201
    assert client.get("/api/v1/subscriptions", headers=_auth(ta)).json()["total"] == 2
    assert client.get("/api/v1/subscriptions", headers=_auth(tb)).json()["total"] == 1

    # A 暂停自己的订阅 → 只有 A 看到 paused
    assert client.post(f"/api/v1/subscriptions/{sub_id}/pause", headers=_auth(ta)).json()["status"] == "paused"
    assert client.get(f"/api/v1/subscriptions/{sub_id}", headers=_auth(ta)).json()["status"] == "paused"
    assert client.get(f"/api/v1/subscriptions/{sub_id}", headers=_auth(tb)).status_code == 404
    assert client.get("/api/v1/subscriptions", params={"status": "paused"}, headers=_auth(tb)).json()["total"] == 0
    assert client.get("/api/v1/subscriptions", params={"status": "active"}, headers=_auth(ta)).json()["total"] == 1

    # 清除浏览器 Cookie 后仍可用 Bearer 访问（API / 小程序场景）
    client.cookies.clear()
    assert client.get("/api/v1/subscriptions", headers=_auth(ta)).json()["total"] == 2
    assert client.get("/api/v1/subscriptions").status_code == 401
