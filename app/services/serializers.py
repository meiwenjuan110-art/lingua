"""JSON serializers shared by API routers."""
from __future__ import annotations

from app.models import (
    BatchJob,
    JourneySession,
    Sentence,
    Video,
    VideoWord,
    WordbookEntry,
    WordRecording,
    iso,
)
from app.services import audio, confusables
from app.services.vocab import tag_labels


def media_url(rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    return "/media/" + rel_path.lstrip("/")


def clip_audio_rel(clip_path: str | None) -> str | None:
    """Audio-only twin of a sentence clip, e.g. ``videos/x/clips/s001.mp4`` ->
    ``videos/x/clips_audio/s001.m4a``. Audio-only files are ~5-8x smaller than the video
    clips, so sentence playback starts much faster on slow links."""
    if not clip_path:
        return None
    clean = str(clip_path).lstrip("/")
    if "/clips/" not in clean or not clean.endswith(".mp4"):
        return None
    return clean.replace("/clips/", "/clips_audio/", 1)[:-4] + ".m4a"


def clip_audio_url(clip_path: str | None) -> str | None:
    rel = clip_audio_rel(clip_path)
    return media_url(rel) if rel else None


def mode_label(video: Video) -> str:
    if video.source_type in {"url", "batch"}:
        sub = video.subtitle_source or ""
        if "bilingual" in sub:
            return "链接 · 双语字幕"
        if "asr" in sub:
            return "链接 · AI 听写"
        if sub:
            return "链接 · 英文字幕"
        return "链接导入"
    return {"bilingual": "中英字幕", "en": "英文字幕", "none": "AI 听写"}.get(video.input_mode, "精听课程")


def subtitle_badge(video: Video) -> dict:
    src = (video.subtitle_source or "").lower()
    trans = (video.translation_source or "").lower()
    if "bilingual" in src:
        sub_label = "双语字幕"
    elif "asr" in src or video.input_mode == "none":
        sub_label = "AI 语音识别"
    else:
        sub_label = "英文字幕"
    if trans in {"provided", "ted_zh_cn"}:
        trans_label = "人工 / 原始译文"
    elif trans in {"mymemory", "ai", "google"}:
        trans_label = "AI 机器翻译"
    elif trans == "lexicon":
        trans_label = "部分为离线关键词"
    elif trans == "cache":
        trans_label = "翻译缓存"
    else:
        trans_label = "机器翻译"
    return {"subtitle": sub_label, "translation": trans_label}


def subtitle_note(video: Video) -> str:
    """User-facing explanation when English subtitles had to be transcribed by Whisper."""
    src = (video.subtitle_source or "").lower()
    if "asr" not in src and video.input_mode != "none":
        return ""
    if video.source_type in {"url", "batch"}:
        return (
            "未找到可用的独立字幕轨（例如 B 站只提供弹幕，或「中英双字幕」是压进画面里的硬字幕），"
            "系统已自动用本地 Whisper 从音频听写英文字幕，再翻译成中文。"
            "如果你能找到这个视频的 .srt / .vtt 字幕文件，可以改用「上传本地视频 → 视频 + 中英字幕」上传，"
            "跳过语音听写、速度更快。"
        )
    if "asr" in src:
        return "该视频没有提供字幕文件，系统已用本地 Whisper 自动听写英文字幕并翻译成中文。"
    return ""


def video_to_summary(video: Video) -> dict:
    """Lightweight card payload for list pages (/videos): drops fields only the detail page needs
    (video_url / source_url / asr_provider / subtitle_sync ...). Cuts /videos from ~1.2KB to ~0.6KB per item."""
    d = {
        "id": video.id,
        "title": video.title,
        "subtitle": video.subtitle,
        "description": (video.description or "")[:160],
        "source_name": video.source_name,
        "source_type": video.source_type,
        "input_mode": video.input_mode,
        "mode_label": mode_label(video),
        "is_demo": video.is_demo,
        "status": video.status,
        "progress": video.progress,
        "stage": video.stage,
        "error": (video.error or "")[:200] or None,
        "duration_ms": video.duration_ms,
        "thumbnail_url": media_url(video.thumbnail_path),
        "series_id": getattr(video, "series_id", None),
        "series_title": getattr(video, "series_title", None),
        "series_order": getattr(video, "series_order", None),
        "sentences_count": video.sentences_count,
        "words_count": video.words_count,
        "phrases_count": video.phrases_count,
        "cet4_count": video.cet4_count,
        "cet6_count": video.cet6_count,
        "badges": subtitle_badge(video),
        "created_at": iso(video.created_at),
        "updated_at": iso(video.updated_at),
    }
    return d


def video_to_dict(video: Video, *, include_ingest: bool = False) -> dict:
    data = {
        "id": video.id,
        "title": video.title,
        "subtitle": video.subtitle,
        "description": video.description,
        "source_name": video.source_name,
        "source_url": video.source_url,
        "source_type": video.source_type,
        "input_mode": video.input_mode,
        "mode_label": mode_label(video),
        "status": video.status,
        "progress": video.progress,
        "stage": video.stage,
        "error": video.error,
        "duration_ms": video.duration_ms,
        "width": video.width,
        "height": video.height,
        "thumbnail_url": media_url(video.thumbnail_path),
        "video_url": media_url(video.video_path) if video.status == "ready" else None,
        "subtitle_source": video.subtitle_source,
        "translation_source": video.translation_source,
        "asr_provider": video.asr_provider,
        "owner_user_id": video.owner_user_id,
        "is_demo": video.is_demo,
        "is_shared": bool(getattr(video, "is_shared", False)),
        "shared_approved": bool(getattr(video, "shared_approved", False)),
        "series_id": getattr(video, "series_id", None),
        "series_title": getattr(video, "series_title", None),
        "series_order": getattr(video, "series_order", None),
        "sentences_count": video.sentences_count,
        "words_count": video.words_count,
        "phrases_count": video.phrases_count,
        "cet4_count": video.cet4_count,
        "cet6_count": video.cet6_count,
        "badges": subtitle_badge(video),
        "subtitle_note": subtitle_note(video),
        "subtitle_sync": (video.ingest_options or {}).get("subtitle_sync"),
        "subtitle_offset_ms": (video.ingest_options or {}).get("subtitle_offset_ms") or 0,
        "created_at": iso(video.created_at),
        "updated_at": iso(video.updated_at),
    }
    if include_ingest:
        data["ingest_options"] = video.ingest_options or {}
    return data


def sentence_to_dict(sentence: Sentence, terms: list[dict] | None = None) -> dict:
    return {
        "id": sentence.id,
        "idx": sentence.idx,
        "start_ms": sentence.start_ms,
        "end_ms": sentence.end_ms,
        "text_en": sentence.text_en,
        "text_zh": sentence.text_zh,
        "clip_url": media_url(sentence.clip_path),
        "clip_audio_url": clip_audio_url(sentence.clip_path),
        "zh_source": sentence.zh_source,
        "terms": terms or [],
    }


def word_to_dict(word: VideoWord, *, in_wordbook: bool = False) -> dict:
    conf = audio.attach_confusable_audio(confusables.for_word(word.term, word.item_type))
    af = audio.serialize_audio(word.term, word.audio_us, word.audio_uk)
    return {
        "id": word.id,
        "term": word.term,
        "term_key": word.term_key,
        "item_type": word.item_type,
        "ipa": word.ipa,
        "meaning_zh": word.meaning_zh,
        "en_def": word.en_def,
        "usage_pattern": word.usage_pattern,
        "confusables": conf,
        "pos": word.pos,
        "level": word.level,
        "cet_tags": word.cet_tags or [],
        "tag_labels": tag_labels(word.cet_tags or []),
        "frequency": word.frequency,
        "score": word.score,
        "reason": word.reason,
        **af,
        "contexts": word.contexts or [],
        "in_wordbook": in_wordbook,
    }


def recording_to_dict(recording: WordRecording) -> dict:
    return {
        "id": recording.id,
        "entry_id": recording.entry_id,
        "url": media_url(recording.file_path),
        "mime": recording.mime,
        "duration_ms": recording.duration_ms,
        "size_bytes": recording.size_bytes,
        "created_at": iso(recording.created_at),
    }


def entry_to_dict(entry: WordbookEntry, *, include_recordings: bool = True) -> dict:
    conf = audio.attach_confusable_audio(confusables.for_word(entry.term, entry.item_type))
    af = audio.serialize_audio(entry.term, entry.audio_us, entry.audio_uk)
    data = {
        "id": entry.id,
        "term": entry.term,
        "lemma": entry.lemma,
        "lemma_key": entry.lemma_key,
        "item_type": entry.item_type,
        "knowledge_type": getattr(entry, "knowledge_type", "word") or "word",
        "classify_source": getattr(entry, "classify_source", "auto") or "auto",
        "ipa": entry.ipa,
        "meaning_zh": entry.meaning_zh,
        "en_def": entry.en_def,
        "usage_pattern": entry.usage_pattern,
        "confusables": conf,
        "level": entry.level,
        "cet_tags": entry.cet_tags or [],
        "tag_labels": tag_labels(entry.cet_tags or []),
        **af,
        "contexts": entry.contexts or [],
        "source_video_id": entry.source_video_id,
        "source_title": entry.source_title,
        "status": entry.status,
        "mastery": entry.mastery,
        "recordings_count": len(entry.recordings or []),
        "created_at": iso(entry.created_at),
        "updated_at": iso(entry.updated_at),
    }
    if include_recordings:
        data["recordings"] = [recording_to_dict(r) for r in (entry.recordings or [])]
    return data


def batch_to_dict(job: BatchJob) -> dict:
    return {
        "id": job.id,
        "user_id": job.user_id,
        "status": job.status,
        "items": job.items or [],
        "total": job.total,
        "completed": job.completed,
        "failed": job.failed,
        "default_level": job.default_level,
        "created_at": iso(job.created_at),
        "updated_at": iso(job.updated_at),
    }


def session_to_dict(session: JourneySession) -> dict:
    return {
        "id": session.id,
        "user_id": session.user_id,
        "video_id": session.video_id,
        "level": session.level,
        "levels": session.levels or [session.level],
        "status": session.status,
        "stage": session.stage,
        "total_words": session.total_words,
        "progress": session.progress or {},
        "summary": session.summary,
        "started_at": iso(session.started_at),
        "completed_at": iso(session.completed_at),
        "updated_at": iso(session.updated_at),
    }
