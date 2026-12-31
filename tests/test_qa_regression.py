"""QA 关键回归检查：测试环境前置、隐私凭据不泄露、媒体路径穿越与 Windows 路径分隔符。"""
from __future__ import annotations

import shutil

import pytest

from app.config import get_settings
from app.db import get_session_factory
from app.services import media_access
from app.services.auth_service import user_from_token


def test_media_toolchain_ffmpeg_and_ffprobe_available():
    """缺少 ffmpeg/ffprobe 会让 conftest 静默跳过 33 个媒体流水线用例，必须显式失败。"""
    assert shutil.which("ffmpeg"), "PATH 缺少 ffmpeg：媒体上传/切片/翻译流水线测试会被静默跳过"
    assert shutil.which("ffprobe"), "PATH 缺少 ffprobe：媒体元数据校验用例会被静默跳过"


def test_secret_hashes_never_exposed_in_auth_and_admin_responses(client):
    """认证与管理端响应不得泄露密码哈希或 Token 哈希。"""
    s = get_settings()
    login = client.post("/api/v1/auth/login", json={"identifier": s.admin_email, "password": s.admin_password})
    assert login.status_code == 200, login.text
    token = login.json()["token"]

    payloads = [
        login.json(),
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json(),
        client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"}).json(),
    ]
    for payload in payloads:
        text = str(payload).lower()
        for forbidden in ("password_hash", "token_hash", "hashed_password", "openid"):
            assert forbidden not in text, f"响应中出现敏感字段 {forbidden}"


def test_media_path_traversal_rejected(client):
    """媒体静态目录不得因路径穿越泄露工程源码或配置文件。"""
    for path in ("/media/../../app/config.py", "/media/../.env", "/media/videos/../../data/lingua_video.db"):
        r = client.get(path)
        # SPA 回退会返回 index.html（200），只要不泄露源码/配置/数据库内容即为安全
        assert not r.headers.get("content-type", "").startswith("text/plain"), f"路径 {path} 返回了纯文本"
        assert "<!doctype html>" in r.text[:120].lower(), f"路径 {path} 响应不是 SPA 回退页"
        for forbidden in ("ADMIN_PASSWORD", "SECRET_KEY", "class Settings", "SQLite format 3"):
            assert forbidden not in r.text, f"路径 {path} 泄露了敏感内容 {forbidden}"


def test_windows_backslash_media_path_ownership(client, sample_media):
    """普通用户必须能访问自己私有课程的 Windows 反斜杠媒体路径（BUG-01 回归守卫）。"""
    reg = client.post("/api/v1/auth/register", json={"email": "winowner@example.com", "password": "secret123"})
    assert reg.status_code == 200, reg.text
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    with open(sample_media["video"], "rb") as vf:
        up = client.post(
            "/api/v1/videos/upload",
            data={"subtitle_mode": "bilingual", "title": "Windows 路径回归"},
            files={
                "file": ("sample.mp4", vf.read(), "video/mp4"),
                "subtitles_bilingual": ("b.srt", sample_media["srt"], "text/plain"),
            },
            headers=headers,
        )
    assert up.status_code == 202, up.text
    vid = up.json()["video_id"]
    detail = client.get(f"/api/v1/videos/{vid}", headers=headers)
    assert detail.status_code == 200 and detail.json()["video"]["status"] == "ready"

    db = get_session_factory()()
    try:
        user = user_from_token(db, token)
        assert user is not None
        # Windows 下 StaticFiles.get_response 传入的路径形如 videos\<id>\video.mp4
        assert media_access.can_access_media(db, user, f"videos\\{vid}\\video.mp4") is True
        assert media_access.can_access_media(db, user, f"videos\\{vid}\\clips\\s001.mp4") is True
        assert media_access.is_public_media("seed\\public.mp4") is True
    finally:
        db.close()
