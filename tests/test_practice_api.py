"""PROP-02 v2: practice API — answer whitelist, idempotency, grading, evidence, isolation."""
from __future__ import annotations

import json
from pathlib import Path

from app.db import get_session_factory
from app.models import PracticeItem
from app.services import practice_bank, practice_grade

ROOT = Path(__file__).resolve().parent.parent
PRACTICE_DIR = ROOT / "resources" / "practice"


def _seed(db):
    total = 0
    for path in sorted(PRACTICE_DIR.glob("*.json")):
        total += practice_bank.upsert_file(db, path)["inserted"]
    return total


def test_practice_seed_and_public_whitelist(client):
    db = get_session_factory()()
    inserted = _seed(db)
    db.close()
    assert inserted >= 38
    meta = client.get("/api/v1/practice/meta").json()
    assert {k["key"] for k in meta["kinds"]} == set(practice_bank.KINDS)
    assert all(k["available_count"] > 0 for k in meta["kinds"])
    assert meta["limits"]["max_per_session"] == 20

    for kind in practice_bank.KINDS:
        r = client.post("/api/v1/practice/sessions", json={"kind": kind, "limit": 3})
        assert r.status_code == 200, (kind, r.text)
        s = r.json()
        assert s["total"] == 3 and s["current"] is not None
        assert set(s["current"]) == {"item_id", "kind", "prompt"}
        raw = json.dumps(r.json(), ensure_ascii=False)
        for forbidden in ('"answer"', '"evidence"', '"explanation"'):
            assert forbidden not in raw, (kind, forbidden)
        # resume same kind
        again = client.post("/api/v1/practice/sessions", json={"kind": kind, "limit": 3}).json()
        assert again["resumed"] is True and again["session_id"] == s["session_id"]
        refreshed = client.get(f"/api/v1/practice/sessions/{s['session_id']}").json()
        assert '"answer"' not in json.dumps(refreshed, ensure_ascii=False)


def test_practice_choice_answer_evidence_after_submit_and_idempotency(client):
    db = get_session_factory()()
    _seed(db)
    db.close()
    s = client.post("/api/v1/practice/sessions", json={"kind": "reading", "limit": 2}).json()
    sid, item = s["session_id"], s["current"]
    db = get_session_factory()()
    right = db.get(PracticeItem, item["item_id"]).answer["key"]
    db.close()
    wrong = "A" if right != "A" else "B"
    bad = client.post(f"/api/v1/practice/sessions/{sid}/answers",
                      json={"item_id": item["item_id"], "choice": "Z"})
    assert bad.status_code == 422
    r1 = client.post(f"/api/v1/practice/sessions/{sid}/answers",
                     headers={"Idempotency-Key": "k-1"},
                     json={"item_id": item["item_id"], "choice": wrong})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["correct"] is False and d1["idempotent"] is False
    assert d1["answer"]["key"] == right
    assert d1["evidence"]["quote"]
    assert d1["next"] is not None and set(d1["next"]) == {"item_id", "kind", "prompt"}
    r2 = client.post(f"/api/v1/practice/sessions/{sid}/answers",
                     headers={"Idempotency-Key": "k-1"},
                     json={"item_id": item["item_id"], "choice": right})
    assert r2.status_code == 200 and r2.json()["idempotent"] is True
    assert r2.json()["attempt_id"] == d1["attempt_id"]
    assert r2.json()["score"] == 0.0  # not re-graded
    # second question with correct answer completes session
    r3 = client.post(f"/api/v1/practice/sessions/{sid}/answers",
                     json={"item_id": d1["next"]["item_id"], "choice": "A"})
    assert r3.status_code == 200
    assert r3.json()["completed"] is True
    assert client.post(f"/api/v1/practice/sessions/{sid}/answers",
                       json={"item_id": d1["next"]["item_id"], "choice": "A"}).status_code == 409
    result = client.get(f"/api/v1/practice/sessions/{sid}/result").json()
    assert len(result["items"]) == 2 and all("evidence" in it and "answer" in it for it in result["items"])
    stats = client.get("/api/v1/practice/stats").json()
    assert stats["by_kind"]["reading"]["answered"] == 2


def test_practice_sentence_grading_and_validation(client):
    db = get_session_factory()()
    _seed(db)
    db.close()
    s = client.post("/api/v1/practice/sessions", json={"kind": "sentence", "limit": 1}).json()
    sid, item = s["session_id"], s["current"]
    assert client.post(f"/api/v1/practice/sessions/{sid}/answers",
                       json={"item_id": item["item_id"], "text": "   "}).status_code == 422
    prompt = item["prompt"]
    text = "It is daily practice that makes my listening much better every week."
    if prompt.get("pattern") != "It is ... that ...":
        text = "I use this pattern to write a clear sentence about my English study."
    r = client.post(f"/api/v1/practice/sessions/{sid}/answers",
                    json={"item_id": item["item_id"], "text": text, "ai_grade": False})
    assert r.status_code == 200, r.text
    d = r.json()
    assert 0.0 <= d["score"] <= 1.0 and d["method"] == "rule"
    assert isinstance(d["feedback"], list) and d["feedback"]
    assert "reference" in d["answer"]
    assert client.get("/api/v1/practice/sessions/999999").status_code == 404
    assert client.get("/api/v1/practice/sessions/999999/result").status_code == 404
    assert client.post("/api/v1/practice/sessions", json={"kind": "bogus"}).status_code == 422


def test_practice_rule_grader_units():
    item = {"prompt": {"pattern": "It is ... that ...", "must_use": ["it", "that"],
                       "min_words": 6, "max_words": 30,
                       "example_en": "It is practice that makes perfect."},
            "answer": {"reference": "It is study that helps me."}}
    good = practice_grade.rule_score("It is daily study that makes my listening better.", item)
    assert good["score"] >= 0.8 and good["english_ok"] is True and not good["missing"]
    copy = practice_grade.rule_score("It is practice that makes perfect.", item)
    assert copy["originality"] is False
    chinese = practice_grade.rule_score("这是每天练习英语的好方法！", item)
    assert chinese["english_ok"] is False and chinese["score"] < 0.6
