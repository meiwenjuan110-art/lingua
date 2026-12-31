"""In-process query-count + cProfile harness for LINGUA (runs against a TEMP copy of the DB).

Env: DATA_DIR must point at the temp copy dir (with lingua_video.db). Nothing here touches the live DB.
"""
from __future__ import annotations

import collections
import cProfile
import io
import json
import os
import pstats
import re
import sys
import time

COPY_DIR = os.environ["DATA_DIR"]
os.environ.setdefault("AI_DISABLED", "true")
os.environ.setdefault("ENABLE_ONLINE_AUDIO", "false")
os.environ.setdefault("SQLITE_JOURNAL_MODE", "DELETE")
sys.path.insert(0, r"C:\lingua-video")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.main import app  # noqa: E402

QUERIES: list[tuple[str, float]] = []


def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()[:220]


def attach_listeners(engine):
    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("q_start", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, executemany):
        t0 = conn.info.setdefault("q_start", []).pop() if conn.info.get("q_start") else time.perf_counter()
        QUERIES.append((_norm(statement), (time.perf_counter() - t0) * 1000))


def main():
    out_path = sys.argv[1]
    with TestClient(app) as client:
        attach_listeners(dbmod.get_engine())
        r = client.post("/api/v1/auth/login", json={"identifier": "admin@lingua.local", "password": "PerfProbe-2026-local"})
        r.raise_for_status()
        tok = r.json()["token"]
        h = {"Authorization": "Bearer " + tok}

        endpoints = [
            ("/api/v1/videos", "/api/v1/videos"),
            ("/api/v1/home/summary", "/api/v1/home/summary"),
            ("/api/v1/stats", "/api/v1/stats"),
            ("/api/v1/series", "/api/v1/series"),
            ("/api/v1/videos/v_demo_language", "/api/v1/videos/v_demo_language"),
            ("/api/v1/videos/v_de56c0bf6c1b", "/api/v1/videos/v_de56c0bf6c1b"),
            ("/api/v1/videos/v_00a24fd1d8c0", "/api/v1/videos/v_00a24fd1d8c0"),
            ("/api/v1/videos/v_db65b7c6ee31", "/api/v1/videos/v_db65b7c6ee31"),
            ("/api/v1/wordbook", "/api/v1/wordbook"),
            ("/api/v1/wordbook?limit=20", "/api/v1/wordbook?limit=20"),
            ("/api/v1/review/daily-plan", "/api/v1/review/daily-plan"),
            ("/api/v1/review/schedule", "/api/v1/review/schedule"),
            ("/api/v1/words/detail?term=example", "/api/v1/words/detail?term=example"),
            ("/api/v1/words/detail?term=abandon", "/api/v1/words/detail?term=abandon"),
            ("/api/v1/words/quick?terms=example,abandon", "/api/v1/words/quick?terms=example,abandon"),
            ("/api/v1/auth/me", "/api/v1/auth/me"),
            ("/api/v1/meta", "/api/v1/meta"),
        ]
        report = {}
        for name, path in endpoints:
            client.get(path, headers=h)  # warm (fills process caches)
            QUERIES.clear()
            n = 3
            times = []
            for _ in range(n):
                t0 = time.perf_counter()
                r = client.get(path, headers=h)
                times.append((time.perf_counter() - t0) * 1000)
            qs = [q for q, _ in QUERIES]
            # queries for 3 requests -> divide
            cnt = collections.Counter(qs)
            per_req = len(qs) / n
            top = cnt.most_common(4)
            report[name] = {
                "status": r.status_code,
                "resp_bytes": len(r.content),
                "median_ms": round(sorted(times)[len(times) // 2], 1),
                "queries_per_request": round(per_req, 1),
                "distinct_sql_patterns": len(cnt),
                "top_repeated": [{"count_per_req": round(c / n, 1), "sql": s} for s, c in top],
                "db_time_ms_per_request": round(sum(t for _, t in QUERIES) / n, 1),
            }

        # cProfile a single big detail call & the list call
        prof_report = {}
        for name, path in [("video_big", "/api/v1/videos/v_de56c0bf6c1b"), ("videos_list", "/api/v1/videos"), ("wordbook", "/api/v1/wordbook"), ("home_summary", "/api/v1/home/summary")]:
            client.get(path, headers=h)
            pr = cProfile.Profile()
            pr.enable()
            for _ in range(5):
                client.get(path, headers=h)
            pr.disable()
            s = io.StringIO()
            st = pstats.Stats(pr, stream=s).sort_stats("cumulative")
            st.print_stats(28)
            txt = s.getvalue()
            lines = [l for l in txt.splitlines() if ("app" in l or "app\\" in l or "ncalls" in l or "function calls" in l)]
            prof_report[name] = "\n".join(lines[:34])

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"endpoints": report, "profiles": prof_report}, f, ensure_ascii=False, indent=2)
    for k, v in report.items():
        print(f"{k:42s} st={v['status']} med={v['median_ms']:7.1f}ms q/req={v['queries_per_request']:6.1f} distinct={v['distinct_sql_patterns']:3d} db={v['db_time_ms_per_request']:6.1f}ms resp={v['resp_bytes']}")
    print("\n--- top repeated queries (per request) ---")
    for k, v in report.items():
        print(k, "->", [(t["count_per_req"], t["sql"][:110]) for t in v["top_repeated"]][:3])


if __name__ == "__main__":
    main()
