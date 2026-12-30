"""AI 英语学习助手（聊天框）+ 备忘录 + flomo 式定期回顾。

- Multi-turn classroom: ask a word / sentence / phrase, get a clear explanation and feedback.
- 拒绝回答 (refuse_answer): a per-user switch (default OFF). When ON, the assistant will ONLY
  answer English-learning questions (meaning, usage, grammar, translation, pronunciation, writing
  feedback...). Anything outside that scope is refused with a polite fixed reply.
- Memo: a phrase/sentence the learner selects from an AI answer (or writes manually) is saved
  flomo-style with tags; each day a batch of older memos is resurfaced for review.
"""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ChatMessage, ChatSession, Memo, MemoReview, User, iso, now_utc
from app.services import ai as ai_service
from app.services.srs import resolve_tz, today_in_tz

# ---------------------------------------------------------------- prompts

_SYSTEM_BASE = (
    "你是 LINGUA 的英语学习助手，像一位耐心的英语老师。你可以用中文解释，但例句必须是英文。\n"
    "回答要求：先直接回答问题，再给必要的音标、词性、中文释义、1-2 个例句或用法提醒。\n"
    "如果用户让你判断/纠正一段英文，请指出问题、给出修改后的句子，并用中文简要说明原因。\n"
    "用简洁的 Markdown 分段，不要输出与英语学习无关的内容。"
)

_SYSTEM_REFUSE_RULE = (
    "\n\n【范围限制】当前用户开启了「拒绝回答」：你只能回答英语学习相关的问题"
    "（单词/短语/句子的意思、读音、用法、语法、翻译、写作或口语反馈、英语学习方法）。"
    "如果用户的问题与英语学习无关（例如编程、新闻、生活百科、闲聊、政治等），"
    "请只回复这一句且不要展开：\n"
    "「这个题目不在英语学习范围内，我暂时不能回答。可以问我单词、句子意思、用法或者英文写作修改哦。」"
)

_REFUSAL_TEXT = "这个题目不在英语学习范围内，我暂时不能回答。可以问我单词、句子意思、用法或者英文写作修改哦。"

_CLASSIFY_PROMPT = (
    "判断用户这句话是否与「英语学习」相关（单词/短语/句子的意思、读音、用法、语法、翻译、"
    "写作或口语修改、英语学习方法）。只返回 JSON："
    '{"english_learning": true|false, "reason": "一句话原因"}。'
)


# ---------------------------------------------------------------- scope / refusal

def refuse_enabled(user: User) -> bool:
    """Per-user「拒绝回答」开关；默认关闭。"""
    prefs = user.prefs if isinstance(user.prefs, dict) else {}
    ai_prefs = prefs.get("ai") if isinstance(prefs.get("ai"), dict) else {}
    return bool(ai_prefs.get("refuse_non_english", False))


def set_refuse_enabled(user: User, enabled: bool) -> dict:
    prefs = dict(user.prefs or {}) if isinstance(user.prefs, dict) else {}
    ai_prefs = dict(prefs.get("ai") or {}) if isinstance(prefs.get("ai"), dict) else {}
    ai_prefs["refuse_non_english"] = bool(enabled)
    prefs["ai"] = ai_prefs
    user.prefs = prefs
    return ai_prefs


def _heuristic_in_scope(text: str) -> bool:
    """Local, deterministic scope check used when the model is unavailable or uncertain."""
    t = (text or "").strip().lower()
    if not t:
        return False
    # any latin letters with at least 2 chars → looks like asking about English
    if re.search(r"[a-z]{2,}", t):
        return True
    learning_keywords = (
        "英语", "英文", "单词", "词组", "短语", "句子", "翻译", "语法", "音标", "发音", "读音",
        "意思", "怎么读", "怎么说", "例句", "用法", "作文", "写作", "口语", "听力", "阅读", "词汇",
        "英文名", "英译", "中译英", "英译中", "什么意思", "拼写", "时态", "从句", "冠词",
        "english", "word", "sentence", "grammar", "translate", "meaning", "pronounce",
    )
    return any(k in t for k in learning_keywords)


def check_in_scope(text: str) -> bool:
    """Return True when the text is an English-learning request.

    Uses a cheap heuristic first (clear english text / learning keywords are accepted), then asks
    the configured model for an ambiguous Chinese sentence. If the model is unavailable, falls
    back to the heuristic result. When refuse mode is OFF this is never used to block.
    """
    if _heuristic_in_scope(text):
        return True
    settings = get_settings()
    if not settings.ai_enabled:
        return False
    reply = ai_service.chat_completion(
        settings,
        [
            {"role": "system", "content": _CLASSIFY_PROMPT},
            {"role": "user", "content": (text or "")[:800]},
        ],
        temperature=0.0,
        max_tokens=80,
        json_mode=True,
        timeout=12,
    )
    parsed = ai_service.parse_json_object(reply)
    if not parsed or "english_learning" not in parsed:
        return False
    return bool(parsed.get("english_learning"))


# ---------------------------------------------------------------- chat


def detect_kind(text: str) -> str:
    t = (text or "").strip()
    if re.search(r"[.!?]$", t) and len(t.split()) >= 3:
        return "sentence"
    if len(t.split()) > 3:
        return "sentence"
    return "word"


def _session_title(text: str) -> str:
    clean = " ".join((text or "").split())
    return (clean[:40] + "…") if len(clean) > 40 else (clean or "新的对话")


def _build_messages(session: ChatSession, history: list[ChatMessage], prompt: str, refuse: bool) -> list[dict]:
    system = _SYSTEM_BASE + (_SYSTEM_REFUSE_RULE if refuse else "")
    msgs: list[dict] = [{"role": "system", "content": system}]
    for m in history[-12:]:
        if m.role not in {"user", "assistant"} or not (m.content or "").strip():
            continue
        msgs.append({"role": m.role, "content": m.content[:4000]})
    msgs.append({"role": "user", "content": prompt})
    return msgs


def _public_message(m: ChatMessage) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content or "",
        "kind": m.kind or "general",
        "refused": bool(m.refused),
        "error": m.error,
        "model": m.model,
        "created_at": iso(m.created_at),
    }


def serialize_session(session: ChatSession, messages: list[ChatMessage]) -> dict:
    return {
        "id": session.id,
        "title": session.title,
        "messages": [_public_message(m) for m in messages],
        "created_at": iso(session.created_at),
        "updated_at": iso(session.updated_at),
    }


def _get_owned_session(db: Session, session_id: str, user: User) -> ChatSession:
    from app.services.srs import SRSError

    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise SRSError("对话不存在或已删除", 404)
    return session


def list_sessions(db: Session, user: User, limit: int = 50) -> list[dict]:
    rows = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())
        .limit(max(1, min(200, limit)))
        .all()
    )
    out = []
    for s in rows:
        last = (
            db.query(ChatMessage)
            .filter(ChatMessage.session_id == s.id)
            .order_by(ChatMessage.id.desc())
            .first()
        )
        out.append({
            "id": s.id,
            "title": s.title,
            "updated_at": iso(s.updated_at),
            "last_message": (last.content or "")[:120] if last else "",
            "message_count": db.query(ChatMessage).filter(ChatMessage.session_id == s.id).count(),
        })
    return out


def get_session(db: Session, session_id: str, user: User) -> dict:
    session = _get_owned_session(db, session_id, user)
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return serialize_session(session, messages)


def create_session(db: Session, user: User, title: str = "") -> dict:
    session = ChatSession(user_id=user.id, title=(title or "").strip()[:80] or "新的对话")
    db.add(session)
    db.commit()
    db.refresh(session)
    return serialize_session(session, [])


def delete_session(db: Session, session_id: str, user: User) -> None:
    session = _get_owned_session(db, session_id, user)
    db.query(ChatMessage).filter(ChatMessage.session_id == session.id).delete(synchronize_session=False)
    db.delete(session)
    db.commit()


def chat(
    db: Session,
    user: User,
    message: str,
    session_id: str | None = None,
) -> dict:
    """Ask the tutor one question (multi-turn when session_id is provided)."""
    from app.services.srs import SRSError

    text = " ".join((message or "").split())
    if not text:
        raise SRSError("请输入要问的单词或句子", 422)
    if len(text) > 2000:
        raise SRSError("问题太长了，请控制在 2000 字以内", 422)

    if session_id:
        session = _get_owned_session(db, session_id, user)
    else:
        session = ChatSession(user_id=user.id, title=_session_title(text))
        db.add(session)
        db.flush()

    history = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    kind = detect_kind(text)
    refuse = refuse_enabled(user)

    user_msg = ChatMessage(session_id=session.id, user_id=user.id, role="user", content=text, kind=kind)
    db.add(user_msg)
    db.flush()

    refused = False
    error: str | None = None
    answer = ""
    model: str | None = None

    if refuse and not check_in_scope(text):
        refused = True
        answer = _REFUSAL_TEXT
        user_msg.kind = "refused"
    else:
        settings = get_settings()
        if not settings.ai_enabled:
            error = "AI 未配置或已暂停，请管理员在「管理端」配置模型后再试。"
        else:
            model = settings.ai_model
            reply = ai_service.chat_completion(
                settings,
                _build_messages(session, history, text, refuse),
                temperature=0.3,
                max_tokens=900,
                timeout=45,
            )
            if reply is None:
                error = "AI 暂时不可用（网络或上游模型错误），请稍后重试。"
            else:
                answer = reply.strip()

    assistant_msg = ChatMessage(
        session_id=session.id,
        user_id=user.id,
        role="assistant",
        content=answer,
        kind="refused" if refused else kind,
        refused=refused,
        error=error,
        model=model,
    )
    db.add(assistant_msg)
    session.updated_at = now_utc()
    if not session.title or session.title == "新的对话":
        session.title = _session_title(text)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(session)

    return {
        "session_id": session.id,
        "title": session.title,
        "user_message": _public_message(user_msg),
        "assistant_message": _public_message(assistant_msg),
        "refused": refused,
        "error": error,
    }


# ---------------------------------------------------------------- memos (flomo style)


def _norm_tags(tags) -> list[str]:
    raw = tags if isinstance(tags, list) else []
    out: list[str] = []
    for t in raw:
        tag = str(t or "").strip().lstrip("#").strip()
        if tag and tag not in out:
            out.append(tag[:24])
    return out[:8]


def memo_public(m: Memo) -> dict:
    return {
        "id": m.id,
        "content": m.content,
        "note": m.note or "",
        "tags": m.tags or [],
        "source": m.source or "manual",
        "source_message_id": m.source_message_id,
        "source_session_id": m.source_session_id,
        "review_count": m.review_count or 0,
        "last_reviewed_at": iso(m.last_reviewed_at),
        "created_at": iso(m.created_at),
        "updated_at": iso(m.updated_at),
    }


def list_memos(db: Session, user: User, *, q: str = "", tag: str = "", limit: int = 100) -> dict:
    rows = (
        db.query(Memo)
        .filter(Memo.user_id == user.id)
        .order_by(Memo.created_at.desc(), Memo.id.desc())
        .all()
    )
    query = (q or "").strip().lower()
    tag_n = (tag or "").strip().lstrip("#").strip()
    filtered = []
    for m in rows:
        if query and query not in (m.content or "").lower() and query not in (m.note or "").lower():
            continue
        if tag_n and tag_n not in (m.tags or []):
            continue
        filtered.append(m)
    all_tags: dict[str, int] = {}
    for m in rows:
        for t in (m.tags or []):
            all_tags[t] = all_tags.get(t, 0) + 1
    return {
        "items": [memo_public(m) for m in filtered[: max(1, min(500, limit))]],
        "total": len(filtered),
        "all_total": len(rows),
        "tags": [{"tag": k, "count": v} for k, v in sorted(all_tags.items(), key=lambda kv: (-kv[1], kv[0]))],
    }


def create_memo(
    db: Session,
    user: User,
    *,
    content: str,
    note: str = "",
    tags: list | None = None,
    source: str = "manual",
    source_message_id: int | None = None,
    source_session_id: str | None = None,
) -> Memo:
    from app.services.srs import SRSError

    text = (content or "").strip()
    if not text:
        raise SRSError("备忘录内容不能为空", 422)
    if len(text) > 4000:
        raise SRSError("备忘录内容太长了（上限 4000 字）", 422)
    # When the memo is picked from an AI answer, verify the message belongs to this user.
    if source_message_id is not None:
        msg = db.get(ChatMessage, source_message_id)
        if msg is None or msg.user_id != user.id:
            raise SRSError("来源消息不存在或不属于当前用户", 404)
        source_session_id = source_session_id or msg.session_id
    memo = Memo(
        user_id=user.id,
        content=text,
        note=(note or "").strip()[:1000] or None,
        tags=_norm_tags(tags or []),
        source="chat" if source_message_id is not None else (source or "manual"),
        source_message_id=source_message_id,
        source_session_id=source_session_id,
    )
    db.add(memo)
    db.commit()
    db.refresh(memo)
    return memo


def _get_owned_memo(db: Session, memo_id: int, user: User) -> Memo:
    from app.services.srs import SRSError

    memo = db.get(Memo, memo_id)
    if memo is None or memo.user_id != user.id:
        raise SRSError("备忘录不存在或已删除", 404)
    return memo


def update_memo(db: Session, user: User, memo_id: int, *, content=None, note=None, tags=None) -> Memo:
    memo = _get_owned_memo(db, memo_id, user)
    if content is not None:
        text = (content or "").strip()
        if not text:
            from app.services.srs import SRSError

            raise SRSError("备忘录内容不能为空", 422)
        memo.content = text[:4000]
    if note is not None:
        memo.note = (note or "").strip()[:1000] or None
    if tags is not None:
        memo.tags = _norm_tags(tags)
    memo.updated_at = now_utc()
    db.commit()
    db.refresh(memo)
    return memo


def delete_memo(db: Session, user: User, memo_id: int) -> None:
    memo = _get_owned_memo(db, memo_id, user)
    db.delete(memo)
    db.commit()


# ---------------------------------------------------------------- flomo-style daily review


def _today_str(user: User) -> str:
    prefs = user.prefs if isinstance(user.prefs, dict) else {}
    ai_prefs = prefs.get("ai") if isinstance(prefs.get("ai"), dict) else {}
    tz = resolve_tz(ai_prefs.get("timezone") or "Asia/Shanghai")
    return today_in_tz(tz).isoformat()


def pick_review_batch(db: Session, user: User, *, limit: int = 6) -> list[Memo]:
    """Choose a batch of older memos to resurface (flomo-style daily recap).

    Priority: never-reviewed memos first, then oldest last_reviewed_at; memos created in the last
    24h are skipped so a note written today is not immediately repeated the same day.
    """
    rows = db.query(Memo).filter(Memo.user_id == user.id).all()
    if not rows:
        return []
    now = now_utc()
    cutoff = now - timedelta(hours=24)
    candidates = []
    for m in rows:
        created = m.created_at
        if created is not None and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created is not None and created > cutoff:
            continue
        last = m.last_reviewed_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        candidates.append((last is not None, last or datetime.min.replace(tzinfo=timezone.utc), m.id, m))
    candidates.sort(key=lambda x: (x[0], x[1], x[2]))
    chosen = [c[3] for c in candidates[: max(1, min(20, limit))]]
    if not chosen:
        # all memos are brand new today: fall back to the oldest few so the recap is never empty
        ordered = sorted(rows, key=lambda m: (m.created_at or now, m.id))
        chosen = ordered[: max(1, min(20, limit))]
    return chosen


_TUTOR_LOCKS: dict[int, "threading.RLock"] = {}
_TUTOR_LOCKS_GUARD = threading.Lock()


def _user_lock(user_id: int) -> threading.RLock:
    with _TUTOR_LOCKS_GUARD:
        lock = _TUTOR_LOCKS.get(user_id)
        if lock is None:
            lock = threading.RLock()
            _TUTOR_LOCKS[user_id] = lock
        return lock


def daily_review(*args, **kwargs):
    user = None
    for a in args[1:]:
        if isinstance(a, User):
            user = a
            break
    if user is None:
        user = kwargs.get("user")
    lock = _user_lock(int(user.id)) if user is not None else _user_lock(0)
    lock.acquire()
    try:
        return daily_review_locked(*args, **kwargs)
    finally:
        lock.release()


def daily_review_locked(db: Session, user: User, *, limit: int = 6, refresh: bool = False) -> dict:
    """Get (or create) today's memo recap batch + progress."""
    today = _today_str(user)
    row = (
        db.query(MemoReview)
        .filter(MemoReview.user_id == user.id, MemoReview.review_date == today)
        .first()
    )
    if row is None or (refresh and not (row.reviewed_ids or [])):
        chosen = pick_review_batch(db, user, limit=limit)
        ids = [m.id for m in chosen]
        if row is None:
            row = MemoReview(user_id=user.id, review_date=today, memo_ids=ids, reviewed_ids=[])
            db.add(row)
        elif not (row.reviewed_ids or []):
            row.memo_ids = ids
        db.commit()
        db.refresh(row)
    memos = db.query(Memo).filter(Memo.id.in_(list(row.memo_ids or []))).all()
    by_id = {m.id: m for m in memos}
    # preserve the picked order; drop memos deleted since the batch was created
    items = [by_id[i] for i in (row.memo_ids or []) if i in by_id]
    reviewed = set(row.reviewed_ids or [])
    return {
        "review_date": today,
        "items": [memo_public(m) for m in items],
        "reviewed_ids": sorted(reviewed),
        "total": len(items),
        "reviewed_count": len([m for m in items if m.id in reviewed]),
        "completed": bool(items) and all(m.id in reviewed for m in items),
        "completed_at": iso(row.completed_at),
    }


def mark_reviewed(*args, **kwargs):
    user = None
    for a in args[1:]:
        if isinstance(a, User):
            user = a
            break
    if user is None:
        user = kwargs.get("user")
    lock = _user_lock(int(user.id)) if user is not None else _user_lock(0)
    lock.acquire()
    try:
        return mark_reviewed_locked(*args, **kwargs)
    finally:
        lock.release()


def mark_reviewed_locked(db: Session, user: User, memo_id: int) -> dict:
    """Mark one memo as reviewed today (updates last_reviewed_at / review_count)."""
    memo = _get_owned_memo(db, memo_id, user)
    today = _today_str(user)
    row = (
        db.query(MemoReview)
        .filter(MemoReview.user_id == user.id, MemoReview.review_date == today)
        .first()
    )
    if row is None:
        row = MemoReview(user_id=user.id, review_date=today, memo_ids=[memo.id], reviewed_ids=[])
        db.add(row)
    reviewed = list(row.reviewed_ids or [])
    if memo.id not in reviewed:
        reviewed.append(memo.id)
    row.reviewed_ids = reviewed
    memo.review_count = int(memo.review_count or 0) + 1
    memo.last_reviewed_at = now_utc()
    memo.updated_at = now_utc()
    if set(row.memo_ids or []) and all(i in reviewed for i in (row.memo_ids or [])):
        row.completed_at = now_utc()
    db.commit()
    db.refresh(memo)
    db.refresh(row)
    return daily_review(db, user)


def memo_stats(db: Session, user: User) -> dict:
    rows = db.query(Memo).filter(Memo.user_id == user.id).all()
    today = _today_str(user)
    row = (
        db.query(MemoReview)
        .filter(MemoReview.user_id == user.id, MemoReview.review_date == today)
        .first()
    )
    return {
        "total": len(rows),
        "reviewed_today": len(set((row.reviewed_ids or []) if row else [])),
        "today_batch": len((row.memo_ids or []) if row else []),
    }
