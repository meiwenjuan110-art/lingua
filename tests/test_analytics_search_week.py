from __future__ import annotations

from datetime import datetime, timezone

from app.db import get_session_factory
from app.models import AppEvent, JourneySession, ReviewAttempt, Video


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, email: str) -> str:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": "secret123"})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _seed_videos(db_session):
    """Insert a handful of ready videos with facets (demo / shared / series / difficulty)."""
    rows = [
        ("v_geo1", "第1集：什么是地理", "crash-course-geography", "Crash Course Geography", 1, True, True, 600000, 55, "l3"),
        ("v_geo2", "第2集：什么是火山", "crash-course-geography", "Crash Course Geography", 2, True, True, 720000, 70, "l4"),
        ("v_psy1", "心理学导论", "discovering-psychology", "探索心理学", 1, True, True, 300000, 30, "l1"),
        ("v_mine", "我的私有精听课", None, None, None, False, False, 1800000, 45, "l2"),
    ]
    for vid, title, sid, stitle, order, demo, shared, dur, score, level in rows:
        db_session.add(Video(
            id=vid, title=title, status="ready", source_type="demo" if demo else "upload",
            input_mode="bilingual", is_demo=demo, is_shared=shared, shared_approved=shared,
            series_id=sid, series_title=stitle, series_order=order, duration_ms=dur,
            difficulty_score=score, difficulty_level=level, sentences_count=3,
        ))
    db_session.commit()


def test_search_filters_facets_cursor_and_series(client):
    token = _register(client, "search@example.com")
    h = _auth(token)
    db = get_session_factory()()
    try:
        _seed_videos(db)
    finally:
        db.close()

    # full list, newest / default sort
    full = client.get("/api/v1/videos/search", headers=h).json()
    assert full["total"] == 4
    assert {it["id"] for it in full["items"]} == {"v_geo1", "v_geo2", "v_psy1", "v_mine"}
    assert full["facets"]["difficulty"]["l3"] == 1
    assert any(s["id"] == "crash-course-geography" and s["count"] == 2 for s in full["facets"]["series"])

    # keyword search (Chinese alias for series) + series filter
    q = client.get("/api/v1/videos/search", params={"q": "地理 地理学"}, headers=h).json()
    assert q["total"] >= 2 and all(it["series_id"] == "crash-course-geography" for it in q["items"])
    s = client.get("/api/v1/videos/search", params={"series": "discovering-psychology"}, headers=h).json()
    assert s["total"] == 1 and s["items"][0]["id"] == "v_psy1"

    # difficulty filter by key and by label
    l4 = client.get("/api/v1/videos/search", params={"level": "l4"}, headers=h).json()
    assert l4["total"] == 1 and l4["items"][0]["id"] == "v_geo2" and l4["items"][0]["difficulty"]["score"] == 70
    l1 = client.get("/api/v1/videos/search", params={"level": "入门"}, headers=h).json()
    assert l1["total"] == 1 and l1["items"][0]["id"] == "v_psy1"

    # duration buckets
    short = client.get("/api/v1/videos/search", params={"duration": "short"}, headers=h).json()
    assert {it["id"] for it in short["items"]} == {"v_psy1", "v_geo1"}
    long = client.get("/api/v1/videos/search", params={"duration": "long"}, headers=h).json()
    assert long["total"] == 1 and long["items"][0]["id"] == "v_mine"

    # cursor pagination
    page1 = client.get("/api/v1/videos/search", params={"limit": 2}, headers=h).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"] == "2"
    page2 = client.get("/api/v1/videos/search", params={"limit": 2, "cursor": page1["next_cursor"]}, headers=h).json()
    assert len(page2["items"]) == 2 and page2["next_cursor"] is None
    assert {it["id"] for it in page1["items"]} | {it["id"] for it in page2["items"]} == {"v_geo1", "v_geo2", "v_psy1", "v_mine"}

    # sort by difficulty
    asc = client.get("/api/v1/videos/search", params={"sort": "difficulty_asc"}, headers=h).json()
    scores = [it["difficulty"]["score"] for it in asc["items"]]
    assert scores == sorted(scores)

    # legacy /videos endpoint also accepts q / level / duration / series
    legacy = client.get("/api/v1/videos", params={"q": "火山"}, headers=h).json()
    assert [it["id"] for it in legacy["items"]] == ["v_geo2"]
    legacy_level = client.get("/api/v1/videos", params={"level": "l1"}, headers=h).json()
    assert [it["id"] for it in legacy_level["items"]] == ["v_psy1"]

    # search event logged
    db = get_session_factory()()
    try:
        names = [e.name for e in db.query(AppEvent).all()]
    finally:
        db.close()
    assert "search_used" in names
    assert "search_used" in names


def test_series_endpoint(client):
    token = _register(client, "series@example.com")
    h = _auth(token)
    db = get_session_factory()()
    try:
        _seed_videos(db)
    finally:
        db.close()
    resp = client.get("/api/v1/series", headers=h).json()
    ids = {s["id"]: s for s in resp["items"]}
    assert ids["crash-course-geography"]["episode_count"] == 2 and ids["crash-course-geography"]["ready_count"] == 2
    assert ids["crash-course-geography"]["total_duration_ms"] == 1320000
    assert ids["crash-course-geography"]["first_episode_id"] == "v_geo1"
    assert ids["discovering-psychology"]["difficulty"]["level"] == "l1"


def test_home_summary_and_weekly_report(client):
    token = _register(client, "home@example.com")
    h = _auth(token)
    db = get_session_factory()()
    try:
        _seed_videos(db)
        # an active journey + a completed one in the past
        db.add(JourneySession(id="j_active", user_id=2, video_id="v_geo1", level="cet4", levels=["cet4"], status="active", stage="listening", total_words=5))
        db.add(JourneySession(id="j_done", user_id=2, video_id="v_psy1", level="cet4", levels=["cet4"], status="completed", stage="done", total_words=3, completed_at=datetime.now(timezone.utc)))
        db.commit()
    finally:
        db.close()

    # add wordbook + review to have data for the report
    entry = client.post("/api/v1/wordbook", json={"term": "summaryword", "meaning_zh": "摘要"}, headers=h).json()["entry"]
    client.post("/api/v1/review/attempts", json={"entry_id": entry["id"], "rating": "good"}, headers=h)
    client.get("/api/v1/videos/v_geo1", headers=h)

    home = client.get("/api/v1/home/summary", headers=h).json()
    assert home["continue_learning"]["session"]["id"] == "j_active"
    assert home["continue_learning"]["video"]["id"] == "v_geo1"
    assert home["continue_learning"]["label"] == "继续学习"
    assert home["today_review"]["plan_date"]
    assert home["review_cta"]["href"] == "#/review"
    assert home["today_review"]["recommended_new_count"] >= 0

    report = client.get("/api/v1/reports/weekly", headers=h).json()
    assert report["summary"]["journeys_completed"] == 1
    assert report["summary"]["review_attempts"] == 1
    assert report["summary"]["review_accuracy"] == 1.0
    assert report["summary"]["words_added"] == 1
    assert len(report["days"]) == 7
    assert any(d["journeys"] >= 1 for d in report["days"])
    assert any(d["reviews"] >= 1 for d in report["days"])
    assert report["wordbook"]["total"] == 1
    assert report["today_review"]["plan_date"] == home["today_review"]["plan_date"]


def test_events_analytics_and_admin_summary(client):
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@lingua.local", "password": "lingua123456"},
    )
    assert admin_login.status_code == 200
    admin_h = _auth(admin_login.json()["token"])
    token = _register(client, "events@example.com")
    h = _auth(token)

    # client batch events + share tracking
    r = client.post("/api/v1/events", json={"events": [
        {"name": "page_view", "screen": "home", "props": {"from": "qr"}},
        {"name": "search_used", "screen": "library", "props": {"q": "地理"}},
        {"name": "", "screen": "x"},
    ]}, headers=h)
    assert r.status_code == 200 and r.json()["accepted"] == 2

    share = client.post("/api/v1/share/track", json={"channel": "qr", "target": "v_geo1"})
    assert share.status_code == 200 and share.json()["ok"] is True

    # non-admin cannot read the dashboard
    assert client.get("/api/v1/events/summary", headers=h).status_code == 403

    # admin dashboard aggregates events, active users, funnel
    summary = client.get("/api/v1/events/summary", params={"days": 7}, headers=admin_h).json()
    assert summary["window_days"] == 7
    assert summary["events"].get("page_view", 0) >= 1
    assert summary["events"].get("search_used", 0) >= 1
    assert summary["events"].get("share_opened", 0) >= 1
    assert summary["overview"]["users_total"] >= 2
    assert len(summary["active"]["days"]) == 7
    assert summary["active"]["total_active_users"] >= 1
    steps = {s["step"]: s for s in summary["funnel"]["steps"]}
    assert "video_opened" in steps and "review_started" in steps
    assert steps["video_opened"]["users"] >= 0


def test_share_landing_public_and_private_guard(client):
    admin_login = client.post("/api/v1/auth/login", json={"identifier": "admin@lingua.local", "password": "lingua123456"})
    h_admin = _auth(admin_login.json()["token"])
    db = get_session_factory()()
    try:
        _seed_videos(db)
    finally:
        db.close()
    # demo/shared lesson is publicly shareable without auth
    client.cookies.clear()
    pub = client.get("/api/v1/share/lesson/v_geo1")
    assert pub.status_code == 200
    body = pub.json()
    assert body["video"]["id"] == "v_geo1" and body["share_url"] == "/s/v_geo1"
    # private lesson is not exposed
    priv = client.get("/api/v1/share/lesson/v_mine")
    assert priv.status_code == 404
    # unknown lesson -> 404
    assert client.get("/api/v1/share/lesson/nope").status_code == 404

    # share landing page HTML route is served by the SPA fallback (front-end landing)
    page = client.get("/s/v_geo1")
    assert page.status_code == 200 and "LINGUA" in page.text
