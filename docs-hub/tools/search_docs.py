"""LINGUA 文档库全文检索。

用法：
    python tools\\search_docs.py 预取 静默
    python tools\\search_docs.py 重切 --category 02-技术与部署
    python tools\\search_docs.py "CLIP_PAD|AUDIO_PREFETCH" --regex
    python tools\\search_docs.py --list
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
CATALOG = HUB / "catalog.json"
REDACT = [("!Mwj1314520", "[REDACTED]")]


def clean(s: str) -> str:
    s = s.strip().replace("\t", " ")
    for a, b in REDACT:
        s = s.replace(a, b)
    return s[:240]


def main() -> None:
    ap = argparse.ArgumentParser(description="Search LINGUA docs hub")
    ap.add_argument("keywords", nargs="*", help="keywords (AND); or a pattern with --regex")
    ap.add_argument("--category", help="limit to a category id, e.g. 02-技术与部署")
    ap.add_argument("--regex", action="store_true", help="treat the first keyword as regex")
    ap.add_argument("--limit", type=int, default=40, help="max matching lines (default 40)")
    ap.add_argument("--list", action="store_true", help="list all indexed documents")
    args = ap.parse_args()

    if not CATALOG.exists():
        print("catalog.json missing; run build_index.py first")
        sys.exit(1)
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    docs = data["documents"]

    if args.list or not args.keywords:
        for d in docs:
            print("[%s] %s -> %s" % (d["category"], d["title"], d["path"]))
        return

    if args.category:
        docs = [d for d in docs if d["category"] == args.category]
    docs = [d for d in docs if d.get("indexable")]

    pats = [re.compile(args.keywords[0], re.I)] if args.regex else [re.compile(re.escape(k), re.I) for k in args.keywords]
    hits = 0
    for d in docs:
        p = Path(d["path"])
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="replace").splitlines()
        found = []
        for ln, line in enumerate(text, 1):
            if all(pat.search(line) for pat in pats):
                found.append((ln, clean(line)))
                if len(found) >= 5:
                    break
        if found:
            print("\n### %s  [%s]  (%s)" % (d["title"], d["category"], d["path"]))
            for ln, line in found:
                print("  L%d: %s" % (ln, line))
            hits += len(found)
            if hits >= args.limit:
                break
    print("\n-- %d line(s) shown --" % hits)


if __name__ == "__main__":
    main()
