#!/usr/bin/env python3
"""Batch-generate rich word/phrase detail cards with a model, resumably and within budget.

Priority order (default ``--source video``):
  video   distinct terms actually used by ready courses (video_words), highest value first
  dict    dictionary headwords (ecdict.sqlite entries), ordered by frequency
  phrases dictionary phrases (ecdict.sqlite dict_phrases)

Guarantees:
  * already-generated terms (word_details v2 or data/cache/word_details.json) are skipped;
  * each term is persisted into SQLite word_details immediately after generation;
  * an append-only JSONL ledger (data/cache/backfill_word_details.jsonl) records every attempt,
    so an interrupted run can be resumed without repeating successful terms;
  * token / cost budgets stop the run early (conservative char-based token estimate);
  * AI failures never abort the batch, and missing AI config degrades to offline detail.

Examples:
  python scripts/backfill_word_details.py --source video --limit 20 --concurrency 4
  python scripts/backfill_word_details.py --source all --limit 5000 --max-tokens 10000000 --concurrency 6
  python scripts/backfill_word_details.py --source video --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import get_session_factory  # noqa: E402
from app.services import rich_word  # noqa: E402

LEDGER_NAME = "backfill_word_details.jsonl"
_ACCOUNT_LOCK = threading.Lock()
_ACCOUNT = {"tokens": 0.0, "cost_cny": 0.0, "ok": 0, "failed": 0, "skipped": 0}


def _cache_dir(settings) -> Path:
    return Path(settings.data_dir) / "cache"


def load_existing(settings) -> set[str]:
    """Terms that already have a v2 detail (DB + JSON cache)."""
    keys: set[str] = set()
    try:
        db = get_session_factory()()
        try:
            from app.models import WordDetail

            for k in db.query(WordDetail.term_key).filter(WordDetail.version == rich_word.WORD_DETAIL_VERSION):
                keys.add(k[0])
        finally:
            db.close()
    except Exception:
        pass
    cache = _cache_dir(settings) / "word_details.json"
    if cache.exists():
        try:
            for k in json.loads(cache.read_text(encoding="utf-8")):
                keys.add(k)
        except Exception:
            pass
    return keys


def ledger_done(settings) -> set[str]:
    path = _cache_dir(settings) / LEDGER_NAME
    done: set[str] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if row.get("status") == "ok":
                    done.add(row["key"])
            except Exception:
                continue
    return done


def append_ledger(settings, row: dict) -> None:
    path = _cache_dir(settings) / LEDGER_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    with _ACCOUNT_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def candidates(settings, source: str, existing: set[str], ledger: set[str]) -> list[tuple[str, str, str]]:
    """Return [(term, item_type, priority), ...] not yet generated."""
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()

    if source in ("video", "all"):
        conn = sqlite3.connect(str(settings.db_path))
        try:
            rows = conn.execute(
                "SELECT DISTINCT lower(trim(term)), item_type FROM video_words "
                "WHERE term IS NOT NULL AND trim(term) != '' ORDER BY term"
            ).fetchall()
        finally:
            conn.close()
        for term, kind in rows:
            key = rich_word._detail_cache_key(term, "phrase" if kind == "phrase" else "word")
            if key in existing or key in ledger or key in seen:
                continue
            seen.add(key)
            out.append((term.strip(), "phrase" if kind == "phrase" else "word", "video"))

    if source in ("dict", "all"):
        conn = sqlite3.connect(str(settings.dict_sqlite_path))
        try:
            rows = conn.execute(
                "SELECT word, COALESCE(frq,0), COALESCE(bnc,0), COALESCE(collins,0) "
                "FROM entries ORDER BY (frq>0) DESC, frq ASC, collins DESC, word ASC"
            ).fetchall()
        finally:
            conn.close()
        for word, *_ in rows:
            key = rich_word._detail_cache_key(word, "word")
            if key in existing or key in ledger or key in seen:
                continue
            seen.add(key)
            out.append((word.strip().lower(), "word", "dict"))

    if source in ("phrases", "all"):
        conn = sqlite3.connect(str(settings.dict_sqlite_path))
        try:
            rows = conn.execute("SELECT phrase FROM dict_phrases ORDER BY phrase").fetchall()
        finally:
            conn.close()
        for (phrase,) in rows:
            key = rich_word._detail_cache_key(phrase, "phrase")
            if key in existing or key in ledger or key in seen:
                continue
            seen.add(key)
            out.append((phrase.strip().lower(), "phrase", "phrases"))
    return out


def in_night_window() -> bool:
    """Token Plan night discount: 22:00 - 08:00 Beijing time (no timezone conversion needed on host)."""
    hour = datetime.now().hour
    return hour >= 22 or hour < 8


class UsageMeter:
    """Wrap rich_word.chat_completion to conservatively estimate tokens for budget control."""

    def __init__(self, price_in: float, price_out: float, discount: float = 1.0, ai_retry: int = 1):
        self.orig = rich_word.chat_completion
        self.price_in = price_in
        self.price_out = price_out
        self.discount = discount
        self.ai_retry = max(0, ai_retry)
        self.local = threading.local()

    def __call__(self, settings, messages, **kwargs):
        prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)
        t0 = time.perf_counter()
        content = None
        for attempt in range(self.ai_retry + 1):
            content = self.orig(settings, messages, **kwargs)
            if content:
                break
            if attempt < self.ai_retry:
                time.sleep(1.2 + attempt * 0.8)
        elapsed = time.perf_counter() - t0
        out_chars = len(content or "")
        # Conservative: Chinese-heavy prompt ~1.8 chars/token, JSON output ~2.0 chars/token.
        est_in = int(prompt_chars / 1.8) + 1
        est_out = int(out_chars / 2.0) + 1
        est_tokens = est_in + est_out
        est_cost = ((est_in / 1000.0) * self.price_in + (est_out / 1000.0) * self.price_out) * self.discount
        with _ACCOUNT_LOCK:
            _ACCOUNT["tokens"] += est_tokens
            _ACCOUNT["cost_cny"] += est_cost
        self.local.last = {"est_tokens": est_tokens, "est_cost_cny": round(est_cost, 6), "elapsed_s": round(elapsed, 2)}
        return content


def generate_one(term: str, kind: str, priority: str, settings, meter: UsageMeter) -> dict:
    key = rich_word._detail_cache_key(term, kind)
    db = get_session_factory()()
    t0 = time.perf_counter()
    try:
        detail = rich_word.get_detail(term, kind, settings=settings, db=db, allow_ai=True)
        usage = getattr(meter.local, "last", {"est_tokens": 0, "est_cost_cny": 0.0, "elapsed_s": 0.0})
        status = "ok" if detail and detail.get("source") == "ai" else "offline"
        row = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "key": key,
            "term": term,
            "item_type": kind,
            "priority": priority,
            "status": status,
            "source": (detail or {}).get("source"),
            "model": (detail or {}).get("model"),
            "elapsed_s": round(time.perf_counter() - t0, 2),
            **usage,
        }
        return row
    except Exception as exc:  # noqa: BLE001
        return {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "key": key,
            "term": term,
            "item_type": kind,
            "priority": priority,
            "status": "failed",
            "error": str(exc)[:300],
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }
    finally:
        db.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill rich word details with budget and resume support")
    ap.add_argument("--source", choices=("video", "dict", "phrases", "all"), default="video")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--max-tokens", type=int, default=0, help="0 = no token cap")
    ap.add_argument("--max-cny", type=float, default=0.0, help="0 = no cost cap")
    ap.add_argument("--price-in", type=float, default=0.0, help="CNY per 1k prompt tokens")
    ap.add_argument("--price-out", type=float, default=0.0, help="CNY per 1k completion tokens")
    ap.add_argument("--discount", type=float, default=1.0, help="Billing discount (0.4 for Token Plan night 22:00-08:00)")
    ap.add_argument("--night-only", action="store_true", help="Run only during 22:00-08:00 night discount window")
    ap.add_argument("--db-only-cache", action="store_true", help="Skip rewriting the 14MB JSON cache; SQLite word_details is authoritative (DB-first lookup)")
    ap.add_argument("--ai-retry", type=int, default=1, help="Extra attempts when the model call returns None (429/5xx/timeout)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.night_only and not in_night_window():
        print("OUTSIDE_NIGHT_WINDOW 22:00-08:00, nothing submitted")
        return 0

    settings = get_settings()
    existing = load_existing(settings)
    ledger = ledger_done(settings)
    todo = candidates(settings, args.source, existing, ledger)
    plan = todo[args.offset : args.offset + args.limit]
    print(
        f"POOL source={args.source} remaining={len(todo)} existing={len(existing)} "
        f"ledger_ok={len(ledger)} plan={len(plan)} night={in_night_window()} discount={args.discount}"
    )
    if args.dry_run:
        for t, k, p in plan[:15]:
            print(f"  {p:8} {k:7} {t}")
        return 0
    if not plan:
        return 0

    meter = UsageMeter(args.price_in, args.price_out, args.discount, args.ai_retry)
    rich_word.chat_completion = meter  # type: ignore[assignment]
    if args.db_only_cache:
        # get_detail / peek_cached both read SQLite word_details first; skipping the full
        # 14MB JSON rewrite per term removes a global lock and ~1TB of disk churn on 70k terms.
        rich_word._save_cache = lambda settings, cache: None  # type: ignore[assignment]
    stopped = threading.Event()
    t0 = time.perf_counter()
    workers = max(1, args.concurrency)

    # Stream submissions so budget / night-window stops take effect immediately.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        queue = iter(plan)
        inflight: set = set()
        for _ in range(workers):
            nxt = next(queue, None)
            if nxt is not None:
                inflight.add(pool.submit(generate_one, *nxt, settings, meter))
        while inflight and not stopped.is_set():
            fut = next(as_completed(inflight))
            inflight.discard(fut)
            row = fut.result()
            append_ledger(settings, row)
            if row["status"] == "ok":
                _ACCOUNT["ok"] += 1
            elif row["status"] == "offline":
                _ACCOUNT["skipped"] += 1
            else:
                _ACCOUNT["failed"] += 1
            if row["status"] == "ok":
                print(f"OK   {row['term']:28} {row['elapsed_s']:5.1f}s est_tok={row['est_tokens']:5} {row['source']}", flush=True)
            else:
                print(f"{row['status'].upper():4} {row['term']:28} {row.get('error','')[:90]}", flush=True)
            if args.max_tokens and _ACCOUNT["tokens"] >= args.max_tokens:
                print(f"BUDGET_STOP tokens={_ACCOUNT['tokens']:.0f} >= {args.max_tokens}")
                stopped.set()
            if args.max_cny and _ACCOUNT["cost_cny"] >= args.max_cny:
                print(f"BUDGET_STOP cost_cny={_ACCOUNT['cost_cny']:.2f} >= {args.max_cny}")
                stopped.set()
            if args.night_only and not in_night_window():
                print("NIGHT_WINDOW_END 08:00 reached, stop submitting")
                stopped.set()
            done = _ACCOUNT["ok"] + _ACCOUNT["skipped"] + _ACCOUNT["failed"]
            if done % 100 == 0:
                rate = done / max(0.1, time.perf_counter() - t0)
                remain = len(todo) - done
                print(
                    f"PROGRESS done={done}/{len(todo)} ok={_ACCOUNT['ok']} failed={_ACCOUNT['failed']} "
                    f"cost_cny={_ACCOUNT['cost_cny']:.2f} rate={rate:.2f}/s eta_min={remain / max(rate, 0.01) / 60:.0f}",
                    flush=True,
                )
            if stopped.is_set():
                break
            nxt = next(queue, None)
            if nxt is not None:
                inflight.add(pool.submit(generate_one, *nxt, settings, meter))

    elapsed = time.perf_counter() - t0
    print(
        "SUMMARY",
        json.dumps(
            {
                "ok": _ACCOUNT["ok"],
                "offline": _ACCOUNT["skipped"],
                "failed": _ACCOUNT["failed"],
                "est_tokens": int(_ACCOUNT["tokens"]),
                "est_cost_cny": round(_ACCOUNT["cost_cny"], 3),
                "elapsed_s": round(elapsed, 1),
                "avg_s_per_ok": round(elapsed / max(1, _ACCOUNT["ok"]), 2),
            },
            ensure_ascii=False,
        ),
    )
    return 0 if _ACCOUNT["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
