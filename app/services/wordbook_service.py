"""Wordbook helpers shared by video and wordbook routers."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Video, VideoWord, WordbookEntry, now_utc
from app.services import knowledge
from app.services.lexicon import get_lexicon


class WordbookError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def add_words_to_wordbook(db: Session, video: Video, word_ids: list[int], user_id: int | None = None) -> dict:
    ids = [int(i) for i in dict.fromkeys(word_ids or [])]
    if not ids:
        raise WordbookError("请先选择要加入单词本的单词或短语", 422)
    words = (
        db.query(VideoWord)
        .filter(VideoWord.video_id == video.id, VideoWord.id.in_(ids))
        .all()
    )
    if not words:
        raise WordbookError("未找到所选词汇，可能已被删除", 404)
    by_id = {w.id: w for w in words}
    added = 0
    existing = 0
    for wid in ids:
        w = by_id.get(wid)
        if w is None:
            continue
        entry = (
            db.query(WordbookEntry)
            .filter(
                WordbookEntry.user_id == user_id,
                WordbookEntry.lemma_key == w.term_key,
                WordbookEntry.item_type == w.item_type,
            )
            .first()
        )
        inferred = knowledge.infer(w.term, w.item_type, w.usage_pattern or "")
        if entry is not None:
            existing += 1
            # Refresh snapshot metadata without clobbering the learner's own status/recordings.
            entry.term = w.term
            entry.ipa = entry.ipa or w.ipa
            entry.meaning_zh = w.meaning_zh or entry.meaning_zh
            entry.en_def = entry.en_def or w.en_def
            entry.usage_pattern = entry.usage_pattern or w.usage_pattern
            entry.audio_us = entry.audio_us or w.audio_us
            entry.audio_uk = entry.audio_uk or w.audio_uk
            entry.cet_tags = w.cet_tags or entry.cet_tags
            entry.level = w.level or entry.level
            cur_type, cur_src = knowledge.resolve_conflict(
                getattr(entry, "knowledge_type", None),
                getattr(entry, "classify_source", None),
                inferred,
                "auto",
            )
            entry.knowledge_type = cur_type
            entry.classify_source = cur_src
            entry.updated_at = now_utc()
            continue
        contexts = list(w.contexts or [])
        entry = WordbookEntry(
            user_id=user_id,
            term=w.term,
            lemma=w.term_key,
            lemma_key=w.term_key,
            item_type=w.item_type,
            knowledge_type=inferred,
            classify_source="auto",
            ipa=w.ipa,
            meaning_zh=w.meaning_zh,
            en_def=w.en_def,
            usage_pattern=w.usage_pattern,
            level=w.level,
            cet_tags=w.cet_tags or [],
            audio_us=w.audio_us,
            audio_uk=w.audio_uk,
            contexts=contexts,
            source_video_id=video.id,
            source_title=video.title,
            status="new",
            mastery=0,
        )
        db.add(entry)
        added += 1
    db.flush()
    # Every wordbook entry gets a review state so the daily SRS plan can include it.
    from app.services import srs

    new_entries = (
        db.query(WordbookEntry)
        .filter(
            WordbookEntry.user_id == user_id,
            WordbookEntry.id.notin_(
                [r[0] for r in db.query(srs.ReviewState.entry_id).filter(srs.ReviewState.user_id == user_id).all()]
                or [-1]
            ),
        )
        .all()
    )
    for ent in new_entries:
        db.add(srs.ReviewState(user_id=user_id or 0, entry_id=ent.id))
    db.commit()
    entries = (
        db.query(WordbookEntry)
        .filter(
            WordbookEntry.user_id == user_id,
            WordbookEntry.lemma_key.in_([by_id[i].term_key for i in ids if i in by_id]),
        )
        .all()
    )
    entry_by_key = {(e.lemma_key, e.item_type): e for e in entries}
    ordered = []
    for wid in ids:
        w = by_id.get(wid)
        if w is not None:
            entry = entry_by_key.get((w.term_key, w.item_type))
            if entry is not None:
                ordered.append(entry)
    return {"added": added, "existing": existing, "entries": ordered}


def _norm_term(term: str | None) -> str:
    return " ".join((term or "").strip().lower().replace("’", "'").split())


def add_term_to_wordbook(
    db: Session,
    term: str,
    *,
    user_id: int | None = None,
    item_type: str = "word",
    ipa: str = "",
    meaning_zh: str = "",
    en_def: str = "",
    usage_pattern: str = "",
    level: str = "",
    cet_tags: list | None = None,
    contexts: list | None = None,
    source_video_id: str | None = None,
    source_title: str | None = None,
    knowledge_type: str | None = None,
) -> tuple[WordbookEntry, bool]:
    """Add any clicked word / phrase (from subtitles, examples, related-word chips) to the wordbook.

    Returns (entry, added). Existing entries are reused and missing metadata is filled in.
    """
    clean = " ".join((term or "").strip().split()).strip(".,!?;:\"“”‘’()[]{}")
    if not clean:
        raise WordbookError("缺少要加入单词本的单词或短语", 422)
    low = clean.lower().replace("’", "'")
    kind = "phrase" if item_type == "phrase" or " " in clean else "word"
    if knowledge_type is not None:
        if not knowledge.is_valid(knowledge_type):
            raise WordbookError("类型仅支持 word / phrase / collocation / pattern / expression / phrasal_verb", 422)
        if not knowledge.is_compatible(kind, knowledge_type):
            raise WordbookError("该类型与条目形式（单词/短语）不匹配", 422)
        inferred_kind, inferred_source = knowledge_type, "user"
    else:
        inferred_kind, inferred_source = knowledge.infer(clean, kind, usage_pattern), "auto"
    lexicon = get_lexicon()
    entry_lex = None
    lemma = low
    lookup_key = low
    if kind == "word":
        search = low
        if search.endswith("'s") and len(search) > 3:
            search = search[:-2]
        entry_lex = lexicon.lookup(search)
        base_form = lexicon.lemmatize(search) or search
        if entry_lex is not None and entry_lex.translation:
            lookup_key = search
            if search == low:
                if base_form and base_form != low:
                    # Inflected surface form that the dictionary also lists (architects, went...):
                    # store under its base lemma so the wordbook stays canonical.
                    base_entry = lexicon.lookup(base_form)
                    if base_entry is not None and base_entry.translation:
                        entry_lex = base_entry
                        lemma = base_form
                        lookup_key = base_form
                    else:
                        lemma = low
                else:
                    lemma = low  # keep the clicked base word as-is (encouraging stays encouraging)
            else:
                lemma = search  # possessive / inflected -> base form
        else:
            base_lemma = lexicon.lemmatize(search)
            if base_lemma and base_lemma != search:
                base_entry = lexicon.lookup(base_lemma)
                if base_entry is not None and base_entry.translation:
                    entry_lex = base_entry
                    lemma = base_lemma
                    lookup_key = base_lemma
            if entry_lex is None or not entry_lex.translation:
                # contractions like "don't" / unknown words keep the clicked form as the key
                lemma = low
                lookup_key = low
                entry_lex = None
        display = lemma if (entry_lex is not None and lookup_key != low) else (entry_lex.word.lower() if entry_lex is not None and entry_lex.word else clean)
        if entry_lex is not None and lookup_key == low:
            display = clean if clean.isupper() and len(clean) == 1 else (entry_lex.word.lower() if entry_lex.word else low)
    else:
        display = clean
        lemma = low
        lookup_key = low

    key = _norm_term(lookup_key if kind == "word" else low)
    if not key:
        raise WordbookError("缺少要加入单词本的单词或短语", 422)

    existing = (
        db.query(WordbookEntry)
        .filter(WordbookEntry.user_id == user_id, WordbookEntry.lemma_key == key, WordbookEntry.item_type == kind)
        .first()
    )
    if existing is not None:
        changed = False
        if not existing.ipa and ipa:
            existing.ipa = ipa
            changed = True
        if not existing.meaning_zh and meaning_zh:
            existing.meaning_zh = meaning_zh
            changed = True
        if not existing.en_def and en_def:
            existing.en_def = en_def
            changed = True
        if not existing.usage_pattern and usage_pattern:
            existing.usage_pattern = usage_pattern
            changed = True
        cur_type, cur_src = knowledge.resolve_conflict(
            getattr(existing, "knowledge_type", None),
            getattr(existing, "classify_source", None),
            inferred_kind,
            inferred_source,
        )
        if cur_type != getattr(existing, "knowledge_type", None) or cur_src != getattr(existing, "classify_source", None):
            existing.knowledge_type = cur_type
            existing.classify_source = cur_src
            changed = True
        if changed:
            existing.updated_at = now_utc()
            db.commit()
            db.refresh(existing)
        return existing, False

    tags = list(cet_tags or [])
    if entry_lex is not None:
        ipa = (ipa or lexicon.display_ipa(entry_lex) or "").strip()
        if not meaning_zh:
            meaning_zh = lexicon.concise_meaning(entry_lex.translation, max_len=82)
        level = level or lexicon.level_of(entry_lex)
        if not tags:
            tags = list(entry_lex.tags or [])
    if not level:
        level = "extended" if kind == "word" else "extended"
    src_video_id = None
    if source_video_id:
        video = db.query(Video).filter(Video.id == source_video_id).first()
        if video is not None:
            src_video_id = video.id
            source_title = source_title or video.title
    row = WordbookEntry(
        user_id=user_id,
        term=display,
        lemma=lemma if kind == "word" else display,
        lemma_key=key,
        item_type=kind,
        knowledge_type=inferred_kind,
        classify_source=inferred_source,
        ipa=ipa or None,
        meaning_zh=meaning_zh or "",
        en_def=en_def or None,
        usage_pattern=usage_pattern or None,
        level=level,
        cet_tags=tags,
        audio_us=None,
        audio_uk=None,
        contexts=list(contexts or []),
        source_video_id=src_video_id,
        source_title=source_title,
        status="new",
        mastery=0,
    )
    db.add(row)
    db.flush()
    from app.services import srs

    db.add(srs.ReviewState(user_id=user_id or 0, entry_id=row.id))
    db.commit()
    db.refresh(row)
    return row, True
