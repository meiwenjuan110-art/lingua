"""Contextual phrase / collocation mining and sentence annotations.

Two jobs:
  1. During ingestion (and backfill): find noun phrases built around key vocabulary words, e.g.
     "computational cognitive scientist" (target word: computational), give them a Chinese meaning
     aligned with the sentence translation, and return phrase items so they can be stored as
     VideoWord(phrase) and included in the listening / dictation pool.
  2. At display time: annotate each sentence with
       * phrases: {en, zh, char offsets, IPA, meaning} for whole-phrase highlighting and Chinese
         translation highlighting (e.g. computational cognitive scientist ↔ 计算认知科学家);
       * hard_words: vocabulary words with IPA so the sentence / subtitle can mark them inline.

Everything is offline and deterministic (ECDICT POS/translations + CMUdict IPA).
"""
from __future__ import annotations

import copy
import itertools
import re
from collections import defaultdict
from functools import lru_cache

from app.services import confusables
from app.services.lexicon import EXAM_TAG_ORDER, Lexicon
from app.services.textutil import STOPWORDS

_TOKEN_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")
_ADVANCED = {"ky", "toefl", "ielts", "gre", "tem4", "tem8"}
_LEVEL_WEIGHT = {"cet4": 3.0, "cet6": 4.0, "advanced": 5.0, "basic": 1.0, "extended": 2.0}


def _pos_tag(entry) -> str:
    if entry is None:
        return ""
    raw = (entry.pos or "").strip().lower()
    if raw:
        first = re.split(r"[&/,\s]+", raw)[0]
        if first.startswith("adj"):
            return "adj"
        if first.startswith(("n", "noun")):
            return "noun"
        if first.startswith("v"):
            return "verb"
        if first.startswith("adv"):
            return "adv"
        if first.startswith(("prep", "conj", "pron", "art", "aux", "num", "int", "det")):
            return "func"
    text = entry.translation or ""
    m = re.match(r"\s*([a-zA-Z&]{1,10})\.", text)
    if m:
        p = m.group(1).lower()
        if p.startswith("adj"):
            return "adj"
        if p.startswith(("n", "noun")):
            return "noun"
        if p.startswith("v"):
            return "verb"
        if p.startswith("adv"):
            return "adv"
        if p.startswith(("prep", "conj", "pron", "art", "aux", "num", "int", "det")):
            return "func"
    return ""


def _zh_options(entry, pos: str) -> list[str]:
    if entry is None or not entry.translation:
        return []
    text = (entry.translation or "").replace("\\n", "\n")
    line = next((ln.strip() for ln in text.split("\n") if ln.strip()), "")
    line = re.sub(r"^[a-zA-Z&]{1,10}\.\s*", "", line)
    line = re.sub(r"\[[^\]]{1,12}\]", "", line)
    line = re.sub(r"[（(][^）)]{0,16}[）)]", "", line)
    opts: list[str] = []
    for seg in re.split(r"[；;，,、]", line):
        seg = seg.strip(" 。.")
        if not seg:
            continue
        if seg not in opts:
            opts.append(seg)
        if seg.endswith("的") and len(seg) > 1 and seg[:-1] not in opts:
            opts.append(seg[:-1])
        if len(opts) >= 4:
            break
    return opts[:4]


def _token_info(token: str, lexicon: Lexicon) -> dict:
    low = token.lower().replace("’", "'")
    lemma = lexicon.lemmatize(low)
    entry = lexicon.lookup(low)
    if entry is None or not entry.translation:
        entry = lexicon.lookup(lemma) if lemma != low else None
    pos = _pos_tag(entry)
    return {"lower": low, "lemma": lemma or low, "entry": entry, "pos": pos}


def _tokens(text_en: str, lexicon: Lexicon) -> list[dict]:
    out = []
    for m in _TOKEN_RE.finditer(text_en or ""):
        info = _token_info(m.group(0), lexicon)
        info.update({"text": m.group(0), "start": m.start(), "end": m.end()})
        out.append(info)
    return out


def _has_boundary(text: str, prev_end: int, next_start: int) -> bool:
    gap = text[prev_end:next_start]
    return bool(gap.strip())


def _align_zh(window: list[dict], text_zh: str) -> tuple[str, int | None, int | None]:
    """Find the Chinese translation of the English phrase inside the sentence translation."""
    option_lists = []
    for tok in window:
        opts = _zh_options(tok.get("entry"), tok.get("pos") or "")
        if not opts:
            return "", None, None
        option_lists.append(opts)
    fallback = "".join(opts[0] for opts in option_lists)
    if not text_zh:
        return fallback, None, None
    total = 1
    for opts in option_lists:
        total *= len(opts)
    if total <= 320:
        best = ""
        for combo in itertools.product(*option_lists):
            cand = "".join(combo)
            if len(cand) >= 2 and cand in text_zh and len(cand) > len(best):
                best = cand
        if best:
            idx = text_zh.find(best)
            return best, idx, idx + len(best)
    if len(fallback) >= 2 and fallback in text_zh:
        idx = text_zh.find(fallback)
        return fallback, idx, idx + len(fallback)
    return fallback, None, None


def _union_tags(window: list[dict], key_tags: list[str] | None = None) -> list[str]:
    tag_set = set(key_tags or [])
    for tok in window:
        entry = tok.get("entry")
        if entry is not None:
            tag_set.update(entry.tags or [])
    return [t for t in EXAM_TAG_ORDER if t in tag_set]


def _level_for(tags: list[str]) -> str:
    tag_set = set(tags)
    if "cet6" in tag_set:
        return "cet6"
    if "cet4" in tag_set:
        return "cet4"
    if tag_set & _ADVANCED:
        return "advanced"
    if tag_set & {"gk", "zk"}:
        return "basic"
    return "extended"


def _key_phrase_spans(text_en: str, text_zh: str, key_map: dict[str, dict], lexicon: Lexicon) -> list[dict]:
    """Extract adjective/noun phrases around key vocabulary words using POS patterns."""
    tokens = _tokens(text_en, lexicon)
    if not tokens:
        return []
    # Mark tokens that are key words and split into runs of content tokens (adj / noun).
    runs: list[list[dict]] = []
    current: list[dict] = []
    for i, tok in enumerate(tokens):
        key_info = key_map.get(tok["lower"]) or key_map.get(tok["lemma"])
        tok["key"] = key_info
        is_content = tok["lower"] not in STOPWORDS and tok["pos"] in {"adj", "noun"}
        separated = False
        if i > 0:
            prev = tokens[i - 1]
            if _has_boundary(text_en, prev["end"], tok["start"]):
                separated = True
            elif prev["lower"] in STOPWORDS or prev["pos"] not in {"adj", "noun"}:
                separated = True
        if not is_content or separated:
            if current:
                runs.append(current)
                current = []
            if not is_content:
                continue
        current.append(tok)
    if current:
        runs.append(current)

    windows: list[list[dict]] = []
    for run in runs:
        n = len(run)
        for i in range(n):
            for j in range(i + 2, min(n, i + 5) + 1):
                window = run[i:j]
                if window[-1]["pos"] != "noun":
                    continue
                if window[0]["pos"] not in {"adj", "noun"}:
                    continue
                if not any(tok.get("key") for tok in window):
                    continue
                # Avoid swallowing two unrelated noun phrases; require the first token to be adj
                # or the whole window to be a tight noun compound (<=3 tokens, all nouns).
                if len(window) > 2 and window[0]["pos"] == "noun" and any(t["pos"] == "adj" for t in window[1:]):
                    continue
                windows.append(window)
    # Prefer the longest non-overlapping spans.
    windows.sort(key=lambda w: (-len(w), w[0]["start"]))
    chosen: list[list[dict]] = []
    for window in windows:
        s, e = window[0]["start"], window[-1]["end"]
        if any(not (e <= c[0]["start"] or s >= c[-1]["end"]) for c in chosen):
            continue
        chosen.append(window)
    spans: list[dict] = []
    for window in sorted(chosen, key=lambda w: w[0]["start"]):
        surface = text_en[window[0]["start"] : window[-1]["end"]]
        term = " ".join(t["lower"] for t in window)
        key_tags: list[str] = []
        for tok in window:
            ki = tok.get("key")
            if ki:
                key_tags.extend(ki.get("cet_tags") or [])
        tags = _union_tags(window, key_tags)
        key_word = next((tok["key"]["term"] for tok in window if tok.get("key")), "")
        zh_text, zh_start, zh_end = _align_zh(window, text_zh)
        spans.append(
            {
                "term": term,
                "term_key": term,
                "en": surface,
                "start": window[0]["start"],
                "end": window[-1]["end"],
                "zh": zh_text if zh_start is not None else "",
                "meaning_zh": zh_text,
                "zh_start": zh_start,
                "zh_end": zh_end,
                "ipa": confusables.ipa_for_text(term) or "",
                "level": _level_for(tags),
                "cet_tags": tags,
                "key_word": key_word,
                "token_count": len(window),
            }
        )
    return spans


def _find_phrase_occurrences(text_en: str, phrase: str, lexicon: Lexicon) -> list[tuple[int, int]]:
    """Character spans of `phrase` in `text_en` using token-level comparison."""
    phrase_tokens = [t["lower"] for t in _tokens(phrase, lexicon)]
    if len(phrase_tokens) < 2:
        return []
    tokens = _tokens(text_en, lexicon)
    out: list[tuple[int, int]] = []
    n = len(phrase_tokens)
    for i in range(0, len(tokens) - n + 1):
        window = tokens[i : i + n]
        if [t["lower"] for t in window] != phrase_tokens:
            continue
        if any(_has_boundary(text_en, window[k]["end"], window[k + 1]["start"]) for k in range(n - 1)):
            continue
        out.append((window[0]["start"], window[-1]["end"]))
    return out


def _sentence_annotations_uncached(
    text_en: str,
    text_zh: str,
    vocab_words: list[dict],
    stored_phrases: list[dict],
    lexicon: Lexicon,
) -> dict:
    """Annotate a sentence with contextual phrases (EN + ZH highlight) and hard words (with IPA)."""
    key_map: dict[str, dict] = {}
    for item in vocab_words or []:
        term = str(item.get("term") or "").strip().lower()
        if not term:
            continue
        key_map[term] = item
        lemma = lexicon.lemmatize(term)
        if lemma and lemma != term:
            key_map.setdefault(lemma, item)

    spans_by_key: dict[str, dict] = {}
    for span in _key_phrase_spans(text_en, text_zh, key_map, lexicon):
        spans_by_key[span["term_key"]] = span

    for item in stored_phrases or []:
        term = str(item.get("term") or "").strip()
        term_key = term.lower()
        if not term or " " not in term_key:
            continue
        if term_key in spans_by_key:
            spans_by_key[term_key].update(
                {
                    "in_wordbook": bool(item.get("in_wordbook")),
                    "phrase_id": item.get("id"),
                    "meaning_zh": spans_by_key[term_key].get("meaning_zh") or item.get("meaning_zh") or "",
                }
            )
            continue
        occurrences = _find_phrase_occurrences(text_en, term, lexicon)
        if not occurrences:
            continue
        start, end = occurrences[0]
        surface = text_en[start:end]
        window = _tokens(surface, lexicon)
        zh_text, zh_start, zh_end = "", None, None
        dictionary_meaning = str(item.get("meaning_zh") or "").strip()
        if dictionary_meaning:
            core = re.split(r"[；;，,]", dictionary_meaning)[0].strip()
            if core and core in (text_zh or ""):
                idx = text_zh.find(core)
                zh_text, zh_start, zh_end = core, idx, idx + len(core)
        if zh_start is None:
            zh_text, zh_start, zh_end = _align_zh(window, text_zh or "")
        spans_by_key[term_key] = {
            "term": term_key,
            "term_key": term_key,
            "en": surface,
            "start": start,
            "end": end,
            "zh": zh_text if zh_start is not None else "",
            "meaning_zh": zh_text or (re.split(r"[；;，,]", dictionary_meaning)[0].strip() if dictionary_meaning else ""),
            "zh_start": zh_start,
            "zh_end": zh_end,
            "ipa": item.get("ipa") or confusables.ipa_for_text(term_key) or "",
            "level": item.get("level") or "extended",
            "cet_tags": item.get("cet_tags") or [],
            "in_wordbook": bool(item.get("in_wordbook")),
            "phrase_id": item.get("id"),
            "token_count": len(term_key.split()),
        }

    # Drop overlapping spans (prefer the longer phrase).
    phrases = sorted(spans_by_key.values(), key=lambda s: (-(s["end"] - s["start"]), s["start"]))
    kept: list[dict] = []
    for span in phrases:
        if any(not (span["end"] <= k["start"] or span["start"] >= k["end"]) for k in kept):
            continue
        kept.append(span)
    kept.sort(key=lambda s: s["start"])

    # Hard words: vocabulary words with IPA that are not already inside a highlighted phrase.
    hard_words: list[dict] = []
    for m in _TOKEN_RE.finditer(text_en or ""):
        s, e = m.start(), m.end()
        if any(not (e <= p["start"] or s >= p["end"]) for p in kept):
            continue
        low = m.group(0).lower().replace("’", "'")
        lemma = lexicon.lemmatize(low)
        info = key_map.get(low) or key_map.get(lemma)
        if not info:
            continue
        ipa = str(info.get("ipa") or "").strip()
        if not ipa:
            entry = lexicon.lookup(low) or lexicon.lookup(lemma)
            ipa = (lexicon.display_ipa(entry) if entry is not None else "") or confusables.ipa_for(low) or ""
        if not ipa:
            continue
        hard_words.append(
            {
                "start": s,
                "end": e,
                "word": m.group(0),
                "term": info.get("term") or lemma or low,
                "ipa": ipa,
                "level": info.get("level") or "extended",
            }
        )
    return {"phrases": kept, "hard_words": hard_words}


# ------------------------------------------------------------------ annotation cache (QW-3)
# sentence_annotations is deterministic and pure Python (tokenising every stored phrase against
# every sentence), and each course/journey request recomputes it for 100-350 sentences. Cache the
# result by (text_en, text_zh, word signature, phrase signature, lexicon version): editing a
# subtitle changes the text, re-mining vocabulary changes the signatures, a new dictionary
# changes the version — so stale entries are never read, they just age out of the LRU.
_ANNOTATION_CACHE_MAX = 1024
_WORD_SIG_KEYS = ("term", "ipa", "level", "cet_tags")
_PHRASE_SIG_KEYS = ("id", "term", "ipa", "meaning_zh", "level", "cet_tags", "in_wordbook")


def _hashable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return tuple(_hashable(v) for v in value)
    try:
        hash(value)
        return value
    except TypeError:
        return repr(value)


def _annotation_signature(items, keys: tuple[str, ...]) -> tuple:
    signature: list[tuple] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        signature.append(tuple(_hashable(item.get(k)) for k in keys))
    return tuple(signature)


def _lexicon_version(lexicon: Lexicon) -> str:
    """Stable token for the dictionary file currently loaded (mtime + size, cached on the object)."""
    version = getattr(lexicon, "_annotation_version", None)
    if version is None:
        path = getattr(lexicon, "path", None)
        try:
            st = path.stat()
            version = f"{path}|{st.st_mtime_ns}|{st.st_size}"
        except (AttributeError, OSError, TypeError):
            version = str(path)
        try:
            lexicon._annotation_version = version
        except Exception:
            pass
    return version


@lru_cache(maxsize=_ANNOTATION_CACHE_MAX)
def _sentence_annotations_cached(
    text_en: str,
    text_zh: str,
    words_sig: tuple,
    phrases_sig: tuple,
    lexicon: Lexicon,
    lexicon_version: str,
) -> dict:
    vocab_words = [
        {"term": term, "ipa": ipa, "level": level, "cet_tags": list(tags or ())}
        for term, ipa, level, tags in words_sig
    ]
    stored_phrases = [
        {
            "id": phrase_id,
            "term": term,
            "ipa": ipa,
            "meaning_zh": meaning_zh or "",
            "level": level,
            "cet_tags": list(tags or ()),
            "in_wordbook": bool(in_wordbook),
        }
        for phrase_id, term, ipa, meaning_zh, level, tags, in_wordbook in phrases_sig
    ]
    return _sentence_annotations_uncached(text_en, text_zh, vocab_words, stored_phrases, lexicon)


def annotation_inputs_signature(vocab_words: list[dict], stored_phrases: list[dict]) -> tuple[tuple, tuple]:
    """Hashable signatures of a video's word / phrase lists, shared by all of its sentences."""
    return (
        _annotation_signature(vocab_words, _WORD_SIG_KEYS),
        _annotation_signature(stored_phrases, _PHRASE_SIG_KEYS),
    )


def sentence_annotations_from_signature(
    text_en: str,
    text_zh: str,
    words_sig: tuple,
    phrases_sig: tuple,
    lexicon: Lexicon,
) -> dict:
    """Cached annotation lookup with pre-computed word / phrase signatures (see
    :func:`annotation_inputs_signature`). Returns a private deep copy for the caller."""
    cached = _sentence_annotations_cached(
        text_en or "",
        text_zh or "",
        words_sig,
        phrases_sig,
        lexicon,
        _lexicon_version(lexicon),
    )
    return copy.deepcopy(cached)


def sentence_annotations(
    text_en: str,
    text_zh: str,
    vocab_words: list[dict],
    stored_phrases: list[dict],
    lexicon: Lexicon,
) -> dict:
    """Annotate a sentence with contextual phrases (EN + ZH highlight) and hard words (with IPA).

    Results are memoised in-process by :func:`_sentence_annotations_cached`; callers receive a
    private deep copy because ``sentence_view`` merges phrase audio fields into the annotations.
    """
    words_sig, phrases_sig = annotation_inputs_signature(vocab_words, stored_phrases)
    return sentence_annotations_from_signature(text_en, text_zh, words_sig, phrases_sig, lexicon)


sentence_annotations.cache_info = _sentence_annotations_cached.cache_info  # type: ignore[attr-defined]
sentence_annotations.cache_clear = _sentence_annotations_cached.cache_clear  # type: ignore[attr-defined]


def extract_contextual_phrases(
    sentences: list[dict],
    vocab_items: list[dict],
    lexicon: Lexicon,
    *,
    limit: int = 8,
    exclude_keys: set[str] | None = None,
) -> list[dict]:
    """Mine contextual phrases around key vocabulary words across sentences (for ingestion/backfill)."""
    exclude = {k.lower() for k in (exclude_keys or set())}
    key_map: dict[str, dict] = {}
    for item in vocab_items or []:
        if item.get("item_type", "word") != "word":
            continue
        term = str(item.get("term") or "").strip().lower()
        if not term:
            continue
        key_map[term] = item
        lemma = lexicon.lemmatize(term)
        if lemma and lemma != term:
            key_map.setdefault(lemma, item)
    if not key_map:
        return []

    agg: dict[str, dict] = {}
    for sent in sentences or []:
        text_en = sent.get("text_en") or ""
        text_zh = sent.get("text_zh") or ""
        for span in _key_phrase_spans(text_en, text_zh, key_map, lexicon):
            key = span["term_key"]
            if not key or " " not in key or key in exclude or key in key_map:
                continue
            # Keep only phrases whose Chinese equivalent is actually aligned in the sentence translation;
            # this avoids storing misleading literal glosses like "bad actors -> 坏的男演员".
            if span.get("zh_start") is None or not span.get("zh"):
                continue
            entry = agg.get(key)
            if entry is None:
                entry = {
                    "term": key,
                    "term_key": key,
                    "item_type": "phrase",
                    "ipa": span.get("ipa") or None,
                    "meaning_zh": span.get("meaning_zh") or "",
                    "pos": "phrase",
                    "level": span.get("level") or "cet6",
                    "cet_tags": span.get("cet_tags") or [],
                    "frequency": 0,
                    "score": 0.0,
                    "reason": "语境词组 · 围绕重点词的搭配",
                    "contexts": [],
                    "_words": int(span.get("token_count") or len(key.split())),
                    "_level": span.get("level") or "cet6",
                    "_key_word": span.get("key_word") or "",
                }
                agg[key] = entry
            entry["frequency"] += 1
            if not entry.get("meaning_zh") and span.get("meaning_zh"):
                entry["meaning_zh"] = span["meaning_zh"]
            if not entry.get("ipa") and span.get("ipa"):
                entry["ipa"] = span["ipa"]
            if len(entry["contexts"]) < 3:
                ctx = {
                    "sentence_idx": sent.get("idx"),
                    "start_ms": sent.get("start_ms"),
                    "end_ms": sent.get("end_ms"),
                    "text_en": text_en,
                    "text_zh": text_zh,
                    "phrase_zh": span.get("zh") or "",
                    "start": span.get("start"),
                    "end": span.get("end"),
                    "zh_start": span.get("zh_start"),
                    "zh_end": span.get("zh_end"),
                }
                entry["contexts"].append(ctx)

    results = []
    for entry in agg.values():
        words = entry.pop("_words")
        level = entry.pop("_level", entry.get("level") or "cet6")
        entry.pop("_key_word", None)
        entry["score"] = round(entry["frequency"] * 10.0 + words * 3.0 + _LEVEL_WEIGHT.get(level, 4.0), 2)
        results.append(entry)
    results.sort(key=lambda x: (-x["score"], -x["frequency"], x["term_key"]))
    return results[:limit]
