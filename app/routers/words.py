from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import Sentence, User, Video, VideoWord, WordbookEntry
from app.services import audio as audio_service, confusables, rich_word, serializers, usage as usage_service
from app.services.lexicon import get_lexicon

router = APIRouter(tags=["words"])

# Short glosses for contractions and common function words so every clickable subtitle word works.
_CONTRACTIONS = {
    "don't": "do not 的缩写：不；不要",
    "doesn't": "does not 的缩写：不",
    "didn't": "did not 的缩写：没有",
    "can't": "cannot 的缩写：不能",
    "won't": "will not 的缩写：不会；不愿意",
    "wouldn't": "would not 的缩写：不会",
    "shouldn't": "should not 的缩写：不应该",
    "couldn't": "could not 的缩写：不能",
    "isn't": "is not 的缩写：不是",
    "aren't": "are not 的缩写：不是",
    "wasn't": "was not 的缩写：不是",
    "weren't": "were not 的缩写：不是",
    "haven't": "have not 的缩写：还没有",
    "hasn't": "has not 的缩写：还没有",
    "hadn't": "had not 的缩写：还没有",
    "it's": "it is / it has 的缩写：它是；它已经",
    "that's": "that is 的缩写：那是",
    "there's": "there is 的缩写：有",
    "what's": "what is / what has 的缩写：是什么",
    "who's": "who is / who has 的缩写：是谁",
    "where's": "where is 的缩写：在哪里",
    "here's": "here is 的缩写：这里是",
    "let's": "let us 的缩写：让我们",
    "i'm": "I am 的缩写：我是",
    "you're": "you are 的缩写：你是",
    "we're": "we are 的缩写：我们是",
    "they're": "they are 的缩写：他们是",
    "i've": "I have 的缩写：我已经",
    "you've": "you have 的缩写",
    "we've": "we have 的缩写",
    "they've": "they have 的缩写",
    "i'll": "I will 的缩写：我将",
    "you'll": "you will 的缩写",
    "we'll": "we will 的缩写",
    "they'll": "they will 的缩写",
    "he'll": "he will 的缩写",
    "she'll": "she will 的缩写",
    "it'll": "it will 的缩写",
    "i'd": "I would / I had 的缩写",
    "you'd": "you would / you had 的缩写",
    "he'd": "he would / he had 的缩写",
    "she'd": "she would / she had 的缩写",
    "we'd": "we would / we had 的缩写",
    "they'd": "they would / they had 的缩写",
}


def _audio_urls(term: str, audio_us: str | None, audio_uk: str | None) -> tuple[str, str]:
    q = quote(term, safe="")
    us = audio_service.audio_media_url(audio_us) or f"/api/v1/audio/word?text={q}&accent=us"
    uk = audio_service.audio_media_url(audio_uk) or f"/api/v1/audio/word?text={q}&accent=uk"
    return us, uk


def _fill_missing_example_zh(db: Session, examples: list[dict]) -> None:
    """Fill missing Chinese translations of example sentences from the aligned course subtitles."""
    if not examples:
        return
    for ex in examples:
        if not isinstance(ex, dict):
            continue
        zh = str(ex.get("zh") or "").strip()
        if zh:
            ex["zh"] = zh
            continue
        en = " ".join(str(ex.get("en") or "").split())
        if not en:
            continue
        row = (
            db.query(Sentence.text_zh)
            .filter(func.lower(Sentence.text_en) == en.lower(), Sentence.text_zh.isnot(None), Sentence.text_zh != "")
            .first()
        )
        if row and str(row[0] or "").strip():
            ex["zh"] = str(row[0]).strip()


def _normalize_context(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    en = str(raw.get("text_en") or raw.get("en") or "").strip()
    zh = str(raw.get("text_zh") or raw.get("zh") or "").strip()
    if not en:
        return None
    return {"en": en, "zh": zh}


def _accessible_video_clause(user: User):
    from app.services.access import visible_videos_clause

    return visible_videos_clause(user)


def _db_meta(db: Session, candidates: list[str], kind: str, user: User | None = None) -> tuple[dict, list[str | None, str | None], list[dict]]:
    """Collect snapshot metadata for a term from WordbookEntry (preferred) and VideoWord rows."""
    cands = [c for c in dict.fromkeys(candidates) if c]
    meta: dict = {}
    audio_us = audio_uk = None
    contexts: list[dict] = []
    if not cands:
        return meta, [None, None], contexts
    wb_query = db.query(WordbookEntry)
    if user is not None:
        wb_query = wb_query.filter(WordbookEntry.user_id == user.id)
    entry = (
        wb_query
        .filter(WordbookEntry.item_type == kind, func.lower(WordbookEntry.term).in_(cands))
        .order_by(WordbookEntry.id.desc())
        .first()
    )
    if entry is None and kind == "word":
        entry = (
            wb_query
            .filter(WordbookEntry.item_type == kind, WordbookEntry.lemma_key.in_(cands))
            .order_by(WordbookEntry.id.desc())
            .first()
        )
    if entry is not None:
        meta.update(
            {
                "ipa": entry.ipa or "",
                "meaning_zh": entry.meaning_zh or "",
                "en_def": entry.en_def or "",
                "usage_pattern": entry.usage_pattern or "",
                "level": entry.level or "",
                "cet_tags": list(entry.cet_tags or []),
                "term": entry.term,
                "lemma_key": entry.lemma_key,
            }
        )
        audio_us, audio_uk = entry.audio_us, entry.audio_uk
        for raw in entry.contexts or []:
            ctx = _normalize_context(raw)
            if ctx:
                contexts.append(ctx)
    vw_query = db.query(VideoWord).join(Video, Video.id == VideoWord.video_id)
    if user is not None:
        vw_query = vw_query.filter(_accessible_video_clause(user))
    vw = (
        vw_query
        .filter(VideoWord.item_type == kind, func.lower(VideoWord.term).in_(cands))
        .order_by(VideoWord.id.desc())
        .first()
    )
    if vw is None and kind == "word":
        vw = vw_query.filter(VideoWord.item_type == kind, VideoWord.term_key.in_(cands)).order_by(VideoWord.id.desc()).first()
    if vw is not None:
        for field, value in (
            ("ipa", vw.ipa),
            ("meaning_zh", vw.meaning_zh),
            ("en_def", vw.en_def),
            ("usage_pattern", vw.usage_pattern),
            ("level", vw.level),
        ):
            if not meta.get(field) and value:
                meta[field] = value
        if not meta.get("cet_tags") and vw.cet_tags:
            meta["cet_tags"] = list(vw.cet_tags or [])
        audio_us = audio_us or vw.audio_us
        audio_uk = audio_uk or vw.audio_uk
        for raw in vw.contexts or []:
            ctx = _normalize_context(raw)
            if ctx:
                contexts.append(ctx)
    return meta, [audio_us, audio_uk], contexts


def _word_lemma_candidates(db: Session, term: str) -> tuple[list[str], str, str]:
    """Return (wordbook candidate keys, lemma, lookup_key) for a clicked word/phrase."""
    lexicon = get_lexicon()
    clean = " ".join((term or "").strip().split()).strip(".,!?;:\"“”‘’()[]{}")
    low = clean.lower().replace("’", "'")
    search = low[:-2] if (low.endswith("'s") and len(low) > 3 and low not in _CONTRACTIONS) else low
    candidates = {low, search}
    lemma = ""
    lookup_key = search
    if " " not in clean and low not in _CONTRACTIONS:
        entry = lexicon.lookup(search)
        has_entry = bool(entry is not None and entry.translation)
        if has_entry:
            lookup_key = search
        found_lemma = lexicon.lemmatize(search)
        if found_lemma and found_lemma != search:
            base_entry = lexicon.lookup(found_lemma)
            if base_entry is not None and base_entry.translation:
                # Report the base form as lemma even when the inflected surface form is also a
                # dictionary entry (the dictionary lists "architects" with a plural gloss).
                lemma = found_lemma
                candidates.add(found_lemma)
                if not has_entry:
                    lookup_key = found_lemma
    return sorted(candidates), lemma, lookup_key


def _in_wordbook(db: Session, candidates: list[str], kind: str, user: User | None = None) -> bool:
    cands = [c for c in dict.fromkeys(candidates) if c]
    if not cands:
        return False
    wb_query = db.query(WordbookEntry.id)
    if user is not None:
        wb_query = wb_query.filter(WordbookEntry.user_id == user.id)
    row = (
        wb_query
        .filter(WordbookEntry.item_type == kind, WordbookEntry.lemma_key.in_(cands))
        .first()
    )
    if row is not None:
        return True
    row = (
        db.query(WordbookEntry.id)
        .filter(WordbookEntry.item_type == kind, func.lower(WordbookEntry.term).in_(cands))
        .first()
    )
    return row is not None


@router.get("/words/detail")
def word_detail(
    term: str = Query(..., min_length=1, max_length=120),
    item_type: str = Query(default="word", alias="type"),
    video_id: str = Query(default=""),
    refresh: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Rich word / phrase detail card (Shanbay-style): senses, style/tone, usage, patterns, examples..."""
    settings = get_settings()
    term = " ".join(term.strip().split())
    clean = term.strip(".,!?;:\"“”‘’()[]{}")
    kind = "phrase" if item_type == "phrase" else "word"
    low = clean.lower().replace("’", "'")
    cands, lemma, lookup_key = _word_lemma_candidates(db, clean)

    meta, audio, contexts = _db_meta(db, cands, kind, user)
    base: dict = {k: meta.get(k) for k in ("ipa", "meaning_zh", "en_def", "usage_pattern", "level") if meta.get(k)}
    if meta.get("cet_tags"):
        base["cet_tags"] = meta["cet_tags"]
    audio_us, audio_uk = audio

    # Real video sentences containing the term make the examples section concrete.
    search_keys = [k for k in dict.fromkeys([clean, low, lookup_key, lemma]) if len(k) >= 3][:2]
    for key in search_keys:
        if len(contexts) >= 5:
            break
        esc = key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = (
            db.query(Sentence)
            .join(Video, Video.id == Sentence.video_id)
            .filter(Sentence.text_en.ilike(f"%{esc}%", escape="\\"), _accessible_video_clause(user))
        )
        if video_id:
            scoped = query.filter(Sentence.video_id == video_id).order_by(Sentence.idx).limit(3).all()
            rows = scoped or query.order_by(Sentence.id.desc()).limit(2).all()
        else:
            rows = query.order_by(Sentence.id.desc()).limit(2).all()
        for s in rows:
            contexts.append({"en": s.text_en, "zh": s.text_zh or ""})

    detail = rich_word.get_detail(
        clean,
        kind,
        settings=settings,
        base=base,
        contexts=contexts,
        force=refresh,
        db=db,
    )
    if kind == "phrase" and not detail.get("ipa"):
        phrase_ipa = confusables.ipa_for_text(clean)
        if phrase_ipa:
            detail["ipa"] = phrase_ipa
    af = audio_service.serialize_audio(clean, audio_us, audio_uk, settings, ensure=True)
    detail["audio_us_url"] = af["audio_us_url"]
    detail["audio_uk_url"] = af["audio_uk_url"]
    detail["audio_us_avail"] = af["audio_us_avail"]
    detail["audio_uk_avail"] = af["audio_uk_avail"]
    detail["en_def"] = base.get("en_def") or detail.get("en_def") or ""
    detail["in_wordbook"] = _in_wordbook(db, cands + ([lemma] if lemma else []), kind, user)
    _fill_missing_example_zh(db, detail.get("examples") or [])
    return detail


@router.get("/words/quick")
def word_quick(
    term: str = Query(..., min_length=1, max_length=120),
    item_type: str = Query(default="word", alias="type"),
    video_id: str = Query(default=""),
    context_en: str = Query(default="", max_length=400),
    context_zh: str = Query(default="", max_length=400),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Instant click-a-word card: IPA, audio, meaning, examples and wordbook status (no AI call)."""
    settings = get_settings()
    lexicon = get_lexicon()
    raw = " ".join(term.strip().split())
    clean = raw.strip(".,!?;:\"“”‘’()[]{}")
    if not clean:
        clean = raw
    kind = "phrase" if item_type == "phrase" else "word"
    low = clean.lower().replace("’", "'")
    cands, lemma, lookup_key = _word_lemma_candidates(db, clean)

    cached = rich_word.peek_cached(clean, kind, settings, db=db)
    if cached is None and lemma:
        cached = rich_word.peek_cached(lemma, kind, settings, db=db)

    ipa = ""
    senses: list[dict] = []
    meaning_zh = ""
    en_def = ""
    usage_pattern = ""
    level = ""
    tags: list[str] = []
    style: dict | None = None
    found = False

    if kind == "word":
        if low in _CONTRACTIONS:
            found = True
            meaning_zh = _CONTRACTIONS[low]
            senses = [{"pos": "缩写", "meaning_zh": meaning_zh}]
            ipa = confusables.ipa_for(low) or ""
        else:
            search = low[:-2] if (low.endswith("'s") and len(low) > 3) else low
            entry = lexicon.lookup(search)
            if entry is None or not entry.translation:
                if lookup_key and lookup_key != search:
                    entry = lexicon.lookup(lookup_key)
                if entry is None or not entry.translation:
                    # try lemma from lexicon again (covers went -> go, has -> have etc.)
                    base_lemma = lexicon.lemmatize(search)
                    if base_lemma and base_lemma != search:
                        base_entry = lexicon.lookup(base_lemma)
                        if base_entry is not None and base_entry.translation:
                            entry = base_entry
                            lemma = lemma or base_lemma
                            lookup_key = base_lemma
            if entry is not None and entry.translation:
                found = True
                ipa = lexicon.display_ipa(entry) or ""
                if lemma or search != low:
                    ipa = confusables.ipa_for(low) or ipa
                senses = rich_word._parse_senses_from_translation(entry.translation, limit=4)
                meaning_zh = lexicon.concise_meaning(entry.translation, max_len=82)
                level = lexicon.level_of(entry)
                tags = list(entry.tags or [])
            if not ipa:
                ipa = confusables.ipa_for(low) or ""
    else:
        phrase_meaning = lexicon.lookup_phrase(low) or lexicon.lookup_phrase(clean)
        if phrase_meaning:
            found = True
            meaning_zh = phrase_meaning[:120]
            senses = [{"pos": "短语", "meaning_zh": phrase_meaning.split("；")[0][:90]}]
        if not ipa:
            ipa = confusables.ipa_for(low) or ""

    # Snapshot metadata from wordbook / video words (ipa, en_def, real contexts...).
    meta, audio, db_contexts = _db_meta(db, cands, kind, user)
    if meta:
        if not ipa and meta.get("ipa"):
            ipa = meta["ipa"]
        if not meaning_zh and meta.get("meaning_zh"):
            meaning_zh = meta["meaning_zh"]
            if not senses:
                senses = [{"pos": "短语" if kind == "phrase" else "", "meaning_zh": meaning_zh}]
            found = True
        en_def = meta.get("en_def") or ""
        usage_pattern = meta.get("usage_pattern") or ""
        if not level and meta.get("level"):
            level = meta["level"]
        if not tags and meta.get("cet_tags"):
            tags = list(meta["cet_tags"])

    # Cached rich detail (if this word was already expanded) gives richer senses/examples/style instantly.
    cached_examples: list[dict] = []
    if cached:
        found = True
        if not senses and cached.get("senses"):
            senses = cached["senses"][:4]
        if not meaning_zh and senses:
            meaning_zh = senses[0].get("meaning_zh") or ""
        if not ipa and cached.get("ipa"):
            ipa = cached["ipa"]
        if not en_def and cached.get("en_def"):
            en_def = cached["en_def"]
        if not usage_pattern and cached.get("usage_pattern"):
            usage_pattern = cached["usage_pattern"]
        if not level and cached.get("level"):
            level = cached["level"]
        if not tags and cached.get("cet_tags"):
            tags = list(cached["cet_tags"])
        style = cached.get("style") if isinstance(cached.get("style"), dict) else None
        cached_examples = [e for e in (cached.get("examples") or []) if isinstance(e, dict)]

    if kind == "phrase" and not senses and not meaning_zh:
        usage_hint = usage_pattern or usage_service.lookup_cached_usage(clean, settings) or usage_service.curated_usage(clean)
        if usage_hint:
            found = True
            usage_pattern = usage_pattern or usage_hint
            meaning_zh = usage_hint[:120]
            senses = [{"pos": "短语", "meaning_zh": usage_hint[:100]}]

    if not meaning_zh and senses:
        meaning_zh = str(senses[0].get("meaning_zh") or "")

    examples: list[dict] = []
    seen_en: set[str] = set()

    def add_example(en: str, zh: str = "") -> None:
        en = " ".join(str(en or "").split())
        if not en or len(examples) >= 4:
            return
        sig = en.lower()
        if sig in seen_en:
            return
        seen_en.add(sig)
        examples.append({"en": en[:260], "zh": str(zh or "").strip()[:220]})

    if context_en.strip():
        add_example(context_en, context_zh)
    for ex in cached_examples:
        add_example(ex.get("en") or "", ex.get("zh") or "")
    for ctx in db_contexts:
        add_example(ctx.get("en") or "", ctx.get("zh") or "")

    if len(examples) < 3:
        search_terms: list[str] = []
        if kind == "word":
            search_terms = [low, lookup_key, lemma]
        else:
            search_terms = [clean, low]
        for key in [k for k in dict.fromkeys(search_terms) if len(k) >= 2][:2]:
            if len(examples) >= 3:
                break
            esc = key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            q = (
                db.query(Sentence)
                .join(Video, Video.id == Sentence.video_id)
                .filter(Sentence.text_en.ilike(f"%{esc}%", escape="\\"), _accessible_video_clause(user))
            )
            rows = []
            if video_id:
                rows = q.filter(Sentence.video_id == video_id).order_by(Sentence.idx).limit(3).all()
            if not rows:
                rows = q.order_by(Sentence.id.desc()).limit(2).all()
            for s in rows:
                add_example(s.text_en, s.text_zh or "")

    if kind == "phrase" and not ipa:
        ipa = confusables.ipa_for_text(clean) or ""

    wb_keys = set(cands)
    if lemma:
        wb_keys.add(lemma)
    if lookup_key:
        wb_keys.add(lookup_key)
    in_wordbook = _in_wordbook(db, sorted(wb_keys), kind, user)

    _fill_missing_example_zh(db, examples)
    audio_term = lemma if (kind == "word" and lemma and lemma != clean) else clean
    af = audio_service.serialize_audio(audio_term, audio[0], audio[1], settings, ensure=True)
    return {
        "term": clean,
        "audio_term": audio_term,
        "item_type": kind,
        "lemma": lemma,
        "lookup_key": lookup_key,
        "ipa": ipa or "",
        "level": level or ("extended" if kind == "word" else ""),
        "cet_tags": tags,
        "senses": senses[:4],
        "meaning_zh": meaning_zh,
        "en_def": en_def,
        "usage_pattern": usage_pattern,
        "style": style,
        "examples": examples,
        "in_wordbook": in_wordbook,
        "found": found,
        "detail_cached": bool(cached),
        "ai_enabled": settings.ai_enabled,
        **af,
    }
