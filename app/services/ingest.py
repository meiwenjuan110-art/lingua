"""End-to-end video ingestion pipeline: source -> subtitles/ASR -> translation -> clips -> vocabulary -> audio."""
from __future__ import annotations

import logging
import time
import re
import shutil
import tempfile
import traceback
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_session_factory
from app.models import Sentence, Video, VideoWord, now_utc
from app.services import asr, audio, collocations, media, merriam, segments as segments_service, subtitles, translator, usage
from app.services.lexicon import get_lexicon
from app.services.textutil import CJK_RE
from app.services.vocab import extract_vocabulary

logger = logging.getLogger("lingua.ingest")

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".flv", ".ts"}
SUBTITLE_EXTENSIONS = {".srt", ".vtt", ".ass", ".ssa"}
BILIBILI_DOMAINS = ("bilibili.com", "b23.tv")
YOUTUBE_DOMAINS = ("youtube.com", "youtu.be")


class IngestError(Exception):
    def __init__(self, message: str, stage: str = "pipeline"):
        super().__init__(message)
        self.message = message
        self.stage = stage


def is_supported_url(url: str) -> tuple[bool, str]:
    """Only Bilibili and YouTube links are accepted, matching the product spec."""
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return False, "链接格式不正确"
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False, "请输入完整的 http(s) 视频链接"
    host = (parsed.hostname or "").lower().rstrip(".")
    if any(host == d or host.endswith("." + d) for d in BILIBILI_DOMAINS + YOUTUBE_DOMAINS):
        return True, ""
    return False, "仅支持 B 站（bilibili.com / b23.tv）与 YouTube 链接"


def abs_media(rel_path: str, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.media_path / rel_path


def rel_media(path: str | Path, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    return Path(path).resolve().relative_to(settings.media_path.resolve()).as_posix()


def _set_progress(db: Session, video: Video, progress: int, stage: str) -> None:
    video.progress = progress
    video.stage = stage
    video.updated_at = now_utc()
    db.commit()


def _mark_failed(db: Session, video: Video, message: str, error_stage: str) -> None:
    try:
        db.rollback()
    except Exception:
        pass
    video = db.get(Video, video.id) or video
    video.status = "failed"
    video.stage = "处理失败"
    video.error = message[:500]
    video.error_stage = error_stage
    video.updated_at = now_utc()
    db.commit()


def _split_mixed_cues(cues: list[subtitles.Cue]) -> tuple[list[subtitles.Cue], list[subtitles.Cue]]:
    """Split parsed cues from a single bilingual file into English cues (possibly inline zh) + Chinese cues."""
    en_cues: list[subtitles.Cue] = []
    zh_cues: list[subtitles.Cue] = []
    for cue in cues:
        if cue.zh_text and cue.text:
            en_cues.append(cue)
            continue
        text = cue.text.strip()
        if not text:
            if cue.zh_text:
                zh_cues.append(subtitles.Cue(cue.start_ms, cue.end_ms, cue.zh_text))
            continue
        has_cjk = bool(CJK_RE.search(text))
        has_latin = bool(re.search(r"[A-Za-z]{2,}", text))
        if has_cjk and has_latin:
            en, zh = subtitles._split_bilingual_lines([text])
            if en:
                en_cues.append(subtitles.Cue(cue.start_ms, cue.end_ms, en, zh))
            elif zh:
                zh_cues.append(subtitles.Cue(cue.start_ms, cue.end_ms, zh))
        elif has_cjk:
            zh_cues.append(subtitles.Cue(cue.start_ms, cue.end_ms, text))
        else:
            en_cues.append(subtitles.Cue(cue.start_ms, cue.end_ms, text))
    return en_cues, zh_cues


def _parse_subtitle_file(rel_path: str, settings: Settings) -> list[subtitles.Cue]:
    path = abs_media(rel_path, settings)
    if not path.exists():
        raise IngestError("字幕文件不存在，请重新上传。", "subtitles")
    return subtitles.parse_subtitle(path.read_bytes(), path.name)


def _load_provided_cues(options: dict, video: Video, settings: Settings) -> tuple[list[subtitles.Cue], list[subtitles.Cue], str]:
    en_cues: list[subtitles.Cue] = []
    zh_cues: list[subtitles.Cue] = []
    source = ""
    bilingual_path = options.get("bilingual_sub_path")
    en_path = options.get("en_sub_path")
    zh_path = options.get("zh_sub_path")

    if bilingual_path:
        parsed = _parse_subtitle_file(bilingual_path, settings)
        en_cues, zh_from_mixed = _split_mixed_cues(parsed)
        if zh_from_mixed:
            zh_cues = zh_from_mixed
        if en_cues:
            source = "provided_bilingual" if (zh_cues or any(c.zh_text for c in en_cues)) else "provided_en"
    if en_path:
        parsed = _parse_subtitle_file(en_path, settings)
        en2, zh2 = _split_mixed_cues(parsed)
        if not en_cues:
            en_cues = en2
        if not zh_cues and zh2:
            zh_cues = zh2
        if not source:
            source = "provided_bilingual" if (zh_cues or any(c.zh_text for c in en_cues)) else "provided_en"
    if zh_path:
        parsed = _parse_subtitle_file(zh_path, settings)
        zc: list[subtitles.Cue] = []
        for cue in parsed:
            text = cue.zh_text or cue.text
            if text and text.strip():
                zc.append(subtitles.Cue(cue.start_ms, cue.end_ms, text.strip()))
        if zc:
            zh_cues = zc
            if en_cues:
                source = "provided_bilingual"
    try:
        offset_ms = int(options.get("subtitle_offset_ms") or 0)
    except (TypeError, ValueError):
        offset_ms = 0
    if offset_ms:
        # Manual sync shift: positive = subtitles later relative to the video audio.
        en_cues = [subtitles.Cue(c.start_ms + offset_ms, c.end_ms + offset_ms, c.text, c.zh_text) for c in en_cues]
        zh_cues = [subtitles.Cue(c.start_ms + offset_ms, c.end_ms + offset_ms, c.text, c.zh_text) for c in zh_cues]
    return en_cues, zh_cues, source or "provided_en"


def _find_downloaded_media(workdir: Path) -> Path | None:
    candidates: list[Path] = []
    for p in workdir.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() in {".vtt", ".srt", ".json", ".part", ".ytdl", ".jpg", ".png", ".webp", ".txt", ".description"}:
            continue
        candidates.append(p)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_size)


def _download_url_source(video: Video, workdir: Path, settings: Settings) -> dict:
    """Download a Bilibili/YouTube video and any available subtitles via yt-dlp."""
    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError
    except Exception as exc:  # pragma: no cover
        raise IngestError("服务器未安装 yt-dlp，无法导入视频链接。", "download") from exc

    workdir.mkdir(parents=True, exist_ok=True)
    src_low = (video.source_url or "").lower()
    is_youtube = "youtube.com" in src_low or "youtu.be" in src_low
    is_bilibili = "bilibili.com" in src_low or "b23.tv" in src_low
    # B 站默认会选 HEVC(hev1) 720p，normalize_to_mp4 会因此整片重编码成 H.264（26 分钟视频约 2 分钟 CPU）；
    # 优先选 avc1(H.264) 的 720p 流，合并后已是浏览器友好的 H.264/AAC MP4，normalize 直接复制，省掉重编码。
    video_format = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]/best"
    if is_bilibili:
        video_format = (
            "bestvideo[height<=720][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]"
            "/best[height<=720][ext=mp4]/best[height<=720]/best"
        )
    # YouTube 的字幕接口对短时间多次请求很敏感（会返回 429）。学习用途只需要英文字幕，
    # 中文由入库后的翻译链生成，所以只请求 en，避免逐个语言触发限流。
    # BBC 等频道的自动字幕语言代码是 en-GB，只请求 en 会取不到而退化成 Whisper；用 en、en-GB、en-US 覆盖。
    sub_langs = ["en", "en-GB", "en-US"] if is_youtube else ["en", "en-US", "en-GB", "en-orig", "zh-Hans", "zh-CN", "zh-Hant", "zh-TW"]
    opts = {
        "outtmpl": str(workdir / "source.%(ext)s"),
        "format": video_format,
        "merge_output_format": "mp4",
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": sub_langs,
        "subtitlesformat": "vtt/srt/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 2,
        "fragment_retries": 2,
        "socket_timeout": 25,
        "restrictfilenames": True,
        "windowsfilenames": True,
    }
    if settings.yt_dlp_cookies_file:
        opts["cookiefile"] = settings.yt_dlp_cookies_file
    if settings.yt_dlp_proxy and is_youtube:
        # 只对 YouTube 走代理：B 站直连更快且代理到海外反而可能受限。
        opts["proxy"] = settings.yt_dlp_proxy

    info = None
    # YouTube 对连续/短时间请求会偶发 403（Unable to download video data）或字幕 429，
    # 这类错误通常等十几秒后重试即可成功，所以自动重试并重新解析（拿到新的流地址）。
    opts["cachedir"] = False
    attempts = 3 if is_youtube else 1
    for attempt in range(attempts):
        try:
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(video.source_url, download=True)
                if isinstance(info, dict) and info.get("entries"):
                    info = next(iter(info["entries"]))
            break
        except DownloadError as exc:
            raw = str(exc)
            low = raw.lower()
            transient = (
                "403" in low
                or "429" in low
                or "too many requests" in low
                or "timed out" in low
                or "timeout" in low
                or "unable to download video data" in low
            )
            if transient and attempt < attempts - 1:
                logger.warning("yt-dlp attempt %s failed for %s, retrying: %s", attempt + 1, video.id, raw[:160])
                for p in workdir.glob("*"):
                    if p.is_file():
                        try:
                            p.unlink()
                        except OSError:
                            pass
                time.sleep(12 * (attempt + 1))
                continue
            if "unsupported url" in low:
                message = "无法识别该视频链接，仅支持 B 站或 YouTube 视频。"
            elif "429" in low or "too many requests" in low:
                message = "视频站点暂时限制了请求（429），请等一两分钟再试，或切换代理节点后重试。"
            elif "403" in low and is_youtube:
                message = "YouTube 暂时限制了这次下载（403），请等一会儿再试，或在 Clash 里切换节点后重试。"
            elif "login" in low or "sign in" in low or "cookies" in low or "403" in low or "members" in low:
                message = "该视频需要登录或 Cookie 才能获取，可配置 YT_DLP_COOKIES_FILE 后重试，或改用本地上传视频。"
            elif "timed out" in low or "timeout" in low or "connection" in low or "network" in low:
                message = "连接视频站点超时，请检查网络 / 代理设置，或改用本地上传视频。"
            elif "not available" in low or "404" in low or "removed" in low:
                message = "视频不存在、已下架或当前地区不可用。"
            else:
                message = "视频下载失败：" + raw.split("ERROR:")[-1].strip()[:160]
            raise IngestError(message, "download") from exc
        except Exception as exc:
            raise IngestError(f"视频下载失败：{str(exc)[:160]}", "download") from exc

    media_file = _find_downloaded_media(workdir)
    if not media_file:
        raise IngestError("下载完成但未找到视频文件。", "download")

    # Collect subtitles: English (manual preferred) and Chinese (simplified preferred).
    sub_files = [p for p in workdir.glob("source*.*") if p.suffix.lower() in {".vtt", ".srt"}]
    en_file: Path | None = None
    zh_file: Path | None = None
    for p in sorted(sub_files, key=lambda x: len(x.name)):
        low = p.name.lower()
        if re.search(r"\.(en|en-us|en-gb|en-orig)\.(vtt|srt)$", low):
            if en_file is None:
                en_file = p
        elif re.search(r"\.(zh|zh-cn|zh-hans|zh-tw|zh-hant)\.(vtt|srt)$", low):
            if zh_file is None or ("zh-hans" in low or "zh-cn" in low):
                zh_file = p

    en_cues: list[subtitles.Cue] = []
    zh_cues: list[subtitles.Cue] = []
    if en_file:
        parsed = subtitles.parse_subtitle(en_file.read_bytes(), en_file.name)
        en_cues, zh_inline = _split_mixed_cues(parsed)
        if zh_inline:
            zh_cues = zh_inline
    if zh_file:
        parsed_zh = subtitles.parse_subtitle(zh_file.read_bytes(), zh_file.name)
        zc = [subtitles.Cue(c.start_ms, c.end_ms, (c.zh_text or c.text).strip()) for c in parsed_zh if (c.zh_text or c.text).strip()]
        if zc:
            zh_cues = zc
    return {
        "media_file": media_file,
        "en_cues": en_cues,
        "zh_cues": zh_cues,
        "title": (info or {}).get("title") or "",
        "uploader": (info or {}).get("uploader") or (info or {}).get("channel") or "",
        "description": (info or {}).get("description") or "",
        "has_en_sub": bool(en_file),
        "has_zh_sub": bool(zh_file),
    }


def _derive_key_concepts(vocab_words: list[dict], phrases: list[dict]) -> list[str]:
    concepts: list[str] = []
    for item in vocab_words[:6] + phrases[:3]:
        term = item.get("term")
        if term and term not in concepts:
            concepts.append(term)
    return concepts[:9]


def _asr_cues(video_path: Path, settings: Settings, tmp_dir: Path) -> tuple[list[subtitles.Cue], str]:
    wav = tmp_dir / "asr.wav"
    if not media.extract_wav(video_path, wav):
        raise IngestError("无法从视频中提取音频，请确认视频包含音轨。", "asr")
    try:
        result = asr.transcribe(wav, language="en", settings=settings)
    except asr.ASRUnavailable as exc:
        raise IngestError(f"语音识别不可用：{exc}", "asr") from exc
    cues = subtitles.cues_from_asr(result.get("segments") or [])
    if not cues and result.get("text"):
        duration = media.probe_media(video_path)["duration_ms"] or 1000
        cues = [subtitles.Cue(0, duration, result["text"])]
    if not cues:
        raise IngestError("未能从视频中识别出英文字幕。", "asr")
    return cues, result.get("provider", "faster-whisper")


def ingest_video(video_id: str, settings: Settings | None = None) -> None:
    """Run the complete ingestion pipeline for one Video row (synchronous; called by a worker thread)."""
    settings = settings or get_settings()
    db: Session = get_session_factory()()
    video = db.get(Video, video_id)
    if video is None:
        db.close()
        return
    tmp_dir = Path(tempfile.mkdtemp(prefix="lingua-ingest-"))
    try:
        video.status = "processing"
        video.error = None
        video.error_stage = None
        _set_progress(db, video, 4, "准备视频源")
        options = dict(video.ingest_options or {})

        # ------------------------------------------------------------------ 1. source media
        if video.source_type in {"url", "batch"} and not video.original_path:
            _set_progress(db, video, 6, "下载视频与字幕（可能需要几分钟）")
            downloaded = _download_url_source(video, tmp_dir / "download", settings)
            if not options.get("custom_title") and downloaded.get("title"):
                video.title = downloaded["title"][:290]
                options["custom_title"] = downloaded["title"]
            if downloaded.get("uploader"):
                video.subtitle = str(downloaded["uploader"])[:200]
                video.source_name = str(downloaded["uploader"])[:160]
            if downloaded.get("description"):
                video.description = str(downloaded["description"])[:600]
            raw_cues_en = downloaded["en_cues"]
            raw_cues_zh = downloaded["zh_cues"]
            video.asr_provider = "yt-dlp subtitles" if raw_cues_en else None
            if raw_cues_en and raw_cues_zh:
                sub_source = "url_bilingual"
            elif raw_cues_en:
                sub_source = "url_en"
            else:
                sub_source = ""
            input_media = downloaded["media_file"]
        else:
            if not video.original_path:
                raise IngestError("未找到上传的视频文件。", "source")
            input_media = abs_media(video.original_path, settings)
            if not input_media.exists():
                raise IngestError("上传的视频文件不存在，请重新上传。", "source")
            raw_cues_en = []
            raw_cues_zh = []
            sub_source = ""

        _set_progress(db, video, 14, "转码并生成封面")
        out_rel = f"videos/{video.id}/video.mp4"
        out_abs = abs_media(out_rel, settings)
        out_abs.parent.mkdir(parents=True, exist_ok=True)
        info = media.normalize_to_mp4(input_media, out_abs, max_height=720)
        if not info.get("has_video"):
            raise IngestError("上传的文件不包含视频画面，请上传视频文件。", "source")
        video.video_path = out_rel
        video.duration_ms = int(info.get("duration_ms") or 0)
        video.width = int(info.get("width") or 0)
        video.height = int(info.get("height") or 0)
        if video.duration_ms <= 0:
            raise IngestError("无法读取视频时长，文件可能已损坏。", "source")
        cover_rel = f"videos/{video.id}/cover.jpg"
        if media.make_thumbnail(out_abs, abs_media(cover_rel, settings)):
            video.thumbnail_path = cover_rel
        db.commit()

        # ------------------------------------------------------------------ 2. subtitles / ASR
        _set_progress(db, video, 24, "解析字幕与句子")
        en_cues: list[subtitles.Cue] = []
        zh_cues: list[subtitles.Cue] = []
        if video.source_type in {"url", "batch"}:
            en_cues, zh_cues = raw_cues_en, raw_cues_zh
        elif video.input_mode in {"bilingual", "en"}:
            en_cues, zh_cues, sub_source = _load_provided_cues(options, video, settings)

        # Boundary handling: drop cues placed after the video ends, clamp end times to the media
        # duration and discard negative timestamps (e.g. after a negative manual offset).
        en_cues = subtitles.clamp_cues(en_cues, video.duration_ms)
        zh_cues = subtitles.clamp_cues(zh_cues, video.duration_ms)

        asr_provider = None
        if not en_cues:
            # Record the reason immediately so the UI can explain why Whisper is needed while it runs.
            video.subtitle_source = "asr"
            options["asr_reason"] = "no_subtitle_track" if video.source_type in {"url", "batch"} else "no_subtitle_file"
            _set_progress(db, video, 30, "AI 语音识别中（Whisper 本地模型）")
            en_cues, asr_provider = _asr_cues(out_abs, settings, tmp_dir)
            sub_source = "asr"
            video.asr_provider = asr_provider

        # Record how well the Chinese track matched the English timeline (offset / fps drift).
        sync_stats: dict = {}
        sentences = subtitles.reconstruct_sentences(en_cues, zh_cues or None, stats=sync_stats)
        if sync_stats:
            options["subtitle_sync"] = sync_stats
        if not sentences:
            raise IngestError("未能从字幕中解析出有效句子，请检查字幕格式。", "subtitles")
        if len(sentences) == 1 and video.duration_ms > 60000:
            # Very long subtitle with no punctuation; fall back to raw cues.
            fallback_cues = [c for c in en_cues if c.text]
            if len(fallback_cues) > 1:
                sentences = [
                    {"idx": i, "start_ms": c.start_ms, "end_ms": c.end_ms, "text_en": c.text, "text_zh": c.zh_text or None}
                    for i, c in enumerate(fallback_cues)
                ]
                if zh_cues and not any(s["text_zh"] for s in sentences):
                    for s in sentences:
                        s["text_zh"] = subtitles.align_chinese(s["start_ms"], s["end_ms"], zh_cues) or None

        # ------------------------------------------------------------------ 3. translation
        _set_progress(db, video, 38, "翻译逐句文本")
        missing_idx = [i for i, s in enumerate(sentences) if not s.get("text_zh")]
        if missing_idx:
            values, provider = translator.translate_texts([sentences[i]["text_en"] for i in missing_idx], settings)
            for idx, value in zip(missing_idx, values):
                sentences[idx]["text_zh"] = value or "（翻译暂不可用）"
                sentences[idx]["zh_source"] = "lexicon" if translator.is_gloss(value) else provider
            video.translation_source = provider
        else:
            video.translation_source = "provided"
        video.subtitle_source = sub_source or ("asr" if asr_provider else "provided_en")
        video.ingest_options = options
        db.commit()

        # ------------------------------------------------------------------ 4. slice clips
        _set_progress(db, video, 48, "逐句切片视频")
        clips_dir_rel = f"videos/{video.id}/clips"
        clips = media.slice_sentences(
            out_abs, abs_media(clips_dir_rel, settings), clips_dir_rel, sentences, max_height=480, workers=4
        )
        db.query(Sentence).filter(Sentence.video_id == video.id).delete()
        db.flush()
        for sent in sentences:
            db.add(
                Sentence(
                    video_id=video.id,
                    idx=sent["idx"],
                    start_ms=sent["start_ms"],
                    end_ms=sent["end_ms"],
                    text_en=sent["text_en"],
                    text_zh=sent["text_zh"],
                    clip_path=clips.get(sent["idx"]),
                    zh_source=sent.get("zh_source") or video.translation_source,
                )
            )
        db.commit()
        _set_progress(db, video, 64, f"已切分 {len(sentences)} 句")

        # Long videos (> 5 min) are also split into 2–5 minute study segments.
        if video.duration_ms > segments_service.SEGMENT_THRESHOLD_MS:
            try:
                seg_defs = segments_service.attach_segments(video, settings, sentences=sentences, cut=True)
                db.commit()
                if seg_defs:
                    logger.info("video %s segmented into %s parts", video.id, len(seg_defs))
            except Exception:
                logger.exception("segmenting failed for %s", video.id)
                db.rollback()

        # ------------------------------------------------------------------ 5. vocabulary
        _set_progress(db, video, 72, "定位重点词汇与短语（初中 / 高中 / 四六级 / 专四专八 / 进阶）")
        lexicon = get_lexicon(settings)
        vocab = extract_vocabulary(sentences, lexicon, max_words=36, max_phrases=12)
        # Contextual noun phrases around key words, e.g. "computational cognitive scientist" for
        # computational. They are stored as phrases and also enter the listening / dictation pool.
        try:
            existing_keys = {p["term_key"] for p in vocab["phrases"]}
            extra_phrases = collocations.extract_contextual_phrases(
                sentences, vocab["words"], lexicon, limit=6, exclude_keys=existing_keys
            )
            if extra_phrases:
                vocab["phrases"].extend(extra_phrases)
                logger.info("video %s: +%s contextual phrases", video.id, len(extra_phrases))
        except Exception:
            logger.exception("contextual phrase extraction failed for %s", video.id)
        items = vocab["words"] + vocab["phrases"]
        if not items:
            raise IngestError("视频文本中未匹配到可用的英语词汇。", "vocab")

        # Kick off concurrent rich-detail (word / phrase extension) generation in the background
        # while the remaining pipeline (definitions, audio, DB write) is still running.
        try:
            from app.services import detail_prewarm

            detail_prewarm.schedule_items(items, settings)
        except Exception:
            logger.exception("scheduling detail pre-generation failed for %s", video.id)

        # Concurrently pre-download US + UK pronunciation audio for target words, phrases and every
        # confusable term (近似音 / 近似形 / 一词多音) so all speakers are ready when the lesson opens.
        try:
            from app.services import audio_prewarm

            audio_prewarm.schedule_items(items, settings)
        except Exception:
            logger.exception("scheduling audio pre-generation failed for %s", video.id)

        _set_progress(db, video, 80, "获取英文释义（韦氏学习者词典）")
        merriam.attach_definitions(items, settings, max_workers=6)
        try:
            usage.enrich_usage(items, settings)
        except Exception:
            logger.exception("usage pattern enrichment failed for %s", video.id)

        _set_progress(db, video, 84, "生成单词语音（韦氏官方美音 / 有道发音 / 本地语音）")
        audio.fill_word_audio(items, settings, max_workers=8)

        db.query(VideoWord).filter(VideoWord.video_id == video.id).delete()
        db.flush()
        for item in items:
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
        words = vocab["words"]
        phrases = vocab["phrases"]
        video.words_count = len(words)
        video.phrases_count = len(phrases)
        video.cet4_count = sum(1 for w in words if "cet4" in (w.get("cet_tags") or []))
        video.cet6_count = sum(1 for w in words if "cet6" in (w.get("cet_tags") or []))
        video.sentences_count = len(sentences)
        video.key_concepts = _derive_key_concepts(words, phrases)
        if not video.reference_summary:
            video.reference_summary = None
        db.commit()

        # Give the parallel audio pre-generation a bounded grace period before opening the course.
        try:
            from app.services import audio_prewarm

            still_pending = audio_prewarm.wait_pending(timeout=25.0)
            if still_pending:
                logger.info("video %s: %s audio prewarm tasks still running in background", video.id, still_pending)
        except Exception:
            logger.exception("waiting for audio pre-generation failed for %s", video.id)

        _set_progress(db, video, 100, "精听课程已生成")
        video.status = "ready"
        video.updated_at = now_utc()
        db.commit()

        # Pre-compute confusables (近似音 / 近似形 / 一词多音 / 一词多义) for every word of this
        # lesson in the background and persist them in confusable_cache, so the first time a user
        # opens the course page the word payloads are served instantly instead of computed on demand.
        try:
            import threading

            lesson_terms = [
                term for (term, kind) in db.query(VideoWord.term, VideoWord.item_type)
                .filter(VideoWord.video_id == video.id).all()
                if kind == "word" and term
            ]

            def _warm_confusables(terms: list[str]) -> None:
                try:
                    from app.services import confusables

                    for term in terms:
                        try:
                            confusables.for_word(term, "word")
                        except Exception:
                            continue
                except Exception:
                    logger.debug("confusables prewarm failed", exc_info=True)

            if lesson_terms:
                threading.Thread(
                    target=_warm_confusables, args=(lesson_terms,), name=f"warm-conf-{video.id}", daemon=True
                ).start()
        except Exception:
            logger.debug("scheduling confusables prewarm failed", exc_info=True)

        # Remove intermediate uploads (original + raw subtitle files) after successful processing.
        if video.source_type == "upload":
            upload_dir = settings.media_path / "uploads" / video.id
            shutil.rmtree(upload_dir, ignore_errors=True)
    except IngestError as exc:
        logger.warning("ingest failed for %s at %s: %s", video_id, exc.stage, exc.message)
        _mark_failed(db, video, exc.message, exc.stage)
    except Exception as exc:  # noqa: BLE001 - worker boundary
        logger.error("ingest crashed for %s: %s\n%s", video_id, exc, traceback.format_exc())
        _mark_failed(db, video, f"处理视频时出错：{str(exc)[:180]}", "unexpected")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        db.close()


def retranslate_gloss_sentences(db: Session, video: Video, settings: Settings | None = None) -> dict:
    """Retry machine translation for sentences that only got the offline keyword gloss.

    Real translations replace the gloss and are cached; legacy "（离线直译）" rows are at least
    rewritten to the new keyword format when no provider is reachable.
    """
    settings = settings or get_settings()
    rows = db.query(Sentence).filter(Sentence.video_id == video.id).order_by(Sentence.idx).all()
    targets = [
        row
        for row in rows
        if translator.is_gloss(row.text_zh) or (row.zh_source or "") == "lexicon"
    ]
    updated = 0
    provider: str | None = None
    if targets:
        values, provider = translator.translate_texts([row.text_en for row in targets], settings)
        for row, value in zip(targets, values):
            if value and not translator.is_gloss(value):
                row.text_zh = value
                row.zh_source = provider
                updated += 1
    # Rewrite legacy "（离线直译）…" rows to the new "离线关键词：…" format even if still untranslated.
    for row in rows:
        if (row.text_zh or "").startswith(translator.LEGACY_GLOSS_PREFIX):
            gloss = translator._lexicon_gloss(row.text_en)
            if gloss:
                row.text_zh = gloss
                row.zh_source = "lexicon"
    remaining = sum(1 for row in rows if translator.is_gloss(row.text_zh))
    if updated:
        if remaining == 0 and provider and provider not in {"lexicon", "cache", "none"}:
            video.translation_source = provider
        video.updated_at = now_utc()
    db.commit()
    return {"updated": updated, "remaining": remaining, "total": len(targets), "provider": provider}
