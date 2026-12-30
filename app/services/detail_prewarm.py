"""Concurrent pre-generation of word / phrase rich details while a video is being processed.

When AI is enabled, newly extracted vocabulary is sent to a small background thread pool right
after vocabulary extraction. Each generated detail is persisted into the SQLite `word_details`
table (shared across courses); anything already generated is simply moved/ensured in the DB
and never requested from the model twice.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from app.config import Settings, get_settings
from app.services import rich_word

logger = logging.getLogger("lingua.prewarm")

_LOCK = threading.Lock()
_EXECUTOR: ThreadPoolExecutor | None = None
_SCHEDULED: set[str] = set()
MAX_WORKERS = 4


def _get_executor() -> ThreadPoolExecutor:
    global _EXECUTOR
    with _LOCK:
        if _EXECUTOR is None:
            _EXECUTOR = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="detail-prewarm")
    return _EXECUTOR


def _base_from_item(item: dict) -> dict:
    base = {}
    for key in ("ipa", "meaning_zh", "en_def", "usage_pattern", "level"):
        if item.get(key):
            base[key] = item[key]
    if item.get("cet_tags"):
        base["cet_tags"] = list(item.get("cet_tags") or [])
    return base


def _contexts_from_item(item: dict) -> list[dict]:
    out: list[dict] = []
    for ctx in item.get("contexts") or []:
        if not isinstance(ctx, dict):
            continue
        en = ctx.get("text_en") or ctx.get("en") or ""
        zh = ctx.get("text_zh") or ctx.get("zh") or ""
        if en:
            out.append({"en": en, "zh": zh})
    return out[:3]


def _run_one(term: str, item_type: str, base: dict, contexts: list[dict], settings: Settings) -> None:
    key = f"{'phrase' if item_type == 'phrase' else 'word'}:{' '.join(term.lower().split())}"
    from app.db import get_session_factory

    db = get_session_factory()()
    try:
        existing = rich_word.peek_cached(term, item_type, settings, db=db)
        if existing:
            # Already generated earlier (JSON cache or DB): make sure it lives in SQLite too.
            rich_word.save_detail_to_db(db, existing)
            return
        detail = rich_word.get_detail(
            term,
            item_type,
            settings=settings,
            base=base,
            contexts=contexts,
            allow_ai=True,
            db=db,
        )
        if isinstance(detail, dict):
            try:
                from app.services import audio_prewarm

                audio_prewarm.schedule_detail(detail, settings)
            except Exception:
                logger.debug("audio prewarm for detail relations failed for %s", term, exc_info=True)
    except Exception:
        logger.exception("prewarm detail failed for %s (%s)", term, item_type)
    finally:
        try:
            db.close()
        except Exception:
            pass
        with _LOCK:
            _SCHEDULED.discard(key)


def schedule_items(items: list[dict], settings: Settings | None = None) -> int:
    """Queue background rich-detail generation for extracted words / phrases. Returns queued count."""
    settings = settings or get_settings()
    if not settings.ai_enabled:
        return 0
    if not items:
        return 0
    # With unlimited 专四/专八 extraction a video can carry 150+ words; keep the AI pre-generation
    # bounded to the highest-priority items (words are already sorted by importance, then phrases).
    MAX_ITEMS_PER_VIDEO = 80
    unique: dict[str, dict] = {}
    for item in items[:MAX_ITEMS_PER_VIDEO]:
        term = " ".join(str(item.get("term") or "").strip().split())
        if not term:
            continue
        kind = "phrase" if item.get("item_type") == "phrase" else "word"
        key = f"{kind}:{term.lower()}"
        if key not in unique:
            unique[key] = {"term": term, "item_type": kind, "raw": item}
    if not unique:
        return 0

    existing_db: set[str] = set()
    try:
        from app.db import get_session_factory
        from app.models import WordDetail

        db = get_session_factory()()
        try:
            keys = list(unique.keys())
            for start in range(0, len(keys), 200):
                batch = keys[start : start + 200]
                existing_db.update(
                    row[0]
                    for row in db.query(WordDetail.term_key).filter(WordDetail.term_key.in_(batch)).all()
                )
        finally:
            db.close()
    except Exception:
        existing_db = set()

    queued = 0
    executor = _get_executor()
    for key, info in unique.items():
        if key in existing_db:
            continue
        with _LOCK:
            if key in _SCHEDULED:
                continue
            _SCHEDULED.add(key)
        raw = info["raw"]
        base = _base_from_item(raw)
        contexts = _contexts_from_item(raw)
        try:
            executor.submit(_run_one, info["term"], info["item_type"], base, contexts, settings)
            queued += 1
        except Exception:
            with _LOCK:
                _SCHEDULED.discard(key)
            logger.exception("failed to queue prewarm for %s", info["term"])
    if queued:
        logger.info("queued %s word/phrase detail pre-generation tasks", queued)
    return queued


def schedule_for_video(video_id: str, settings: Settings | None = None) -> int:
    """Backfill helper: queue details for an existing video's stored words & phrases."""
    settings = settings or get_settings()
    if not settings.ai_enabled:
        return 0
    from app.db import get_session_factory
    from app.models import Video, VideoWord

    db = get_session_factory()()
    try:
        video = db.get(Video, video_id)
        if video is None:
            return 0
        items = []
        for w in db.query(VideoWord).filter(VideoWord.video_id == video_id).all():
            items.append(
                {
                    "term": w.term,
                    "item_type": w.item_type,
                    "ipa": w.ipa,
                    "meaning_zh": w.meaning_zh,
                    "en_def": w.en_def,
                    "usage_pattern": w.usage_pattern,
                    "level": w.level,
                    "cet_tags": list(w.cet_tags or []),
                    "contexts": list(w.contexts or []),
                }
            )
        return schedule_items(items, settings)
    finally:
        db.close()
