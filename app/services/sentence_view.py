"""Shared sentence payload builder: per-sentence terms, contextual annotations and phrase audio.

Used by both the video detail endpoint and the journey state serializer so the sentence-by-sentence
step (逐句精听) renders exactly the same clickable text, keyword highlights, phrase tools and term
chips as the sentence list below the video.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Sentence, Video, WordbookEntry
from app.services import audio as audio_service, collocations, confusables
from app.services.lexicon import get_lexicon
from app.services.serializers import sentence_to_dict


def wordbook_keys(db: Session, user_id: int | None = None) -> set[str]:
    if user_id is None:
        return set()
    query = db.query(WordbookEntry.lemma_key).filter(WordbookEntry.user_id == user_id)
    return {row[0] for row in query.all()}


def build_sentence_payloads(
    db: Session,
    video: Video,
    rows: list[Sentence] | None = None,
    *,
    settings: Settings | None = None,
    in_book: set[str] | None = None,
) -> list[dict]:
    """Return serialized sentences with `terms` and `annotations` (phrases + hard words)."""
    settings = settings or get_settings()
    in_book = in_book if in_book is not None else wordbook_keys(db)
    sentences = list(rows) if rows is not None else sorted(video.sentences, key=lambda s: s.idx)
    all_words = sorted(video.words, key=lambda w: (-(w.score or 0), w.term_key))
    words = [w for w in all_words if w.item_type == "word"]
    phrases = [w for w in all_words if w.item_type != "word"]

    terms_by_sentence: dict[int, list[dict]] = {}
    # Words first, then phrases, so the per-sentence chips always show the key words of a sentence.
    ordered_terms = words + phrases
    for w in ordered_terms:
        for ctx in w.contexts or []:
            idx = ctx.get("sentence_idx")
            if idx is None:
                continue
            bucket = terms_by_sentence.setdefault(int(idx), [])
            if len(bucket) < 8:
                bucket.append(
                    {
                        "id": w.id,
                        "term": w.term,
                        "item_type": w.item_type,
                        "level": w.level,
                        "cet_tags": w.cet_tags or [],
                        "ipa": w.ipa or confusables.ipa_for(w.term) or "",
                        "in_wordbook": w.term_key in in_book,
                    }
                )

    lexicon = get_lexicon()
    words_ann = [
        {
            "term": w.term,
            "ipa": w.ipa or confusables.ipa_for(w.term) or "",
            "level": w.level,
            "cet_tags": w.cet_tags or [],
        }
        for w in words
    ]
    phrases_ann = [
        {
            "id": p.id,
            "term": p.term,
            "ipa": p.ipa or confusables.ipa_for_text(p.term) or "",
            "meaning_zh": p.meaning_zh or "",
            "level": p.level,
            "cet_tags": p.cet_tags or [],
            "in_wordbook": p.term_key in in_book,
        }
        for p in phrases
    ]

    # Signature of the word/phrase lists is identical for every sentence of this video: compute it
    # once so the per-sentence lookup is a plain LRU hit instead of re-hashing the full vocabulary.
    words_sig, phrases_sig = collocations.annotation_inputs_signature(words_ann, phrases_ann)
    payloads: list[dict] = []
    for s in sentences:
        sd = sentence_to_dict(s, terms_by_sentence.get(s.idx, []))
        try:
            sd["annotations"] = collocations.sentence_annotations_from_signature(
                s.text_en, s.text_zh or "", words_sig, phrases_sig, lexicon
            )
        except Exception:
            sd["annotations"] = {"phrases": [], "hard_words": []}
        try:
            ann = sd.get("annotations") or {}
            enriched_phrases = []
            for p in ann.get("phrases") or []:
                if isinstance(p, dict):
                    enriched_phrases.append(
                        {**p, **audio_service.serialize_audio(str(p.get("term") or ""), settings=settings)}
                    )
                else:
                    enriched_phrases.append(p)
            ann["phrases"] = enriched_phrases
            sd["annotations"] = ann
        except Exception:
            pass
        payloads.append(sd)
    return payloads
