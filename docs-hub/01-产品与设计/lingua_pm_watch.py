#!/usr/bin/env python3
"""LINGUA 产品经理板块 · Vikunja 看板变动检测（只读 + 输出变更摘要）

用法：
  python lingua_pm_watch.py check   # 与缓存对比，有变动输出变更摘要并以退出码 10 结束
  python lingua_pm_watch.py init    # 仅建立首次缓存（不输出变更）
  python lingua_pm_watch.py show    # 打印当前缓存摘要（调试用）

凭据只从环境变量读取：VIKUNJA_API_TOKEN 或 VIKUNJA_USERNAME + VIKUNJA_PASSWORD。
绝不把密码 / token 写入缓存或输出。
缓存文件：C:/lingua-video/docs-hub/01-产品与设计/.pm_watch_state.json
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

BASE = os.environ.get("VIKUNJA_URL", "http://localhost:3456/api/v1").rstrip("/")
PROJECT = os.environ.get("VIKUNJA_PROJECT", "项目管理进程")
SECTOR = os.environ.get("VIKUNJA_SECTOR", "产品经理")
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".pm_watch_state.json")

TOKEN = None


def req(method, path, data=None):
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    r = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        print("无法连接 Vikunja:", e, file=sys.stderr)
        sys.exit(2)


def auth():
    global TOKEN
    tok = os.environ.get("VIKUNJA_API_TOKEN")
    if tok:
        TOKEN = tok
        return
    u, p = os.environ.get("VIKUNJA_USERNAME"), os.environ.get("VIKUNJA_PASSWORD")
    if u and p:
        st, res = req("POST", "/login", {"username": u, "password": p})
        if st == 200 and isinstance(res, dict) and res.get("token"):
            TOKEN = res["token"]
            return
        print("登录失败:", st, file=sys.stderr)
        sys.exit(2)
    print("缺少 Vikunja 认证：请设置 VIKUNJA_API_TOKEN 或 VIKUNJA_USERNAME+VIKUNJA_PASSWORD", file=sys.stderr)
    sys.exit(2)


def find_project(name):
    if str(name).isdigit():
        st, p = req("GET", f"/projects/{name}")
        if st == 200 and isinstance(p, dict):
            return p
    st, data = req("GET", "/projects?per_page=50")
    for p in data or []:
        if p.get("title") == name:
            return p
    for p in data or []:
        if name.lower() in (p.get("title") or "").lower():
            return p
    print("找不到项目:", name, file=sys.stderr)
    sys.exit(1)


def parse_fields(desc):
    out = {}
    for line in (desc or "").splitlines():
        s = line.strip()
        if s.startswith("【") and "】" in s:
            k, _, v = s[1:].partition("】")
            out[k.strip()] = v.strip()
    return out


def snapshot():
    p = find_project(PROJECT)
    st, views = req("GET", f"/projects/{p['id']}/views")
    kv = next((v for v in (views or []) if v.get("view_kind") == "kanban"), None)
    if not kv:
        print("项目无看板视图", file=sys.stderr)
        sys.exit(1)
    st, buckets = req("GET", f"/projects/{p['id']}/views/{kv['id']}/tasks")
    snap, index = {}, {}
    if isinstance(buckets, list):
        for b in buckets:
            btitle = b.get("title") or "?"
            for t in b.get("tasks", []) or []:
                tid = t["id"]
                labels = [l.get("title", "") for l in (t.get("labels") or [])]
                f = parse_fields(t.get("description"))
                own = f.get("负责板块", "-")
                title = t.get("title") or ""
                related = (own == SECTOR) or (SECTOR in labels) or (SECTOR in title)
                item = {
                    "id": tid,
                    "title": t.get("title"),
                    "bucket": btitle,
                    "done": bool(t.get("done")),
                    "labels": labels,
                    "sector": own,
                    "related": related,
                    "dep": f.get("依赖", "无"),
                    "updated_at": t.get("updated") or t.get("updated_at") or "",
                    "has_result": "## 执行结果" in (t.get("description") or ""),
                    "desc_hash": hashlib.sha1((t.get("description") or "").encode("utf-8")).hexdigest()[:12],
                }
                snap[str(tid)] = item
                index[str(tid)] = item
    return {
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "project": p.get("title") if isinstance(p, dict) else PROJECT,
        "view_id": kv["id"],
        "tasks": snap,
    }


def load():
    if not os.path.exists(STATE):
        return None
    try:
        with open(STATE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save(s):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)


def fmt_item(i):
    return f"#{i['id']}「{i['title']}」[{i['bucket']}] 板块:{i['sector']} 标签:{','.join(i['labels']) or '-'} 结果回写:{'有' if i['has_result'] else '无'}"


def diff(old, new):
    o, n = old["tasks"], new["tasks"]
    lines, related_changed = [], False
    for k in sorted(set(o) | set(n), key=lambda x: int(x)):
        a, b = o.get(k), n.get(k)
        if a is None:
            lines.append(f"+ 新任务 {fmt_item(b)}")
            related_changed |= b["related"]
            continue
        if b is None:
            lines.append(f"- 任务消失（已删除/移出项目）#{k}「{a['title']}」")
            related_changed |= a["related"]
            continue
        changes = []
        if a["bucket"] != b["bucket"]:
            changes.append(f"列: {a['bucket']} -> {b['bucket']}")
        if a["title"] != b["title"]:
            changes.append(f"标题: {a['title']} -> {b['title']}")
        if a["labels"] != b["labels"]:
            changes.append(f"标签: {','.join(a['labels']) or '-'} -> {','.join(b['labels']) or '-'}")
        if a["sector"] != b["sector"]:
            changes.append(f"板块: {a['sector']} -> {b['sector']}")
        if a["dep"] != b["dep"]:
            changes.append(f"依赖: {a['dep']} -> {b['dep']}")
        if a["has_result"] != b["has_result"]:
            changes.append(f"执行结果回写: {a['has_result']} -> {b['has_result']}")
        if a["desc_hash"] != b["desc_hash"] and not a["has_result"] != b["has_result"]:
            changes.append("描述内容变更")
        if changes:
            lines.append(f"~ #{b['id']}「{b['title']}」: " + "；".join(changes))
            related_changed |= (a["related"] or b["related"])
    return lines, related_changed


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    auth()
    new = snapshot()
    old = load()
    if mode in ("init",) or old is None:
        save(new)
        print("首次缓存已建立：%d 个任务" % len(new["tasks"]))
        return 0
    lines, related = diff(old, new)
    # 无论是否有变动，更新缓存快照
    old["tasks"] = new["tasks"]
    old["saved_at"] = new["saved_at"]
    save(old)
    if not lines:
        print("NO_CHANGE")
        return 0
    print("CHANGE" + ("_RELATED" if related else "_UNRELATED"))
    for l in lines:
        print(" - " + l)
    for k in sorted(new["tasks"], key=lambda x: int(x)):
        if new["tasks"][k]["related"]:
            print("   [本板块] " + fmt_item(new["tasks"][k]))
    # 记录最近一次变动，供分钟级循环读取
    try:
        with open(os.path.join(os.path.dirname(STATE), ".pm_last_change.json"), "w", encoding="utf-8") as f:
            json.dump({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "related": related, "lines": lines}, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return 10


if __name__ == "__main__":
    sys.exit(main())
