from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.db import get_session_factory
from app.models import ReviewState, WordbookEntry


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, email: str, nickname: str = "SRS User") -> str:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": "secret123", "nickname": nickname})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _add_entries(client, headers: dict, terms: list[str]) -> list[int]:
    ids: list[int] = []
    for term in terms:
        r = client.post(
            "/api/v1/wordbook",
            json={"term": term, "item_type": "word", "meaning_zh": f"{term} 的中文释义", "ipa": "/test/"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        entry = r.json()["entry"]
        ids.append(entry["id"])
        assert "review" in entry and entry["review"]["learning_state"] == "new"
    return ids


def test_review_prefs_and_daily_plan_include_new_words(client):
    token = _register(client, "srs1@example.com")
    h = _auth(token)
    entries = _add_entries(client, h, ["alpha", "beta", "gamma"])

    # default prefs: 10 new words/day, review first
    settings = client.get("/api/v1/review/settings", headers=h).json()
    assert settings["prefs"]["daily_new_target"] == 10
    assert settings["prefs"]["new_word_policy"] == "review_first"

    # daily plan: 3 new words available, suggested count follows the plan
    plan = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan["due_total"] == 0 and plan["recommended_new_count"] == 3
    assert plan["new_available"] == 3 and plan["plan_date"]
    assert "建议学习" in plan["reason"]
    assert plan["due_preview"] == []

    # change daily new target to 1 -> plan shrinks
    put = client.put("/api/v1/review/settings", json={"daily_new_target": 1}, headers=h)
    assert put.status_code == 200 and put.json()["prefs"]["daily_new_target"] == 1
    plan2 = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan2["recommended_new_count"] == 1

    # pause_new -> no new words recommended, reason explains
    client.put("/api/v1/review/settings", json={"new_word_policy": "pause_new", "daily_new_target": 10}, headers=h)
    plan3 = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan3["recommended_new_count"] == 0 and "暂停新词" in plan3["reason"]

    # restore and start a session -> queue = new words
    client.put("/api/v1/review/settings", json={"new_word_policy": "review_first"}, headers=h)
    session = client.post("/api/v1/review/sessions", json={"mode": "text", "include_new": True}, headers=h)
    assert session.status_code == 200, session.text
    body = session.json()
    assert body["status"] == "active" and body["total"] == 3
    assert body["current"]["entry"]["id"] == entries[0]
    assert body["items"][0]["is_current"] is True


def test_review_session_ratings_update_srs_and_complete(client):
    token = _register(client, "srs2@example.com")
    h = _auth(token)
    ids = _add_entries(client, h, ["delta", "epsilon"])

    session = client.post("/api/v1/review/sessions", json={"mode": "text", "limit": 2}, headers=h).json()
    sid = session["session_id"]
    first = ids[0]

    # rating "again": lapse, due again in ~10 minutes (same day re-review)
    r1 = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": first, "rating": "again", "mode": "audio"}, headers=h)
    assert r1.status_code == 200, r1.text
    p1 = r1.json()
    assert p1["completed"] is False
    assert p1["review_state"]["learning_state"] == "learning"
    assert p1["review_state"]["lapses"] == 1
    assert p1["review_state"]["interval_days"] == 0
    assert p1["review_state"]["mode_confidence"]["audio"] == 0.0
    assert p1["attempt"]["rating"] == "again" and p1["attempt"]["mode"] == "audio"
    due = datetime.fromisoformat(p1["review_state"]["next_due_at"])
    assert due - datetime.now(timezone.utc) < timedelta(minutes=15)

    # rating "good" on the second word: interval 1 day, state reviewing
    r2 = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[1], "rating": "good"}, headers=h)
    assert r2.status_code == 200, r2.text
    p2 = r2.json()
    assert p2["completed"] is True
    assert p2["review_state"]["interval_days"] == 1
    assert p2["review_state"]["learning_state"] == "reviewing"
    assert p2["session"]["status"] == "completed"
    assert p2["session"]["remaining"] == 0

    # completed session rejects further attempts
    again = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[0], "rating": "good"}, headers=h)
    assert again.status_code == 409

    # schedule shows the reviewed word due tomorrow
    sched = client.get("/api/v1/review/schedule", headers=h).json()
    assert any(item["entry"]["id"] == ids[1] for item in sched["items"])
    assert sched["days"][0]["count"] >= 1

    # wordbook list carries the live review state + due count
    wb = client.get("/api/v1/wordbook", headers=h).json()
    by_id = {item["id"]: item for item in wb["items"]}
    assert by_id[ids[1]]["review"]["learning_state"] == "reviewing"
    assert wb["counts"]["due"] >= 0

    # stats aggregate
    stats = client.get("/api/v1/review/stats", headers=h).json()
    assert stats["entries_total"] == 2
    assert stats["attempts_total"] == 2
    assert stats["states"]["reviewing"] == 1 and stats["states"]["learning"] == 1
    assert len(stats["weekly"]) == 7


def test_review_idempotency_and_resume(client):
    token = _register(client, "srs3@example.com")
    h = _auth(token)
    ids = _add_entries(client, h, ["zeta"])
    session = client.post("/api/v1/review/sessions", json={"mode": "sentence"}, headers=h).json()
    sid = session["session_id"]
    key = "idem-key-123"
    first = client.post(
        f"/api/v1/review/sessions/{sid}/attempts",
        json={"entry_id": ids[0], "rating": "good", "mode": "sentence"},
        headers={**h, "Idempotency-Key": key},
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/v1/review/sessions/{sid}/attempts",
        json={"entry_id": ids[0], "rating": "good", "mode": "sentence"},
        headers={**h, "Idempotency-Key": key},
    )
    assert second.status_code == 200 and second.json().get("idempotent") is True
    assert second.json()["attempt"]["id"] == first.json()["attempt"]["id"]
    # only one attempt recorded
    stats = client.get("/api/v1/review/stats", headers=h).json()
    assert stats["attempts_total"] == 1

    # quick review outside a session (wordbook card)
    quick = client.post("/api/v1/review/attempts", json={"entry_id": ids[0], "rating": "hard", "mode": "audio"}, headers=h)
    assert quick.status_code == 200 and quick.json()["review_state"]["learning_state"] == "learning"
    assert client.get("/api/v1/review/stats", headers=h).json()["attempts_total"] == 2


def test_review_user_isolation_and_validation(client):
    t_a = _register(client, "srsa@example.com")
    t_b = _register(client, "srsb@example.com")
    ha, hb = _auth(t_a), _auth(t_b)
    ids = _add_entries(client, ha, ["isolated"])
    session = client.post("/api/v1/review/sessions", json={"mode": "text"}, headers=ha).json()
    sid = session["session_id"]

    # B cannot see A's session / plan / answer A's word
    assert client.get(f"/api/v1/review/sessions/{sid}", headers=hb).status_code == 404
    assert client.get("/api/v1/review/daily-plan", headers=hb).json()["due_total"] == 0
    assert client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[0], "rating": "good"}, headers=hb).status_code == 404
    assert client.post("/api/v1/review/attempts", json={"entry_id": ids[0], "rating": "good"}, headers=hb).status_code == 404

    # bad rating / invalid mode rejected by schema
    assert client.post("/api/v1/review/sessions", json={"mode": "video"}, headers=ha).status_code == 422
    assert client.post("/api/v1/review/attempts", json={"entry_id": ids[0], "rating": "meh"}, headers=ha).status_code == 422

    # start with no due items -> 409
    assert client.post("/api/v1/review/sessions", json={"mode": "text"}, headers=hb).status_code == 409


def test_mastered_interval_and_mirror_to_wordbook(client):
    token = _register(client, "srs4@example.com")
    h = _auth(token)
    ids = _add_entries(client, h, ["mirror"])
    db = get_session_factory()()
    try:
        entry = db.get(WordbookEntry, ids[0])
        st = db.query(ReviewState).filter(ReviewState.entry_id == entry.id).first()
        assert st is not None
        # simulate a long-running successful review: mark mastered via wordbook PATCH
        patched = client.patch(f"/api/v1/wordbook/{ids[0]}", json={"status": "mastered"}, headers=h)
        assert patched.status_code == 200, patched.text
        db.expire_all()
        st = db.query(ReviewState).filter(ReviewState.entry_id == ids[0]).first()
        assert st.learning_state == "mastered"
        due = st.next_due_at
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        assert due > datetime.now(timezone.utc) + timedelta(days=30)
        # the entry's review is no longer due today
        plan = client.get("/api/v1/review/daily-plan", headers=h).json()
        assert plan["due_total"] == 0
    finally:
        db.close()


def test_review_session_accepts_any_order_and_idempotent(client):
    token = _register(client, "srs3@example.com")
    h = _auth(token)
    ids = _add_entries(client, h, ["zeta", "eta"])
    session = client.post("/api/v1/review/sessions", json={"mode": "text", "limit": 2}, headers=h).json()
    sid = session["session_id"]

    # answer the SECOND entry first -> accepted (任意顺序)
    r2 = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[1], "rating": "good"}, headers=h)
    assert r2.status_code == 200, r2.text
    assert r2.json()["completed"] is False
    # replay same entry -> idempotent (already_answered), not double-counted
    r2b = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[1], "rating": "good"}, headers=h)
    assert r2b.status_code == 200 and r2b.json().get("already_answered") is True
    # first entry still answerable, completes the session
    r1 = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": ids[0], "rating": "good"}, headers=h)
    assert r1.status_code == 200 and r1.json()["completed"] is True
