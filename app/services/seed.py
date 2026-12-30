"""Load bundled demo lessons (TED excerpts) and starter wordbook entries on first run."""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from app.config import Settings, get_settings
from app.db import get_session_factory
from app.models import Sentence, Video, VideoWord, WordbookEntry, now_utc

logger = logging.getLogger("lingua.seed")


def seed_demo_videos(settings: Settings | None = None) -> int:
    settings = settings or get_settings()
    manifest_path = settings.data_path / "seed" / "lessons.json"
    if not manifest_path.exists():
        return 0
    db = get_session_factory()()
    try:
        if db.query(Video).filter(Video.is_demo.is_(True)).count() > 0:
            return 0
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            logger.exception("invalid seed manifest")
            return 0
        lessons = manifest.get("videos") or []
        created_videos: dict[str, Video] = {}
        base_time = now_utc()
        for order, lesson in enumerate(lessons):
            sentences = lesson.get("sentences") or []
            words = lesson.get("words") or []
            phrases = lesson.get("phrases") or []
            all_items = words + phrases
            video = Video(
                id=lesson["id"],
                title=lesson["title"],
                subtitle=lesson.get("subtitle"),
                description=lesson.get("description"),
                source_name=lesson.get("source_name") or "TED",
                source_url=lesson.get("source_url"),
                source_type="demo",
                input_mode=lesson.get("input_mode") or "bilingual",
                status="ready",
                progress=100,
                stage="精听课程已生成",
                video_path=lesson["video_path"],
                thumbnail_path=lesson.get("thumbnail_path"),
                duration_ms=int(lesson.get("duration_ms") or 0),
                width=int(lesson.get("width") or 0),
                height=int(lesson.get("height") or 0),
                subtitle_source=lesson.get("subtitle_source") or "provided_bilingual",
                translation_source=lesson.get("translation_source") or "ted_zh_cn",
                is_demo=True,
                sentences_count=len(sentences),
                words_count=len(words),
                phrases_count=len(phrases),
                cet4_count=sum(1 for w in words if "cet4" in (w.get("cet_tags") or [])),
                cet6_count=sum(1 for w in words if "cet6" in (w.get("cet_tags") or [])),
                key_concepts=lesson.get("key_concepts") or [],
                reference_summary=lesson.get("reference_summary"),
                ingest_options={},
                created_at=base_time - timedelta(seconds=order * 5),
                updated_at=base_time,
            )
            db.add(video)
            db.flush()
            for sent in sentences:
                db.add(
                    Sentence(
                        video_id=video.id,
                        idx=int(sent["idx"]),
                        start_ms=int(sent["start_ms"]),
                        end_ms=int(sent["end_ms"]),
                        text_en=sent["text_en"],
                        text_zh=sent.get("text_zh"),
                        clip_path=sent.get("clip_path"),
                        zh_source=lesson.get("translation_source") or "ted_zh_cn",
                    )
                )
            for item in all_items:
                db.add(
                    VideoWord(
                        video_id=video.id,
                        term=item["term"],
                        term_key=item["term_key"],
                        item_type=item["item_type"],
                        ipa=item.get("ipa"),
                        meaning_zh=item.get("meaning_zh") or "",
                        en_def=item.get("en_def"),
                        usage_pattern=item.get("usage_pattern"),
                        pos=item.get("pos"),
                        level=item.get("level") or "extended",
                        cet_tags=item.get("cet_tags") or [],
                        frequency=int(item.get("frequency") or 1),
                        score=float(item.get("score") or 0),
                        reason=item.get("reason"),
                        audio_us=item.get("audio_us"),
                        audio_uk=item.get("audio_uk"),
                        contexts=item.get("contexts") or [],
                    )
                )
            created_videos[lesson["id"]] = video
        db.commit()

        # Starter wordbook entries (only when the wordbook is still empty).
        if db.query(WordbookEntry).count() == 0:
            for starter in manifest.get("starter_wordbook") or []:
                video = created_videos.get(starter.get("video_id"))
                entry = WordbookEntry(
                    term=starter["term"],
                    lemma=starter["term_key"],
                    lemma_key=starter["term_key"],
                    item_type=starter.get("item_type") or "word",
                    ipa=starter.get("ipa"),
                    meaning_zh=starter.get("meaning_zh") or "",
                    en_def=starter.get("en_def"),
                    usage_pattern=starter.get("usage_pattern"),
                    level=starter.get("level") or "cet4",
                    cet_tags=starter.get("cet_tags") or [],
                    audio_us=starter.get("audio_us"),
                    audio_uk=starter.get("audio_uk"),
                    contexts=starter.get("contexts") or [],
                    source_video_id=video.id if video else None,
                    source_title=video.title if video else starter.get("source_title"),
                    status=starter.get("status") or "new",
                    mastery=int(starter.get("mastery") or 0),
                )
                db.add(entry)
            db.commit()
        return len(lessons)
    finally:
        db.close()
