"""Local speech recognition via faster-whisper (CTranslate2) with an optional cloud fallback."""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import httpx

from app.config import Settings, get_settings

_MODEL = None
_MODEL_KEY: str | None = None
_LOCK = threading.Lock()


class ASRUnavailable(RuntimeError):
    """Raised when no local model or cloud ASR provider is available."""


def model_available(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    path = settings.asr_model_path
    return (path / "model.bin").exists() and (path / "config.json").exists()


def _load_model(settings: Settings):
    global _MODEL, _MODEL_KEY
    key = str(settings.asr_model_path.resolve()) if settings.asr_model_path.exists() else ""
    if _MODEL is not None and _MODEL_KEY == key:
        return _MODEL
    with _LOCK:
        if _MODEL is not None and _MODEL_KEY == key:
            return _MODEL
        if not model_available(settings):
            raise ASRUnavailable("本地语音识别模型尚未安装")
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:  # pragma: no cover - optional dependency
            raise ASRUnavailable("faster-whisper 未安装") from exc
        try:
            cpu_count = os.cpu_count() or 4
            threads = int(getattr(settings, "asr_cpu_threads", 0) or 0)
            if threads <= 0:
                threads = max(1, min(4, cpu_count - 1))
            model = WhisperModel(
                str(settings.asr_model_path),
                device="cpu",
                compute_type="int8",
                cpu_threads=max(1, min(threads, cpu_count)),
                local_files_only=True,
            )
        except Exception as exc:  # pragma: no cover - model/runtime dependent
            raise ASRUnavailable(f"语音识别模型加载失败：{exc}") from exc
        _MODEL = model
        _MODEL_KEY = key
        return model


def _load_wav_float32(audio_path: Path):
    """Decode a 16 kHz mono PCM WAV into a float32 numpy array (avoids PyAV version coupling)."""
    import wave

    import numpy as np

    with wave.open(str(audio_path), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError("expected 16-bit PCM wav")
        frames = wf.readframes(wf.getnframes())
        channels = wf.getnchannels()
        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1)
        return samples


def _cloud_transcribe(audio_path: Path, settings: Settings) -> dict:
    if not settings.ai_enabled:
        raise ASRUnavailable("未配置本地模型或云端语音识别服务")
    endpoint = settings.ai_base_url.rstrip("/") + "/audio/transcriptions"
    try:
        with open(audio_path, "rb") as fh:
            resp = httpx.post(
                endpoint,
                headers={"Authorization": f"Bearer {settings.ai_api_key}"},
                data={"model": settings.ai_model, "language": "en", "response_format": "json"},
                files={"file": (audio_path.name, fh, "application/octet-stream")},
                timeout=max(settings.translate_timeout_seconds * 6, 60),
            )
        resp.raise_for_status()
        data = resp.json()
        text = re.sub(r"\s+", " ", str(data.get("text", ""))).strip()
        if not text:
            raise ASRUnavailable("语音识别服务返回了空文本")
        return {"text": text, "segments": [], "provider": "cloud", "duration_ms": 0}
    except ASRUnavailable:
        raise
    except Exception as exc:
        raise ASRUnavailable(f"云端语音识别失败：{exc}") from exc


def transcribe(audio_path: str | Path, *, language: str = "en", settings: Settings | None = None) -> dict:
    """Transcribe a WAV/WebM/MP4 file into text and timestamped segments."""
    settings = settings or get_settings()
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise ASRUnavailable("音频文件不存在")
    use_local = settings.asr_backend.lower() in {"faster-whisper", "local", "auto"} and model_available(settings)
    if not use_local:
        return _cloud_transcribe(audio_path, settings)
    try:
        model = _load_model(settings)
        try:
            audio_input = _load_wav_float32(audio_path)
        except Exception:
            audio_input = str(audio_path)
        with _LOCK:
            segments_iter, info = model.transcribe(
                audio_input,
                language="en" if language.startswith("en") else None,
                beam_size=3,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 350},
                condition_on_previous_text=True,
            )
            segments: list[dict] = []
            texts: list[str] = []
            for seg in segments_iter:
                text = re.sub(r"\s+", " ", (seg.text or "")).strip()
                if not text:
                    continue
                segments.append(
                    {"start_ms": int(seg.start * 1000), "end_ms": int(seg.end * 1000), "text": text}
                )
                texts.append(text)
        full_text = re.sub(r"\s+", " ", " ".join(texts)).strip()
        if not full_text:
            raise ASRUnavailable("没有识别到清晰的英语语音")
        return {
            "text": full_text,
            "segments": segments,
            "provider": f"faster-whisper-{settings.asr_model_size}",
            "duration_ms": int(getattr(info, "duration", 0) * 1000),
        }
    except ASRUnavailable:
        if settings.ai_enabled:
            return _cloud_transcribe(audio_path, settings)
        raise
    except Exception as exc:  # pragma: no cover - runtime/model dependent
        if settings.ai_enabled:
            return _cloud_transcribe(audio_path, settings)
        raise ASRUnavailable(f"语音识别失败：{exc}") from exc
