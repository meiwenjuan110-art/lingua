"""AI Content Engine（智能内容引擎）API：内容采集 / 清洗 / 去重 / 理解 / 查询。

对应 Notion 产品设计 §4.2 的最小可用流水线，接口约定：

- ``GET /contents``、``GET /contents/{id}``、``GET /contents/meta`` 为**公开只读**（内容库是共享内容池）；
- ``POST /contents/import`` **需要登录**（``get_current_user``），记录导入者 ``user_id`` 便于追溯；
- 抓取失败：临时性网络错误返回 502 + ``X-Retryable: true``（可重试）；链接不合法返回 422；
  目标站点 4xx 返回 502 + ``X-Retryable: false``；RSS/Atom 无法解析或页面抽不出正文返回 422。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Content, User
from app.schemas_contents import ContentImportRequest
from app.services import content_engine
from app.services.content_engine import (
    DIFFICULTY_LEVELS,
    MAX_IMPORT_TEXT_LENGTH,
    READING_WPM,
    TOPIC_LABELS,
    FetchError,
    IngestBatch,
    serialize_content,
)

router = APIRouter(tags=["contents"])


# ---------------------------------------------------------------------------
# 静态路由（必须声明在 /contents/{content_id} 之前）
# ---------------------------------------------------------------------------


@router.get("/contents/meta")
def content_meta() -> dict:
    """内容引擎元信息：可选主题、难度等级、来源类型、阅读速度等（无需登录）。"""
    return {
        "topics": [{"key": key, "label": label} for key, label in TOPIC_LABELS.items()],
        "difficulties": list(DIFFICULTY_LEVELS),
        "source_types": ["text", "url", "rss"],
        "reading_wpm": READING_WPM,
        "max_body_length": content_engine.MAX_BODY_LENGTH,
        "max_import_text_length": MAX_IMPORT_TEXT_LENGTH,
        "max_items_per_import": 50,
    }


# ---------------------------------------------------------------------------
# 查询（公开只读）
# ---------------------------------------------------------------------------


@router.get("/contents")
def list_contents(
    topic: str = Query(default="", max_length=40, description="按主题过滤（如 ai / technology / sports）"),
    difficulty: str = Query(default="", max_length=8, description="按难度过滤（A2 / B1 / B2 / C1）"),
    source_type: str = Query(default="", max_length=20, description="按来源类型过滤（text / url / rss）"),
    q: str = Query(default="", max_length=100, description="在标题 / 摘要 / 来源中搜索"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(Content)
    topic_filter = (topic or "").strip().lower()
    if topic_filter and topic_filter != "all":
        query = query.filter(func.lower(Content.topic) == topic_filter)
    difficulty_filter = (difficulty or "").strip().upper()
    if difficulty_filter and difficulty_filter != "ALL":
        query = query.filter(func.lower(Content.difficulty) == difficulty_filter.lower())
    source_filter = (source_type or "").strip().lower()
    if source_filter and source_filter != "all":
        query = query.filter(func.lower(Content.source_type) == source_filter)
    keyword = (q or "").strip().lower()
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            or_(
                func.lower(Content.title).like(like),
                func.lower(Content.summary).like(like),
                func.lower(Content.source).like(like),
            )
        )
    total = query.count()
    rows = (
        query.order_by(Content.created_at.desc(), Content.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    pages = (total + page_size - 1) // page_size if total else 0
    facets = {
        "topics": dict(db.query(Content.topic, func.count(Content.id)).group_by(Content.topic).all()),
        "difficulties": dict(db.query(Content.difficulty, func.count(Content.id)).group_by(Content.difficulty).all()),
        "source_types": dict(
            db.query(Content.source_type, func.count(Content.id)).group_by(Content.source_type).all()
        ),
    }
    return {
        "items": [serialize_content(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "filters": {
            "topic": topic_filter or None,
            "difficulty": difficulty_filter or None,
            "source_type": source_filter or None,
            "q": keyword or None,
        },
        "facets": facets,
    }


@router.get("/contents/{content_id}")
def get_content(content_id: str, db: Session = Depends(get_db)) -> dict:
    """内容详情：含完整正文 body、难度指标 metrics、主题得分 topic_scores（无需登录）。"""
    content = db.get(Content, content_id)
    if content is None:
        raise HTTPException(404, "内容不存在")
    return serialize_content(content, include_body=True)


# ---------------------------------------------------------------------------
# 导入（需要登录）
# ---------------------------------------------------------------------------


@router.post("/contents/import")
def import_content(
    payload: ContentImportRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """导入内容：``text``（粘贴文本）/ ``url``（网页文章，自动识别 RSS）/ ``rss_url``（订阅源）三选一。

    - 至少新建 1 条返回 201，全部命中重复返回 200（``duplicate: true`` 并带回已有记录）；
    - 抓取失败见模块文档（502 可重试 / 422 不可重试）。
    """
    text = (payload.text or "").strip()
    url = (payload.url or "").strip()
    rss_url = (payload.rss_url or "").strip()
    provided = [name for name, value in (("text", text), ("url", url), ("rss_url", rss_url)) if value]
    if len(provided) != 1:
        raise HTTPException(422, "text / url / rss_url 必须且只能提供一个")

    topic = (payload.topic or "").strip().lower() or None
    if topic is not None and topic not in TOPIC_LABELS:
        raise HTTPException(422, f"topic 只能是 {' / '.join(TOPIC_LABELS)}")
    source = (payload.source or "").strip() or None

    try:
        if text:
            if len(text) > MAX_IMPORT_TEXT_LENGTH:
                raise HTTPException(422, f"文本过长（最多 {MAX_IMPORT_TEXT_LENGTH} 字）")
            outcome = content_engine.ingest_text(
                db,
                text=text,
                title=payload.title,
                source=source or "manual",
                source_type="text",
                topic=topic,
                use_ai=payload.use_ai,
                user_id=user.id,
            )
            batch = IngestBatch(kind="text", outcomes=[outcome])
        elif url:
            batch = content_engine.ingest_url(
                db,
                url,
                max_items=payload.max_items,
                topic=topic,
                source=source,
                use_ai=payload.use_ai,
                user_id=user.id,
            )
        else:
            batch = content_engine.ingest_rss(
                db,
                rss_url,
                max_items=payload.max_items,
                topic=topic,
                source=source,
                use_ai=payload.use_ai,
                user_id=user.id,
            )
    except FetchError as exc:
        if exc.retryable or exc.status_code:
            suffix = "，请稍后重试" if exc.retryable else "（不可重试，请检查链接）"
            raise HTTPException(
                status_code=502,
                detail=f"抓取失败：{exc}{suffix}",
                headers={"X-Retryable": "true" if exc.retryable else "false"},
            ) from exc
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    response.status_code = 201 if batch.created else 200
    return {
        "kind": batch.kind,
        "feed_title": batch.feed_title,
        "created": batch.created,
        "duplicates": batch.duplicates,
        "items": [
            serialize_content(outcome.content, duplicate=outcome.duplicate) for outcome in batch.outcomes
        ],
        "errors": batch.errors,
    }
