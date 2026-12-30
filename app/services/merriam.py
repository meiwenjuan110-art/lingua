"""Merriam-Webster Dictionary API client.

Learner's Dictionary is queried first (learner-friendly definitions, IPA, official US audio);
Collegiate Dictionary is the fallback when a word is not in the learner's corpus. Keys come from
MW_LEARNERS_KEY / MW_COLLEGIATE_KEY. Every response (including misses) is cached as JSON under
data/cache/mw, so repeated lookups, restarts and offline runs stay fast. Without keys configured
every helper is a no-op and the app keeps using Youdao audio + the bundled wordbooks.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import httpx

from app.config import Settings, get_settings

API_BASE = "https://dictionaryapi.com/api/v3/references"
AUDIO_BASE = "https://media.merriam-webster.com/audio/prons/en/us/mp3"
MISS_TTL_SECONDS = 24 * 3600
# Keep cards readable: at most 3 senses and roughly this many characters.
MAX_EN_DEF_CHARS = 170

_LOCK = threading.Lock()

_ENTITIES = {
    "ldquo": "\u201c",
    "rdquo": "\u201d",
    "lsquo": "\u2018",
    "rsquo": "\u2019",
    "mdash": "\u2014",
    "ndash": "\u2013",
    "hellip": "\u2026",
    "deg": "\u00b0",
    "times": "\u00d7",
    "eacute": "\u00e9",
    "egrave": "\u00e8",
    "aacute": "\u00e1",
    "ouml": "\u00f6",
    "uuml": "\u00fc",
}


def normalize_term(text: str) -> str:
    text = (text or "").replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(text.strip().lower().split())


def clean_markup(text: str) -> str:
    """Strip Merriam-Webster's inline markup ({bc}, {it}...{/it}, {a_link|word}, {sx|word||})."""
    if not text:
        return ""

    def entity(match: re.Match) -> str:
        return _ENTITIES.get(match.group(1), "")

    text = re.sub(r"\{([a-z]+)\}", entity, str(text))
    text = re.sub(r"\{/[a-z]+\}", "", text)
    text = re.sub(r"\{[a-z_]+(?:\|([^|}]*))[^}]*\}", lambda m: m.group(1) or "", text)
    text = re.sub(r"\{[^{}]*\}", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" ;,")


def compose_en_def(shortdef: list[str], limit: int = MAX_EN_DEF_CHARS) -> str:
    """Join the first senses with "; ", stopping before the text gets too long for a vocab card."""
    parts: list[str] = []
    for raw in shortdef or []:
        line = (raw or "").strip()
        if not line:
            continue
        candidate = "; ".join(parts + [line])
        if parts and len(candidate) > limit:
            break
        parts.append(line)
        if len("; ".join(parts)) >= limit or len(parts) >= 3:
            break
    return "; ".join(parts)


def audio_subdir(audio: str) -> str:
    """Merriam-Webster audio files live in sub-directories derived from the file name."""
    name = (audio or "").strip()
    low = name.lower()
    if not low:
        return ""
    if low.startswith("bix"):
        return "bix"
    if low.startswith("gg"):
        return "gg"
    if low.startswith("wav"):
        return "wav"
    first = low[0]
    if first.isdigit() or first in "_-:.":
        return "number"
    return first


def audio_url(audio: str | None) -> str | None:
    if not audio:
        return None
    sub = audio_subdir(audio)
    if not sub:
        return None
    return f"{AUDIO_BASE}/{sub}/{audio.strip()}.mp3"


def _cache_path(settings: Settings, ref: str, word: str) -> Path:
    key = normalize_term(word)
    slug = re.sub(r"[^a-z0-9]+", "_", key).strip("_")[:48] or "word"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return settings.data_path / "cache" / "mw" / ref / f"{slug}-{digest}.json"


def _read_cache(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_cache(path: Path, payload: dict) -> None:
    try:
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
    except Exception:
        pass


def _select_candidate(items: list[dict], term: str) -> dict | None:
    """Pick the entry that really belongs to the queried term.

    Multi-word phrases must match the entry id exactly: Merriam-Webster answers "wipe out" with
    the noun "wipeout" (a bicycle fall), which is a different word and must not be attached.
    Single words may follow an inflection redirect when the queried form is listed in meta.stems
    (e.g. electrification -> electrify).
    """
    norm = normalize_term(term)
    multiword = " " in norm
    for item in items:
        meta = item.get("meta") or {}
        head = normalize_term(str(meta.get("id") or ""))
        if head == norm:
            return item
    if multiword:
        return None
    for item in items:
        meta = item.get("meta") or {}
        stems = [normalize_term(str(s)) for s in (meta.get("stems") or [])]
        if norm in stems:
            return item
    return None


def _parse_item(item: dict, term: str, ref: str) -> dict:
    meta = item.get("meta") or {}
    hwi = item.get("hwi") or {}
    prs = [p for p in (hwi.get("prs") or []) if isinstance(p, dict)]
    ipa = None
    audio = None
    for pron in prs:
        if ipa is None and pron.get("ipa"):
            ipa = str(pron["ipa"]).strip().strip("/")
        sound = pron.get("sound") or {}
        if audio is None and sound.get("audio"):
            audio = str(sound["audio"]).strip()
    shortdef: list[str] = []
    for raw in item.get("shortdef") or []:
        line = clean_markup(str(raw))
        if line and line not in shortdef:
            shortdef.append(line)
    return {
        "ref": ref,
        "term": normalize_term(term),
        "headword": str(meta.get("id") or "").strip(),
        "pos_en": item.get("fl"),
        "ipa": ipa,
        "audio": audio,
        "audio_url": audio_url(audio),
        "shortdef": shortdef,
        "en_def": compose_en_def(shortdef),
        "fetched_at": int(time.time()),
    }


def _fetch_reference(word: str, ref: str, key: str, timeout: float) -> dict | None:
    """Query one Merriam-Webster reference. Returns None on transport / auth errors (not cached)."""
    url = f"{API_BASE}/{ref}/json/{quote(word)}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "lingua-video/1.0"}) as client:
            resp = client.get(url, params={"key": key})
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except Exception:
        return None
    if not isinstance(data, list) or not data:
        return {"miss": True, "ts": int(time.time())}
    items = [x for x in data if isinstance(x, dict)]
    item = _select_candidate(items, word)
    if item is None:
        suggestions = [x for x in data if isinstance(x, str)][:6]
        return {"miss": True, "ts": int(time.time()), "suggestions": suggestions}
    return _parse_item(item, word, ref)


def _targets(settings: Settings) -> list[tuple[str, str]]:
    targets: list[tuple[str, str]] = []
    if settings.mw_learners_key:
        targets.append(("learners", settings.mw_learners_key))
    if settings.mw_collegiate_key:
        targets.append(("collegiate", settings.mw_collegiate_key))
    return targets


def lookup(word: str, settings: Settings | None = None, *, refresh: bool = False) -> dict | None:
    """Return the Merriam-Webster entry for a word/phrase, or None when unavailable/missing."""
    settings = settings or get_settings()
    term = normalize_term(word)
    if not term:
        return None
    targets = _targets(settings)
    if not targets:
        return None
    for ref, key in targets:
        path = _cache_path(settings, ref, term)
        cached = None if refresh else _read_cache(path)
        if cached is not None and cached.get("miss") and int(cached.get("ts") or 0) + MISS_TTL_SECONDS < time.time():
            cached = None  # stale miss, try again
        if cached is None:
            payload = _fetch_reference(term, ref, key, settings.mw_timeout_seconds)
            if payload is None:
                continue
            _write_cache(path, payload)
            cached = payload
        if cached.get("miss"):
            continue
        entry = dict(cached)
        entry.setdefault("audio_url", audio_url(entry.get("audio")))
        # Recompute from the cached senses so older cache files follow the current length limit.
        entry["en_def"] = compose_en_def(entry.get("shortdef") or []) or entry.get("en_def") or ""
        return entry
    return None


def attach_definitions(items: list[dict], settings: Settings | None = None, max_workers: int = 6) -> int:
    """Populate en_def (and fill missing IPA) on vocabulary dicts from Merriam-Webster."""
    settings = settings or get_settings()
    if not settings.mw_enabled or not items:
        return 0
    targets = [item for item in items if item.get("term")]
    if not targets:
        return 0

    def task(item: dict) -> tuple[dict, dict | None]:
        try:
            return item, lookup(str(item.get("term") or ""), settings)
        except Exception:
            return item, None

    filled = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(task, item) for item in targets]
        for fut in as_completed(futures):
            try:
                item, entry = fut.result()
            except Exception:
                continue
            if not entry:
                continue
            if entry.get("en_def"):
                item["en_def"] = entry["en_def"]
                filled += 1
            if not item.get("ipa") and entry.get("ipa"):
                item["ipa"] = f"/{entry['ipa'].strip('/')}/"
    return filled
