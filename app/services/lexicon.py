"""Offline English-Chinese lexicon built on ECDICT (phonetics, translations, CET tags)."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import Settings, get_settings
from app.services.textutil import IRREGULAR_LEMMAS, normalize_token

EXAM_TAG_ORDER = ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "ky", "toefl", "ielts", "gre"]


def lowest_exam_tag(tags) -> str | None:
    """Exclusive (差集) exam level of a word: the lowest level among all sets it belongs to.

    Priority: 初中(zk) < 高中(gk) < 四级(cet4) < 六级(cet6) < 专四(tem4) < 专八(tem8)
              < 考研(ky) < 托福(toefl) < 雅思(ielts) < GRE(gre).
    """
    tag_set = set(tags or [])
    for name in EXAM_TAG_ORDER:
        if name in tag_set:
            return name
    return None
EXAM_LABELS = {
    "cet4": "四级",
    "cet6": "六级",
    "tem4": "专四",
    "tem8": "专八",
    "advanced": "进阶",
    "zk": "初中",
    "gk": "高中",
    "ky": "考研",
    "toefl": "托福",
    "ielts": "雅思",
    "gre": "GRE",
    "basic": "基础",
    "extended": "拓展",
}
AMBIGUOUS_BASE_FORMS = {"left", "found", "lay", "ground", "rose", "wound", "bound", "fell", "felt", "lent"}

# Tokens that look inflected but are lexical base words / adjectives / nouns we want to keep as-is.
ED_KEEP = {
    "interested", "excited", "worried", "tired", "bored", "surprised", "amazed", "scared", "frightened",
    "married", "learned", "talented", "skilled", "detailed", "limited", "balanced", "advanced", "involved",
    "related", "based", "controlled", "dedicated", "committed", "determined", "experienced", "qualified",
    "organized", "established", "recognized", "distinguished", "disabled", "aged", "blessed", "beloved",
    "sacred", "naked", "rugged", "confused", "concerned", "pleased", "satisfied", "disappointed",
    "embarrassed", "exhausted", "relaxed", "untouched", "sacred", "wicked", "crooked", "jagged",
}
ING_KEEP = {
    "building", "meeting", "meaning", "feeling", "wedding", "clothing", "housing", "lighting", "heating",
    "painting", "drawing", "training", "learning", "beginning", "ending", "finding", "setting",
    "surroundings", "surrounding", "during", "nothing", "something", "anything", "everything", "morning",
    "evening", "king", "ring", "wing", "thing", "spring", "string", "bring", "ceiling", "sibling",
    "darling", "savings", "belongings", "earnings", "outstanding", "willing", "amazing", "interesting",
    "exciting", "boring", "tiring", "surprising", "frightening", "worrying", "challenging", "encouraging",
    "inspiring", "striking", "existing", "leading", "living", "dying", "missing", "ongoing", "upcoming",
}
S_KEEP = {
    "news", "series", "species", "means", "always", "perhaps", "sometimes", "besides", "towards", "upwards",
    "nowadays", "indoors", "outdoors", "whereas", "across", "glass", "class", "pass", "mass", "grass",
    "lens", "yes", "this", "its", "bus", "gas", "plus", "thus", "us", "chaos", "cosmos", "canvas",
    "christmas", "clothes", "jeans", "headquarters", "thanks", "congratulations", "regards", "physics",
    "mathematics", "politics", "economics", "ethics", "statistics", "linguistics", "genetics", "electronics",
    "athletics", "gymnastics", "aesthetics", "diabetes", "measles", "business", "witness", "awareness",
    "illness", "darkness", "kindness", "weakness", "happiness", "sadness", "progress", "process", "access",
    "success", "focus", "analysis", "basis", "crisis", "thesis", "status", "virus", "campus", "census",
    "bonus", "chaos", "ethos", "pathos",
}
LY_KEEP = {
    "only", "early", "likely", "friendly", "lovely", "lonely", "daily", "weekly", "monthly", "yearly",
    "nightly", "hourly", "costly", "orderly", "timely", "elderly", "hardly", "lately", "nearly", "highly",
    "mostly", "barely", "merely", "rarely", "scarcely", "namely", "unlikely", "friendly", "silly", "ugly",
    "family", "supply", "apply", "reply", "rely", "imply", "comply", "multiply", "july", "italy", "ally",
    "belly", "jelly", "rally", "tally", "bully", "dolly", "holly", "lily", "monopoly", "anomaly",
}
LY_IRREGULAR = {
    "simply": "simple", "truly": "true", "wholly": "whole", "fully": "full", "duly": "due", "gently": "gentle",
    "possibly": "possible", "probably": "probable", "terribly": "terrible", "horribly": "horrible",
    "comfortably": "comfortable", "reasonably": "reasonable", "sadly": "sad", "happily": "happy",
    "easily": "easy", "heavily": "heavy", "lazily": "lazy", "busily": "busy", "angrily": "angry",
    "necessarily": "necessary", "primarily": "primary", "ordinarily": "ordinary", "temporarily": "temporary",
    "voluntarily": "voluntary", "generally": "general", "usually": "usual", "actually": "actual",
    "basically": "basic", "typically": "typical", "logically": "logical", "specifically": "specific",
    "scientifically": "scientific", "dramatically": "dramatic", "automatically": "automatic",
    "economically": "economic", "historically": "historic", "publicly": "public", "widely": "wide",
    "largely": "large", "closely": "close", "highly": "high", "lowly": "low", "lately": "late",
}


@dataclass(frozen=True)
class Entry:
    word: str
    phonetic: str
    translation: str
    pos: str
    collins: int
    oxford: int
    tags: tuple[str, ...]
    bnc: int
    frq: int
    exchange: str


def _parse_int(value) -> int:
    try:
        return int(str(value).strip() or 0)
    except (TypeError, ValueError):
        return 0


def _parse_tags(tag: str) -> tuple[str, ...]:
    found = {t.strip().lower() for t in (tag or "").replace(",", " ").split() if t.strip()}
    return tuple(t for t in EXAM_TAG_ORDER if t in found)


def _row_to_entry(row) -> Entry:
    return Entry(
        word=row[0] or "",
        phonetic=(row[1] or "").strip(),
        translation=(row[2] or "").strip(),
        pos=(row[3] or "").strip(),
        collins=_parse_int(row[4]),
        oxford=_parse_int(row[5]),
        tags=_parse_tags(row[6] or ""),
        bnc=_parse_int(row[7]),
        frq=_parse_int(row[8]),
        exchange=(row[9] or "").strip(),
    )


class Lexicon:
    def __init__(self, path: Path, fallback_path: Path | None = None):
        self.path = Path(path)
        self.fallback_path = fallback_path
        self._fallback: dict[str, Entry] | None = None
        self._db_ok: bool | None = None
        self._local = threading.local()

    @property
    def has_db(self) -> bool:
        # The dictionary file never changes at runtime; checking it on every lookup meant
        # thousands of stat() calls on Docker Desktop bind mounts (slow on Windows).
        if self._db_ok is None:
            try:
                self._db_ok = self.path.exists() and self.path.stat().st_size > 0
            except OSError:
                self._db_ok = False
        return self._db_ok

    def _read_conn(self) -> sqlite3.Connection | None:
        """Keep one read-only SQLite connection per thread (opening one per lookup costs ~8ms on
        Docker Desktop bind mounts; a warm connection executes in microseconds)."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            try:
                conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=5)
                conn.execute("SELECT 1").fetchone()
            except sqlite3.Error:
                return None
            self._local.conn = conn
        return conn

    def _load_fallback(self) -> dict[str, Entry]:
        if self._fallback is None:
            entries: dict[str, Entry] = {}
            if self.fallback_path and self.fallback_path.exists():
                try:
                    data = json.loads(self.fallback_path.read_text(encoding="utf-8"))
                    for word, item in data.items():
                        tags = tuple(t for t in EXAM_TAG_ORDER if t in (item.get("tags") or []))
                        entries[word.lower()] = Entry(
                            word=word,
                            phonetic=item.get("phonetic", ""),
                            translation=item.get("translation", ""),
                            pos=item.get("pos", ""),
                            collins=int(item.get("collins", 0) or 0),
                            oxford=int(item.get("oxford", 0) or 0),
                            tags=tags,
                            bnc=int(item.get("bnc", 0) or 0),
                            frq=int(item.get("frq", 0) or 0),
                            exchange=item.get("exchange", ""),
                        )
                except Exception:
                    pass
            self._fallback = entries
        return self._fallback

    @lru_cache(maxsize=30000)
    def lookup(self, word: str) -> Entry | None:
        key = (word or "").strip().lower()
        if not key:
            return None
        if self.has_db:
            try:
                conn = self._read_conn()
                row = conn.execute(
                    "SELECT word, phonetic, translation, pos, collins, oxford, tag, bnc, frq, exchange "
                    "FROM entries WHERE word = ? LIMIT 1",
                    (key,),
                ).fetchone() if conn is not None else None
                if row:
                    return _row_to_entry(row)
            except sqlite3.Error:
                self._local.conn = None
        return self._load_fallback().get(key)

    def lookup_many(self, words: list[str]) -> dict[str, Entry | None]:
        return {w: self.lookup(w) for w in words}

    def enrich_online(self, words: list[str], max_fetch: int = 30, timeout: float = 6.0) -> int:
        """Fetch missing English words from Youdao's public dictionary and persist them locally (best effort)."""
        if not self.has_db:
            return 0
        from app.services.youdao import fetch_and_store

        added = 0
        for word in words[:max_fetch]:
            low = word.lower()
            if len(low) < 3 or not low.isalpha() or self.lookup(low) is not None:
                continue
            fetched = fetch_and_store(low, self.path, timeout=timeout)
            if fetched:
                added += 1
        if added:
            self.lookup.cache_clear()
            # Let caches keyed by the dictionary version (collocations.sentence_annotations) refresh.
            self._annotation_version = None
        return added

    # ------------------------------------------------------------------ lemmatization
    @lru_cache(maxsize=30000)
    def freq_rank(self, word: str) -> int:
        key = (word or "").strip().lower()
        if not key or not self.has_db:
            return 0
        try:
            conn = self._read_conn()
            if conn is None:
                return 0
            row = conn.execute("SELECT rank FROM freq_rank WHERE word = ? LIMIT 1", (key,)).fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            self._local.conn = None
            return 0

    @lru_cache(maxsize=30000)
    def lookup_phrase(self, key: str) -> str | None:
        key = " ".join((key or "").lower().split())
        if not key or not self.has_db:
            return None
        try:
            conn = self._read_conn()
            if conn is None:
                return None
            row = conn.execute("SELECT meaning FROM dict_phrases WHERE phrase = ? LIMIT 1", (key,)).fetchone()
            return row[0] if row else None
        except sqlite3.Error:
            self._local.conn = None
            return None

    @staticmethod
    def morph_base_candidates(token: str) -> list[str]:
        """Ordered base-form guesses for an inflected English token (regardless of dictionary records)."""
        token = normalize_token(token)
        if not token or len(token) < 4:
            return []
        out: list[str] = []

        def add(value: str) -> None:
            if value and value != token and len(value) >= 2 and value not in out:
                out.append(value)

        if token in IRREGULAR_LEMMAS:
            add(IRREGULAR_LEMMAS[token])
            return out

        # -ly adverbs -> adjective / base
        if token.endswith("ly") and len(token) > 4 and token not in LY_KEEP:
            if token in LY_IRREGULAR:
                add(LY_IRREGULAR[token])
            if token.endswith("ically"):
                add(token[:-4])
                add(token[:-4] + "al")
            if token.endswith("ally"):
                add(token[:-4])
                add(token[:-2])
            add(token[:-2])
            add(token[:-2] + "e")
            add(token[:-3] + "y")
            return out

        # plural / third-person singular
        if (
            token.endswith("s")
            and not token.endswith(("ss", "us", "is", "ics"))
            and len(token) > 3
            and token not in S_KEEP
        ):
            if token.endswith("ies"):
                add(token[:-3] + "y")
            if token.endswith(("ches", "shes", "xes", "zes", "sses")):
                add(token[:-2])
            if token.endswith("es"):
                add(token[:-2])
                add(token[:-1])
            add(token[:-1])

        # past tense / past participle (prefer magic-e base: wiped -> wipe, created -> create)
        if token.endswith("ed") and len(token) > 4 and token not in ED_KEEP:
            if token.endswith("ied"):
                add(token[:-3] + "y")
            raw_base = token[:-2]
            if len(raw_base) >= 3 and raw_base[-1] == raw_base[-2] and raw_base[-1] not in "aeiou":
                add(raw_base[:-1])  # stopped -> stop
            add(token[:-1])         # wiped -> wipe, created -> create, revised -> revise
            add(raw_base)           # published -> publish, wanted -> want

        # present participle / gerund (prefer magic-e base: making -> make, running -> run)
        if token.endswith("ing") and len(token) > 5 and token not in ING_KEEP:
            stem = token[:-3]
            if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "aeiou":
                add(stem[:-1])      # running -> run, getting -> get
            add(stem + "e")         # making -> make, moving -> move
            add(stem)               # working -> work, studying -> study

        return out

    def lemmatize(self, token: str) -> str:
        """Prefer dictionary base forms for inflected tokens (plural, past, -ing, adverb -ly)."""
        token = normalize_token(token)
        if not token:
            return token
        exact = self.lookup(token)
        if token in IRREGULAR_LEMMAS:
            base = IRREGULAR_LEMMAS[token]
            if token in AMBIGUOUS_BASE_FORMS and exact is not None:
                return token
            return base
        candidates = [c for c in self.morph_base_candidates(token) if self.lookup(c) is not None]
        if candidates:
            if len(candidates) == 1:
                return candidates[0]
            order = {c: i for i, c in enumerate(self.morph_base_candidates(token))}

            def _rank(c: str):
                entry = self.lookup(c)
                text = (entry.translation if entry else "") or ""
                proper = 1 if (("人名" in text or "姓氏" in text or "地名" in text) and not (entry.tags if entry else ())) else 0
                tagged = 0 if (entry and entry.tags) else 1
                return (proper, tagged, -((entry.bnc or 0) + (entry.frq or 0) + (entry.collins or 0) + (entry.oxford or 0)) if entry else 0, order.get(c, 99))

            # Pick the most plausible base form even when online lookup added obscure entries
            # such as person names (e.g. "starte") alongside the real base ("start").
            return min(candidates, key=_rank)
        if exact is not None:
            return token
        return token

    @staticmethod
    def _lemma_candidates(token: str) -> list[str]:
        cands: list[str] = []
        n = len(token)
        if n > 4 and token.endswith("ier"):
            cands.append(token[:-3] + "y")
        if n > 5 and token.endswith("iest"):
            cands.append(token[:-4] + "y")
        if n > 4 and token.endswith("er"):
            cands.append(token[:-2])
            cands.append(token[:-1])
        if n > 5 and token.endswith("est"):
            cands.append(token[:-3])
            cands.append(token[:-2])
        seen: set[str] = set()
        out: list[str] = []
        for c in cands:
            if c not in seen:
                seen.add(c)
                out.append(c)
        return out

    # ------------------------------------------------------------------ presentation helpers
    @staticmethod
    def display_ipa(entry: Entry | None) -> str | None:
        if not entry or not entry.phonetic:
            return None
        return "/" + entry.phonetic.strip().strip("/").lstrip(",;'ˈ ").strip() + "/"

    @staticmethod
    def concise_meaning(translation: str, max_len: int = 52) -> str:
        if not translation:
            return ""
        lines = [re.sub(r"\s+", " ", line).strip() for line in translation.replace("\\n", "\n").split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            return ""
        first = lines[0]
        if len(first) > max_len:
            cut = max(first.rfind("；", 0, max_len), first.rfind("，", 0, max_len), first.rfind(";", 0, max_len))
            first = (first[:cut] if cut > 12 else first[:max_len]) + "…"
        if len(lines) > 1 and len(first) < 30 and len(first) + len(lines[1]) + 1 <= max_len + 8:
            return first + "；" + lines[1]
        return first

    @staticmethod
    def pos_of(entry: Entry | None) -> str | None:
        if not entry:
            return None
        match = re.match(r"^([a-z]+)\.", entry.translation.strip())
        if match:
            return match.group(1) + "."
        if entry.pos:
            parts = [p.split(":")[0] for p in entry.pos.split("/") if p.split(":")[0] in {
                "n", "v", "adj", "adv", "prep", "conj", "pron", "num", "art", "int", "vt", "vi", "aux"
            }]
            if parts:
                return parts[0] + "."
        return None

    @staticmethod
    def exam_tags(entry: Entry | None) -> list[str]:
        """Exactly one (the lowest) exam level tag for a word — levels are mutually exclusive."""
        if not entry:
            return []
        low = lowest_exam_tag(t for t in entry.tags if t in EXAM_LABEL_KEYS)
        return [low] if low else []

    @staticmethod
    def level_of(entry: Entry | None) -> str:
        if not entry:
            return "extended"
        low = lowest_exam_tag(t for t in entry.tags if t in EXAM_LABEL_KEYS)
        if low in {"zk", "gk", "cet4", "cet6", "tem4", "tem8"}:
            return low
        if low in {"ky", "toefl", "ielts", "gre"}:
            return "advanced"
        return "extended"


EXAM_LABEL_KEYS = {"zk", "gk", "cet4", "cet6", "tem4", "tem8", "ky", "toefl", "ielts", "gre"}

LEXICON_INSTANCE: Lexicon | None = None
LEXICON_PATH: Path | None = None


def get_lexicon(settings: Settings | None = None) -> Lexicon:
    global LEXICON_INSTANCE, LEXICON_PATH
    settings = settings or get_settings()
    path = settings.dict_sqlite_path
    if LEXICON_INSTANCE is None or LEXICON_PATH != path:
        fallback = settings.data_path / "dict" / "fallback_lexicon.json"
        LEXICON_INSTANCE = Lexicon(path, fallback)
        LEXICON_PATH = path
    return LEXICON_INSTANCE


def reset_lexicon() -> None:
    global LEXICON_INSTANCE, LEXICON_PATH
    if LEXICON_INSTANCE is not None:
        try:
            LEXICON_INSTANCE.lookup.cache_clear()
        except Exception:
            pass
    LEXICON_INSTANCE = None
    LEXICON_PATH = None
