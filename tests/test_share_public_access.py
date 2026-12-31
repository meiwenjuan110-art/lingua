"""公开分享（H5 分享页）匿名访问回归：分享封面可匿名读取、分享埋点可匿名记录，私有媒体守卫不放宽。

覆盖 BUG-03（匿名访客分享页封面 401 裂图）与 BUG-04（匿名访客 POST /api/v1/share/track 401）。
"""
from __future__ import annotations

from app.config import get_settings
from app.db import get_session_factory
from app.models import AppEvent, Video


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _admin_token(client) -> str:
    s = get_settings()
    resp = client.post("/api/v1/auth/login", json={"identifier": s.admin_email, "password": s.admin_password})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _register(client, email: str) -> tuple[str, int]:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": "secret123"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    me = client.get("/api/v1/auth/me", headers=_auth(token)).json()
    return token, me["user"]["id"]


def _write_cover(video_id: str) -> None:
    cover = get_settings().media_path / "videos" / video_id / "cover.jpg"
    cover.parent.mkdir(parents=True, exist_ok=True)
    cover.write_bytes(b"\xff\xd8\xff\xe0" + b"lingua-cover" * 8)


def _share_opened_events() -> list[AppEvent]:
    db = get_session_factory()()
    try:
        return db.query(AppEvent).filter(AppEvent.name == "share_opened").order_by(AppEvent.id.asc()).all()
    finally:
        db.close()


def test_anonymous_public_share_cover_and_track(client, ready_video):
    """BUG-03 + BUG-04：公开课程封面匿名 200、匿名 share/track 200 且 share_opened 入库（user_id 为空）。"""
    admin = _admin_token(client)
    vid = ready_video["video"]["id"]
    _write_cover(vid)

    # 未公开前，匿名访客读不到封面（私有媒体仍要求登录）
    client.cookies.clear()
    assert client.get(f"/media/videos/{vid}/cover.jpg").status_code == 401

    # 管理员公开课程（is_shared + shared_approved，与 /share/lesson/{id} 公开口径一致）
    pub = client.patch(f"/api/v1/admin/videos/{vid}/visibility", json={"visible": True}, headers=_auth(admin))
    assert pub.status_code == 200, pub.text

    # 匿名访客打开分享落地页
    client.cookies.clear()
    landing = client.get(f"/api/v1/share/lesson/{vid}")
    assert landing.status_code == 200, landing.text
    assert landing.json()["video"]["thumbnail_url"].endswith(f"/media/videos/{vid}/cover.jpg")

    # BUG-03：匿名访客可读取公开课程封面（仅 cover.jpg）
    cover_resp = client.get(f"/media/videos/{vid}/cover.jpg")
    assert cover_resp.status_code == 200, cover_resp.text
    assert cover_resp.content.startswith(b"\xff\xd8")
    assert cover_resp.headers["cache-control"].startswith("public")

    # BUG-04：匿名访客上报分享埋点成功，事件以匿名（user_id=None）入库
    track = client.post("/api/v1/share/track", json={"channel": "qr", "target": vid, "referrer": "https://example.com/"})
    assert track.status_code == 200, track.text
    assert track.json() == {"ok": True}
    events = _share_opened_events()
    assert len(events) == 1
    assert events[0].user_id is None
    assert events[0].screen == "share"
    assert events[0].props.get("channel") == "qr" and events[0].props.get("target") == vid

    # 无效 token 不报错，按匿名记录
    stale = client.post("/api/v1/share/track", json={"channel": "link", "target": vid}, headers=_auth("expired-or-bogus"))
    assert stale.status_code == 200 and stale.json() == {"ok": True}
    events = _share_opened_events()
    assert len(events) == 2 and events[1].user_id is None

    # 已登录用户上报则归属到该用户
    token, uid = _register(client, "shareuser@example.com")
    authed = client.post("/api/v1/share/track", json={"channel": "link", "target": vid}, headers=_auth(token))
    assert authed.status_code == 200 and authed.json() == {"ok": True}
    events = _share_opened_events()
    assert len(events) == 3 and events[2].user_id == uid

    # 撤回公开后匿名封面重新被拒（不会对未公开课程泄露封面）
    hide = client.patch(f"/api/v1/admin/videos/{vid}/visibility", json={"visible": False}, headers=_auth(admin))
    assert hide.status_code == 200, hide.text
    client.cookies.clear()
    assert client.get(f"/media/videos/{vid}/cover.jpg").status_code == 401


def test_private_media_guard_not_relaxed(client, ready_video):
    """只有公开课程的 cover.jpg 放行：私有封面 / 视频 / 切片 / 他人私有资源匿名或越权仍被拒绝。"""
    admin = _admin_token(client)
    vid = ready_video["video"]["id"]
    _write_cover(vid)
    clip_url = ready_video["sentences"][0]["clip_url"]
    assert clip_url.startswith("/media/")

    other_token, _ = _register(client, "otheruser@example.com")

    # 匿名：私有封面 / 视频 / 切片均 401
    client.cookies.clear()
    for url in (f"/media/videos/{vid}/cover.jpg", f"/media/videos/{vid}/video.mp4", clip_url):
        assert client.get(url).status_code == 401, url

    # 其他登录用户：非公开课程的封面 / 视频 / 切片仍 404（所有权校验未放宽）
    for url in (f"/media/videos/{vid}/cover.jpg", f"/media/videos/{vid}/video.mp4", clip_url):
        assert client.get(url, headers=_auth(other_token)).status_code == 404, url

    # 课程所有者本人仍可正常读取自己的封面
    owner = client.get(f"/media/videos/{vid}/cover.jpg", headers=_auth(admin))
    assert owner.status_code == 200 and owner.content.startswith(b"\xff\xd8")

    # 不存在的课程 / 非法 id 的封面不放行
    for url in ("/media/videos/not-exist/cover.jpg", "/media/videos/not-exist/video.mp4"):
        assert client.get(url).status_code == 401, url


def test_public_share_cover_requires_ready_status(client, ready_video):
    """课程未就绪（status != ready）时封面不对匿名访客放行，与 /share/lesson/{id} 一致。"""
    vid = ready_video["video"]["id"]
    _write_cover(vid)
    db = get_session_factory()()
    try:
        video = db.get(Video, vid)
        video.is_shared = True
        video.shared_approved = True
        video.status = "processing"
        db.commit()
    finally:
        db.close()

    client.cookies.clear()
    assert client.get("/api/v1/share/lesson/" + vid).status_code == 404
    assert client.get(f"/media/videos/{vid}/cover.jpg").status_code == 401

    # 仅放行 cover.jpg：同目录 video.mp4 即使课程公开仍要求登录
    db = get_session_factory()()
    try:
        video = db.get(Video, vid)
        video.status = "ready"
        db.commit()
    finally:
        db.close()
    client.cookies.clear()
    assert client.get(f"/media/videos/{vid}/cover.jpg").status_code == 200
    assert client.get(f"/media/videos/{vid}/video.mp4").status_code == 401
