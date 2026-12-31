#!/usr/bin/env python3
"""Idempotent practice item bank upsert by item_hash (PROP-02-A/C).

Usage: python scripts/seed_practice_items.py [--file data/practice/*.json] [--dry-run]
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import get_session_factory, init_db  # noqa: E402
from app.services import practice_bank  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", nargs="*", default=sorted(glob.glob(str(ROOT / "resources" / "practice" / "*.json"))))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not args.file:
        raise SystemExit("没有找到题库文件 resources/practice/*.json")
    init_db()
    db = get_session_factory()()
    try:
        total = {"inserted": 0, "updated": 0, "skipped": 0}
        for path in args.file:
            stats = practice_bank.upsert_file(db, Path(path), dry_run=args.dry_run)
            print(f"{Path(path).name}: total={stats['total']} inserted={stats['inserted']} skipped={stats['skipped']}")
            for k in total:
                total[k] += stats.get(k, 0)
        print("SUMMARY", total, "DRY_RUN" if args.dry_run else "COMMITTED")
    finally:
        db.close()


if __name__ == "__main__":
    main()
