#!/usr/bin/env python3
"""Build the offline dictionary SQLite database from bundled wordbooks.

Bundled books: CET-4 / CET-6 / 考研 / IELTS / TOEFL / GRE / 专四（TEM-4）/ 专八（TEM-8）.

Source data: resources/wordbooks/*.zip (JSON-lines wordbooks, one word per line with phonetic,
Chinese translations and phrases). Run from project root:

    .venv/bin/python scripts/build_dictionary.py

The generated database (data/dict/ecdict.sqlite) keeps the ECDICT-style schema used by
app/services/lexicon.py so additional sources (e.g. full ECDICT CSV) can be merged later.
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ensure_dirs, get_settings  # noqa: E402
from app.services.youdao import fetch_youdao_entry, insert_entry  # noqa: E402

BOOK_TAGS = {
    "CET4_3.json": "cet4",
    "CET6_3.json": "cet6",
    "KaoYan_2.json": "ky",
    "IELTS_2.json": "ielts",
    "TOEFL_2.json": "toefl",
    "GRE_2.json": "gre",
    # 专四：核心词汇 + 真题高频词；专八：核心词汇 + 真题高频词
    "Level4_2.json": "tem4",
    "Level4luan_1.json": "tem4",
    "Level8_2.json": "tem8",
    "Level8_1.json": "tem8",
}


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        DROP TABLE IF EXISTS entries;
        DROP TABLE IF EXISTS dict_phrases;
        DROP TABLE IF EXISTS freq_rank;
        CREATE TABLE entries (
            word TEXT PRIMARY KEY,
            phonetic TEXT NOT NULL DEFAULT '',
            translation TEXT NOT NULL DEFAULT '',
            pos TEXT NOT NULL DEFAULT '',
            collins INTEGER NOT NULL DEFAULT 0,
            oxford INTEGER NOT NULL DEFAULT 0,
            tag TEXT NOT NULL DEFAULT '',
            bnc INTEGER NOT NULL DEFAULT 0,
            frq INTEGER NOT NULL DEFAULT 0,
            exchange TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE dict_phrases (
            phrase TEXT PRIMARY KEY,
            meaning TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE freq_rank (
            word TEXT PRIMARY KEY,
            rank INTEGER NOT NULL
        );
        """
    )


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\u00a0", " ")).strip()


def parse_word_line(line: str) -> tuple[dict, list[tuple[str, str]]] | None:
    try:
        data = json.loads(line)
        word = clean_text(data.get("headWord", ""))
        content = data.get("content", {}).get("word", {}).get("content", {})
        if not word or not isinstance(content, dict):
            return None
    except Exception:
        return None
    word_key = word.lower()
    phonetic = clean_text(content.get("usphone") or content.get("ukphone") or "").strip("'")
    lines: list[str] = []
    pos_first = ""
    for tr in content.get("trans") or []:
        if not isinstance(tr, dict):
            continue
        cn = clean_text(tr.get("tranCn", ""))
        if not cn:
            continue
        pos = clean_text(tr.get("pos", ""))
        if pos and not pos_first:
            pos_first = pos
        lines.append(f"{pos}. {cn}" if pos else cn)
    if not lines:
        return None
    phrases: list[tuple[str, str]] = []
    phrase_block = content.get("phrase") or {}
    if isinstance(phrase_block, dict):
        for p in phrase_block.get("phrases") or []:
            if isinstance(p, dict):
                pc = clean_text(p.get("pContent", ""))
                pm = clean_text(p.get("pCn", ""))
                if pc and pm:
                    phrases.append((pc, pm))
    return {
        "word": word_key,
        "phonetic": phonetic,
        "translation": "\n".join(lines),
        "pos": pos_first,
        "tags": [],
    }, phrases


def main() -> None:
    settings = get_settings()
    ensure_dirs(settings)
    books_dir = ROOT / "resources" / "wordbooks"
    db_path = settings.dict_sqlite_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict] = {}
    phrases: dict[str, tuple[str, str]] = {}
    for zip_path in sorted(books_dir.glob("*.zip")):
        try:
            with zipfile.ZipFile(zip_path) as zf:
                names = [n for n in zf.namelist() if n.endswith(".json")]
                for name in names:
                    tag = BOOK_TAGS.get(Path(name).name)
                    if not tag:
                        continue
                    count = 0
                    with zf.open(name) as fh:
                        for raw_line in io.TextIOWrapper(fh, encoding="utf-8"):
                            raw_line = raw_line.strip()
                            if not raw_line:
                                continue
                            parsed = parse_word_line(raw_line)
                            if not parsed:
                                continue
                            entry, word_phrases = parsed
                            exists = entries.get(entry["word"])
                            if exists:
                                if tag not in exists["tags"]:
                                    exists["tags"].append(tag)
                                if len(entry["translation"]) > len(exists["translation"]):
                                    exists["translation"] = entry["translation"]
                            else:
                                entry["tags"] = [tag]
                                entries[entry["word"]] = entry
                            for phrase, meaning in word_phrases:
                                key = phrase.lower()
                                if key not in phrases:
                                    phrases[key] = (meaning, Path(name).stem)
                            count += 1
                    print(f"loaded {name}: {count} words (tag={tag})")
        except zipfile.BadZipFile:
            print(f"skip incomplete zip: {zip_path.name}")

    # Merge curated extra entries (baked offline from earlier Youdao lookups, no network needed).
    extra_path = ROOT / "resources" / "dictionary_extra.json"
    extra_count = 0
    if extra_path.exists():
        try:
            for item in json.loads(extra_path.read_text(encoding="utf-8")):
                word = (item.get("word") or "").strip().lower()
                if not word or not item.get("translation"):
                    continue
                if word in entries:
                    for tag in item.get("tags") or []:
                        if tag not in entries[word]["tags"]:
                            entries[word]["tags"].append(tag)
                    continue
                entries[word] = {
                    "word": word, "phonetic": item.get("phonetic", ""), "translation": item.get("translation", ""),
                    "pos": item.get("pos", ""), "tags": list(item.get("tags") or []),
                }
                extra_count += 1
        except Exception as exc:
            print(f"skip dictionary_extra.json: {exc}")
    print(f"merged {extra_count} extra entries")

    # Merge 初中(zk) / 高中(gk) word lists, then reduce every word to its single lowest exam level
    # (差集: zk < gk < cet4 < cet6 < tem4 < tem8 < ky < toefl < ielts < gre) so levels never overlap.
    exam_order = ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "ky", "toefl", "ielts", "gre"]
    k12_path = ROOT / "resources" / "k12_wordlists.json"
    k12_zk: set[str] = set()
    k12_gk: set[str] = set()
    if k12_path.exists():
        try:
            k12 = json.loads(k12_path.read_text(encoding="utf-8"))
            k12_zk = {str(w).lower() for w in k12.get("zk") or []}
            k12_gk = {str(w).lower() for w in k12.get("gk") or []}
        except Exception as exc:
            print(f"skip k12_wordlists.json: {exc}")
    for word, entry in entries.items():
        tags = set(entry.get("tags") or [])
        if word in k12_zk:
            tags.add("zk")
        elif word in k12_gk:
            tags.add("gk")
        low = next((t for t in exam_order if t in tags), "")
        entry["tags"] = [low] if low else []
    print(f"k12 lists merged: zk={len(k12_zk)} gk={len(k12_gk)}; tags reduced to single lowest level")

    conn = sqlite3.connect(str(db_path))
    try:
        create_schema(conn)
        for word, entry in entries.items():
            conn.execute(
                "INSERT OR REPLACE INTO entries(word, phonetic, translation, pos, collins, oxford, tag, bnc, frq, exchange) "
                "VALUES (?, ?, ?, ?, 0, 0, ?, 0, 0, '')",
                (word, entry["phonetic"], entry["translation"], entry["pos"], " ".join(entry["tags"])),
            )
        for phrase, (meaning, source) in phrases.items():
            conn.execute(
                "INSERT OR REPLACE INTO dict_phrases(phrase, meaning, source) VALUES (?, ?, ?)",
                (phrase, meaning, source),
            )
        freq_path = ROOT / "resources" / "freq_rank_10k.txt"
        if freq_path.exists():
            for idx, line in enumerate(freq_path.read_text(encoding="utf-8").splitlines(), start=1):
                word = line.strip().lower()
                if word and word.isalpha():
                    conn.execute("INSERT OR IGNORE INTO freq_rank(word, rank) VALUES (?, ?)", (word, idx))
        conn.commit()
    finally:
        conn.close()
    print(f"dictionary written: {db_path} ({len(entries)} entries, {len(phrases)} phrases, {db_path.stat().st_size // 1024} KB)")

    # Try to enrich words that are still missing from Youdao (best effort, used for seed preparation).
    extra_words = sys.argv[1:]
    for extra in extra_words:
        if extra.lower() in entries:
            continue
        fetched = fetch_youdao_entry(extra)
        if fetched:
            fetched["tags"] = fetched.get("tags", [])
            if insert_entry(db_path, fetched):
                print(f"enriched from Youdao: {extra} -> {fetched['tags']}")


if __name__ == "__main__":
    main()
