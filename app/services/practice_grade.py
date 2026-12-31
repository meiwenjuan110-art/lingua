"""PROP-02 sentence-writing grader: rule score + optional AI blend with hard fallbacks.

AI budget: user daily limit 30 calls, global monthly circuit breaker ¥300, concurrency <=4,
timeout 6s, deviation >0.35 discards AI; any exception returns rule result with fallback=True.
"""
from __future__ import annotations

import json
import re
import threading
import time

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import PracticeAttempt, now_utc
from app.services import ai as ai_service

AI_DAILY_USER_LIMIT = 30
AI_MONTHLY_BUDGET_CNY = 300.0
AI_ESTIMATED_COST_CNY = 0.002
AI_CONCURRENCY = 4
AI_TIMEOUT_SECONDS = 6.0
_SEMAPHORE = threading.BoundedSemaphore(AI_CONCURRENCY)


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z']+", text or "")


def rule_score(text: str, item: dict) -> dict:
    prompt = item.get("prompt") or {}
    answer = item.get("answer") or {}
    words = _words(text)
    low = " ".join(words).lower()
    must_use = [str(x).lower() for x in (prompt.get("must_use") or answer.get("must_use") or []) if str(x).strip()]
    hit = sum(1 for m in must_use if re.search(r"\b" + re.escape(m) + r"\b", low)) / len(must_use) if must_use else 1.0
    min_w = int(prompt.get("min_words") or 4)
    max_w = int(prompt.get("max_words") or 60)
    in_range = 1.0 if min_w <= len(words) <= max_w else 0.0
    reference = " ".join(_words(str(prompt.get("example_en") or answer.get("reference") or ""))).lower()
    similarity = len(set(low.split()) & set(reference.split())) / max(1, len(set(low.split()) | set(reference.split())))
    originality = 1.0 if similarity < 0.9 else 0.0
    ascii_ratio = len(re.findall(r"[A-Za-z0-9\s'.,!?;:\-]", text or "")) / max(1, len(text or ""))
    english_ok = ascii_ratio >= 0.8
    score = 0.45 * hit + 0.2 * in_range + 0.2 * originality + (0.15 if english_ok else 0.0)
    feedback: list[str] = []
    missing: list[str] = []
    if hit < 1.0:
        missing = [m for m in must_use if not re.search(r"\b" + re.escape(m) + r"\b", low)]
        feedback.append("试着用上提示中的关键结构：" + ", ".join(missing))
    if not in_range:
        feedback.append(f"建议写 {min_w}–{max_w} 个英文词（当前 {len(words)} 词）")
    if not originality:
        feedback.append("不要直接照抄例句，换一个自己的情境")
    if not english_ok:
        feedback.append("请用英文作答")
    if not feedback:
        feedback.append("结构完整、表达自然，继续保持！")
    return {
        "score": round(max(0.0, min(1.0, score)), 3),
        "feedback": feedback[:3],
        "missing": missing,
        "english_ok": english_ok,
        "hit": round(hit, 3),
        "in_range": bool(in_range),
        "originality": bool(originality),
    }


def ai_budget_ok(db: Session, user_id: int, settings) -> bool:
    if not settings.ai_enabled:
        return False
    start_day = now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    used_today = db.query(func.count(PracticeAttempt.id)).filter(
        PracticeAttempt.user_id == user_id,
        PracticeAttempt.created_at >= start_day,
        PracticeAttempt.grade["method"].as_string() == "ai",
    ).scalar() or 0
    if used_today >= AI_DAILY_USER_LIMIT:
        return False
    month_start = now_utc().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used_month = db.query(func.count(PracticeAttempt.id)).filter(
        PracticeAttempt.created_at >= month_start,
        PracticeAttempt.grade["method"].as_string() == "ai",
    ).scalar() or 0
    return used_month * AI_ESTIMATED_COST_CNY < AI_MONTHLY_BUDGET_CNY


def grade_sentence(text: str, item: dict, settings, *, db: Session | None = None,
                   user_id: int | None = None, use_ai: bool = True) -> dict:
    """Return {score, method, fallback, feedback, missing, ai_model?, latency_ms}."""
    started = time.monotonic()
    ruled = rule_score(text, item)
    result = {
        "score": ruled["score"],
        "method": "rule",
        "fallback": False,
        "feedback": ruled["feedback"],
        "missing": ruled["missing"],
        "latency_ms": int((time.monotonic() - started) * 1000),
    }
    if not use_ai or not ruled["english_ok"] or ruled["score"] < 0.4 or not settings.ai_enabled:
        return result
    if db is not None and user_id is not None and not ai_budget_ok(db, user_id, settings):
        result["fallback"] = True
        return result
    if not _SEMAPHORE.acquire(blocking=False):
        result["fallback"] = True
        return result
    try:
        prompt = item.get("prompt") or {}
        messages = [
            {"role": "system", "content": "你是英语写作评分老师，只输出 JSON：{\"score\": 0-100, \"feedback\": [最多3条中文简短建议]}。"},
            {"role": "user", "content": f"句型：{prompt.get('pattern','')}\n要求：{prompt.get('must_use',[])}\n学生答案：{text}"},
        ]
        raw = ai_service.chat_completion(
            settings, messages, json_mode=True, max_tokens=300,
            timeout=AI_TIMEOUT_SECONDS, temperature=0.2,
        )
        if not raw:
            raise ValueError("empty AI response")
        parsed = json.loads(raw)
        ai_score = float(parsed["score"]) / 100.0
        feedback = [str(x) for x in (parsed.get("feedback") or [])][:3]
        if not (0.0 <= ai_score <= 1.0) or not feedback:
            raise ValueError("invalid AI payload")
        blended = 0.5 * ruled["score"] + 0.5 * ai_score
        if abs(ai_score - ruled["score"]) > 0.35:
            return result
        result.update({"score": round(blended, 3), "method": "ai", "feedback": feedback,
                       "ai_model": settings.ai_model, "fallback": False})
        return result
    except Exception:
        result["fallback"] = True
        return result
    finally:
        _SEMAPHORE.release()
