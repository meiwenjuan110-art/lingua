"""Knowledge classification helpers for the six-category Learning Collection (PROP-01 v2).

Two orthogonal axes:
- ``item_type`` (word / phrase) stays untouched for dictionary, audio and legacy callers.
- ``knowledge_type`` (six Notion categories) is stored on ``wordbook_entries`` for filtering,
  badges and practice-item generation.

This module is pure (no DB / no network) so the inference and conflict rules are unit-testable.
"""
from __future__ import annotations

import re

KNOWLEDGE_TYPES: tuple[str, ...] = (
    "word", "phrase", "collocation", "pattern", "expression", "phrasal_verb",
)
PHRASE_KINDS: tuple[str, ...] = KNOWLEDGE_TYPES[1:]
CLASSIFY_SOURCES: tuple[str, ...] = ("auto", "user", "legacy")

KNOWLEDGE_LABELS: dict[str, str] = {
    "word": "单词",
    "phrase": "短语",
    "collocation": "搭配",
    "pattern": "句型",
    "expression": "表达",
    "phrasal_verb": "短语动词",
}

# Conservative v1 signals for sentence patterns only: placeholder markers that a real
# collocation / phrasal verb almost never contains.
_PATTERN_RE = re.compile(
    r"\.\.\.|…|\+|\bsb\b|\bsth\b|\bto do\b|\bdoing\b",
    re.IGNORECASE,
)


def label_of(kind: str | None) -> str:
    return KNOWLEDGE_LABELS.get(kind or "", KNOWLEDGE_LABELS["word"])


def compatible(item_type: str | None) -> tuple[str, ...]:
    return ("word",) if item_type == "word" else PHRASE_KINDS


def is_valid(kind: str | None) -> bool:
    return kind in KNOWLEDGE_TYPES


def is_compatible(item_type: str | None, kind: str | None) -> bool:
    return is_valid(kind) and kind in compatible(item_type)


def meta_list() -> list[dict]:
    return [
        {"code": code, "label": KNOWLEDGE_LABELS[code], "item_type": "word" if code == "word" else "phrase"}
        for code in KNOWLEDGE_TYPES
    ]


def infer(term: str, item_type: str, usage_pattern: str = "") -> str:
    """Conservatively infer a category; v1 only recognizes word / phrase / pattern.

    Collocation / expression / phrasal_verb have no dictionary-grade signal yet, so they
    are left for the user to choose (or a future v0.3 AI backfill with cost accounting).
    """
    if item_type == "word":
        return "word"
    haystack = f"{usage_pattern or ''} {term or ''}"
    if _PATTERN_RE.search(haystack):
        return "pattern"
    return "phrase"


def resolve_conflict(
    existing_type: str | None,
    existing_source: str | None,
    incoming_type: str | None,
    incoming_source: str | None,
) -> tuple[str, str]:
    """Resolve a deduplication conflict: refine, never downgrade, never clobber a user choice."""
    cur = existing_type if is_valid(existing_type) else "word"
    cur_src = existing_source if existing_source in CLASSIFY_SOURCES else "auto"
    new = incoming_type if is_valid(incoming_type) else None
    new_src = incoming_source if incoming_source in CLASSIFY_SOURCES else "auto"

    if cur == "word" or cur_src == "user":
        return cur, cur_src
    if new is None or new == "word" or new not in PHRASE_KINDS:
        return cur, cur_src
    if new_src == "user":
        return new, "user"
    rank = {code: idx for idx, code in enumerate(PHRASE_KINDS)}
    if rank.get(new, 0) > rank.get(cur, 0):
        return new, cur_src
    return cur, cur_src
