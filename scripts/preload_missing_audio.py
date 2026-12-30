#!/usr/bin/env python3
"""Batch preload US + UK pronunciation audio for dictionary words that have no local audio yet.

Processes one level batch at a time in this order:
  初中(zk) -> 高中(gk) -> 四级(cet4) -> 六级(cet6) -> 专四(tem4) -> 专八(tem8) -> 进阶(ky/toefl/ielts/gre) -> 未分级

For every word both accents are ensured (files that already exist are reused; usually both are missing).
Bulk mode uses Youdao US/UK first (fast, reliable for single words), then DictionaryAPI.dev, then macOS
`say`, skipping the Merriam-Webster API lookup to avoid rate limits for 17k words. Results are written to
data/cache/word_audio_index.json (debounced) and live progress to data/reports/audio_preload_status.json
(read by GET /api/v1/audio/preload/status and the admin panel). Safe to re-run: it only processes words
still missing at least one accent.

Usage:
  python scripts/preload_missing_audio.py                # all levels, 16 workers
  python scripts/preload_missing_audio.py --dry-run      # show the plan only
  python scripts/preload_missing_audio.py --levels zk,gk --limit 20
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services import audio  # noqa: E402
from app.services.audio_coverage import build_coverage  # noqa: E402

# UI-visible level order; 进阶 merges 考研 / 托福 / 雅思 / GRE into one batch.
BATCHES: list[tuple[str, str]] = [
    ("zk", "初中"),
    ("gk", "高中"),
    ("cet4", "四级"),
    ("cet6", "六级"),
    ("tem4", "专四"),
    ("tem8", "专八"),
    ("advanced", "进阶"),
    ("untagged", "未分级"),
]
ADV_TAGS = {"ky", "toefl", "ielts", "gre"}
KNOWN_TAGS = {bid for bid, _ in BATCHES if bid != "advanced"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def batch_of(level: str | None) -> str:
    tag = (level or "").strip()
    if not tag or tag == "untagged":
        return "untagged"
    if tag in ADV_TAGS:
        return "advanced"
    return tag if tag in KNOWN_TAGS else "untagged"


def write_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] cannot write {path}: {exc}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="按等级分批预下载缺失的 US/UK 单词语音")
    parser.add_argument("--levels", default="", help="只处理指定等级，逗号分隔：zk,gk,cet4,cet6,tem4,tem8,advanced,untagged")
    parser.add_argument("--workers", type=int, default=16, help="并发线程数（默认 16）")
    parser.add_argument("--limit", type=int, default=0, help="每个等级最多处理多少个词（测试用，默认 0 = 全部）")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不下载")
    args = parser.parse_args()

    settings = get_settings()
    reports_dir = settings.data_path / "reports"
    status_path = reports_dir / "audio_preload_status.json"
    failed_path = reports_dir / "audio_preload_failed.json"

    # Bulk mode: Youdao (US type=2 / UK type=1) -> DictionaryAPI.dev -> local say; skip Merriam lookup.
    bulk_settings = settings.model_copy(update={"word_audio_source": "youdao", "enable_dictionaryapi_audio": True})

    coverage = build_coverage(settings, include_words=True)
    groups: dict[str, list[dict]] = {bid: [] for bid, _ in BATCHES}
    for w in coverage["words"]:
        if w["status"] == "complete":
            continue
        groups.setdefault(batch_of(w.get("level")), []).append(w)

    wanted = [s.strip().lower() for s in args.levels.split(",") if s.strip()]
    if wanted:
        unknown = [s for s in wanted if s not in {bid for bid, _ in BATCHES}]
        if unknown:
            raise SystemExit(f"unknown levels: {unknown}; valid: {[b for b, _ in BATCHES]}")

    plan_levels: list[dict] = []
    batches: dict[str, list[str]] = {}
    for bid, label in BATCHES:
        if wanted and bid not in wanted:
            continue
        words = [w["word"] for w in groups.get(bid, [])]
        if args.limit and args.limit > 0:
            words = words[: args.limit]
        if not words:
            continue
        batches[bid] = words
        plan_levels.append(
            {
                "id": bid,
                "label": label,
                "total": len(words),
                "done": 0,
                "ok": 0,
                "partial": 0,
                "failed": 0,
                "status": "pending",
            }
        )
    total_words = sum(p["total"] for p in plan_levels)
    before = coverage["summary"]

    if args.dry_run:
        print(f"plan: {len(plan_levels)} levels, {total_words} words missing audio (workers={args.workers})")
        for p in plan_levels:
            print(f"  {p['label']:<4} ({p['id']:<8}) {p['total']} words")
        print(f"before: {before}")
        return

    status: dict = {
        "status": "running",
        "phase": "main",
        "pid": os.getpid(),
        "started_at": now_iso(),
        "updated_at": now_iso(),
        "finished_at": None,
        "current_level": plan_levels[0]["id"] if plan_levels else "",
        "current_level_label": plan_levels[0]["label"] if plan_levels else "",
        "workers": args.workers,
        "total_words": total_words,
        "done_words": 0,
        "ok_words": 0,
        "partial_words": 0,
        "failed_words": 0,
        "levels": plan_levels,
        "before": before,
        "after": None,
        "failed_report": str(failed_path),
        "note": "按最低等级分批（进阶 = 考研 + 托福 + 雅思 + GRE）；每词补齐缺失的 US/UK 音频，已存在的文件直接复用",
    }
    last_write = 0.0

    def write_status(force: bool = False) -> None:
        nonlocal last_write
        now = time.monotonic()
        if not force and now - last_write < 0.8:
            return
        status["updated_at"] = now_iso()
        write_json(status_path, status)
        last_write = now

    if total_words == 0:
        status.update({"status": "completed", "finished_at": now_iso(), "current_level": "", "current_level_label": "", "after": before})
        write_json(failed_path, {"generated_at": now_iso(), "summary": status, "failed": []})
        write_status(force=True)
        print("no missing audio words — nothing to do")
        return

    write_json(status_path, status)
    print(f"start: {len(plan_levels)} levels, {total_words} words, workers={args.workers}", flush=True)

    failed_records: list[dict] = []
    stopping = {"flag": False}

    def _handle_signal(signum, _frame):  # noqa: ANN001
        stopping["flag"] = True
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    def work(word: str) -> dict:
        result = {"us": False, "uk": False}
        for accent in ("us", "uk"):
            # If a previous run cached a negative result (transient Youdao drop / say timeout),
            # forget it so this run retries the accent again.
            dest = bulk_settings.audio_words_path / audio.audio_filename(word, accent)
            if not (dest.exists() and dest.stat().st_size > 600):
                try:
                    audio.forget_missing(word, accent, bulk_settings)
                except Exception:
                    pass
            try:
                rel = audio.word_audio_file(word, accent, bulk_settings)
                result[accent] = bool(rel)
            except Exception:
                result[accent] = False
        return result

    started = time.monotonic()
    pool = ThreadPoolExecutor(max_workers=max(1, args.workers))
    try:
        if True:
            for plan in plan_levels:
                if stopping["flag"]:
                    break
                words = batches[plan["id"]]
                plan["status"] = "running"
                status["current_level"] = plan["id"]
                status["current_level_label"] = plan["label"]
                write_status(force=True)
                audio.flush_index(settings)
                print(f"[{plan['label']}] start {len(words)} words", flush=True)
                level_started = time.monotonic()
                last_flush = time.monotonic()
                futures = {pool.submit(work, word): word for word in words}
                for fut in as_completed(futures):
                    word = futures[fut]
                    try:
                        res = fut.result()
                    except Exception:
                        res = {"us": False, "uk": False}
                    both = res["us"] and res["uk"]
                    partial = res["us"] != res["uk"]
                    plan["done"] += 1
                    status["done_words"] += 1
                    if both:
                        plan["ok"] += 1
                        status["ok_words"] += 1
                    elif partial:
                        plan["partial"] += 1
                        status["partial_words"] += 1
                    else:
                        plan["failed"] += 1
                        status["failed_words"] += 1
                    if not both:
                        failed_records.append(
                            {"word": word, "batch": plan["id"], "level": plan["label"], "us": res["us"], "uk": res["uk"]}
                        )
                    now = time.monotonic()
                    if now - last_flush >= 2.0:
                        audio.flush_index(settings)
                        last_flush = now
                    write_status()
                    if plan["done"] % 100 == 0 or plan["done"] == plan["total"]:
                        elapsed = now - level_started
                        rate = plan["done"] / elapsed if elapsed > 0 else 0
                        print(
                            f"[{plan['label']}] {plan['done']}/{plan['total']} ok={plan['ok']} partial={plan['partial']} failed={plan['failed']} "
                            f"({rate:.1f} words/s)",
                            flush=True,
                        )
                plan["status"] = "done"
                audio.flush_index(settings)
                write_status(force=True)
                print(
                    f"[{plan['label']}] done in {time.monotonic() - level_started:.1f}s: ok={plan['ok']} partial={plan['partial']} failed={plan['failed']}",
                    flush=True,
                )
        # ---- automatic retry pass for words that still miss one accent (transient failures) --------
        if failed_records:
            print(f"retry pass: {len(failed_records)} words still missing an accent", flush=True)
            status["phase"] = "retry"
            write_status(force=True)
            retry_map: dict[int, dict] = {}
            with ThreadPoolExecutor(max_workers=min(6, max(1, args.workers))) as rpool:
                rfuts = {rpool.submit(work, rec["word"]): rec for rec in failed_records}
                for fut in as_completed(rfuts):
                    rec = rfuts[fut]
                    try:
                        retry_map[id(rec)] = fut.result()
                    except Exception:
                        retry_map[id(rec)] = {"us": rec["us"], "uk": rec["uk"]}
            remaining: list[dict] = []
            for rec in failed_records:
                res = retry_map.get(id(rec)) or {"us": rec["us"], "uk": rec["uk"]}
                if not (res["us"] and res["uk"]):
                    remaining.append({**rec, "us": bool(res["us"]), "uk": bool(res["uk"])})
            for plan in plan_levels:
                bad = [r for r in remaining if r["batch"] == plan["id"]]
                plan["partial"] = sum(1 for r in bad if r["us"] != r["uk"])
                plan["failed"] = sum(1 for r in bad if not r["us"] and not r["uk"])
                plan["ok"] = plan["total"] - plan["partial"] - plan["failed"]
            status["ok_words"] = sum(p["ok"] for p in plan_levels)
            status["partial_words"] = sum(p["partial"] for p in plan_levels)
            status["failed_words"] = sum(p["failed"] for p in plan_levels)
            failed_records = remaining
            audio.flush_index(settings)
            write_status(force=True)
            print(f"retry pass done: {len(failed_records)} words still missing", flush=True)

        after = build_coverage(settings, include_words=False)["summary"]
        status["after"] = after
        status["phase"] = "done"
        status["finished_at"] = now_iso()
        status["current_level"] = ""
        status["current_level_label"] = ""
        status["status"] = "completed"
        status["elapsed_seconds"] = round(time.monotonic() - started, 1)
        write_json(
            failed_path,
            {
                "generated_at": now_iso(),
                "total": len(failed_records),
                "records": failed_records,
                "summary": {k: status[k] for k in ("total_words", "done_words", "ok_words", "partial_words", "failed_words")},
            },
        )
        audio.flush_index(settings)
        write_status(force=True)
        print(f"completed in {status['elapsed_seconds']:.1f}s; after: {after}", flush=True)
        pool.shutdown(wait=False, cancel_futures=True)
    except KeyboardInterrupt:
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        status["status"] = "stopped"
        status["finished_at"] = now_iso()
        status["elapsed_seconds"] = round(time.monotonic() - started, 1)
        write_json(
            failed_path,
            {
                "generated_at": now_iso(),
                "total": len(failed_records),
                "records": failed_records,
                "summary": {k: status[k] for k in ("total_words", "done_words", "ok_words", "partial_words", "failed_words")},
                "stopped": True,
            },
        )
        audio.flush_index(settings)
        write_status(force=True)
        print(f"stopped after {status['done_words']}/{status['total_words']} words", flush=True)


if __name__ == "__main__":
    main()
