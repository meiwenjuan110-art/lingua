"""Measure wire-level transfer size (Content-Length / bytes downloaded) with and without gzip."""
from __future__ import annotations

import json
import os
import sys

import httpx

BASE = sys.argv[1].rstrip("/")
OUT = sys.argv[2]
IDENT = os.environ.get("LINGUA_PROBE_IDENTIFIER", "admin@lingua.local")
PWD = os.environ.get("LINGUA_PROBE_PASSWORD", "")


def wire(client, method, path, headers):
    with client.stream(method, path, headers=headers) as r:
        raw = b""
        for chunk in r.iter_raw():
            raw += chunk
        return {"status": r.status_code, "wire_bytes": len(raw), "headers": {k: r.headers.get(k) for k in ("content-encoding", "content-length", "cache-control", "vary", "etag")}}


def main():
    res = {}
    with httpx.Client(base_url=BASE, timeout=60) as c:
        tok = ""
        if PWD:
            r = c.post("/api/v1/auth/login", json={"identifier": IDENT, "password": PWD})
            r.raise_for_status()
            tok = r.json()["token"]
        auth = {"Authorization": "Bearer " + tok} if tok else {}
        paths = [
            "static", "/", "css", "/assets/styles.css",
            "js_app", "/assets/js/app.js", "js_api", "/assets/js/api.js", "js_ui", "/assets/js/ui.js",
            "js_pages_library", "/assets/js/pages-library.js", "js_pages_auth", "/assets/js/pages-auth.js",
            "js_word_card", "/assets/js/word-card.js", "js_word_detail", "/assets/js/word-detail.js",
            "api_videos", "/api/v1/videos", "api_home_summary", "/api/v1/home/summary",
            "api_stats", "/api/v1/stats", "api_wordbook", "/api/v1/wordbook",
            "api_video_demo", "/api/v1/videos/v_demo_language", "api_video_big", "/api/v1/videos/v_de56c0bf6c1b",
        ]
        it = iter(paths)
        for key, path in zip(it, it):
            ident = wire(c, "GET", path, {**auth, "Accept-Encoding": "identity"})
            gz = wire(c, "GET", path, {**auth, "Accept-Encoding": "gzip"})
            res[key] = {"path": path, "identity": ident, "gzip": gz}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    for k, v in res.items():
        print(f"{k:20s} id={v['identity']['wire_bytes']:>8}B ({v['identity']['status']}) gz={v['gzip']['wire_bytes']:>8}B enc={v['gzip']['headers']['content-encoding']} cc={v['identity']['headers']['cache-control']}")


if __name__ == "__main__":
    main()
