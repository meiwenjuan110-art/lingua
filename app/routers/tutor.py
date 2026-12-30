"""AI 英语学习助手：聊天问答（多轮）+ 备忘录（flomo 式）+ 每日定期回顾 + 拒绝回答开关。

Routes (under /api/v1, session-token authenticated):

- GET  /ai/settings                     用户 AI 助手偏好（拒绝回答是否开启，默认关闭）
- PUT  /ai/settings                     切换「拒绝回答（仅回答英语学习范围）」
- GET  /ai/chat/sessions                历史对话列表
- POST /ai/chat/sessions                新建对话（可空）
- GET  /ai/chat/sessions/{id}           读取对话（多轮消息）
- DELETE /ai/chat/sessions/{id}         删除对话
- POST /ai/chat/ask                     提问（session_id 可选；不带则自动新建对话）
- GET  /memos                           备忘录列表（q / tag 筛选 + 标签统计）
- POST /memos                           新建备忘录（可带 source_message_id：从回答中选中内容）
- PATCH /memos/{id}                     编辑内容 / 标签 / 笔记
- DELETE /memos/{id}                    删除备忘录
- GET  /memos/daily-review              今日定期回顾批次（flomo 式）
- POST /memos/{id}/review-marked        标记某条备忘录今天已回顾
- GET  /memos/stats                     备忘录计数
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import (
    AIAssistantPrefsRequest,
    ChatMessageRequest,
    ChatSessionCreateRequest,
    MemoCreateRequest,
    MemoUpdateRequest,
)
from app.services import events as events_service, tutor

router = APIRouter(tags=["ai-tutor"])


def _srs_error_to_http(exc) -> HTTPException:
    return HTTPException(getattr(exc, "status_code", 400), getattr(exc, "message", str(exc)))


# ---------------------------------------------------------------- settings (拒绝回答)


@router.get("/ai/settings")
def get_ai_settings(user: User = Depends(get_current_user)) -> dict:
    return {
        "refuse_non_english": tutor.refuse_enabled(user),
        "default_refuse_non_english": False,
        "hint": "开启后，AI 只回答英语学习相关的问题（单词、句子意思、用法、语法、翻译、英文写作修改等）；英语范围之外的问题会被拒绝回答。默认关闭。",
    }


@router.put("/ai/settings")
@router.post("/ai/settings")
def put_ai_settings(
    payload: AIAssistantPrefsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.refuse_non_english is not None:
        tutor.set_refuse_enabled(user, payload.refuse_non_english)
        db.commit()
        db.refresh(user)
    return {
        "refuse_non_english": tutor.refuse_enabled(user),
        "default_refuse_non_english": False,
    }


# ---------------------------------------------------------------- chat


@router.get("/ai/chat/sessions")
def list_chat_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return {"items": tutor.list_sessions(db, user, limit=limit)}


@router.post("/ai/chat/sessions")
def create_chat_session(
    payload: ChatSessionCreateRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return tutor.create_session(db, user, payload.title if payload else "")


@router.get("/ai/chat/sessions/{session_id}")
def get_chat_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return tutor.get_session(db, session_id, user)
    except Exception as exc:
        raise _srs_error_to_http(exc) from exc


@router.delete("/ai/chat/sessions/{session_id}")
def delete_chat_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tutor.delete_session(db, session_id, user)
    except Exception as exc:
        raise _srs_error_to_http(exc) from exc
    return {"ok": True, "deleted_id": session_id}


@router.post("/ai/chat/ask")
def ask_tutor(
    payload: ChatMessageRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        result = tutor.chat(db, user, payload.message, session_id=payload.session_id)
    except Exception as exc:
        if hasattr(exc, "status_code"):
            raise _srs_error_to_http(exc) from exc
        raise
    events_service.safe_log(
        db,
        user.id,
        "ai_chat_ask",
        screen="chat",
        props={"session_id": result["session_id"], "refused": result["refused"], "kind": result["user_message"]["kind"]},
    )
    return result


# ---------------------------------------------------------------- memos


@router.get("/memos")
def list_memos(
    q: str = Query(default="", max_length=80),
    tag: str = Query(default="", max_length=30),
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return tutor.list_memos(db, user, q=q, tag=tag, limit=limit)


@router.post("/memos")
def create_memo(
    payload: MemoCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        memo = tutor.create_memo(
            db,
            user,
            content=payload.content,
            note=payload.note or "",
            tags=payload.tags or [],
            source=payload.source or "manual",
            source_message_id=payload.source_message_id,
            source_session_id=payload.source_session_id,
        )
    except Exception as exc:
        if hasattr(exc, "status_code"):
            raise _srs_error_to_http(exc) from exc
        raise
    events_service.safe_log(db, user.id, "memo_created", screen="memo", props={"source": memo.source})
    return {"memo": tutor.memo_public(memo)}


@router.patch("/memos/{memo_id}")
def update_memo(
    memo_id: int,
    payload: MemoUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        memo = tutor.update_memo(
            db, user, memo_id, content=payload.content, note=payload.note, tags=payload.tags
        )
    except Exception as exc:
        raise _srs_error_to_http(exc) from exc
    return {"memo": tutor.memo_public(memo)}


@router.delete("/memos/{memo_id}")
def delete_memo(
    memo_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tutor.delete_memo(db, user, memo_id)
    except Exception as exc:
        raise _srs_error_to_http(exc) from exc
    return {"ok": True, "deleted_id": memo_id}


@router.get("/memos/daily-review")
def get_daily_review(
    limit: int = Query(default=6, ge=1, le=20),
    refresh: bool = Query(default=False, description="重新挑选今日回顾批次（仅在没有已回顾记录时）"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return tutor.daily_review(db, user, limit=limit, refresh=refresh)


@router.post("/memos/{memo_id}/review-marked")
def mark_memo_reviewed(
    memo_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        state = tutor.mark_reviewed(db, user, memo_id)
    except Exception as exc:
        raise _srs_error_to_http(exc) from exc
    events_service.safe_log(db, user.id, "memo_reviewed", screen="memo", props={"memo_id": memo_id})
    return state


@router.get("/memos/stats")
def memo_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return tutor.memo_stats(db, user)
