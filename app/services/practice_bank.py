"""PROP-02 question bank helpers: whitelist serialization, queue building, seed upsert."""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import PracticeAttempt, PracticeItem, WordbookEntry, now_utc

KINDS = ("collocation", "sentence", "reading")
KIND_LABELS = {"collocation": "选搭配", "sentence": "写句子", "reading": "读短文找依据"}
KIND_DESC = {
    "collocation": "从真实语境里挑出地道搭配",
    "sentence": "按句型仿写并获取语法与自然度反馈",
    "reading": "读短文，依据原文段落选答案",
}
MAX_PER_SESSION = 20
MAX_TEXT = 600


def item_hash(kind: str, prompt: dict, answer: dict) -> str:
    raw = json.dumps([kind, prompt, answer], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def serialize_item_public(item: PracticeItem) -> dict:
    """Only {item_id, kind, prompt} may reach a client before submission."""
    return {"item_id": item.id, "kind": item.kind, "prompt": item.prompt or {}}


def grade_choice(item: PracticeItem, choice: str | None) -> tuple[float, bool]:
    expected = str((item.answer or {}).get("key") or "").strip().upper()
    picked = str(choice or "").strip().upper()
    ok = bool(expected and picked == expected)
    return (1.0 if ok else 0.0), ok


def build_queue(db: Session, user_id: int, kind: str, limit: int = 5, entry_ids: list[int] | None = None) -> list[str]:
    pool = (
        db.query(PracticeItem)
        .filter(PracticeItem.kind == kind, PracticeItem.status == "published")
        .order_by(PracticeItem.created_at.desc(), PracticeItem.id.asc())
        .limit(200)
        .all()
    )
    if not pool:
        return []
    words = {
        (e.term or "").lower()
        for e in db.query(WordbookEntry)
        .filter(WordbookEntry.user_id == user_id)
        .all()
    }
    cutoff = now_utc() - timedelta(days=7)
    recent_correct = {
        r[0] for r in db.query(PracticeAttempt.item_id)
        .filter(PracticeAttempt.user_id == user_id, PracticeAttempt.is_correct.is_(True),
                PracticeAttempt.created_at >= cutoff)
        .all()
    }
    meta_keys = {
        str((it.payload_meta or {}).get("entry_key") or "").lower() for it in pool
    }

    def _score(it: PracticeItem) -> tuple:
        key = str((it.payload_meta or {}).get("entry_key") or "").lower()
        in_book = 1 if (key and (key in words or key in meta_keys and bool(words))) else 0
        fresh = 0 if it.id in recent_correct else 1
        return (fresh, in_book)

    ordered = sorted(pool, key=_score, reverse=True)
    return [it.id for it in ordered[: max(1, min(int(limit), MAX_PER_SESSION))]]


def validate_item(raw: dict) -> dict:
    """Validate one seed item and compute its hash; raises ValueError on invalid evidence."""
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise ValueError(f"invalid kind: {kind}")
    prompt = raw.get("prompt") or {}
    answer = raw.get("answer") or {}
    evidence = raw.get("evidence") or {}
    if kind in ("collocation", "reading"):
        options = prompt.get("options") or []
        keys = [o.get("key") for o in options if isinstance(o, dict)]
        if len(keys) < 2 or str(answer.get("key") or "") not in keys:
            raise ValueError(f"{kind}: answer.key must be one of options")
    if kind == "sentence":
        if not prompt.get("pattern") or not (answer.get("reference") or prompt.get("example_en")):
            raise ValueError("sentence: pattern and reference/example_en required")
    if kind == "reading":
        passage = str(prompt.get("passage") or "")
        start, end = int(evidence.get("start_char", -1)), int(evidence.get("end_char", -1))
        if start < 0 or end <= start or end > len(passage) or passage[start:end] != evidence.get("quote"):
            raise ValueError("reading: evidence quote must equal passage[start:end]")
    h = item_hash(kind, prompt, answer)
    return {
        "kind": kind,
        "source": str(raw.get("source") or "curated"),
        "status": str(raw.get("status") or "published"),
        "prompt": prompt,
        "answer": answer,
        "evidence": evidence,
        "explanation": str(raw.get("explanation") or ""),
        "payload_meta": {**(raw.get("payload_meta") or {}), "item_hash": h},
        "item_hash": h,
    }


def upsert_file(db: Session, path: Path, *, dry_run: bool = False) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else (data.get("items") or [])
    stats = {"file": str(path), "total": len(rows), "inserted": 0, "updated": 0, "skipped": 0}
    for raw in rows:
        try:
            rec = validate_item(raw)
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        existing = db.query(PracticeItem).filter(PracticeItem.item_hash == rec["item_hash"]).first()
        if existing is not None:
            stats["skipped"] += 1
            continue
        stats["inserted"] += 1
        if not dry_run:
            db.add(PracticeItem(**rec))
    if not dry_run:
        db.commit()
    return stats
