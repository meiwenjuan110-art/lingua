#!/usr/bin/env python3
"""Agent Hub: 组织架构 / 运行中 Agent / Vikunja 任务看板 的可视化服务（仅标准库）。"""

import http.server
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = os.path.join(HERE, "agents.json")
BASE = os.environ.get("VIKUNJA_URL", "http://localhost:3456/api/v1").rstrip("/")
PORT = int(os.environ.get("AGENT_HUB_PORT", "8787"))
PROJECTS = ("项目管理进程", "LINGUA 项目")
REPO_DIR = os.environ.get("REPO_DIR", "/repo" if os.path.isdir("/repo/docs-hub") else "C:/lingua-video")
DOCS_DIR = os.path.join(REPO_DIR, "docs-hub")


def doc_fs_path(p):
    """Resolve a catalog doc path (may be a Windows absolute path under C:/lingua-video) to a
    real path inside REPO_DIR only; returns None on traversal / outside repo."""
    norm = (p or "").replace("\\", "/")
    if norm.lower().startswith("c:/lingua-video/"):
        norm = norm[len("c:/lingua-video/"):]
    if os.path.isabs(norm):
        real = os.path.realpath(norm)
    else:
        real = os.path.realpath(os.path.join(REPO_DIR, norm))
    root = os.path.realpath(REPO_DIR)
    if real == root or real.startswith(root + os.sep):
        return real
    return None


def _query_params(path):
    from urllib.parse import urlparse, parse_qs
    q = parse_qs(urlparse(path).query)
    return {k: v[0] for k, v in q.items() if v}


def load_token():
    tok = os.environ.get("VIKUNJA_API_TOKEN")
    if tok:
        return tok
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
        return winreg.QueryValueEx(k, "VIKUNJA_API_TOKEN")[0]
    except Exception:
        return ""


TOKEN = load_token()


def vreq(path):
    if not TOKEN:
        return None
    req = urllib.request.Request(BASE + path, headers={"Authorization": "Bearer " + TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


_cache = {"t": 0.0, "tasks": None}


def fetch_tasks():
    now = time.time()
    if _cache["tasks"] is not None and now - _cache["t"] < 5:
        return _cache["tasks"]
    out = []
    projs = vreq("/projects?per_page=50") or []
    for p in projs:
        if p.get("id", 0) < 0 or p.get("title") not in PROJECTS:
            continue
        cols = {}
        kv = next((v for v in (vreq(f"/projects/{p['id']}/views") or []) if v.get("view_kind") == "kanban"), None)
        if kv:
            for b in (vreq(f"/projects/{p['id']}/views/{kv['id']}/tasks") or []):
                for t in (b.get("tasks") or []):
                    cols[t["id"]] = b.get("title", "")
        for t in (vreq(f"/projects/{p['id']}/tasks?per_page=100") or []):
            done = bool(t.get("done"))
            out.append({
                "id": t["id"],
                "project": p["title"],
                "title": t.get("title") or "",
                "done": done,
                "col": "已完成" if done else cols.get(t["id"], "待开始"),
                "labels": [l.get("title", "") for l in (t.get("labels") or [])],
                "assignees": [a.get("username", "") for a in (t.get("assignees") or [])],
            })
    _cache.update(t=now, tasks=out)
    return out


def load_registry():
    try:
        with open(REGISTRY, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"org": {}, "agents": []}


def load_ratings():
    try:
        with open(os.path.join(HERE, "ratings.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"entries": [], "reviewers": [], "phrases": {}, "criteria": ""}


_WRITE_LOCK = threading.Lock()


def save_registry(reg):
    """Atomically persist agents.json so report approvals never corrupt concurrent reads."""
    tmp = REGISTRY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, REGISTRY)


def build_history(reg):
    """Return persisted report history, falling back to synthesized records from reviewed agents."""
    hist = reg.get("report_history")
    if isinstance(hist, list) and hist:
        return hist
    out = []
    for ag in reg.get("agents", []):
        rv = ag.get("review")
        msg = ag.get("report_msg") or ag.get("last_report")
        if not rv and not msg:
            continue
        out.append({
            "agent_id": ag.get("id"), "name": ag.get("name"), "role": ag.get("role"),
            "report_to": (rv or {}).get("report_to") or ag.get("report_to") or "lead",
            "report_msg": msg or "", "summary": ag.get("summary") or "",
            "tasks": ag.get("tasks") or [],
            "action": (rv or {}).get("action") or "pending",
            "approver": (rv or {}).get("by") or "待审批",
            "message": (rv or {}).get("message") or "",
            "at": (rv or {}).get("at") or "",
            "logs_tail": (ag.get("logs") or [])[-4:],
        })
    return out[-60:]


def parse_briefing():
    """Extract the latest product version and changelog from the version roadmap doc."""
    path = os.path.join(DOCS_DIR, "00-总览", "LINGUA-版本规划.md")
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        return {"plan_version": "", "plan_date": "", "versions": [], "changes": [],
                "source": "docs-hub/00-总览/LINGUA-版本规划.md"}
    head = "\n".join(lines[:8])
    m = re.search(r"定稿\s*(v\d+)\s*·\s*(\d{4}-\d{2}-\d{2})", head)
    plan_version, plan_date = (m.group(1), m.group(2)) if m else ("", "")
    versions, changes = [], []
    section = ""
    for ln in lines:
        if ln.startswith("## "):
            section = ln.strip()
            continue
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 4 or set("".join(cells)) <= set("-: "):
            continue
        ver = cells[0].replace("**", "").strip()
        if section.startswith("## 1.") and re.match(r"^v\d", ver):
            versions.append({"version": ver, "theme": cells[1], "status": cells[3].replace("**", "").strip()})
        elif section.startswith("## 7.") and re.match(r"\d{4}-\d{2}-\d{2}", cells[0]):
            changes.append({"date": cells[0], "version": cells[1].replace("**", "").strip(),
                            "change": cells[2], "note": cells[3]})
    return {"plan_version": plan_version, "plan_date": plan_date,
            "versions": versions, "changes": changes[-3:][::-1],
            "source": "docs-hub/00-总览/LINGUA-版本规划.md"}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    # When True this listener skips Basic Auth (used only by the local-only port).
    NO_AUTH = False

    def _authorized(self):
        """Optional HTTP Basic Auth (enabled when HUB_USER and HUB_PASS are set)."""
        if getattr(self, "NO_AUTH", False):
            return True
        user = os.environ.get("HUB_USER")
        pwd = os.environ.get("HUB_PASS")
        if not user or not pwd:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            import base64
            raw = base64.b64decode(header[6:]).decode("utf-8")
        except Exception:
            return False
        return raw == user + ":" + pwd

    def _deny(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="LINGUA Hub"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, code, body, ctype):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._authorized():
            self._deny()
            return
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "r", encoding="utf-8") as f:
                self._send(200, f.read(), "text/html")
            return
        if path in ("/docs", "/docs.html"):
            with open(os.path.join(HERE, "docs.html"), "r", encoding="utf-8") as f:
                self._send(200, f.read(), "text/html")
            return
        if path in ("/office", "/office.html"):
            with open(os.path.join(HERE, "office.html"), "r", encoding="utf-8") as f:
                self._send(200, f.read(), "text/html")
            return
        if path == "/api/docs":
            try:
                with open(os.path.join(DOCS_DIR, "catalog.json"), "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}), "application/json")
                return
            self._send(200, json.dumps(data, ensure_ascii=False), "application/json")
            return
        if path == "/api/doc":
            q = _query_params(self.path)
            fp = doc_fs_path(q.get("path", ""))
            if not fp or not os.path.isfile(fp):
                self._send(404, json.dumps({"error": "not found"}), "application/json")
                return
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            self._send(200, json.dumps({"path": q.get("path", ""), "content": content}, ensure_ascii=False), "application/json")
            return
        if path == "/api/raw":
            q = _query_params(self.path)
            fp = doc_fs_path(q.get("path", ""))
            if not fp or not os.path.isfile(fp):
                self._send(404, "not found", "text/plain")
                return
            ext = os.path.splitext(fp)[1].lower()
            ctype = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
                     ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}.get(ext, "application/octet-stream")
            with open(fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/briefing":
            reg = load_registry()
            data = parse_briefing()
            data["ack"] = reg.get("briefing_ack")
            data["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._send(200, json.dumps(data, ensure_ascii=False), "application/json")
            return
        if path == "/api/state":
            reg = load_registry()
            state = {
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "org": reg.get("org", {}),
                "boss": reg.get("boss", "大虎虎"),
                "agents": reg.get("agents", []),
                "ratings": load_ratings(),
                "tasks": fetch_tasks(),
                "report_history": build_history(reg),
            }
            self._send(200, json.dumps(state, ensure_ascii=False), "application/json")
            return
        self._send(404, "not found", "text/plain")

    def do_POST(self):
        if not self._authorized():
            self._deny()
            return
        path = self.path.split("?")[0]
        if path == "/api/role":
            try:
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except Exception:
                self._send(400, json.dumps({"ok": False, "error": "invalid json"}), "application/json")
                return
            name = payload.get("name")
            desc = payload.get("desc")
            if not isinstance(name, str) or not isinstance(desc, str):
                self._send(400, json.dumps({"ok": False, "error": "name/desc required"}), "application/json")
                return
            reg = load_registry()
            org = reg.get("org", {})
            ok = False
            if name == org.get("name"):
                org["desc"] = desc
                ok = True
            for c in org.get("children", []):
                if c.get("name") == name:
                    c["desc"] = desc
                    ok = True
                    break
            if not ok:
                self._send(404, json.dumps({"ok": False, "error": "role not found"}), "application/json")
                return
            reg["org"] = org
            with open(REGISTRY, "w", encoding="utf-8") as f:
                json.dump(reg, f, ensure_ascii=False, indent=2)
            self._send(200, json.dumps({"ok": True, "name": name, "desc": desc}, ensure_ascii=False), "application/json")
            return
        if path == "/api/briefing":
            try:
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except Exception:
                self._send(400, json.dumps({"ok": False, "error": "invalid json"}), "application/json")
                return
            action = payload.get("action")
            message = str(payload.get("message") or "").strip()[:600]
            if action not in ("read", "note"):
                self._send(400, json.dumps({"ok": False, "error": "action must be read/note"}), "application/json")
                return
            with _WRITE_LOCK:
                reg = load_registry()
                ack = {"by": "大虎虎", "action": action, "message": message,
                       "at": datetime.now().isoformat(timespec="seconds")}
                reg["briefing_ack"] = ack
                save_registry(reg)
            self._send(200, json.dumps({"ok": True, "ack": ack}, ensure_ascii=False), "application/json")
            return
        if path == "/api/report":
            try:
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except Exception:
                self._send(400, json.dumps({"ok": False, "error": "invalid json"}), "application/json")
                return
            agent_id = payload.get("agent_id")
            action = payload.get("action")
            message = str(payload.get("message") or "").strip()[:600]
            if action not in ("accept", "reject", "note"):
                self._send(400, json.dumps({"ok": False, "error": "action must be accept/reject/note"}), "application/json")
                return
            with _WRITE_LOCK:
                reg = load_registry()
                ag = next((a for a in reg.get("agents", []) if a.get("id") == agent_id), None)
                if not ag:
                    self._send(404, json.dumps({"ok": False, "error": "agent not found"}), "application/json")
                    return
                now = datetime.now().strftime("%Y-%m-%d %H:%M")
                verb = {"accept": "验收通过", "reject": "打回返工", "note": "批注"}[action]
                target = "boss" if ag.get("report_to") == "boss" else "lead"
                approver = "老板大虎虎" if target == "boss" else "老大猫头鹰"
                if action in ("accept", "reject") and not (ag.get("reporting") is True or ag.get("status") == "reporting"):
                    self._send(200, json.dumps({"ok": False, "error": "already_reviewed",
                                                "agent": ag.get("name")}, ensure_ascii=False), "application/json")
                    return
                report_msg_before = ag.get("report_msg") or ""
                logs = ag.setdefault("logs", [])
                logs.append(f"{now} {approver}{verb}" + (f"：{message}" if message else ""))
                ag["review"] = {
                    "by": approver,
                    "report_to": target,
                    "action": action,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "message": message,
                }
                ratings = load_ratings()
                rt = next((e for e in (ratings.get("entries") or [])
                           if e.get("agent") == ag.get("name")), None)
                hist = list(reg.get("report_history") or [])
                hist.append({
                    "agent_id": ag.get("id"), "name": ag.get("name"), "role": ag.get("role"),
                    "report_to": target, "report_msg": report_msg_before,
                    "summary": ag.get("summary") or "", "tasks": list(ag.get("tasks") or []),
                    "rating_avg": rt.get("avg") if rt else None,
                    "action": action, "approver": approver, "message": message,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "logs_tail": list(logs)[-4:],
                })
                reg["report_history"] = hist[-80:]
                if action == "accept":
                    ag["reporting"] = False
                    ag["status"] = "done"
                    ag["report_to"] = ""
                    ag["finished_at"] = ag.get("finished_at") or datetime.now().isoformat(timespec="seconds")
                    logs.append(f"{now} 验收完成，离开汇报工位回到座位")
                elif action == "reject":
                    ag["last_report"] = ag.get("report_msg", "")
                    ag["report_msg"] = ""
                    ag["reporting"] = False
                    ag["report_to"] = ""
                    ag["status"] = "running"
                    logs.append(f"{now} 返回工位继续处理：" + (message or "按验收意见返工"))
                save_registry(reg)
            self._send(200, json.dumps({
                "ok": True, "agent": ag.get("name"), "action": action,
                "status": ag.get("status"), "reporting": ag.get("reporting"),
            }, ensure_ascii=False), "application/json")
            return
        self._send(404, "not found", "text/plain")


class LocalHandler(Handler):
    """Same app, no Basic Auth — only published on a localhost-bound port."""
    NO_AUTH = True


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    host = os.environ.get("AGENT_HUB_HOST", "127.0.0.1")
    srv = http.server.ThreadingHTTPServer((host, PORT), Handler)
    print(f"Agent Hub listening on http://{host}:{PORT} (token={'yes' if TOKEN else 'no'})", flush=True)
    local_port = os.environ.get("AGENT_HUB_LOCAL_PORT", "").strip()
    if local_port:
        import threading
        lsrv = http.server.ThreadingHTTPServer((host, int(local_port)), LocalHandler)
        threading.Thread(target=lsrv.serve_forever, daemon=True).start()
        print(f"Agent Hub local no-auth listener on http://{host}:{local_port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
