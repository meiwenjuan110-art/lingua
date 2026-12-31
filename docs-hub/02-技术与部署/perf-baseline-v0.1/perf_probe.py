"""Read-only performance probe for a running LINGUA server (GET only).

Usage: python perf_probe.py [base_url] [out_json]
Credentials for the probe come from env LINGUA_PROBE_IDENTIFIER / LINGUA_PROBE_PASSWORD
(in-memory only; never written to output).
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010").rstrip("/")
OUT = sys.argv[2] if len(sys.argv) > 2 else ""
IDENT = os.environ.get("LINGUA_PROBE_IDENTIFIER", "")
PWD = os.environ.get("LINGUA_PROBE_PASSWORD", "")

client = httpx.Client(base_url=BASE, timeout=60.0, follow_redirects=True)


def login() -> str:
    r = client.post("/api/v1/auth/login", json={"identifier": IDENT, "password": PWD})
    r.raise_for_status()
    tok = r.json()["token"]
    client.headers["Authorization"] = "Bearer " + tok
    return tok


def probe(method: str, path: str, n: int = 5, gzip: bool = False, headers: dict | None = None, raw: bool = False):
    h = dict(headers or {})
    if not gzip:
        h["Accept-Encoding"] = "identity"
    times = []
    status = None
    size = None
    enc = None
    cc = None
    body = None
    for i in range(n):
        t0 = time.perf_counter()
        r = client.request(method, path, headers=h)
        dt = (time.perf_counter() - t0) * 1000
        if i == 0 and not raw:
            pass
        times.append(dt)
        status = r.status_code
        size = len(r.content)
        enc = r.headers.get("content-encoding")
        cc = r.headers.get("cache-control")
        body = r.content
    return {
        "status": status,
        "median_ms": round(statistics.median(times), 1),
        "min_ms": round(min(times), 1),
        "max_ms": round(max(times), 1),
        "samples_ms": [round(t, 1) for t in times],
        "bytes": size,
        "content_encoding": enc,
        "cache_control": cc,
        "body": body if raw else None,
    }


def main():
    tok = login()
    results = {}
    # ---- static / first-screen
    static = [
        ("html_index", "/"),
        ("css_styles", "/assets/styles.css"),
        ("js_app", "/assets/js/app.js"),
        ("js_api", "/assets/js/api.js"),
        ("js_ui", "/assets/js/ui.js"),
        ("js_pages_library", "/assets/js/pages-library.js"),
        ("js_pages_auth", "/assets/js/pages-auth.js"),
        ("js_word_card", "/assets/js/word-card.js"),
        ("js_word_detail", "/assets/js/word-detail.js"),
        ("favicon", "/favicon.svg"),
        # lazy chunks (loaded on navigation)
        ("js_pages_video", "/assets/js/pages-video.js"),
        ("js_pages_journey", "/assets/js/pages-journey.js"),
        ("js_pages_reader", "/assets/js/pages-reader.js"),
        ("js_pages_wordbook", "/assets/js/pages-wordbook.js"),
        ("js_pages_review", "/assets/js/pages-review.js"),
        ("js_pages_admin", "/assets/js/pages-admin.js"),
        ("js_sentence_view", "/assets/js/sentence-view.js"),
    ]
    for key, path in static:
        r = probe("GET", path, n=5)
        r_gz = probe("GET", path, n=2, gzip=True)
        r["gzip_bytes"] = r_gz["bytes"]
        r["gzip_encoding"] = r_gz["content_encoding"]
        results[key] = {k: v for k, v in r.items() if k != "body"}

    # ---- versioned asset (the URL the browser actually loads after index rewrite)
    root = client.get("/")
    import re
    m = re.search(r"/assets/v/([0-9a-f]+)/assets/styles.css", root.text)
    if m:
        v = m.group(1)
        for key, path in [
            ("versioned_css", f"/assets/v/{v}/assets/styles.css"),
            ("versioned_js_app", f"/assets/v/{v}/assets/js/app.js"),
            ("versioned_js_ui", f"/assets/v/{v}/assets/js/ui.js"),
            ("versioned_js_pages_library", f"/assets/v/{v}/assets/js/pages-library.js"),
        ]:
            r = probe("GET", path, n=5)
            r_gz = probe("GET", path, n=2, gzip=True)
            r["gzip_bytes"] = r_gz["bytes"]
            r["gzip_encoding"] = r_gz["content_encoding"]
            results[key] = {k: v for k, v in r.items() if k != "body"}
        # conditional revalidation (what the browser does on every visit with no-cache)
        r0 = client.get(f"/assets/v/{v}/assets/js/pages-library.js", headers={"Accept-Encoding": "identity"})
        etag = r0.headers.get("etag")
        if etag:
            r = probe("GET", f"/assets/v/{v}/assets/js/pages-library.js", n=5, headers={"If-None-Match": etag})
            results["versioned_js_pages_library_304"] = {k: val for k, val in r.items() if k != "body"}
    results["_assets_version"] = m.group(1) if m else None

    # ---- API endpoints (authenticated, read-only GETs)
    api = [
        ("api_health", "/api/v1/health", 10),
        ("api_auth_me", "/api/v1/auth/me", 10),
        ("api_stats", "/api/v1/stats", 10),
        ("api_home_summary", "/api/v1/home/summary", 10),
        ("api_videos", "/api/v1/videos", 10),
        ("api_videos_q_ai", "/api/v1/videos?q=ai", 5),
        ("api_videos_search", "/api/v1/videos/search?q=ai", 5),
        ("api_series", "/api/v1/series", 10),
        ("api_video_demo", "/api/v1/videos/v_demo_language", 10),
        ("api_video_big", "/api/v1/videos/v_de56c0bf6c1b", 10),
        ("api_video_big2", "/api/v1/videos/v_00a24fd1d8c0", 10),
        ("api_wordbook", "/api/v1/wordbook", 10),
        ("api_review_daily_plan", "/api/v1/review/daily-plan", 10),
        ("api_review_schedule", "/api/v1/review/schedule", 5),
        ("api_journey_active", "/api/v1/journey/active", 10),
        ("api_words_detail_example", "/api/v1/words/detail?term=example", 10),
        ("api_words_detail_abandon", "/api/v1/words/detail?term=abandon", 10),
        ("api_words_detail_phrase", "/api/v1/words/detail?term=on%20purpose&type=phrase", 10),
        ("api_words_quick", "/api/v1/words/quick?terms=example,abandon,ability", 5),
        ("api_audio_word_us", "/api/v1/audio/word?text=example&accent=us", 10),
        ("api_audio_word_uk", "/api/v1/audio/word?text=example&accent=uk", 10),
        ("api_audio_coverage", "/api/v1/audio/coverage", 3),
        ("api_meta", "/api/v1/meta", 10),
        ("api_contents_meta", "/api/v1/contents/meta", 10),
        ("api_contents", "/api/v1/contents", 5),
    ]
    for key, path, n in api:
        r = probe("GET", path, n=n, raw=(key in {"api_videos", "api_home_summary"}))
        body = r.pop("body")
        r_gz = probe("GET", path, n=2, gzip=True)
        r["gzip_bytes"] = r_gz["bytes"]
        r["gzip_encoding"] = r_gz["content_encoding"]
        results[key] = r
        if key == "api_videos" and body:
            try:
                results[key]["items"] = len(json.loads(body).get("items", []))
            except Exception:
                pass
        if key == "api_home_summary" and body:
            try:
                results[key]["keys"] = list(json.loads(body).keys())
            except Exception:
                pass

    # ---- media / audio start latency (Range probe: first chunk TTFB)
    media_probes = []
    # find demo video's first sentence clip url + word audio url from API payloads
    try:
        v = client.get("/api/v1/videos/v_demo_language").json()
        first_sent = v["sentences"][0] if v.get("sentences") else None
        if first_sent:
            for kk in ("audio_url", "clip_url", "audio", "slow_audio_url"):
                if first_sent.get(kk):
                    media_probes.append(("sentence_clip_" + kk, first_sent[kk]))
            media_probes.append(("sentence_keys", list(first_sent.keys())))
        w = v["words"][0] if v.get("words") else None
        if w:
            for kk in ("audio_us_url", "audio_uk_url"):
                if w.get(kk):
                    media_probes.append(("word_audio_" + kk, w[kk]))
        if v.get("video", {}).get("video_url"):
            media_probes.append(("video_stream", v["video"]["video_url"]))
        if v.get("video", {}).get("stream_url"):
            media_probes.append(("video_stream", v["video"]["stream_url"]))
        for kk in ("video_url", "stream_url", "url", "media_url"):
            if v.get("video", {}).get(kk):
                media_probes.append(("video_keys", kk))
    except Exception as e:  # noqa: BLE001
        results["_media_probe_error"] = repr(e)
    results["_media_candidates"] = [(a, b if isinstance(b, str) else b) for a, b in media_probes]
    results["_demo_sentence_sample"] = None
    media_results = {}
    for name, url in media_probes:
        if not isinstance(url, str) or not (url.startswith("/") or url.startswith("http")):
            continue
        h = {"Range": "bytes=0-4095", "Accept-Encoding": "identity"}
        if url.startswith("/"):
            url = url.replace(" ", "%20")
        times = []
        for _ in range(5):
            t0 = time.perf_counter()
            r = client.get(url, headers=h)
            times.append((time.perf_counter() - t0) * 1000)
        media_results[name] = {
            "url": url,
            "status": r.status_code,
            "median_ms": round(statistics.median(times), 1),
            "min_ms": round(min(times), 1),
            "max_ms": round(max(times), 1),
            "bytes": len(r.content),
            "headers": {k: r.headers.get(k) for k in ("content-type", "content-length", "content-range", "accept-ranges", "cache-control")},
        }
    results["media"] = media_results

    out = json.dumps(results, ensure_ascii=False, indent=2)
    if OUT:
        with open(OUT, "w", encoding="utf-8") as f:
            f.write(out)
    print(out)


if __name__ == "__main__":
    main()
