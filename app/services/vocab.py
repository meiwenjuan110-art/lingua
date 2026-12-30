"""Key word / phrase extraction and exam-level (CET-4 / CET-6) tagging."""
from __future__ import annotations

import math
import re
from collections import defaultdict

from app.services.lexicon import EXAM_LABELS, Lexicon
from app.services.phrases import extract_phrases
from app.services.textutil import IRREGULAR_LEMMAS, STOPWORDS, tokenize_words

# Exam levels are mutually exclusive (差集): every word keeps only its lowest level tag
# (zk < gk < cet4 < cet6 < tem4 < tem8 < ky < toefl < ielts < gre), so a word belongs to exactly one
# of the 7 UI categories: 初中(zk) / 高中(gk) / 四级(cet4) / 六级(cet6) / 专四(tem4) / 专八(tem8) / 进阶(advanced).
ADVANCED_TAGS = {"ky", "toefl", "ielts", "gre", "tem4", "tem8"}  # scoring weight / legacy helpers
ADVANCED_EXAM_TAGS = {"ky", "toefl", "ielts", "gre"}  # the "进阶" card: 考研 / 雅思 / 托福 / GRE
LEVEL_TAGS = {"zk", "gk", "cet4", "cet6", "tem4", "tem8"}
EXAM_CORE_TAGS = {"zk", "gk", "cet4", "cet6"} | ADVANCED_TAGS
# Words that belong to TEM-4 / TEM-8 / TOEFL / GRE but to none of 初中 / 高中 / CET-4 / CET-6 / 考研
# are extracted without any quota: every such word in a video is kept, regardless of max_words.
UNLIMITED_ADVANCED_TAGS = {"tem4", "tem8", "toefl", "gre"}
LIMITED_CORE_TAGS = {"zk", "gk", "cet4", "cet6", "ky"}


def is_unlimited_advanced(tags: list[str] | tuple[str, ...] | None) -> bool:
    """True for 专四 / 专八 / 托福 / GRE words that are not also 初中 / 高中 / 四级 / 六级 / 考研 words."""
    tag_set = set(tags or [])
    return bool(tag_set & UNLIMITED_ADVANCED_TAGS) and not bool(tag_set & LIMITED_CORE_TAGS)


_LEVEL_BASE_WEIGHT = {"zk": 1.0, "gk": 2.0, "cet4": 5.0, "cet6": 8.0, "advanced": 9.0, "basic": 2.0, "extended": 1.0}


def matches_level(tags: list[str] | tuple[str, ...] | None, level: str) -> bool:
    """Exclusive category matching: each word belongs to exactly one of the 7 levels."""
    tag_set = set(tags or [])
    if not tag_set:
        return False
    if level in LEVEL_TAGS:
        return level in tag_set
    if level == "advanced":
        return bool(tag_set & ADVANCED_EXAM_TAGS)
    return False


def tag_labels(tags: list[str] | tuple[str, ...] | None) -> list[str]:
    return [EXAM_LABELS.get(t, t) for t in (tags or []) if t in EXAM_LABELS]


def _reason_for(tags: list[str], freq: int, level: str) -> str:
    labels = [EXAM_LABELS.get(t, t) for t in tags if t in EXAM_CORE_TAGS]
    if labels:
        head = "·".join(labels[:2])
        return f"{head}词汇 · 出现 {freq} 次"
    if level == "basic":
        return f"基础高频词 · 出现 {freq} 次"
    return f"重点词汇 · 出现 {freq} 次"


_ECHO_RE = re.compile(r"\b([A-Za-z]+)\s*[-–—]\s*\1\b", re.IGNORECASE)
_ASCII_WORD_RE = re.compile(r"[A-Za-z]+")


def echo_only_tokens(text: str) -> set[str]:
    """Tokens that only appear inside hyphenated repetitions such as "doom-doom".

    Those are normally onomatopoeia / sound imitation (e.g. drum beats in a poem), not the
    dictionary word they look like, so they must not become vocabulary targets.
    """
    if not text:
        return set()
    echo: dict[str, int] = {}
    for m in _ECHO_RE.finditer(text):
        key = m.group(1).lower()
        echo[key] = echo.get(key, 0) + 2
    if not echo:
        return set()
    total: dict[str, int] = {}
    for m in _ASCII_WORD_RE.finditer(text):
        key = m.group(0).lower()
        total[key] = total.get(key, 0) + 1
    return {key for key, n in echo.items() if total.get(key, 0) <= n}


def extract_key_words(
    sentences: list[dict], lexicon: Lexicon, max_words: int = 36, allow_online: bool | None = None
) -> list[dict]:
    from app.services.textutil import BASIC_VOCAB_WORDS

    if allow_online is None:
        from app.config import get_settings
        allow_online = get_settings().youdao_lookup_fallback
    if allow_online and lexicon.has_db:
        # Collect unknown content tokens and look up the most promising base forms online once.
        unknown_tokens: dict[str, int] = defaultdict(int)
        for sent in sentences:
            echo_skip = echo_only_tokens(sent["text_en"])
            for token in tokenize_words(sent["text_en"]):
                if token in echo_skip:
                    continue
                if len(token) < 4 or token in STOPWORDS or token in BASIC_VOCAB_WORDS or not token.isalpha():
                    continue
                if lexicon.lookup(token) is None:
                    unknown_tokens[token] += 1
        fetch_plan: list[str] = []
        for token, _freq in sorted(unknown_tokens.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0])):
            bases = lexicon.morph_base_candidates(token) or [token]
            for cand in bases[:3]:
                if cand not in fetch_plan and lexicon.lookup(cand) is None:
                    fetch_plan.append(cand)
            if token not in fetch_plan and lexicon.lookup(token) is None:
                fetch_plan.append(token)
        if fetch_plan:
            try:
                lexicon.enrich_online(fetch_plan[:44], max_fetch=44, timeout=4.5)
            except Exception:
                pass

    stats: dict[str, dict] = {}
    for sent in sentences:
        tokens = tokenize_words(sent["text_en"])
        echo_skip = echo_only_tokens(sent["text_en"])
        for token in tokens:
            if token in echo_skip:
                continue
            if len(token) < 3 or token in STOPWORDS or token in BASIC_VOCAB_WORDS or token.isdigit():
                continue
            if re.fullmatch(r"[a-z]+", token) is None:
                continue
            lemma = lexicon.lemmatize(token)
            entry = lexicon.lookup(lemma) or lexicon.lookup(token)
            if entry is None or not entry.translation:
                continue
            lemma_word = (lemma if lexicon.lookup(lemma) else token).lower()
            if len(lemma_word) < 3 or lemma_word in STOPWORDS or lemma_word in BASIC_VOCAB_WORDS:
                continue
            if token in STOPWORDS or token in BASIC_VOCAB_WORDS:
                continue
            item = stats.setdefault(
                lemma_word,
                {"entry": entry, "lemma": lemma_word, "frequency": 0, "contexts": [], "surfaces": set()},
            )
            item["frequency"] += 1
            item["surfaces"].add(token)
            if len(item["contexts"]) < 4 and all(
                c["sentence_idx"] != sent["idx"] for c in item["contexts"]
            ):
                item["contexts"].append(
                    {
                        "sentence_idx": sent["idx"],
                        "start_ms": sent["start_ms"],
                        "end_ms": sent["end_ms"],
                        "text_en": sent["text_en"],
                    }
                )

    candidates: list[dict] = []
    for lemma_word, item in stats.items():
        entry = item["entry"]
        tags = lexicon.exam_tags(entry)
        exam_core_tags = [t for t in tags if t in EXAM_CORE_TAGS]
        level = lexicon.level_of(entry)
        freq = item["frequency"]

        exam_weight = 0.0
        if "cet4" in tags:
            exam_weight += 5.0
        if "cet6" in tags:
            exam_weight += 5.0
        if any(adv in tags for adv in ADVANCED_TAGS):
            exam_weight += 3.0
        if "gk" in tags:
            exam_weight += 1.0
        if "zk" in tags:
            exam_weight += 0.3

        rank = lexicon.freq_rank(lemma_word)
        if rank == 0:
            # Not in the top-10k frequency list: likely a valuable advanced / topic word.
            familiarity = 2.0
        elif rank <= 800:
            familiarity = -17.0
        elif rank <= 1500:
            familiarity = -11.0
        elif rank <= 2500:
            familiarity = -6.0
        elif rank <= 4000:
            familiarity = -3.0
        elif rank <= 6000:
            familiarity = -1.0
        else:
            familiarity = 0.0

        rarity = min(entry.collins, 5) * 0.7 + min(entry.oxford, 1) * 1.2
        length_bonus = min(len(lemma_word), 13) * 0.42
        suffix_bonus = 1.6 if re.search(r"(tion|sion|ment|ity|ive|ous|ical|ally|ism|ist|ance|ence|ify|ize)$", lemma_word) else 0.0
        score = freq * 6.0 + exam_weight + familiarity + rarity + length_bonus + suffix_bonus
        if not exam_core_tags and not tags:
            score -= 4.0

        candidates.append(
            {
                "term": lemma_word,
                "term_key": lemma_word,
                "item_type": "word",
                "ipa": lexicon.display_ipa(entry),
                "meaning_zh": lexicon.concise_meaning(entry.translation),
                "pos": lexicon.pos_of(entry),
                "level": level,
                "cet_tags": exam_core_tags,
                "frequency": freq,
                "score": round(score, 2),
                "reason": _reason_for(tags, freq, level),
                "contexts": item["contexts"][:3],
            }
        )

    exam_candidates = [c for c in candidates if c["cet_tags"]]
    if len(exam_candidates) >= 8:
        candidates = exam_candidates
    ranked = sorted(candidates, key=lambda c: (-c["score"], -c["frequency"], c["term_key"]))
    # TEM-4 / TEM-8 / TOEFL / GRE only words are never capped and do not consume max_words quota.
    unlimited = [c for c in ranked if is_unlimited_advanced(c["cet_tags"])]
    unlimited_keys = {c["term_key"] for c in unlimited}
    others: dict[str, dict] = {}
    # Guarantee a balanced minimum per exam level among the remaining words, then fill by score.
    for level in ("advanced", "cet6", "cet4"):
        bucket = [
            c for c in ranked
            if c["term_key"] not in unlimited_keys and matches_level(c["cet_tags"], level)
        ]
        for c in bucket[:8]:
            others.setdefault(c["term_key"], c)
    for c in ranked:
        if len(others) >= max_words:
            break
        if c["term_key"] in unlimited_keys:
            continue
        others.setdefault(c["term_key"], c)
    retained = sorted(others.values(), key=lambda c: (-c["score"], -c["frequency"], c["term_key"]))[:max_words]
    combined = unlimited + retained
    words = sorted(combined, key=lambda c: (-c["score"], -c["frequency"], c["term_key"]))
    return words


def extract_vocabulary(
    sentences: list[dict], lexicon: Lexicon, max_words: int = 36, max_phrases: int = 12, allow_online: bool | None = None
) -> dict:
    words = extract_key_words(sentences, lexicon, max_words=max_words, allow_online=allow_online)
    phrases = extract_phrases(sentences, lexicon, limit=max_phrases)
    return {"words": words, "phrases": phrases}


def _priority_for_level(word, level: str) -> tuple[int, float, str]:
    tags = set(word.cet_tags or [])
    score = -(word.score or 0)
    if level == "cet4":
        tier = 0 if ("cet4" in tags and "cet6" not in tags) else (1 if "cet4" in tags else 9)
    elif level == "cet6":
        if "cet6" in tags and not (tags & ADVANCED_TAGS) and "cet4" not in tags:
            tier = 0
        elif "cet6" in tags and not (tags & ADVANCED_TAGS):
            tier = 1
        elif "cet6" in tags:
            tier = 2
        else:
            tier = 9
    elif level in ("zk", "gk"):
        tier = 0 if level in tags else 9
    elif level == "tem4":
        if "tem4" in tags and "tem8" not in tags:
            tier = 0
        elif "tem4" in tags:
            tier = 1
        else:
            tier = 9
    elif level == "tem8":
        if "tem8" in tags and not (tags & {"cet4", "cet6"}):
            tier = 0
        elif "tem8" in tags:
            tier = 1
        else:
            tier = 9
    else:  # advanced: 考研 / 雅思 / 托福 / GRE（互不重叠的「进阶」类别）
        tier = 0 if (tags & ADVANCED_EXAM_TAGS) else 9
    return (tier, score, word.term_key)



def _contextual_phrase_picks(words: list, levels: list[str], limit: int | None = 2) -> list:
    """Contextual phrases mined around key words (e.g. 'computational cognitive scientist') also enter dictation.

    ``limit=None`` means unlimited (used by the "全部单词" round size).
    """
    clean = [lv for lv in levels if lv]
    phrases = [w for w in words if w.item_type == "phrase" and str(getattr(w, "reason", "") or "").startswith("语境词组")]
    if not phrases:
        return []
    matched = [w for w in phrases if any(matches_level(w.cet_tags, lv) for lv in clean)] if clean else []
    pool = matched or phrases
    pool = sorted(pool, key=lambda w: (-(w.score or 0), -(w.frequency or 0), w.term_key))
    if limit is None:
        return pool
    return pool[: max(0, limit)]


def select_words_for_level(words: list, level: str, limit: int | None = 12) -> tuple[list, int]:
    """Pick practice words for a level from VideoWord rows.

    Matched words come first, ordered to surface the most representative vocabulary for that level
    (e.g. CET4-only words before words shared with CET6; advanced-only words first for 进阶).
    Falls back to top-up words only when the video has fewer than 6 matched words.
    ``limit=None`` selects every word of the level in the video (round size "全部单词").
    """
    unlimited = limit is None
    phrase_picks = _contextual_phrase_picks(words, [level], limit=None if unlimited else (2 if limit >= 4 else 0))
    matched = [w for w in words if w.item_type == "word" and matches_level(w.cet_tags, level)]
    matched.sort(key=lambda w: _priority_for_level(w, level))
    if unlimited:
        word_limit = len(words)
        selected = [(w, False) for w in matched]
        if not selected:
            rest = [w for w in words if w.item_type == "word"]
            rest.sort(key=lambda w: (-w.score, -w.frequency, w.term_key))
            selected = [(w, False) for w in rest]
    else:
        word_limit = max(1, limit - len(phrase_picks))
        selected = [(w, False) for w in matched[:word_limit]]
        if len(selected) < min(word_limit, 6):
            chosen_ids = {w.id for w, _ in selected}
            rest = [w for w in words if w.item_type == "word" and w.id not in chosen_ids]
            rest.sort(key=lambda w: (-w.score, -w.frequency, w.term_key))
            for w in rest:
                selected.append((w, True))
                if len(selected) >= min(word_limit, 8):
                    break
    selected.extend((w, False) for w in phrase_picks)
    return (selected if unlimited else selected[:limit]), len(matched)


def select_words_for_levels(words: list, levels: list[str], limit: int | None = 12) -> tuple[list, int]:
    """Pick practice words for one or several selected categories (e.g. ["cet4", "tem4"]).

    A word matching several selected levels uses its best (lowest) tier so the most representative
    words of the chosen categories surface first; ties fall back to score / frequency.
    ``limit=None`` returns all matching words / contextual phrases (round size "全部单词").
    """
    clean = [lv for lv in dict.fromkeys(levels or []) if lv]
    if not clean:
        return [], 0
    if len(clean) == 1:
        return select_words_for_level(words, clean[0], limit)
    unlimited = limit is None
    phrase_picks = _contextual_phrase_picks(words, clean, limit=None if unlimited else (2 if limit >= 4 else 0))
    matched = [
        w
        for w in words
        if w.item_type == "word" and any(matches_level(w.cet_tags, lv) for lv in clean)
    ]

    def _key(w):
        tiers = [_priority_for_level(w, lv)[0] for lv in clean if matches_level(w.cet_tags, lv)]
        return (min(tiers) if tiers else 9, -(w.score or 0), -(w.frequency or 0), w.term_key)

    matched.sort(key=_key)
    if unlimited:
        selected = [(w, False) for w in matched]
        if not selected:
            rest = [w for w in words if w.item_type == "word"]
            rest.sort(key=lambda w: (-(w.score or 0), -(w.frequency or 0), w.term_key))
            selected = [(w, False) for w in rest]
    else:
        word_limit = max(1, limit - len(phrase_picks))
        selected = [(w, False) for w in matched[:word_limit]]
        if len(selected) < min(word_limit, 6):
            chosen_ids = {w.id for w, _ in selected}
            rest = [w for w in words if w.item_type == "word" and w.id not in chosen_ids]
            rest.sort(key=lambda w: (-(w.score or 0), -(w.frequency or 0), w.term_key))
            for w in rest:
                selected.append((w, True))
                if len(selected) >= min(word_limit, 8):
                    break
    selected.extend((w, False) for w in phrase_picks)
    return (selected if unlimited else selected[:limit]), len(matched)
