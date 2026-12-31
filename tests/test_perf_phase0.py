"""Phase 0 performance quick wins: static asset gzip / immutable cache, asset fingerprint,
``/api/v1/videos`` last_session without N+1, and the sentence annotation LRU cache."""
from __future__ import annotations

import os
import re
from datetime import timedelta

from app.config import get_settings
from app.db import get_session_factory
from app.main import _compute_assets_version
from app.models import JourneySession, now_utc, new_id
from app.services import collocations
from app.services.lexicon import get_lexicon


# --------------------------------------------------------------------------- QW-1 / P-02
def _index_asset_version(client) -> str:
    html = client.get("/", headers={"Accept-Encoding": "identity"}).text
    m = re.search(r"/assets/v/([0-9a-f]+)/styles\.css", html)
    assert m, "index.html should reference the versioned stylesheet"
    return m.group(1)


def test_assets_are_gzipped_but_media_range_is_not(client):
    settings = get_settings()
    styles = settings.web_path / "assets" / "styles.css"
    assert styles.exists(), f"expected built front-end assets at {styles}"
    raw_size = styles.stat().st_size
    assert raw_size > 1024

    # Plain /assets/... is compressed (≥1KB text asset) and stays revalidated.
    gz = client.get("/assets/styles.css", headers={"Accept-Encoding": "gzip"})
    assert gz.status_code == 200
    assert gz.headers.get("content-encoding") == "gzip"
    assert gz.headers.get("cache-control") == "no-cache, must-revalidate"
    assert len(gz.content) == raw_size  # httpx transparently decodes the body
    assert "accept-encoding" in gz.headers.get("vary", "").lower()

    identity = client.get("/assets/styles.css", headers={"Accept-Encoding": "identity"})
    assert identity.status_code == 200
    assert "content-encoding" not in identity.headers
    assert len(identity.content) == raw_size

    # JS and JSON under /assets/ are compressed too.
    for rel in ("js/pages-library.js", "data/difficulty.json"):
        path = settings.web_path / "assets" / rel
        if not path.exists() or path.stat().st_size < 1024:
            continue
        resp = client.get(f"/assets/{rel}", headers={"Accept-Encoding": "gzip"})
        assert resp.status_code == 200, rel
        assert resp.headers.get("content-encoding") == "gzip", rel

    # /media/ byte-range responses (206) must never be compressed.
    seed_dir = settings.media_path / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    probe = seed_dir / "perf_probe.css"
    probe.write_text("body{margin:0}\n" * 300, encoding="utf-8")
    ranged = client.get(
        "/media/seed/perf_probe.css",
        headers={"Range": "bytes=0-2047", "Accept-Encoding": "gzip"},
    )
    assert ranged.status_code == 206
    assert "content-encoding" not in ranged.headers


def test_versioned_assets_are_immutable_only_for_current_fingerprint(client):
    version = _index_asset_version(client)

    current = client.get(f"/assets/v/{version}/styles.css", headers={"Accept-Encoding": "gzip"})
    assert current.status_code == 200
    assert current.headers.get("cache-control") == "public, max-age=31536000, immutable"
    assert current.headers.get("content-encoding") == "gzip"

    # A stale / unknown version number falls back to revalidation (it may point at changed files).
    stale = client.get("/assets/v/000000000000/styles.css")
    assert stale.status_code == 200
    assert stale.headers.get("cache-control") == "no-cache, must-revalidate"

    # Unversioned URL keeps revalidation as well.
    plain = client.get("/assets/styles.css")
    assert plain.headers.get("cache-control") == "no-cache, must-revalidate"


# --------------------------------------------------------------------------- P-15
def test_assets_fingerprint_tracks_mtime_and_size_not_file_contents(tmp_path):
    (tmp_path / "js").mkdir()
    entry = tmp_path / "js" / "app.js"
    entry.write_text("console.log(1);", encoding="utf-8")
    (tmp_path / "styles.css").write_text("body{}", encoding="utf-8")

    v1 = _compute_assets_version(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{12}", v1)
    assert _compute_assets_version(tmp_path) == v1  # stable when nothing changes

    entry.write_text("console.log(12);", encoding="utf-8")  # size changed
    v2 = _compute_assets_version(tmp_path)
    assert v2 != v1

    entry.write_text("console.log(13);", encoding="utf-8")  # same size, new mtime
    st = entry.stat()
    os.utime(entry, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    v3 = _compute_assets_version(tmp_path)
    assert v3 != v2


# --------------------------------------------------------------------------- QW-2
def test_videos_list_last_session_matches_legacy_per_video_query(client, ready_video):
    settings = get_settings()
    video_id = ready_video["video"]["id"]

    def listed() -> dict[str, dict]:
        resp = client.get("/api/v1/videos")
        assert resp.status_code == 200, resp.text
        return {item["id"]: item for item in resp.json()["items"]}

    # No journey session yet -> last_session is null.
    first = listed()
    assert first[video_id]["last_session"] is None

    # Starting a journey makes it the latest session.
    started = client.post(f"/api/v1/videos/{video_id}/journey", json={"level": "cet4", "limit": 1})
    assert started.status_code == 200, started.text
    active_sid = started.json()["session_id"]
    assert listed()[video_id]["last_session"] == {"status": "active"}

    # Another user's newer session must not leak into the admin's list.
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "perf-other@example.com", "password": "OtherPassw0rd!", "nickname": "other"},
    )
    assert other.status_code in (200, 201), other.text
    other_id = other.json()["user"]["id"]
    # Registering signed the test client in as the new user; log back in as admin for the listing.
    relogin = client.post(
        "/api/v1/auth/login",
        json={"identifier": settings.admin_email, "password": settings.admin_password},
    )
    assert relogin.status_code == 200, relogin.text

    admin_id = client.get("/api/v1/auth/me").json()["user"]["id"]
    assert admin_id != other_id
    db = get_session_factory()()
    try:
        future = now_utc() + timedelta(minutes=10)
        db.add(
            JourneySession(
                id=new_id("j_"),
                user_id=other_id,
                video_id=video_id,
                level="cet4",
                status="completed",
                stage="done",
                updated_at=future,
            )
        )
        # The active session from the API stays the admin's latest -> still "active".
        db.commit()
        assert listed()[video_id]["last_session"] == {"status": "active"}

        # A newer completed admin session becomes the latest one (and beats the older active row).
        newer = JourneySession(
            id=new_id("j_"),
            user_id=admin_id,
            video_id=video_id,
            level="cet4",
            status="completed",
            stage="done",
            updated_at=future + timedelta(minutes=1),
        )
        # An older abandoned session must be ignored even though it is inserted afterwards.
        older = JourneySession(
            id=new_id("j_"),
            user_id=admin_id,
            video_id=video_id,
            level="cet4",
            status="abandoned",
            stage="listening",
            updated_at=now_utc() - timedelta(hours=2),
        )
        db.add_all([newer, older])
        db.commit()
        assert listed()[video_id]["last_session"] == {"status": "completed"}

        # Equivalence with the original per-video query for every listed course.
        db.expire_all()
        for vid, item in listed().items():
            legacy = (
                db.query(JourneySession)
                .filter(JourneySession.video_id == vid, JourneySession.user_id == admin_id)
                .order_by(JourneySession.updated_at.desc())
                .first()
            )
            expected = {"status": legacy.status} if legacy is not None else None
            assert item["last_session"] == expected, vid
        assert active_sid  # the API-created session was part of the comparison set
    finally:
        db.close()


# --------------------------------------------------------------------------- QW-3
SENT_EN = (
    "I am a computational cognitive scientist, and the question that I ask in my research is, "
    "how does language work in the human mind?"
)
SENT_ZH = "我是一位计算认知科学家，我的研究在探讨的问题是：在人类心智中，语言是怎么运作的？"
SENT_WORDS = [
    {"term": "computational", "ipa": "/ˌkɑːmpjuˈteɪʃənl/", "level": "advanced", "cet_tags": ["tem4", "tem8"], "item_type": "word"},
    {"term": "cognitive", "ipa": "/ˈkɑːɡnətɪv/", "level": "cet6", "cet_tags": ["cet6"], "item_type": "word"},
    {"term": "language", "ipa": "/ˈlæŋɡwɪdʒ/", "level": "cet4", "cet_tags": ["cet4"], "item_type": "word"},
]
SENT_PHRASES = [
    {
        "id": "w_phrase_1",
        "term": "human mind",
        "ipa": "",
        "meaning_zh": "人类心智",
        "level": "cet6",
        "cet_tags": ["cet6"],
        "in_wordbook": True,
    }
]


def test_sentence_annotations_cache_hits_and_matches_uncached():
    lexicon = get_lexicon()
    collocations.sentence_annotations.cache_clear()

    expected = collocations._sentence_annotations_uncached(SENT_EN, SENT_ZH, SENT_WORDS, SENT_PHRASES, lexicon)
    first = collocations.sentence_annotations(SENT_EN, SENT_ZH, SENT_WORDS, SENT_PHRASES, lexicon)
    info_after_first = collocations.sentence_annotations.cache_info()
    second = collocations.sentence_annotations(SENT_EN, SENT_ZH, SENT_WORDS, SENT_PHRASES, lexicon)
    info_after_second = collocations.sentence_annotations.cache_info()

    assert first == expected and second == expected
    assert info_after_first.misses == 1 and info_after_first.hits == 0
    assert info_after_second.hits == 1 and info_after_second.misses == 1
    assert info_after_second.currsize == 1

    # Returned objects are private copies: mutating one must not poison the cache.
    assert first is not second
    first["phrases"].clear()
    first["hard_words"].clear()
    assert collocations.sentence_annotations(SENT_EN, SENT_ZH, SENT_WORDS, SENT_PHRASES, lexicon) == expected

    # Changing the phrase signature (e.g. wordbook membership) is a cache miss with fresh output.
    changed_phrases = [dict(SENT_PHRASES[0], in_wordbook=False)]
    changed = collocations.sentence_annotations(SENT_EN, SENT_ZH, SENT_WORDS, changed_phrases, lexicon)
    info_changed = collocations.sentence_annotations.cache_info()
    assert info_changed.misses == 2 and info_changed.currsize == 2
    assert all(p["in_wordbook"] is False for p in changed["phrases"] if p["term"] == "human mind")
    assert any(p["in_wordbook"] is True for p in expected["phrases"] if p["term"] == "human mind")

    # Changing only the sentence text (subtitle edit) never reuses the old entry.
    edited = collocations.sentence_annotations("So " + SENT_EN, SENT_ZH, SENT_WORDS, SENT_PHRASES, lexicon)
    assert collocations.sentence_annotations.cache_info().misses == 3
    assert edited != expected  # offsets shifted by the new leading word

    collocations.sentence_annotations.cache_clear()
    assert collocations.sentence_annotations.cache_info().currsize == 0


def test_annotation_cache_serves_repeated_video_detail_requests(client, ready_video):
    video_id = ready_video["video"]["id"]
    collocations.sentence_annotations.cache_clear()
    first = client.get(f"/api/v1/videos/{video_id}")
    assert first.status_code == 200, first.text
    misses_after_first = collocations.sentence_annotations.cache_info().misses
    assert misses_after_first >= 1  # the 3 sample sentences were annotated once

    second = client.get(f"/api/v1/videos/{video_id}")
    assert second.status_code == 200, second.text
    info = collocations.sentence_annotations.cache_info()
    assert info.misses == misses_after_first  # no recomputation on the second request
    assert info.hits >= misses_after_first
    assert second.json()["sentences"] == first.json()["sentences"]
