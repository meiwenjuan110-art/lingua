from __future__ import annotations

import logging
import os
from concurrent.futures import Future, ThreadPoolExecutor

from app.config import get_settings

logger = logging.getLogger("lingua.runner")

_EXECUTOR: ThreadPoolExecutor | None = None


def _executor() -> ThreadPoolExecutor:
    global _EXECUTOR
    if _EXECUTOR is None:
        _EXECUTOR = ThreadPoolExecutor(
            max_workers=int(os.environ.get("LINGUA_JOB_WORKERS", "3")),
            thread_name_prefix="lingua-job",
        )
    return _EXECUTOR


def run_job(fn, *args, **kwargs) -> Future | None:
    """Run a background job, or inline when SYNC_JOBS=true (tests / CLI tooling)."""
    if get_settings().sync_jobs:
        fn(*args, **kwargs)
        return None

    def wrapped():
        try:
            return fn(*args, **kwargs)
        except Exception:  # pragma: no cover - defensive; jobs also catch their own errors
            logger.exception("background job crashed: %s", getattr(fn, "__name__", fn))
            return None

    return _executor().submit(wrapped)
