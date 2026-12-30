from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db import get_session_factory
from app.models import Memo, MemoReview


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, email: str, nickname: str = "Tutor User") -> str:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": "secret123", "nickname": nickname})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _admin_token(client) -> str:
    from app.config import get_settings

    s = get_settings()
    r = client.post("/api/v1/auth/login", json={"identifier": s.admin_email, "password": s.admin_password})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _fake_ai(monkeypatch, reply: str = "**architecture** /ˈɑːkɪtektʃə/ n. 建筑；结构。\n\n例句：The architecture is beautiful."):
    from app.config import get_settings
    from app.services import ai as ai_service

    s = get_settings()
    monkeypatch.setattr(s, "ai_base_url", "https://ai.test/v1")
    monkeypatch.setattr(s, "ai_api_key", "sk-test-key")
    monkeypatch.setattr(s, "ai_model", "test-model")
    monkeypatch.setattr(s, "ai_disabled", False)
    calls: list[list[dict]] = []

    def fake_chat(settings, messages, **kwargs):
        calls.append(messages)
        # Scope-classifier probes (refuse mode) return JSON; normal tutor calls return the answer.
        sys_prompt = messages[0]["content"] if messages else ""
        if "english_learning" in sys_prompt:
            return '{"english_learning": false, "reason": "非英语学习问题"}'
        return reply

    monkeypatch.setattr(ai_service, "chat_completion", fake_chat)
    return calls


# ---------------------------------------------------------------- AI tutor chat


def test_ai_chat_multiturn_and_memos(client, monkeypatch):
    token = _register(client, "tutor1@example.com")
    h = _auth(token)
    calls = _fake_ai(monkeypatch)

    # 1) ask a word (no session_id → auto-create)
    first = client.post("/api/v1/ai/chat/ask", json={"message": "architecture 是什么意思"}, headers=h)
    assert first.status_code == 200, first.text
    body = first.json()
    sid = body["session_id"]
    assert body["session_id"].startswith("cs_")
    assert body["user_message"]["role"] == "user" and body["assistant_message"]["role"] == "assistant"
    assert body["refused"] is False
    assert body["assistant_message"]["content"].startswith("**architecture**")
    assert body["assistant_message"]["model"] == "test-model"
    assert len(calls) == 1
    # system prompt present, no refusal rule by default
    assert calls[0][0]["role"] == "system" and "拒绝回答" not in calls[0][0]["content"]

    # 2) follow-up in same session keeps history
    second = client.post("/api/v1/ai/chat/ask", json={"message": "Give me one more example sentence.", "session_id": sid}, headers=h)
    assert second.status_code == 200, second.text
    assert second.json()["session_id"] == sid
    assert len(calls) == 2
    assert len(calls[1]) >= 3  # system + history (user+assistant) + new user
    assert any(m["content"] == "architecture 是什么意思" for m in calls[1])

    # session list & detail
    sessions = client.get("/api/v1/ai/chat/sessions", headers=h).json()["items"]
    assert any(s["id"] == sid and s["message_count"] == 4 for s in sessions)
    detail = client.get(f"/api/v1/ai/chat/sessions/{sid}", headers=h).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]

    # 3) memo from selected answer text (source_message_id binds to the assistant message)
    assistant_id = body["assistant_message"]["id"]
    memo = client.post("/api/v1/memos", json={
        "content": "The architecture is beautiful.",
        "note": "建筑 例句",
        "tags": ["#examp", "architecture"],
        "source_message_id": assistant_id,
    }, headers=h)
    assert memo.status_code == 200, memo.text
    m = memo.json()["memo"]
    assert m["source"] == "chat" and m["source_message_id"] == assistant_id and m["source_session_id"] == sid
    assert m["tags"] == ["examp", "architecture"]

    # manual memo + tag filter + search
    manual = client.post("/api/v1/memos", json={"content": "take into account 考虑到", "tags": ["phrase"]}, headers=h).json()["memo"]
    assert manual["source"] == "manual"
    listing = client.get("/api/v1/memos", headers=h).json()
    assert listing["total"] == 2 and listing["all_total"] == 2
    assert {t["tag"] for t in listing["tags"]} == {"examp", "architecture", "phrase"}
    by_tag = client.get("/api/v1/memos", params={"tag": "phrase"}, headers=h).json()
    assert [x["id"] for x in by_tag["items"]] == [manual["id"]]
    searched = client.get("/api/v1/memos", params={"q": "beautiful"}, headers=h).json()
    assert [x["id"] for x in searched["items"]] == [memo.json()["memo"]["id"]]

    # edit + delete
    patched = client.patch(f"/api/v1/memos/{manual['id']}", json={"content": "take into account = 考虑到", "tags": ["phrase", "cet6"]}, headers=h)
    assert patched.status_code == 200 and patched.json()["memo"]["tags"] == ["phrase", "cet6"]
    deleted = client.delete(f"/api/v1/memos/{manual['id']}", headers=h)
    assert deleted.status_code == 200 and deleted.json()["ok"] is True
    assert client.get("/api/v1/memos", headers=h).json()["total"] == 1

    # delete session (memo survives)
    assert client.delete(f"/api/v1/ai/chat/sessions/{sid}", headers=h).status_code == 200
    assert client.get(f"/api/v1/ai/chat/sessions/{sid}", headers=h).status_code == 404
    assert client.get("/api/v1/memos", headers=h).json()["total"] == 1


def test_ai_chat_when_ai_not_configured_returns_error_message(client):
    token = _register(client, "tutor2@example.com")
    h = _auth(token)
    r = client.post("/api/v1/ai/chat/ask", json={"message": "hello"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["assistant_message"]["error"]
    assert "AI" in body["assistant_message"]["error"]


def test_refuse_non_english_toggle_and_scope(client, monkeypatch):
    token = _register(client, "tutor3@example.com")
    h = _auth(token)
    calls = _fake_ai(monkeypatch, reply="ok")

    # default: refuse switch is OFF (even non-English questions go to the model)
    assert client.get("/api/v1/ai/settings", headers=h).json()["refuse_non_english"] is False
    r1 = client.post("/api/v1/ai/chat/ask", json={"message": "今天天气怎么样"}, headers=h)
    assert r1.status_code == 200 and r1.json()["refused"] is False

    # enable refuse switch → non-English rejected with fixed reply, model not called
    put = client.put("/api/v1/ai/settings", json={"refuse_non_english": True}, headers=h)
    assert put.status_code == 200 and put.json()["refuse_non_english"] is True
    calls.clear()
    refused = client.post("/api/v1/ai/chat/ask", json={"message": "今天天气怎么样"}, headers=h)
    assert refused.status_code == 200
    rb = refused.json()
    assert rb["refused"] is True and rb["assistant_message"]["refused"] is True
    assert "不在英语学习范围内" in rb["assistant_message"]["content"]
    assert rb["user_message"]["kind"] == "refused"
    # only the cheap scope-classifier probe was made; no tutor answer was generated
    assert len(calls) == 1 and "english_learning" in calls[0][0]["content"]

    # English-learning questions still answered (system prompt carries the scope rule)
    calls.clear()
    english = client.post("/api/v1/ai/chat/ask", json={"message": "architecture 是什么意思"}, headers=h)
    assert english.status_code == 200 and english.json()["refused"] is False
    assert len(calls) == 1
    assert "拒绝回答" in calls[0][0]["content"] and "范围限制" in calls[0][0]["content"]

    # English sentence correction also passes (contains latin text)
    corrected = client.post("/api/v1/ai/chat/ask", json={"message": "Please correct: He go to school yesterday."}, headers=h)
    assert corrected.status_code == 200 and corrected.json()["refused"] is False

    # switch back off
    assert client.put("/api/v1/ai/settings", json={"refuse_non_english": False}, headers=h).json()["refuse_non_english"] is False


def test_refuse_flag_visible_to_admin_and_admin_can_toggle(client, monkeypatch):
    _fake_ai(monkeypatch)
    token = _register(client, "tutor4@example.com")
    h = _auth(token)
    admin_h = _auth(_admin_token(client))
    # user turns it on
    client.put("/api/v1/ai/settings", json={"refuse_non_english": True}, headers=h)

    users = client.get("/api/v1/admin/users", params={"q": "tutor4@example.com"}, headers=admin_h).json()
    target = next(u for u in users["items"] if u["email"] == "tutor4@example.com")
    assert target["refuse_non_english"] is True
    assert target["counts"]["memos"] == 0

    # admin can toggle it off
    off = client.patch(f"/api/v1/admin/users/{target['id']}", json={"refuse_non_english": False}, headers=admin_h)
    assert off.status_code == 200 and off.json()["user"]["refuse_non_english"] is False
    assert client.get("/api/v1/ai/settings", headers=h).json()["refuse_non_english"] is False

    # admin overview counts memos + refuse switches
    client.post("/api/v1/memos", json={"content": "hello memo"}, headers=h)
    ov = client.get("/api/v1/admin/overview", headers=admin_h).json()
    assert ov["memos"] >= 1
    assert "refuse_non_english_on" in ov["users"]
    users2 = client.get("/api/v1/admin/users", params={"q": "tutor4@example.com"}, headers=admin_h).json()
    t2 = next(u for u in users2["items"] if u["email"] == "tutor4@example.com")
    assert t2["counts"]["memos"] == 1


def test_ai_memo_isolation_and_validation(client, monkeypatch):
    _fake_ai(monkeypatch)
    ta = _register(client, "tutora@example.com")
    tb = _register(client, "tutorb@example.com")
    ha, hb = _auth(ta), _auth(tb)
    a_ask = client.post("/api/v1/ai/chat/ask", json={"message": "word a"}, headers=ha).json()
    a_sid = a_ask["session_id"]
    a_msg = a_ask["assistant_message"]["id"]
    a_memo = client.post("/api/v1/memos", json={"content": "A memo"}, headers=ha).json()["memo"]

    # B cannot read / delete A's session or memos, nor reference A's message
    assert client.get(f"/api/v1/ai/chat/sessions/{a_sid}", headers=hb).status_code == 404
    assert client.delete(f"/api/v1/ai/chat/sessions/{a_sid}", headers=hb).status_code == 404
    assert client.patch(f"/api/v1/memos/{a_memo['id']}", json={"content": "hack"}, headers=hb).status_code == 404
    assert client.delete(f"/api/v1/memos/{a_memo['id']}", headers=hb).status_code == 404
    assert client.post("/api/v1/memos", json={"content": "steal", "source_message_id": a_msg}, headers=hb).status_code == 404
    assert client.get("/api/v1/memos", headers=hb).json()["total"] == 0

    # validation
    assert client.post("/api/v1/ai/chat/ask", json={"message": "   "}, headers=ha).status_code == 422
    assert client.post("/api/v1/memos", json={"content": "   "}, headers=ha).status_code == 422


def test_flomo_daily_review_batch_and_mark(client):
    token = _register(client, "memo1@example.com")
    h = _auth(token)
    ids = []
    for i in range(8):
        r = client.post("/api/v1/memos", json={"content": f"memo #{i}", "tags": ["test"]}, headers=h)
        assert r.status_code == 200
        ids.append(r.json()["memo"]["id"])
    # make all memos "old" (created 3 days ago) so the recap can pick them
    db = get_session_factory()()
    try:
        old = datetime.now(timezone.utc) - timedelta(days=3)
        for m in db.query(Memo).filter(Memo.user_id > 0).all():
            m.created_at = old
        db.commit()
    finally:
        db.close()

    recap = client.get("/api/v1/memos/daily-review", headers=h).json()
    assert recap["total"] == 6  # default batch size
    assert recap["reviewed_count"] == 0 and recap["completed"] is False
    batch_ids = [m["id"] for m in recap["items"]]
    assert len(set(batch_ids)) == 6

    # second call reuses the same daily batch
    recap2 = client.get("/api/v1/memos/daily-review", headers=h).json()
    assert [m["id"] for m in recap2["items"]] == batch_ids

    # mark 5 of 6 reviewed -> not completed yet, then last -> completed
    for mid in batch_ids[:5]:
        st = client.post(f"/api/v1/memos/{mid}/review-marked", headers=h).json()
        assert st["reviewed_count"] >= 1
    assert st["completed"] is False
    final = client.post(f"/api/v1/memos/{batch_ids[5]}/review-marked", headers=h).json()
    assert final["completed"] is True and final["completed_at"]

    # review_count / last_reviewed_at updated
    db = get_session_factory()()
    try:
        memo = db.get(Memo, batch_ids[0])
        assert memo.review_count == 1 and memo.last_reviewed_at is not None
        row = db.query(MemoReview).filter(MemoReview.review_date == final["review_date"]).first()
        assert row is not None and row.completed_at is not None
    finally:
        db.close()

    stats = client.get("/api/v1/memos/stats", headers=h).json()
    assert stats["total"] == 8 and stats["reviewed_today"] >= 6

    # 次日会重新挑一批：今天已完成的那批都算「已回顾」，剩下 2 条未回顾排在最前。
    # 用 fetch limit 固定为 2，并用「新建一个次日日期」避免与真实日期冲突。
    import app.services.tutor as _t

    trick_day = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
    orig_today = _t._today_str
    try:
        _t._today_str = lambda user: trick_day
        next_day = client.get("/api/v1/memos/daily-review", params={"limit": 2}, headers=h).json()
    finally:
        _t._today_str = orig_today
    assert next_day["total"] == 2, next_day["total"]
    assert {m["content"] for m in next_day["items"]} == {"memo #6", "memo #7"}


def test_daily_review_prefers_unreviewed_oldest_and_skips_fresh(client):
    token = _register(client, "memo2@example.com")
    h = _auth(token)
    r1 = client.post("/api/v1/memos", json={"content": "old one"}, headers=h).json()["memo"]
    r2 = client.post("/api/v1/memos", json={"content": "old two"}, headers=h).json()["memo"]
    client.post("/api/v1/memos", json={"content": "brand new today"}, headers=h)
    db = get_session_factory()()
    try:
        old = datetime.now(timezone.utc) - timedelta(days=5)
        for mid in (r1["id"], r2["id"]):
            m = db.get(Memo, mid)
            m.created_at = old
        db.commit()
    finally:
        db.close()
    recap = client.get("/api/v1/memos/daily-review", headers=h).json()
    contents = [m["content"] for m in recap["items"]]
    assert "brand new today" not in contents
    assert set(contents) == {"old one", "old two"}
