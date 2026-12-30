#!/usr/bin/env python3
"""Local pronunciation coverage report for ALL dictionary words (19k).

For every word in data/dict/ecdict.sqlite checks whether the local US (美音) and UK (英音) audio
files exist under data/media/audio/words (file names are content hashes, no network involved).
Reports counts and word lists for:
  * complete    — both US and UK present
  * missing_uk  — has US, missing UK (缺英音)
  * missing_us  — has UK, missing US (缺美音)
  * missing_both — both missing (英美都缺)

Outputs:
  data/reports/audio_coverage.json  (summary + by_level + all word lists)
  data/reports/audio_missing_words.csv (word, level, us, uk, missing)
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services.audio_coverage import build_coverage  # noqa: E402


def main() -> None:
    settings = get_settings()
    data = build_coverage(settings, include_words=True)
    out_dir = settings.data_path / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "audio_coverage.json"
    # Report JSON keeps the compact summary + per-level + word lists grouped by status.
    buckets: dict[str, list[str]] = {"complete": [], "missing_uk": [], "missing_us": [], "missing_both": []}
    for w in data["words"]:
        buckets[w["status"]].append(w["word"])
    report = {"summary": data["summary"], "by_level": data["by_level"], "words": buckets}
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    csv_path = out_dir / "audio_missing_words.csv"
    order = ("missing_uk", "missing_us", "missing_both", "complete")
    by_status: dict[str, list[dict]] = {k: [] for k in order}
    for w in data["words"]:
        by_status[w["status"]].append(w)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["word", "level", "level_label", "us", "uk", "missing"])
        for key in order:
            for w in by_status[key]:
                writer.writerow([w["word"], w["level"], w["level_label"], int(w["us"]), int(w["uk"]), key])

    s = data["summary"]
    print(
        f"total={s['total_words']} complete={s['complete']} "
        f"missing_uk(缺英音)={s['missing_uk']} missing_us(缺美音)={s['missing_us']} "
        f"missing_both(英美都缺)={s['missing_both']}"
    )
    for tag, item in data["by_level"].items():
        print(
            f"  {item['label']:<4} total={item['total']:<5} complete={item['complete']:<5} "
            f"缺英={item['missing_uk']:<4} 缺美={item['missing_us']:<3} 都缺={item['missing_both']}"
        )
    print(f"report: {json_path}")
    print(f"csv:    {csv_path}")


if __name__ == "__main__":
    main()
