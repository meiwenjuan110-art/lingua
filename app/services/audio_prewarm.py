"""Parallel pre-generation of US + UK pronunciation audio.

While a video is being parsed, right after vocabulary extraction, the terms that can show a speaker
anywhere in the UI are queued into a small background thread pool:

  * every target word / phrase of the lesson;
  * every 近似音 / 近似形 / 一词多音 related term of those words;
  * related words of rich word details (derivatives / synonyms / antonyms) as soon as generated.

Each term resolves both accents (US and UK) in parallel. Audio that already exists locally is reused
instantly; results (including "this accent has no audio") are stored in data/cache/word_audio_index.json
for the whole app (see services/audio.py). Nothing blocks page requests: ingestion only waits a bounded
amount of time before marking the lesson ready so that the course page opens with audio already cached.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait

from app.config import Settings, get_settings
from app.services import audio, confusables

logger = logging.getLogger("lingua.audio_prewarm")

_LOCK = threading.Lock()
_EXECUTOR: ThreadPoolExecutor | None = None
_PENDING: dict[str, Future | None] = {}
MAX_WORKERS = 10


def _norm(term: str) -> str:
    return " ".join((term or "").strip().lower().replace("’", "'").split())


def _get_executor() -> ThreadPoolExecutor:
    global _EXECUTOR
    with _LOCK:
        if _EXECUTOR is None:
            _EXECUTOR = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="audio-prewarm")
    return _EXECUTOR


def _run(term: str, settings: Settings) -> None:
    try:
        for accent in ("us", "uk"):
            try:
                audio.word_audio_file(term, accent, settings)
            except Exception:
                logger.debug("audio prewarm failed for %s (%s)", term, accent, exc_info=True)
    finally:
        with _LOCK:
            _PENDING.pop(_norm(term), None)


def _needs_work(term: str, settings: Settings) -> bool:
    info = audio.audio_info(term, settings)
    return not (info["us"]["known"] and info["uk"]["known"])


def ensure_terms(terms: list[str] | set[str], settings: Settings | None = None) -> int:
    """Queue US + UK audio generation for the given terms. Returns number of newly queued terms."""
    settings = settings or get_settings()
    if settings.word_audio_source == "none":
        return 0
    executor = _get_executor()
    seen: set[str] = set()
    queued = 0
    for raw in terms or []:
        term = " ".join(str(raw or "").strip().split())
        if not term or len(term) > 120:
            continue
        key = _norm(term)
        if not key or key in seen:
            continue
        seen.add(key)
        if not _needs_work(term, settings):
            continue
        with _LOCK:
            if key in _PENDING:
                continue
            _PENDING[key] = None  # reserve so concurrent callers do not double-queue
        try:
            fut = executor.submit(_run, term, settings)
        except Exception:
            with _LOCK:
                _PENDING.pop(key, None)
            logger.exception("failed to queue audio prewarm for %s", term)
            continue
        with _LOCK:
            _PENDING[key] = fut
        queued += 1
    return queued


def pending_count() -> int:
    with _LOCK:
        return sum(1 for f in _PENDING.values() if f is None or not f.done())


def wait_pending(timeout: float | None = None) -> int:
    """Wait for queued audio tasks (at most ``timeout`` seconds). Returns how many are still pending."""
    with _LOCK:
        futures = [f for f in _PENDING.values() if isinstance(f, Future)]
    if not futures:
        return 0
    wait(futures, timeout=timeout)
    return sum(1 for f in futures if not f.done())


def terms_for_confusables(term: str, item_type: str = "word") -> list[str]:
    if not term or item_type == "phrase":
        return []
    try:
        data = confusables.for_word(term, "word")
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    out: list[str] = []
    for key in ("sounds", "forms", "homophones"):
        for item in data.get(key) or []:
            if isinstance(item, dict):
                t = str(item.get("term") or item.get("word") or "").strip()
                if t:
                    out.append(t)
    for key in ("heteronyms", "homographs"):
        for group in data.get(key) or []:
            if isinstance(group, dict):
                t = str(group.get("term") or "").strip()
                if t:
                    out.append(t)
    return out


def terms_for_items(items: list[dict]) -> list[str]:
    """Target words / phrases plus every confusable (近似音 / 近似形 / 一词多音) term."""
    terms: list[str] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term") or "").strip()
        if not term:
            continue
        terms.append(term)
        kind = "phrase" if item.get("item_type") == "phrase" else "word"
        terms.extend(terms_for_confusables(term, kind))
    return terms


def terms_for_detail(detail: dict) -> list[str]:
    """Speakers that appear inside the rich word detail modal: derivatives / synonyms / antonyms."""
    if not isinstance(detail, dict):
        return []
    terms: list[str] = []
    main_term = str(detail.get("term") or "").strip()
    if main_term:
        terms.append(main_term)
    for key, field in (("derivatives", "word"), ("synonyms", "term"), ("antonyms", "term")):
        for item in detail.get(key) or []:
            if isinstance(item, dict):
                t = str(item.get(field) or "").strip()
                if t:
                    terms.append(t)
    return terms


def schedule_items(items: list[dict], settings: Settings | None = None) -> int:
    terms = terms_for_items(items)
    queued = ensure_terms(terms, settings)
    if queued:
        logger.info("queued %s audio pre-generation tasks (words + confusables)", queued)
    return queued


def schedule_detail(detail: dict, settings: Settings | None = None) -> int:
    terms = terms_for_detail(detail)
    # Related words may bring their own confusables when a speaker chip opens; queue main ones only.
    queued = ensure_terms(terms, settings)
    if queued:
        logger.info("queued %s audio pre-generation tasks (rich detail relations)", queued)
    return queued


def schedule_video(video_id: str, settings: Settings | None = None) -> int:
    """Backfill helper: queue audio for an existing video's stored words, phrases and confusables."""
    settings = settings or get_settings()
    if settings.word_audio_source == "none":
        return 0
    from app.db import get_session_factory
    from app.models import VideoWord

    db = get_session_factory()()
    try:
        items = [
            {"term": w.term, "item_type": w.item_type}
            for w in db.query(VideoWord).filter(VideoWord.video_id == video_id).all()
        ]
        return schedule_items(items, settings)
    finally:
        db.close()
