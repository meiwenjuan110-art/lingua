from __future__ import annotations

import time

from app.config import get_settings


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, **payload):
    payload.setdefault("password", "secret123")
    resp = client.post("/api/v1/auth/register", json=payload)
    return resp


def _login(client, identifier: str, password: str):
    return client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


def _admin_token(client) -> str:
    s = get_settings()
    resp = _login(client, s.admin_email, s.admin_password)
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def test_register_login_email_phone_logout_and_change_password(client):
    # Email registration + login
    r = _register(client, email="Alice@Example.com", nickname="Alice", phone="13800138001")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"] and body["user"]["role"] == "user"
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["phone"] == "13800138001"
    token = body["token"]
    me = client.get("/api/v1/auth/me", headers=_auth(token))
    assert me.status_code == 200 and me.json()["user"]["nickname"] == "Alice"

    # Duplicate email / phone are rejected; bad password/format rejected
    assert _register(client, email="alice@example.com").status_code == 409
    assert _register(client, phone="13800138001").status_code == 409
    assert client.post("/api/v1/auth/register", json={"email": "bad", "password": "secret123"}).status_code == 422
    assert client.post("/api/v1/auth/register", json={"email": "weak@example.com", "password": "123"}).status_code == 422

    # Phone login works; wrong password rejected
    login = _login(client, "13800138001", "secret123")
    assert login.status_code == 200 and login.json()["user"]["email"] == "alice@example.com"
    assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "nobody@example.com", "secret123").status_code == 401

    # Change password requires old password, keeps current token, revokes other tokens
    token2 = login.json()["token"]
    bad = client.post("/api/v1/auth/change-password", json={"old_password": "nope", "new_password": "newsecret"}, headers=_auth(token))
    assert bad.status_code == 400
    ok = client.post("/api/v1/auth/change-password", json={"old_password": "secret123", "new_password": "newsecret"}, headers=_auth(token))
    assert ok.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(token2)).status_code == 401
    assert _login(client, "alice@example.com", "secret123").status_code == 401
    assert _login(client, "alice@example.com", "newsecret").status_code == 200

    # Logout revokes the token
    out = client.post("/api/v1/auth/logout", headers=_auth(token))
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_wechat_login_mock_and_unconfigured(client, monkeypatch):
    from app.services import auth_service

    s = get_settings()
    monkeypatch.setattr(s, "wechat_app_id", "")
    monkeypatch.setattr(s, "wechat_app_secret", "")
    unconfigured = client.post("/api/v1/auth/wechat/login", json={"code": "mock-code"})
    assert unconfigured.status_code == 503 and "WECHAT_APP_ID" in unconfigured.json()["detail"]

    monkeypatch.setattr(s, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(s, "wechat_app_secret", "wx-secret")
    monkeypatch.setattr(auth_service, "wechat_code2session", lambda code, settings=None: {"openid": "openid_demo_1", "unionid": "union_demo_1"})
    first = client.post("/api/v1/auth/wechat/login", json={"code": "wx-code-1", "nickname": "微信同学"})
    assert first.status_code == 200, first.text
    u1 = first.json()["user"]
    assert u1["wechat_bound"] is True and u1["nickname"] == "微信同学"
    second = client.post("/api/v1/auth/wechat/login", json={"code": "wx-code-2"})
    assert second.status_code == 200 and second.json()["user"]["id"] == u1["id"]
    # WeChat-only account can set an initial password (no old password required) then use email/phone login? no email; just verify change-password works.
    ch = client.post(
        "/api/v1/auth/change-password",
        json={"new_password": "wxpass123"},
        headers=_auth(first.json()["token"]),
    )
    assert ch.status_code == 200


def test_user_isolation_wordbook_journey_video_admin_and_media(client, sample_media):
    admin = _admin_token(client)
    r_a = _register(client, email="usera@example.com", phone="13900000001", nickname="User A")
    r_b = _register(client, email="userb@example.com", phone="13900000002", nickname="User B")
    assert r_a.status_code == 200 and r_b.status_code == 200
    a = r_a.json()
    b = r_b.json()
    ta, tb = a["token"], b["token"]

    # Unauthenticated API rejects (force no cookie by clearing session cookie first)
    client.cookies.clear()
    assert client.get("/api/v1/videos").status_code == 401
    assert client.get("/api/v1/wordbook").status_code == 401
    assert client.get("/api/v1/stats").status_code == 401

    # User A uploads a private video (sync pipeline in tests)
    with open(sample_media["video"], "rb") as vf:
        up = client.post(
            "/api/v1/videos/upload",
            data={"subtitle_mode": "bilingual", "title": "A 的私有课程"},
            files={"file": ("sample.mp4", vf.read(), "video/mp4"), "subtitles_bilingual": ("b.srt", sample_media["srt"], "text/plain")},
            headers=_auth(ta),
        )
    assert up.status_code == 202, up.text
    vid = up.json()["video_id"]
    detail_a = client.get(f"/api/v1/videos/{vid}", headers=_auth(ta))
    assert detail_a.status_code == 200 and detail_a.json()["video"]["status"] == "ready"
    words = detail_a.json()["words"]
    assert words
    wid = words[0]["id"]

    # A adds a word to wordbook and starts a journey
    add = client.post("/api/v1/videos/{}/wordbook".format(vid), json={"word_ids": [wid]}, headers=_auth(ta))
    assert add.status_code == 200 and add.json()["added"] == 1
    entry_id = add.json()["entries"][0]["id"]
    wb_a = client.get("/api/v1/wordbook", headers=_auth(ta)).json()
    assert wb_a["counts"]["total"] == 1
    journey = client.post(f"/api/v1/videos/{vid}/journey", json={"level": "cet4", "limit": 2}, headers=_auth(ta))
    assert journey.status_code == 200, journey.text
    sid = journey.json()["session_id"]

    # B cannot see A's video, wordbook entry, journey or stats
    vids_b = client.get("/api/v1/videos", headers=_auth(tb)).json()["items"]
    assert all(v["id"] != vid for v in vids_b)
    assert all(v["is_demo"] for v in vids_b)  # only public demo lessons can appear
    assert client.get(f"/api/v1/videos/{vid}", headers=_auth(tb)).status_code == 404
    assert client.post(f"/api/v1/videos/{vid}/journey", json={"level": "cet4"}, headers=_auth(tb)).status_code == 404
    assert client.get("/api/v1/wordbook", headers=_auth(tb)).json()["counts"]["total"] == 0
    assert client.patch(f"/api/v1/wordbook/{entry_id}", json={"status": "learning"}, headers=_auth(tb)).status_code == 404
    assert client.delete(f"/api/v1/wordbook/{entry_id}", headers=_auth(tb)).status_code == 404
    assert client.get(f"/api/v1/journey/{sid}", headers=_auth(tb)).status_code == 404
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "listening"}, headers=_auth(tb)).status_code == 404
    stats_a = client.get("/api/v1/stats", headers=_auth(ta)).json()
    stats_b = client.get("/api/v1/stats", headers=_auth(tb)).json()
    assert stats_a["wordbook"]["total"] == 1 and stats_b["wordbook"]["total"] == 0
    assert any(v["id"] == vid for v in []) or stats_a["videos"] >= 1

    # A's session isolated from admin too (admin's library does not include A's private video unless admin uses admin panel)
    # Private media requires auth + ownership; demo media stays public
    media_url = f"/media/videos/{vid}/video.mp4"
    clip_url = detail_a.json()["sentences"][0]["clip_url"]
    client.cookies.clear()
    assert client.get(media_url).status_code == 401
    assert client.get(media_url, headers=_auth(tb)).status_code == 404
    assert client.get(clip_url, headers=_auth(tb)).status_code == 404
    ok = client.get(media_url, headers=_auth(ta))
    assert ok.status_code == 200 and len(ok.content) > 500
    ok_q = client.get(media_url, params={"access_token": ta})
    assert ok_q.status_code == 200
    seed_file = get_settings().media_path / "seed" / "public-test.txt"
    seed_file.parent.mkdir(parents=True, exist_ok=True)
    seed_file.write_text("public demo asset", encoding="utf-8")
    assert client.get("/media/seed/public-test.txt").status_code == 200  # demo assets stay public

    # Admin-only endpoints
    assert client.get("/api/v1/admin/users", headers=_auth(ta)).status_code == 403
    assert client.get("/api/v1/system/ai/config", headers=_auth(ta)).status_code == 403
    assert client.get("/api/v1/audio/coverage", headers=_auth(ta)).status_code == 403
    users = client.get("/api/v1/admin/users", headers=_auth(admin))
    assert users.status_code == 200
    listed = users.json()["items"]
    assert any(u["email"] == "usera@example.com" for u in listed) and any(u["email"] == "userb@example.com" for u in listed)

    # Disable B -> B's token invalid and login blocked; enable again -> login works
    uid_b = b["user"]["id"]
    off = client.patch(f"/api/v1/admin/users/{uid_b}", json={"status": "disabled"}, headers=_auth(admin))
    assert off.status_code == 200 and off.json()["user"]["status"] == "disabled"
    assert client.get("/api/v1/auth/me", headers=_auth(tb)).status_code == 401
    assert _login(client, "userb@example.com", "secret123").status_code == 403
    on = client.patch(f"/api/v1/admin/users/{uid_b}", json={"status": "active"}, headers=_auth(admin))
    assert on.status_code == 200
    assert _login(client, "userb@example.com", "secret123").status_code == 200

    # Admin reset password works; user deletion cleans up
    reset = client.post(f"/api/v1/admin/users/{uid_b}/reset-password", json={"new_password": "resetpass1"}, headers=_auth(admin))
    assert reset.status_code == 200
    login_b = _login(client, "userb@example.com", "resetpass1")
    assert login_b.status_code == 200
    tb2 = login_b.json()["token"]
    assert client.patch("/api/v1/auth/me", json={"nickname": "B 新昵称"}, headers=_auth(tb2)).json()["user"]["nickname"] == "B 新昵称"
    removed = client.delete(f"/api/v1/admin/users/{uid_b}", headers=_auth(admin))
    assert removed.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(tb2)).status_code == 401
    # A's data still intact
    assert client.get("/api/v1/wordbook", headers=_auth(ta)).json()["counts"]["total"] == 1


def test_stats_are_scoped_per_user(client, ready_video):
    admin = _admin_token(client)
    admin_stats = client.get("/api/v1/stats", headers=_auth(admin)).json()
    assert admin_stats["videos"] >= 1 and admin_stats["wordbook"]["total"] == 0
    r = _register(client, email="fresh@example.com", nickname="Fresh")
    tf = r.json()["token"]
    fresh_stats = client.get("/api/v1/stats", headers=_auth(tf)).json()
    # The isolated test DATA_DIR has no seeded demo lessons, so a new user sees zero videos.
    assert fresh_stats["videos"] == 0
    assert fresh_stats["wordbook"]["total"] == 0
    assert fresh_stats["journeys"]["completed"] == 0
