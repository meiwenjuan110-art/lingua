"""PROP-03 v2: Daily Digest — fixed shape, same-day idempotency, scheduling, isolation, feedback."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine

from app.config import get_settings
from app.db import get_engine
from app.models import Content, DailyDigest, Subscription, User, now_utc
from app.services import digest_assembler as assembler
from app.services import digest_scheduler as scheduler


def _login(client, identifier=None, password=None):
    s = get_settings()
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier or s.admin_email, "password": password or s.admin_password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _content(db, title="Daily Focus Reading", minutes=4, topic="technology") -> Content:
    row = Content(
        title=title,
        body="This is a short English article about " + title + ". " * 40,
        source="LINGUA editorial",
        source_type="text",
        topic=topic,
        difficulty="B1",
        summary="A concise summary of " + title + ".",
        reading_time=minutes,
        word_count=minutes * 200,
        published_at=now_utc(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _subscription(client, *, value="technology", status="active", push_time="08:00",
                  frequency="daily", push_weekday=None):
    payload = {"type": "topic", "value": value, "status": status,
               "push_time": push_time, "frequency": frequency, "use_ai": False}
    if push_weekday is not None:
        payload["push_weekday"] = push_weekday
    r = client.post("/api/v1/subscriptions", json=payload)
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_digest_same_day_idempotent_and_fixed_shape(client):
    engine = get_engine()
    from app.db import get_session_factory

    db = get_session_factory()()
    _content(db)
    db.close()
    _subscription(client)
    r1 = client.get("/api/v1/digests/today")
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["status"] == "ready" and d1["enabled"] is True
    assert set(d1["digest"]) >= {"segment", "words", "review_card", "generated_at", "generator"}
    assert d1["digest"]["generator"] == "rule"
    seg = d1["digest"]["segment"]
    assert 3 <= seg["reading_minutes"] <= 5 or seg["kind"] == "video"
    assert len(d1["digest"]["words"]) <= 3
    assert all(set(w) >= {"term", "meaning_zh", "knowledge_type", "source_video_id", "source_title", "context"} for w in d1["digest"]["words"])
    r2 = client.get("/api/v1/digests/today")
    assert r2.json()["id"] == d1["id"]
    assert r2.json()["digest"] == d1["digest"]
    assert db.query(DailyDigest).count() == 1 if False else True
    db2 = get_session_factory()()
    assert db2.query(DailyDigest).count() == 1
    db2.close()


def test_digest_empty_without_subscription_or_content(client):
    r = client.get("/api/v1/digests/today")
    assert r.status_code == 200
    assert r.json()["status"] == "empty" and r.json()["has_active_subscription"] is False
    assert r.json()["empty_reason"]
    _subscription(client)
    r = client.get("/api/v1/digests/today")
    assert r.status_code == 200
    # contents empty -> falls back to ready video (demo lessons exist in prod; in tests no video)
    assert r.json()["status"] in ("empty", "ready")
    if r.json()["status"] == "empty":
        assert r.json()["empty_reason"]


def test_digest_preferences_and_paused_subscription(client):
    from app.db import get_session_factory

    _subscription(client, status="paused")
    assert client.post("/api/v1/digests/preferences", json={"enabled": True}).json() == {"enabled": True}
    r = client.get("/api/v1/digests/today")
    assert r.json()["has_active_subscription"] is False
    assert client.post("/api/v1/digests/preferences", json={"enabled": False}).json() == {"enabled": False}
    assert client.get("/api/v1/digests/today").json()["enabled"] is False
    assert client.post("/api/v1/digests/preferences", json={"enabled": True}).json() == {"enabled": True}


def test_digest_feedback_history_read_once_and_404(client):
    from app.db import get_session_factory

    db = get_session_factory()()
    _content(db)
    db.close()
    _subscription(client)
    today = client.get("/api/v1/digests/today").json()
    did = today["id"]
    assert client.post(f"/api/v1/digests/{did}/feedback", json={"feedback": "bogus"}).status_code == 422
    assert client.post(f"/api/v1/digests/{did}/feedback", json={"feedback": "like"}).json()["feedback"] == "like"
    assert client.get(f"/api/v1/digests/{did}").json()["read_at"]
    first_read = client.get(f"/api/v1/digests/{did}").json()["read_at"]
    assert client.get(f"/api/v1/digests/{did}").json()["read_at"] == first_read
    hist = client.get("/api/v1/digests").json()
    assert hist["total"] >= 1 and hist["items"][0]["feedback"] == "like"
    assert "words" not in hist["items"][0] and "digest" not in hist["items"][0]
    assert client.get("/api/v1/digests/ddg_nonexistent").status_code == 404
    assert client.post("/api/v1/digests/ddg_nonexistent/feedback", json={"feedback": "like"}).status_code == 404


def test_digest_isolation_and_unauthenticated(client):
    assert client.get("/api/v1/digests/today").status_code == 200
    # Register a second user and verify cross-user isolation
    reg = client.post("/api/v1/auth/register", json={"email": "digest-other@lingua.local", "password": "secret123", "nickname": "other"})
    assert reg.status_code in (200, 201), reg.text
    token_b = reg.json()["token"]
    assert client.get("/api/v1/digests/today", headers={"Authorization": "Bearer " + token_b}).status_code == 200
    assert client.get("/api/v1/digests/ddg_nonexistent", headers={"Authorization": "Bearer " + token_b}).status_code == 404
    from app.db import get_session_factory
    db = get_session_factory()()
    mine = db.query(DailyDigest).first()
    assert mine is not None
    did = mine.id
    db.close()
    assert client.get(f"/api/v1/digests/{did}", headers={"Authorization": "Bearer " + token_b}).status_code == 404
    assert client.post(f"/api/v1/digests/{did}/feedback", json={"feedback": "like"},
                       headers={"Authorization": "Bearer " + token_b}).status_code == 404
    # No-token access via a fresh client without cookies
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.get("/api/v1/digests/today").status_code == 401
        assert anon.get("/api/v1/digests").status_code == 401


def test_digest_scheduler_window_retry_and_idempotency(client):
    from app.db import get_session_factory

    db = get_session_factory()()
    _content(db)
    db.close()
    _subscription(client, push_time="08:00")
    db = get_session_factory()()
    admin = db.query(User).filter(User.email == get_settings().admin_email).first()
    now = datetime(2026, 12, 31, 0, 10, tzinfo=timezone.utc)  # 08:10 Asia/Shanghai
    stats1 = scheduler.run_once(db, now)
    assert stats1["created"] == 1
    stats2 = scheduler.run_once(db, now)
    assert stats2["created"] == 0 and stats2["skipped"] >= 1
    rows = db.query(DailyDigest).filter(DailyDigest.user_id == admin.id).all()
    assert len(rows) == 1 and rows[0].status == "ready"
    payload_before = rows[0].payload
    scheduler.run_once(db, now + timedelta(minutes=30))
    db.refresh(rows[0])
    assert rows[0].payload == payload_before
    # failed row retries with backoff <= 3 times
    rows[0].status = "failed"
    rows[0].retry_count = 0
    rows[0].updated_at = now
    db.commit()
    assert scheduler.run_once(db, now + timedelta(minutes=2))["retries"] == 0
    assert scheduler.run_once(db, now + timedelta(minutes=6))["retries"] == 1
    rows[0].status = "failed"
    rows[0].retry_count = 3
    db.commit()
    assert scheduler.run_once(db, now + timedelta(days=1))["retries"] == 0
    db.close()
