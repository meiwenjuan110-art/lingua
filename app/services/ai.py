"""Small shared client for OpenAI-compatible chat completions (Token Plan / Qwen / DeepSeek ...)."""
from __future__ import annotations

import json
import re
from typing import Any

import threading

import httpx

from app.config import Settings

# Reuse TLS connections across concurrent backfill workers (creating a fresh httpx.Client
# per request wastes a handshake on every word detail and caps throughput).
_POOL_LOCK = threading.Lock()
_POOL_CLIENT: httpx.Client | None = None


def _pool_client() -> httpx.Client:
    global _POOL_CLIENT
    with _POOL_LOCK:
        if _POOL_CLIENT is None or _POOL_CLIENT.is_closed:
            _POOL_CLIENT = httpx.Client(
                limits=httpx.Limits(max_connections=48, max_keepalive_connections=24),
                follow_redirects=True,
            )
        return _POOL_CLIENT


def _content_text(data: dict) -> str | None:
    try:
        content = data["choices"][0]["message"]["content"]
    except Exception:
        return None
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
    if content is None:
        return None
    return str(content)


def chat_completion(
    settings: Settings,
    messages: list[dict],
    *,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    json_mode: bool = False,
    timeout: float | None = None,
    disable_thinking: bool = True,
) -> str | None:
    """Call /chat/completions and return the text content, or None on any failure.

    Qwen3 reasoning models spend a lot of tokens on ``reasoning_content``; ``enable_thinking: false``
    keeps responses fast. Providers that reject either ``response_format`` or ``enable_thinking`` are
    retried without the offending field (only on HTTP 400/422, never on auth errors).
    """
    if not (settings.ai_base_url and settings.ai_api_key and settings.ai_model):
        return None
    endpoint = settings.ai_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.ai_api_key}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "model": settings.ai_model,
        "temperature": temperature,
        "messages": messages,
    }
    if max_tokens:
        payload["max_tokens"] = int(max_tokens)
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if disable_thinking:
        payload["enable_thinking"] = False
    variants: list[dict] = [payload]
    if json_mode or disable_thinking:
        reduced = {k: v for k, v in payload.items() if k != "response_format"}
        if json_mode:
            variants.append(reduced)
        no_think = {k: v for k, v in payload.items() if k != "enable_thinking"}
        if disable_thinking:
            variants.append(no_think)
        if json_mode and disable_thinking:
            variants.append({k: v for k, v in payload.items() if k not in {"response_format", "enable_thinking"}})
    wait = timeout if timeout is not None else max(settings.translate_timeout_seconds * 4, 30)
    try:
        client = _pool_client()
        for i, body in enumerate(variants):
            resp = client.post(endpoint, headers=headers, json=body, timeout=wait)
            if resp.status_code in (400, 422) and i < len(variants) - 1:
                continue
            resp.raise_for_status()
            return _content_text(resp.json())
    except Exception:
        return None
    return None


def parse_json_object(content: str | None) -> dict | None:
    """Extract the first JSON object from a model reply (tolerates code fences / leading prose)."""
    if not content:
        return None
    text = str(content).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None
