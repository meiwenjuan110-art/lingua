"""Subscription Center（订阅中心）API：Topic / Source / AI Prompt 三类订阅。

所有接口都通过 ``get_current_user`` 鉴权并按 ``user_id`` 隔离：用户只能读写自己的订阅，
访问他人的订阅返回 404（不泄露是否存在）。
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Subscription, User, now_utc
from app.schemas_subscriptions import (
    PromptParseRequest,
    SubscriptionCreateRequest,
    SubscriptionUpdateRequest,
)
from app.services import subscriptions as sub_service

router = APIRouter(tags=["subscriptions"])


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _get_subscription(db: Session, sub_id: str, user: User) -> Subscription:
    sub = (
        db.query(Subscription)
        .filter(Subscription.id == sub_id, Subscription.user_id == user.id)
        .first()
    )
    if sub is None:
        raise HTTPException(404, "订阅不存在或已取消")
    return sub


def _validate_source(value: str) -> str:
    if len(value) > sub_service.MAX_VALUE_LENGTH:
        raise HTTPException(422, f"来源内容过长（最多 {sub_service.MAX_VALUE_LENGTH} 字）")
    if "://" in value:
        if not re.match(r"^https?://", value, re.I):
            raise HTTPException(422, "来源链接仅支持 http / https")
        if any(ch.isspace() for ch in value):
            raise HTTPException(422, "来源链接不能包含空白字符")
    elif value.lower().startswith("www.") and any(ch.isspace() for ch in value):
        raise HTTPException(422, "来源链接不能包含空白字符")
    return value


def _parse_frequency(value) -> str:
    if value is None or str(value).strip() == "":
        return "daily"
    freq = sub_service.normalize_frequency(value)
    if freq is None:
        raise HTTPException(422, f"推送频率只能是 {' / '.join(sub_service.FREQUENCIES)}")
    return freq


def _parse_time(value) -> str | None:
    try:
        return sub_service.normalize_push_time(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _parse_weekday(value) -> int | None:
    try:
        return sub_service.normalize_weekday(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _normalize_status(value: str | None) -> str:
    status = (value or "active").strip().lower()
    if status not in sub_service.STATUSES:
        raise HTTPException(422, "状态只能是 active 或 paused（取消订阅请调用 DELETE）")
    return status


# ---------------------------------------------------------------------------
# static routes (must be declared before /subscriptions/{sub_id})
# ---------------------------------------------------------------------------


@router.get("/subscriptions/meta")
def subscription_meta() -> dict:
    return {
        "types": list(sub_service.SUBSCRIPTION_TYPES),
        "frequencies": list(sub_service.FREQUENCIES),
        "statuses": list(sub_service.STATUSES),
        "default_timezone": sub_service.DEFAULT_TIMEZONE,
        "default_push_time": dict(sub_service.DEFAULT_PUSH_TIME),
        "weekdays": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
        "max_prompt_length": sub_service.MAX_PROMPT_LENGTH,
    }


@router.post("/subscriptions/parse-prompt")
def parse_prompt(payload: PromptParseRequest, user: User = Depends(get_current_user)) -> dict:
    """把自然语言需求解析为结构化条件（不落库）：topics / keywords / sources / frequency / constraints。"""
    text = (payload.prompt or "").strip()
    if not text:
        raise HTTPException(422, "需求描述不能为空")
    if len(text) > sub_service.MAX_PROMPT_LENGTH:
        raise HTTPException(422, f"需求描述最多 {sub_service.MAX_PROMPT_LENGTH} 字")
    parsed = sub_service.parse_prompt(text, use_ai=payload.use_ai)
    conditions = sub_service.prompt_to_conditions(parsed)
    return {
        "prompt": text,
        "title": parsed.get("title") or "",
        "topics": conditions["topics"],
        "keywords": conditions["keywords"],
        "sources": conditions["sources"],
        "constraints": conditions["constraints"],
        "frequency": parsed.get("frequency") or "daily",
        "push_time": parsed.get("push_time"),
        "push_weekday": parsed.get("push_weekday"),
        "parse_source": conditions["parse_source"],
        "parse_model": conditions["parse_model"],
    }


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


@router.get("/subscriptions")
def list_subscriptions(
    type: str = Query(default="", alias="type"),
    status: str = Query(default=""),
    q: str = Query(default="", max_length=80),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(Subscription)
        .filter(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc(), Subscription.id.desc())
        .all()
    )
    type_filter = (type or "").strip().lower()
    status_filter = (status or "").strip().lower()
    query = (q or "").strip().lower()
    items = []
    for sub in rows:
        if type_filter and sub.type != type_filter:
            continue
        if status_filter and sub.status != status_filter:
            continue
        if query:
            haystack = " ".join(
                [
                    sub.name or "",
                    sub.value or "",
                    " ".join(sub.conditions.get("keywords") or []) if isinstance(sub.conditions, dict) else "",
                    " ".join(sub.conditions.get("topics") or []) if isinstance(sub.conditions, dict) else "",
                ]
            ).lower()
            if query not in haystack:
                continue
        items.append(sub_service.serialize_subscription(sub))
    counts = {
        "total": len(rows),
        "topic": sum(1 for s in rows if s.type == "topic"),
        "source": sum(1 for s in rows if s.type == "source"),
        "ai_prompt": sum(1 for s in rows if s.type == "ai_prompt"),
        "active": sum(1 for s in rows if s.status == "active"),
        "paused": sum(1 for s in rows if s.status == "paused"),
    }
    return {"items": items, "total": len(items), "counts": counts}


@router.post("/subscriptions", status_code=201)
def create_subscription(
    payload: SubscriptionCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        sub_type = sub_service.normalize_type(payload.type)
        timezone = sub_service.normalize_timezone(payload.timezone)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    status = _normalize_status(payload.status)
    extra_constraints = sub_service.sanitize_constraints(payload.conditions or {})

    explicit_time = payload.push_time is not None and str(payload.push_time).strip() != ""
    weekday_provided = payload.push_weekday is not None

    if sub_type == "ai_prompt":
        text = (payload.prompt if payload.prompt is not None else payload.value) or ""
        if not text.strip() and payload.value:
            text = payload.value
        text = text.strip()
        if not text:
            raise HTTPException(422, "AI 订阅需要提供自然语言需求（prompt 或 value）")
        if len(text) > sub_service.MAX_PROMPT_LENGTH:
            raise HTTPException(422, f"需求描述最多 {sub_service.MAX_PROMPT_LENGTH} 字")
        parsed = sub_service.parse_prompt(text, use_ai=payload.use_ai)
        conditions = sub_service.prompt_to_conditions(parsed)
        conditions["constraints"] = sub_service.sanitize_constraints(
            {**(conditions.get("constraints") or {}), **extra_constraints}
        )
        value = text
        name = (payload.name or "").strip() or (parsed.get("title") or text[:40])
        freq_input = payload.frequency if payload.frequency is not None else parsed.get("frequency")
        pt_input = payload.push_time if explicit_time else parsed.get("push_time")
        wd_input = payload.push_weekday if weekday_provided else parsed.get("push_weekday")
    else:
        value = (payload.value if payload.value is not None else payload.prompt) or ""
        value = value.strip()
        if sub_type == "topic":
            if not value:
                raise HTTPException(422, "主题订阅需要提供主题词（value）")
            if len(value) > 200:
                raise HTTPException(422, "主题词最多 200 字")
            conditions = sub_service.clean_base_conditions("topic", value, extra_constraints)
            name = (payload.name or "").strip() or f"主题：{value}"
        else:
            if not value:
                raise HTTPException(422, "来源订阅需要提供来源名称或链接（value）")
            value = _validate_source(value)
            conditions = sub_service.clean_base_conditions("source", value, extra_constraints)
            name = (payload.name or "").strip() or f"来源：{value[:40]}"
        freq_input = payload.frequency
        pt_input = payload.push_time
        wd_input = payload.push_weekday

    frequency = _parse_frequency(freq_input)
    push_time = _parse_time(pt_input)
    push_weekday = _parse_weekday(wd_input)
    push_time, push_weekday = sub_service.resolve_schedule(
        frequency,
        push_time,
        push_weekday,
        explicit_time=explicit_time and push_time is not None,
        weekday_provided=weekday_provided,
    )
    sub = Subscription(
        user_id=user.id,
        type=sub_type,
        name=(name or "")[:120],
        value=value,
        conditions=conditions,
        frequency=frequency,
        push_time=push_time,
        push_weekday=push_weekday,
        timezone=timezone,
        status=status,
        paused_at=now_utc() if status == "paused" else None,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub_service.serialize_subscription(sub)


@router.get("/subscriptions/{sub_id}")
def get_subscription(
    sub_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return sub_service.serialize_subscription(_get_subscription(db, sub_id, user))


@router.patch("/subscriptions/{sub_id}")
def update_subscription(
    sub_id: str,
    payload: SubscriptionUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sub = _get_subscription(db, sub_id, user)
    fields = payload.model_fields_set

    if "status" in fields and payload.status is not None:
        status = _normalize_status(payload.status)
        if status != sub.status:
            sub.status = status
            sub.paused_at = now_utc() if status == "paused" else None

    if "name" in fields and payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(422, "订阅名称不能为空")
        sub.name = name[:120]

    if "timezone" in fields and payload.timezone is not None:
        try:
            sub.timezone = sub_service.normalize_timezone(payload.timezone)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    if payload.conditions is not None and not isinstance(payload.conditions, dict):
        raise HTTPException(422, "conditions 必须是对象")

    explicit_time = "push_time" in fields and payload.push_time is not None and str(payload.push_time).strip() != ""
    weekday_provided = "push_weekday" in fields and payload.push_weekday is not None

    if sub.type == "ai_prompt":
        new_text = None
        if "prompt" in fields and payload.prompt is not None:
            new_text = payload.prompt
        elif "value" in fields and payload.value is not None:
            new_text = payload.value
        changed = False
        if new_text is not None:
            new_text = new_text.strip()
            if not new_text:
                raise HTTPException(422, "AI 需求描述不能为空")
            if len(new_text) > sub_service.MAX_PROMPT_LENGTH:
                raise HTTPException(422, f"需求描述最多 {sub_service.MAX_PROMPT_LENGTH} 字")
            if new_text != sub.value:
                sub.value = new_text
                changed = True
        if changed and payload.reparse and payload.conditions is None:
            parsed = sub_service.parse_prompt(sub.value, use_ai=payload.use_ai)
            conditions = sub_service.prompt_to_conditions(parsed)
            sub.conditions = conditions
            sub.frequency = _parse_frequency(parsed.get("frequency"))
            sub.push_time = _parse_time(parsed.get("push_time"))
            sub.push_weekday = _parse_weekday(parsed.get("push_weekday"))
            if not (payload.name or "").strip() and not (sub.name or "").strip():
                sub.name = (parsed.get("title") or sub.value[:40])[:120]
    elif payload.value is not None or payload.prompt is not None:
        raw = payload.value if payload.value is not None else payload.prompt
        raw = (raw or "").strip()
        if sub.type == "topic":
            if not raw:
                raise HTTPException(422, "主题词不能为空")
            if len(raw) > 200:
                raise HTTPException(422, "主题词最多 200 字")
            existing_cons = (sub.conditions or {}).get("constraints") if isinstance(sub.conditions, dict) else {}
            sub.conditions = sub_service.clean_base_conditions("topic", raw, existing_cons)
            sub.value = raw
        else:
            if not raw:
                raise HTTPException(422, "来源不能为空")
            raw = _validate_source(raw)
            existing_cons = (sub.conditions or {}).get("constraints") if isinstance(sub.conditions, dict) else {}
            sub.conditions = sub_service.clean_base_conditions("source", raw, existing_cons)
            sub.value = raw

    if payload.conditions is not None:
        current = dict(sub.conditions) if isinstance(sub.conditions, dict) else {}
        for key, val in payload.conditions.items():
            if key == "constraints":
                current["constraints"] = sub_service.sanitize_constraints(val)
            elif key in {"topics", "keywords", "sources"}:
                current[key] = sub_service.sanitize_list(val, max_items=20, max_len=80, lower=(key == "topics"))
            elif key in {"parse_source", "parse_model"}:
                continue
            else:
                current[key] = val
        sub.conditions = current

    if "frequency" in fields and payload.frequency is not None:
        sub.frequency = _parse_frequency(payload.frequency)
    if "push_time" in fields:
        sub.push_time = _parse_time(payload.push_time)
    if "push_weekday" in fields:
        sub.push_weekday = _parse_weekday(payload.push_weekday)

    sub.push_time, sub.push_weekday = sub_service.resolve_schedule(
        sub.frequency,
        sub.push_time,
        sub.push_weekday,
        explicit_time=explicit_time,
        weekday_provided=weekday_provided,
    )
    db.commit()
    db.refresh(sub)
    return sub_service.serialize_subscription(sub)


@router.delete("/subscriptions/{sub_id}")
def delete_subscription(
    sub_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """取消订阅：永久删除该订阅。"""
    sub = _get_subscription(db, sub_id, user)
    db.delete(sub)
    db.commit()
    return {"deleted": True, "id": sub_id, "cancelled": True}


@router.post("/subscriptions/{sub_id}/pause")
def pause_subscription(
    sub_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sub = _get_subscription(db, sub_id, user)
    if sub.status != "paused":
        sub.status = "paused"
        sub.paused_at = now_utc()
        db.commit()
        db.refresh(sub)
    return sub_service.serialize_subscription(sub)


@router.post("/subscriptions/{sub_id}/resume")
def resume_subscription(
    sub_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sub = _get_subscription(db, sub_id, user)
    if sub.status != "active":
        sub.status = "active"
        sub.paused_at = None
        db.commit()
        db.refresh(sub)
    return sub_service.serialize_subscription(sub)
