"""Runtime AI model settings managed from the admin page.

Values are persisted to data/ai_config.json and layered over .env on startup / immediately on save,
so switching models does not require restarting the server. API keys are never returned in full.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.config import Settings

KNOWN_CHAT_MODELS = [
    "qwen3.8-flash",
    "qwen3.8-max",
    "qwen3.7-plus",
    "qwen3.7-max",
    "qwen3.6-flash",
    "qwen4-max",
    "deepseek-v4.1-flash",
    "deepseek-v4-pro",
    "glm-5.4",
    "glm-5.3",
    "auto",
]
# Model service families that are not suitable for chat/JSON generation.
_NON_CHAT_KEYWORDS = (
    "image", "video", "audio", "asr", "tts", "realtime", "embed", "wan",
    "happywan", "decision-model",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 10:
        return key[:2] + "***"
    return f"{key[:7]}…{key[-4:]}（共 {len(key)} 位）"


def is_chat_model(model_id: str) -> bool:
    low = (model_id or "").lower()
    return bool(low) and not any(word in low for word in _NON_CHAT_KEYWORDS)


def _restrict_file_permissions(path: Path) -> None:
    """Best-effort owner-only permissions for the config file containing the API key.

    POSIX: chmod 0600. Windows: ``os.chmod`` only toggles the read-only bit, so the read-only
    attribute is cleared and the DACL is replaced with a single full-control ACE for the current
    user (inheritance disabled) — no group/other access.
    """
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if os.name == "nt":
        try:
            import getpass
            import subprocess

            user = os.environ.get("USERNAME") or getpass.getuser()
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                check=False,
                capture_output=True,
                timeout=10,
            )
        except Exception:
            pass


def _cache_path(settings: Settings) -> Path:
    path = settings.data_path / "cache" / "ai_models.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def public_config(settings: Settings) -> dict:
    key = settings.ai_api_key or ""
    return {
        "enabled": settings.ai_enabled,
        "configured": bool(settings.ai_base_url and settings.ai_api_key and settings.ai_model),
        "model": settings.ai_model,
        "base_url": settings.ai_base_url,
        "api_key_set": bool(key),
        "api_key_masked": mask_key(key),
        "paused": bool(settings.ai_disabled),
        "config_file": str(settings.ai_config_path),
        "features": [
            {"key": "translation", "name": "字幕翻译", "desc": "AI 翻译优先，失败时回退 MyMemory / Google / 离线关键词", "on": settings.ai_enabled},
            {"key": "summary", "name": "英文复述点评", "desc": "AI 评分与建议，失败时回退启发式评分", "on": settings.ai_enabled},
            {"key": "usage", "name": "短语用法搭配", "desc": "内置模板未覆盖的短语由 AI 生成并缓存", "on": settings.ai_enabled},
            {"key": "word_detail", "name": "单词 / 短语扩展页", "desc": "语气场景、日常用法、搭配、派生词、近反义词", "on": settings.ai_enabled},
        ],
    }


def save_config(
    settings: Settings,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    enabled: bool | None = None,
) -> dict:
    base = (base_url if base_url is not None else settings.ai_base_url or "").strip().rstrip("/")
    if base and not base.startswith(("http://", "https://")):
        raise ValueError("Base URL 需以 http:// 或 https:// 开头")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    new_key = (api_key or "").strip()
    key = new_key or (settings.ai_api_key or "")
    new_model = (model if model is not None else settings.ai_model or "").strip()
    on = (not settings.ai_disabled) if enabled is None else bool(enabled)
    if on and not (base and key and new_model):
        raise ValueError("启用 AI 前请先填写 Base URL、API Key 和模型")
    if new_model and any(ch.isspace() for ch in new_model):
        raise ValueError("模型 ID 不能包含空格")
    data = {
        "base_url": base or settings.ai_base_url,
        "api_key": key,
        "model": new_model,
        "enabled": on,
        "updated_at": _now_iso(),
    }
    path = settings.ai_config_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _restrict_file_permissions(tmp)
    tmp.replace(path)
    _restrict_file_permissions(path)
    # Apply immediately to the cached Settings object used by every service.
    settings.ai_base_url = data["base_url"]
    settings.ai_api_key = data["api_key"]
    settings.ai_model = data["model"]
    settings.ai_disabled = not on
    return public_config(settings)


def fetch_models(settings: Settings, *, force: bool = False) -> dict:
    """List models from the OpenAI-compatible /models endpoint, with cache and offline fallback."""
    base = (settings.ai_base_url or "").strip().rstrip("/")
    key = settings.ai_api_key or ""
    cache_path = _cache_path(settings)
    cache: dict | None = None
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = None
    fresh = bool(
        cache
        and cache.get("base_url") == base
        and cache.get("chat_models")
        and (time.time() - float(cache.get("fetched_ts") or 0) < 300)
    )
    if fresh and not force:
        return {**cache, "source": "remote-cache"}
    if base and key:
        try:
            resp = httpx.get(base + "/models", headers={"Authorization": f"Bearer {key}"}, timeout=15)
            resp.raise_for_status()
            payload = resp.json()
            ids: list[str] = []
            for item in payload.get("data") or []:
                if isinstance(item, dict) and item.get("id"):
                    mid = str(item["id"]).strip()
                    if mid and mid not in ids:
                        ids.append(mid)
            if ids:
                chat = [m for m in ids if is_chat_model(m)]
                # Put curated recommendations first while preserving the rest as returned upstream.
                preferred = [m for m in KNOWN_CHAT_MODELS if m in chat]
                chat_sorted = preferred + [m for m in chat if m not in preferred]
                data = {
                    "models": ids,
                    "chat_models": chat_sorted,
                    "base_url": base,
                    "fetched_at": _now_iso(),
                    "fetched_ts": time.time(),
                    "source": "remote",
                }
                try:
                    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                except OSError:
                    pass
                return data
        except Exception:
            pass
    if cache and cache.get("base_url") == base and cache.get("chat_models"):
        return {**cache, "source": "cache"}
    return {
        "models": KNOWN_CHAT_MODELS,
        "chat_models": KNOWN_CHAT_MODELS,
        "base_url": base,
        "fetched_at": "",
        "source": "fallback",
    }


def test_connection(settings: Settings, *, base_url: str | None = None, api_key: str | None = None, model: str | None = None) -> dict:
    """Send a tiny chat completion with (optionally overridden) credentials. Never raises."""
    base = (base_url if base_url is not None and base_url.strip() else settings.ai_base_url or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    key = (api_key or "").strip() or settings.ai_api_key or ""
    mdl = (model or "").strip() or settings.ai_model or ""
    if not (base and key and mdl):
        return {"ok": False, "error": "请先完整填写 Base URL、API Key 和模型", "latency_ms": 0, "reply": "", "model": mdl}
    url = base + "/chat/completions"
    payload = {
        "model": mdl,
        "temperature": 0,
        "max_tokens": 24,
        "enable_thinking": False,
        "messages": [
            {"role": "system", "content": "You are a connectivity probe. Reply with exactly: OK"},
            {"role": "user", "content": "ping"},
        ],
    }
    started = time.time()
    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(url, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=payload)
            if resp.status_code in (400, 422):
                body = {k: v for k, v in payload.items() if k != "enable_thinking"}
                resp = client.post(url, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=body)
            latency = int((time.time() - started) * 1000)
            if resp.status_code >= 400:
                message = ""
                try:
                    data = resp.json()
                    err = data.get("error")
                    message = (err.get("message") if isinstance(err, dict) else str(err)) or data.get("message") or ""
                except Exception:
                    message = resp.text[:200]
                return {"ok": False, "error": f"HTTP {resp.status_code}：{message[:180] or '调用失败'}", "latency_ms": latency, "reply": "", "model": mdl}
            data = resp.json()
            try:
                msg = data["choices"][0]["message"]
                content = msg.get("content")
                if isinstance(content, list):
                    content = "".join(str(p.get("text", "")) if isinstance(p, dict) else str(p) for p in content)
                reply = str(content or "").strip()
            except Exception:
                reply = ""
            if not reply:
                return {"ok": False, "error": "接口返回成功但内容为空，请换一个模型再试", "latency_ms": latency, "reply": "", "model": mdl}
            return {"ok": True, "error": "", "latency_ms": latency, "reply": reply[:120], "model": mdl}
    except httpx.TimeoutException:
        return {"ok": False, "error": "请求超时（30 秒），请检查网络或 Base URL", "latency_ms": int((time.time() - started) * 1000), "reply": "", "model": mdl}
    except Exception as exc:
        return {"ok": False, "error": f"连接失败：{type(exc).__name__}", "latency_ms": int((time.time() - started) * 1000), "reply": "", "model": mdl}
