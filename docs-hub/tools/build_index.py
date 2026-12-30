"""构建 LINGUA 文档库索引 INDEX.md 与 catalog.json。

扫描库内各分类目录下的 .md（库内自有），并合并 sources.json 登记的库外引用文档。
"""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

HUB = Path(__file__).resolve().parent.parent
CONFIG = HUB / "sources.json"


def file_url(path: Path) -> str:
    p = path.resolve().as_posix()
    if p.startswith("/"):
        p = p[1:]
    return "file:///" + quote(p, safe="/:")


def link_for(path: Path) -> str:
    try:
        rel = path.resolve().relative_to(HUB.resolve())
        return quote(rel.as_posix(), safe="/")
    except ValueError:
        return file_url(path)


def excerpt(text: str) -> tuple[str, str]:
    title = ""
    summary = ""
    lines = text.splitlines()
    for line in lines:
        m = re.match(r"^#\s+(.+?)\s*$", line)
        if m and not title:
            title = m.group(1).strip()
            break
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(">") or s.startswith("---"):
            continue
        summary = re.sub(r"[*`\[\]()]", "", s)[:110]
        break
    return title, summary


def word_count(text: str) -> int:
    cn = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z0-9_]+", text))
    return cn + en


def collect() -> list[dict]:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cat_map = {c["id"]: c for c in cfg["categories"]}
    docs: list[dict] = []
    seen: set[str] = set()

    for cat_id in cat_map:
        cdir = HUB / cat_id
        if not cdir.is_dir():
            continue
        for f in sorted(cdir.rglob("*.md")):
            key = str(f.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            text = f.read_text(encoding="utf-8", errors="replace")
            title, summary = excerpt(text)
            st = f.stat()
            docs.append({
                "title": title or f.stem,
                "category": cat_id,
                "path": str(f.resolve()),
                "link": link_for(f),
                "kind": "库内",
                "tags": [],
                "note": "",
                "summary": summary,
                "size": st.st_size,
                "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "words": word_count(text),
                "indexable": True,
            })

    for ref in cfg.get("references", []):
        f = Path(ref["path"])
        if not f.exists():
            print("WARN missing reference:", f)
            continue
        key = str(f.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        cat = ref.get("category", "00-总览")
        text = ""
        summary = ""
        wc = 0
        if f.suffix.lower() in (".md", ".txt"):
            text = f.read_text(encoding="utf-8", errors="replace")
            _, summary = excerpt(text)
            wc = word_count(text)
        st = f.stat()
        docs.append({
            "title": ref.get("title") or f.stem,
            "category": cat,
            "path": str(f.resolve()),
            "link": link_for(f),
            "kind": "引用",
            "tags": ref.get("tags", []),
            "note": ref.get("note", ""),
            "summary": summary,
            "size": st.st_size,
            "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "words": wc,
            "indexable": bool(text),
        })
    return docs


def main() -> None:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    docs = collect()
    (HUB / "catalog.json").write_text(
        json.dumps({"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                    "categories": cfg["categories"], "documents": docs,
                    "assets": cfg.get("assets", [])},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines = ["# LINGUA 文档总索引\n"]
    lines.append("> 由 `tools\\build_index.py` 自动生成；共 %d 篇文档（库内 %d / 引用 %d）。\n" % (
        len(docs), sum(1 for d in docs if d["kind"] == "库内"), sum(1 for d in docs if d["kind"] == "引用")))
    lines.append("> 全文检索：`python tools\\search_docs.py 关键词`；详见 [README](README.md)。\n")
    for c in cfg["categories"]:
        cid = c["id"]
        items = [d for d in docs if d["category"] == cid]
        lines.append("\n## %s — %s\n" % (cid, c["title"]))
        lines.append("> %s\n" % c["description"])
        if not items:
            lines.append("\n_（暂无文档）_\n")
            continue
        lines.append("\n| 文档 | 来源 | 字数 | 更新 | 说明 |\n")
        lines.append("| --- | --- | ---: | --- | --- |\n")
        for d in sorted(items, key=lambda x: (x["kind"] != "库内", x["title"])):
            desc = " / ".join(x for x in (", ".join(d["tags"]), d["note"] or d["summary"]) if x)
            desc = desc.replace("|", "\\|").replace("\n", " ")[:90]
            lines.append("| [%s](%s) | %s | %d | %s | %s |\n" % (
                d["title"].replace("|", "\\|"), d["link"], d["kind"], d["words"], d["mtime"], desc))
    (HUB / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")
    print("indexed %d docs -> INDEX.md, catalog.json" % len(docs))


if __name__ == "__main__":
    main()
