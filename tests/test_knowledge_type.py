"""PROP-01 v2: six-category Knowledge Collection (word / phrase / collocation /
pattern / expression / phrasal_verb) — migration, inference, API, isolation and SRS safety.
"""
from __future__ import annotations

import sqlalchemy as sa

from app.db import _migrate_sqlite, get_engine
from app.services import knowledge


def _login(client):
    from app.config import get_settings

    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": get_settings().admin_email, "password": get_settings().admin_password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_knowledge_infer_rules_and_meta():
    assert knowledge.infer("give up", "phrase", "") == "phrase"
    assert knowledge.infer("It is ... that ...", "phrase", "") == "pattern"
    assert knowledge.infer("be used to", "phrase", "be used to + doing") == "pattern"
    assert knowledge.infer("a lot of", "phrase", "常用于口语") == "phrase"
    assert knowledge.infer("running", "word", "") == "word"
    assert knowledge.infer("something", "phrase", "something special") == "phrase"  # sb/sth word boundary
    assert knowledge.infer("in terms of", "phrase", "sb can do sth") == "pattern"
    assert knowledge.compatible("word") == ("word",)
    assert knowledge.compatible("phrase") == knowledge.PHRASE_KINDS
    assert knowledge.label_of("pattern") == "句型"
    assert knowledge.label_of("bogus") == "单词"
    meta = knowledge.meta_list()
    assert [m["code"] for m in meta] == list(knowledge.KNOWLEDGE_TYPES)
    assert all({"code", "label", "item_type"} <= set(m) for m in meta)


def test_knowledge_resolve_conflict():
    assert knowledge.resolve_conflict("phrase", "auto", "pattern", "auto") == ("pattern", "auto")
    assert knowledge.resolve_conflict("phrase", "legacy", "phrasal_verb", "user") == ("phrasal_verb", "user")
    assert knowledge.resolve_conflict("pattern", "auto", "phrase", "auto") == ("pattern", "auto")
    assert knowledge.resolve_conflict("pattern", "user", "expression", "user") == ("pattern", "user")
    assert knowledge.resolve_conflict("word", "auto", "collocation", "user") == ("word", "auto")


def test_knowledge_migrate_columns_and_backfill_idempotent(tmp_path):
    import tempfile

    db_file = tmp_path / "legacy.sqlite"
    legacy_engine = sa.create_engine(f"sqlite:///{db_file}")
    with legacy_engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE wordbook_entries ("
            "id INTEGER PRIMARY KEY, item_type VARCHAR(20) NOT NULL DEFAULT 'word')"
        )
        conn.exec_driver_sql("INSERT INTO wordbook_entries (id,item_type) VALUES (1,'word'),(2,'phrase')")
    _migrate_sqlite(legacy_engine)
    _migrate_sqlite(legacy_engine)  # idempotent
    with legacy_engine.connect() as conn:
        rows = {r[0]: (r[1], r[2]) for r in conn.execute(
            sa.text("SELECT id, knowledge_type, classify_source FROM wordbook_entries")
        ).all()}
    assert rows[1] == ("word", "legacy")
    assert rows[2] == ("phrase", "legacy")
    # Startup repair must not clobber a user-chosen category on repeated migration.
    with legacy_engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE wordbook_entries SET knowledge_type='collocation', classify_source='user' WHERE id=2"
        )
    _migrate_sqlite(legacy_engine)
    with legacy_engine.connect() as conn:
        assert conn.execute(sa.text("SELECT knowledge_type FROM wordbook_entries WHERE id=2")).scalar_one() == "collocation"
    legacy_engine.dispose()


def test_post_wordbook_infers_and_explicit_type(client):
    r = client.post("/api/v1/wordbook", json={"term": "give up", "item_type": "phrase"})
    assert r.status_code == 200, r.text
    entry = r.json()["entry"]
    assert entry["knowledge_type"] == "phrase"
    assert entry["classify_source"] == "auto"
    assert "classify_source" in entry and "knowledge_type" in entry

    r = client.post("/api/v1/wordbook", json={"term": "be used to + doing"})
    assert r.status_code == 200
    assert r.json()["entry"]["item_type"] == "phrase"
    assert r.json()["entry"]["knowledge_type"] == "pattern"

    r = client.post("/api/v1/wordbook", json={"term": "abandon"})
    assert r.status_code == 200
    assert r.json()["entry"]["knowledge_type"] == "word"

    for term, code in [("on purpose", "expression"), ("make up", "phrasal_verb"),
                       ("take into account", "collocation"), ("It is ... that ...", "pattern")]:
        r = client.post("/api/v1/wordbook", json={"term": term, "knowledge_type": code})
        assert r.status_code == 200, (term, r.text)
        e = r.json()["entry"]
        assert e["knowledge_type"] == code and e["classify_source"] == "user"


def test_post_wordbook_rejects_invalid_or_incompatible(client):
    assert client.post("/api/v1/wordbook", json={"term": "give up", "knowledge_type": "bogus"}).status_code == 422
    r = client.post("/api/v1/wordbook", json={"term": "abandon", "knowledge_type": "collocation"})
    assert r.status_code == 422 and "不匹配" in r.json()["detail"]
    r = client.post("/api/v1/wordbook", json={"term": "give up", "knowledge_type": "word"})
    assert r.status_code == 422 and "不匹配" in r.json()["detail"]


def test_post_wordbook_dedupe_upgrade_and_user_protection(client):
    first = client.post("/api/v1/wordbook", json={"term": "give up", "item_type": "phrase"}).json()
    assert first["entry"]["knowledge_type"] == "phrase"
    second = client.post("/api/v1/wordbook", json={"term": "give up", "knowledge_type": "phrasal_verb"}).json()
    assert second["existing"] == 1 and second["added"] == 0
    assert second["entry"]["id"] == first["entry"]["id"]
    assert second["entry"]["knowledge_type"] == "phrasal_verb"
    pid = second["entry"]["id"]
    patched = client.patch(f"/api/v1/wordbook/{pid}", json={"knowledge_type": "expression"})
    assert patched.status_code == 200
    third = client.post("/api/v1/wordbook", json={"term": "give up", "knowledge_type": "pattern"}).json()
    assert third["entry"]["knowledge_type"] == "expression"
    assert client.get("/api/v1/wordbook").json()["counts"]["total"] == 1


def test_get_wordbook_filters_counts_and_meta(client):
    client.post("/api/v1/wordbook", json={"term": "abandon"})
    client.post("/api/v1/wordbook", json={"term": "give up", "knowledge_type": "phrase"})
    client.post("/api/v1/wordbook", json={"term": "be used to + doing", "knowledge_type": "pattern"})
    client.post("/api/v1/wordbook", json={"term": "in terms of", "knowledge_type": "pattern"})

    r = client.get("/api/v1/wordbook", params={"knowledge_type": "pattern", "limit": 30})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 2 and len(d["items"]) == 2
    assert all(e["knowledge_type"] == "pattern" for e in d["items"])
    assert d["counts"]["total"] == 4
    k = d["counts"]["knowledge"]
    assert set(k) == set(knowledge.KNOWLEDGE_TYPES)
    assert sum(k.values()) == 4 and k["pattern"] == 2
    assert [m["code"] for m in d["knowledge_types"]] == list(knowledge.KNOWLEDGE_TYPES)
    assert client.get("/api/v1/wordbook", params={"knowledge_type": "pattern", "type": "phrase"}).json()["total"] == 2
    assert client.get("/api/v1/wordbook", params={"knowledge_type": "foo"}).status_code == 422
    # empty collection still returns six keys
    assert client.get("/api/v1/wordbook", params={"knowledge_type": "expression"}).json()["counts"]["total"] == 4


def test_patch_knowledge_type_and_srs_safety(client):
    word = client.post("/api/v1/wordbook", json={"term": "abandon"}).json()["entry"]
    phrase = client.post("/api/v1/wordbook", json={"term": "give up"}).json()["entry"]
    assert client.patch(f"/api/v1/wordbook/{word['id']}", json={"knowledge_type": "collocation"}).status_code == 422
    assert client.patch(f"/api/v1/wordbook/{phrase['id']}", json={"knowledge_type": "word"}).status_code == 422
    assert client.patch(f"/api/v1/wordbook/{phrase['id']}", json={"knowledge_type": "bogus"}).status_code == 422
    assert client.patch("/api/v1/wordbook/999999", json={"knowledge_type": "pattern"}).status_code == 404

    client.patch(f"/api/v1/wordbook/{phrase['id']}", json={"status": "learning"})
    before = client.get("/api/v1/wordbook").json()
    before_entry = next(e for e in before["items"] if e["id"] == phrase["id"])
    r = client.patch(f"/api/v1/wordbook/{phrase['id']}", json={"knowledge_type": "collocation"})
    assert r.status_code == 200, r.text
    after = r.json()["entry"]
    assert after["knowledge_type"] == "collocation" and after["classify_source"] == "user"
    assert after["status"] == before_entry["status"]
    assert after["mastery"] == before_entry["mastery"]
    assert after["item_type"] == before_entry["item_type"]
    assert after["lemma_key"] == before_entry["lemma_key"]
    assert after["review"] == before_entry["review"]
    assert next(e for e in client.get("/api/v1/wordbook").json()["items"] if e["id"] == phrase["id"])["knowledge_type"] == "collocation"


def test_readers_include_knowledge_type(client, ready_video):
    ids = [w["id"] for w in ready_video["words"]][:1] + [p["id"] for p in ready_video["phrases"]][:1]
    assert ids
    resp = client.post(f"/api/v1/videos/{ready_video['video']['id']}/wordbook", json={"word_ids": ids})
    assert resp.status_code == 200, resp.text
    assert all("knowledge_type" in e and "classify_source" in e for e in resp.json()["entries"])
    summary = client.get("/api/v1/home/summary")
    assert summary.status_code == 200
    assert all("knowledge_type" in e for e in summary.json().get("wordbook_preview", []))
    plan = client.get("/api/v1/review/daily-plan")
    assert plan.status_code == 200
    assert all("knowledge_type" in item.get("entry", {}) for item in (plan.json().get("items") or []) if item.get("entry"))
