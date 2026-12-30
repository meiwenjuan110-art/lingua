from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from app.config import get_settings
from app.deps import get_current_user, require_admin
from app.models import User
from app.services import asr, audio, audio_coverage, media

router = APIRouter(tags=["speech-audio"])
ROOT = Path(__file__).resolve().parents[2]

SPEECH_EXTS = {".webm", ".mp4", ".m4a", ".mp3", ".wav", ".ogg", ".aac", ".caf", ".flac"}


def _preload_status_file() -> Path:
    return get_settings().data_path / "reports" / "audio_preload_status.json"


def _read_preload_status() -> dict:
    path = _preload_status_file()
    empty = {"status": "idle", "levels": [], "total_words": 0, "done_words": 0}
    if not path.exists():
        return empty
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception:
        return empty
    if not isinstance(data, dict):
        return empty
    if data.get("status") == "running":
        pid = int(data.get("pid") or 0)
        if not _pid_alive(pid):
            data["status"] = "stopped"
            data["stale_process"] = True
    return data


def _pid_alive(pid: int) -> bool:
    """True only for a live non-zombie process (a killed child may linger as 'Z' until reaped)."""
    if pid <= 0:
        return False
    try:
        proc = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        stat = (proc.stdout or "").strip()
        if proc.returncode == 0 and stat:
            return not stat.startswith("Z")
        if proc.returncode != 0:
            return False
    except Exception:
        pass
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@router.get("/audio/preload/status")
def get_audio_preload_status(_admin: User = Depends(require_admin)) -> dict:
    """Live progress of the level-by-level batch audio preload (reads data/reports/audio_preload_status.json)."""
    return _read_preload_status()


@router.post("/audio/preload/start")
def start_audio_preload(payload: dict = Body(default={}), _admin: User = Depends(require_admin)) -> dict:
    """Start (or resume) scripts/preload_missing_audio.py as an independent background process."""
    settings = get_settings()
    current = _read_preload_status()
    if current.get("status") == "running":
        raise HTTPException(409, "已有语音预下载任务正在运行")
    script = ROOT / "scripts" / "preload_missing_audio.py"
    if not script.exists():
        raise HTTPException(500, "预下载脚本不存在：scripts/preload_missing_audio.py")
    args = [sys.executable, str(script)]
    levels = payload.get("levels") if isinstance(payload, dict) else None
    if isinstance(levels, list) and levels:
        clean = [str(x).strip().lower() for x in levels if str(x).strip()]
        if clean:
            args += ["--levels", ",".join(clean)]
    workers = payload.get("workers") if isinstance(payload, dict) else None
    if isinstance(workers, int) and 1 <= workers <= 64:
        args += ["--workers", str(workers)]
    log_path = settings.data_path / "logs" / "audio_preload.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    try:
        logf = open(log_path, "a", encoding="utf-8")
        logf.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] start {' '.join(args)}\n")
        logf.flush()
        proc = subprocess.Popen(
            args,
            cwd=str(ROOT),
            stdout=logf,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        logf.close()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"启动预下载失败：{exc}") from exc
    return {"started": True, "pid": proc.pid, "log": str(log_path)}


@router.get("/audio/coverage")
def get_audio_coverage(
    list: str = Query(default="", description="complete | missing_uk | missing_us | missing_both"),
    _admin: User = Depends(require_admin),
) -> dict:
    """Local US / UK pronunciation coverage for every dictionary word (counts + optional word list)."""
    return audio_coverage.coverage_list(get_settings(), list.strip())


@router.get("/audio/word")
def get_word_audio(text: str = Query(..., min_length=1, max_length=160), accent: str = Query(default="us")) -> FileResponse:
    settings = get_settings()
    accent = "uk" if accent == "uk" else "us"
    rel = audio.word_audio_file(text, accent, settings)
    if not rel:
        raise HTTPException(404, "暂时无法生成该词的发音音频")
    path = settings.media_path / rel
    if not path.exists():
        raise HTTPException(404, "发音音频不存在")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


@router.post("/speech/transcribe")
async def transcribe_speech(
    file: Annotated[UploadFile, File(description="录音文件")],
    duration_ms: Annotated[int | None, Form()] = None,
    language: Annotated[str, Form()] = "en",
    _user: User = Depends(get_current_user),
) -> dict:
    settings = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SPEECH_EXTS:
        ctype = (file.content_type or "").lower()
        ext = ".webm" if "webm" in ctype else ".mp4" if "mp4" in ctype else ".ogg" if "ogg" in ctype else ""
    if ext not in SPEECH_EXTS:
        raise HTTPException(422, "录音格式不支持")
    max_bytes = 25 * 1024 * 1024
    data = await file.read(max_bytes + 1)
    await file.close()
    if not data:
        raise HTTPException(422, "没有收到录音数据")
    if len(data) > max_bytes:
        raise HTTPException(413, "录音文件过大（上限 25 MB）")
    tmp_dir = Path(tempfile.mkdtemp(prefix="lingua-stt-"))
    try:
        src = tmp_dir / f"upload{ext}"
        src.write_bytes(data)
        wav = tmp_dir / "audio.wav"
        if not media.extract_wav(src, wav, max_seconds=300):
            raise HTTPException(422, "无法解析这段录音，请重新录制")
        try:
            result = asr.transcribe(wav, language="en" if language.startswith("en") else language, settings=settings)
        except asr.ASRUnavailable as exc:
            raise HTTPException(503, f"语音识别暂不可用：{exc}") from exc
        return {
            "text": result["text"],
            "provider": result["provider"],
            "duration_ms": result.get("duration_ms") or duration_ms or 0,
            "segments": result.get("segments") or [],
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
