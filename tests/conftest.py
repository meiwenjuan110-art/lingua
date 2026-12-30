from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEST_DATA = Path(tempfile.mkdtemp(prefix="lingua-video-tests-"))

# Configure the app before importing it (environment variables override .env).
os.environ.update(
    {
        "DATA_DIR": str(TEST_DATA),
        "DICTIONARY_PATH": str(ROOT / "data" / "dict" / "ecdict.sqlite"),
        "SYNC_JOBS": "true",
        "WORD_AUDIO_SOURCE": "none",
        "ENABLE_ONLINE_AUDIO": "false",
        "ENABLE_DICTIONARYAPI_AUDIO": "false",
        "YOUDO_LOOKUP_FALLBACK": "false",
        "TRANSLATE_PROVIDER": "none",
        "ASR_BACKEND": "faster-whisper",
        "MW_LEARNERS_KEY": "",
        "MW_COLLEGIATE_KEY": "",
        "AI_BASE_URL": "",
        "AI_API_KEY": "",
        "AI_MODEL": "",
    }
)
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import ensure_dirs, get_settings  # noqa: E402
from app.db import Base, get_engine  # noqa: E402
from app.main import app  # noqa: E402

BILINGUAL_SRT = """1
00:00:00,100 --> 00:00:01,250
The architecture of modern cities depends on reliable energy.
现代城市的建筑依赖可靠的能源。

2
00:00:01,400 --> 00:00:02,600
Engineers analyze complex data to design sustainable systems.
工程师分析复杂数据来设计可持续的系统。

3
00:00:02,750 --> 00:00:03,900
This transition requires deliberate investment and global cooperation.
这一转型需要深思熟虑的投资与全球合作。
"""


@pytest.fixture(scope="session")
def sample_media() -> dict:
    """Create a tiny 4-second test video for upload/pipeline tests."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is required for media pipeline tests")
    tmp = Path(tempfile.mkdtemp(prefix="lingua-video-media-"))
    video = tmp / "sample.mp4"
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=16:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=4",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k", "-shortest", str(video),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0 and video.exists(), proc.stderr
    wav = tmp / "tone.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2", "-ar", "16000", "-ac", "1", str(wav)],
        capture_output=True, timeout=30,
    )
    audio_webm = tmp / "pron.webm"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libopus", "-b:a", "24k", str(audio_webm)],
        capture_output=True, timeout=30,
    )
    return {"video": video, "wav": wav, "srt": BILINGUAL_SRT.encode("utf-8"), "audio_webm": audio_webm if audio_webm.exists() else wav}


@pytest.fixture()
def client():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    settings = get_settings()
    ensure_dirs(settings)
    for sub in ("videos", "uploads", "recordings"):
        shutil.rmtree(settings.media_path / sub, ignore_errors=True)
    with TestClient(app) as test_client:
        # All functional tests run as the default admin account (which owns the seeded demo data
        # and any pre-existing single-user data after migration). Auth/isolation tests register
        # their own users explicitly.
        login = test_client.post(
            "/api/v1/auth/login",
            json={"identifier": settings.admin_email, "password": settings.admin_password},
        )
        assert login.status_code == 200, login.text
        yield test_client


@pytest.fixture()
def ready_video(client, sample_media) -> dict:
    resp = client.post(
        "/api/v1/videos/upload",
        data={"subtitle_mode": "bilingual", "title": "测试精听课"},
        files={
            "file": ("sample.mp4", sample_media["video"].read_bytes(), "video/mp4"),
            "subtitles_bilingual": ("bilingual.srt", sample_media["srt"], "text/plain"),
        },
    )
    assert resp.status_code == 202, resp.text
    video_id = resp.json()["video_id"]
    detail = client.get(f"/api/v1/videos/{video_id}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["video"]["status"] == "ready", payload["video"]
    return payload
