"""Backfill Chinese translations for example sentences stored in word_details.

Order of resolution:
  1. exact match against the aligned course subtitles (sentences.text_en -> text_zh)
  2. remaining few sentences: translate with the configured AI model (batches)
  3. anything still missing is reported at the end (left empty, never guessed)

Usage (inside the container):  python scripts/backfill_example_zh.py [--no-ai]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.services import ai  # noqa: E402


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _load_sentence_map(db_path: Path) -> dict[str, str]:
    conn = sqlite3.connect(str(db_path))
    out: dict[str, str] = {}
    try:
        for en, zh in conn.execute("SELECT text_en, text_zh FROM sentences"):
            if en and zh and str(zh).strip():
                out.setdefault(_norm(en), str(zh).strip())
    finally:
        conn.close()
    return out


def _ai_translate(settings, sentences: list[str]) -> list[str | None]:
    if not sentences:
        return []
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sentences))
    messages = [
        {"role": "system", "content": "你是英语学习词典编辑，翻译要贴近口语、自然简洁，并结合单词在句中的用法。"},
        {"role": "user", "content": (
            "请把下面每个英文例句翻译成简体中文。只输出 JSON 对象，不要解释：\n"
            '{"items":[{"i":0,"zh":"中文翻译"}, ...]}\n\n句子：\n' + numbered
        )},
    ]
    content = ai.chat_completion(settings, messages, temperature=0.2, max_tokens=2000, json_mode=True)
    parsed = ai.parse_json_object(content)
    if not parsed:
        return [None] * len(sentences)
    out: list[str | None] = [None] * len(sentences)
    for item in parsed.get("items") or []:
        try:
            idx = int(item.get("i"))
        except (TypeError, ValueError):
            continue
        zh = str(item.get("zh") or "").strip()
        if 0 <= idx < len(sentences) and zh:
            out[idx] = zh
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ai", action="store_true")
    args = ap.parse_args()

    settings = get_settings()
    db_path = settings.data_path / "lingua_video.db"
    sent_map = _load_sentence_map(db_path)
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT id, term, payload FROM word_details").fetchall()
    print(f"word_details rows={len(rows)} sentence_map={len(sent_map)}", flush=True)

    # pass 1: subtitle alignment
    changed = 0
    missing: list[tuple[int, int, str]] = []  # (row_id, example_index, en)
    payloads: dict[int, dict] = {}
    for row_id, term, payload in rows:
        try:
            d = json.loads(payload or "{}")
        except Exception:
            continue
        exs = d.get("examples") or []
        touched = False
        for i, ex in enumerate(exs):
            if not isinstance(ex, dict):
                continue
            if str(ex.get("zh") or "").strip():
                continue
            key = _norm(ex.get("en") or "")
            zh = sent_map.get(key)
            if zh:
                ex["zh"] = zh
                touched = True
            elif key:
                missing.append((row_id, i, ex.get("en") or ""))
        if touched:
            payloads[row_id] = d
            changed += 1
    for row_id, d in payloads.items():
        conn.execute("UPDATE word_details SET payload = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), row_id))
    conn.commit()
    print(f"pass1 subtitle-aligned: rows_changed={changed} still_missing_examples={len(missing)}", flush=True)

    # pass 2: AI translate the rest (deduped)
    remain = 0
    if missing and not args.no_ai:
        uniq = list(dict.fromkeys(en for _, _, en in missing))
        print(f"pass2 AI translate unique_sentences={len(uniq)}", flush=True)
        translated: dict[str, str] = {}
        for start in range(0, len(uniq), 15):
            batch = uniq[start:start + 15]
            got = _ai_translate(settings, batch)
            for s, zh in zip(batch, got):
                if zh:
                    translated[s] = zh
            print(f"  {min(start + 15, len(uniq))}/{len(uniq)} translated={len(translated)}", flush=True)
            time.sleep(0.4)
        if translated:
            payloads = {}
            for row_id, idx, en in missing:
                zh = translated.get(en)
                if not zh:
                    continue
                if row_id not in payloads:
                    cur = conn.execute("SELECT payload FROM word_details WHERE id = ?", (row_id,)).fetchone()
                    try:
                        payloads[row_id] = json.loads(cur[0] or "{}")
                    except Exception:
                        continue
                try:
                    payloads[row_id]["examples"][idx]["zh"] = zh
                except Exception:
                    continue
            for row_id, d in payloads.items():
                conn.execute("UPDATE word_details SET payload = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), row_id))
            conn.commit()
            print(f"pass2 rows_updated={len(payloads)} translated={len(translated)}", flush=True)
        remain = len([1 for _, _, en in missing if en not in translated])
        sample = [en[:60] for _, _, en in missing if en not in translated][:8]
        if sample:
            print("still missing sample:", sample, flush=True)
    elif missing:
        remain = len(missing)

    # final stats
    total = with_zh = 0
    for (payload,) in conn.execute("SELECT payload FROM word_details"):
        try:
            d = json.loads(payload or "{}")
        except Exception:
            continue
        for ex in d.get("examples") or []:
            total += 1
            if isinstance(ex, dict) and str(ex.get("zh") or "").strip():
                with_zh += 1
    print(f"final: examples={total} with_zh={with_zh} without_zh={total - with_zh} (unfilled_remaining={remain})", flush=True)
    conn.close()


if __name__ == "__main__":
    main()
