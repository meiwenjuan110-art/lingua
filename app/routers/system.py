from __future__ import annotations

import importlib.util
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import __version__
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, require_admin
from app.models import JourneySession, Sentence, User, Video, VideoWord, WordRecording, WordbookEntry
from app.services import ai_settings, asr, ingest, media, serializers
from app.services.journey import LEVELS

router = APIRouter(tags=["system"])

def _audio_guide(settings) -> list[dict]:
    mw_live = settings.mw_enabled and settings.enable_online_audio and settings.word_audio_source in {"auto", "mw", "merriam"}
    return [
        {
            "name": "Merriam-Webster Learner's Dictionary API",
            "type": "权威美音 · 学习者释义 · 官方 API",
            "url": "https://dictionaryapi.com/products/api-learners-dictionary",
            "license": "免费申请 Key（dictionaryapi.com），有调用限额，需保留出处署名；正式产品友好",
            "note": (
                "本项目主来源（已配置 Key）：官方真人美音 MP3 + IPA 音标 + 浅显英文释义，按单词缓存到本地；短语或查不到的词自动回退到有道。"
                if mw_live
                else "申请 Key 并填入 MW_LEARNERS_KEY 后即成为主来源：官方真人美音 MP3 + IPA 音标 + 浅显英文释义，查不到时回退到有道。"
            ),
            "recommended": bool(mw_live),
        },
        {
            "name": "有道词典发音接口",
            "type": "真人发音 · 美音 / 英音",
            "url": "https://dict.youdao.com/dictvoice?audio=word&type=2",
            "license": "公开页面接口，适合原型验证；正式商用请改用有道智云等授权服务",
            "note": (
                "备用来源：负责英音 UK 以及韦氏没有音频的短语 / 新词；失败时用系统语音兜底。"
                if mw_live
                else "本项目备选来源：按单词实时拉取 MP3 并缓存到本地；失败时用系统语音兜底。"
            ),
            "recommended": not mw_live,
        },
        {
            "name": "Free Dictionary API + Wikimedia Commons",
            "type": "开放词典音频 · 英/美/澳音",
            "url": "https://dictionaryapi.dev/",
            "license": "音频多为 CC BY-SA，需要署名并遵守共享条款",
            "note": "适合作为第三来源，可与有道互为备份；部分单词没有音频。",
            "recommended": False,
        },
        {
            "name": "CC-CEDICT 类开源词典 / CMU 发音词典",
            "type": "离线音素库 · 自建方案",
            "url": "http://www.speech.cs.cmu.edu/cgi-bin/cmudict",
            "license": "CMUdict 为 BSD 风格开源许可",
            "note": "只有音素没有音频，需要配合 TTS 或自建语音库；适合做发音评分基线。",
            "recommended": False,
        },
        {
            "name": "Azure Speech / 讯飞开放平台 / 有道智云 TTS",
            "type": "商用 TTS · 批量预生成",
            "url": "https://azure.microsoft.com/products/ai-services/ai-speech",
            "license": "商业 API，按量计费，授权清晰",
            "note": "上线前推荐：批量预生成重点词音频放入对象存储，稳定且可离线播放。",
            "recommended": False,
        },
    ]


def _word_audio_label(settings) -> str:
    source = settings.word_audio_source
    if source == "none":
        return "已关闭单词发音"
    mw_live = settings.mw_enabled and settings.enable_online_audio and source in {"auto", "mw", "merriam"}
    if mw_live:
        return "韦氏学习者词典官方美音（主）→ 有道发音（备）→ 系统语音兜底" if source == "auto" else "韦氏学习者词典官方美音（本地缓存）+ 系统语音兜底"
    if settings.enable_online_audio and source in {"auto", "youdao"}:
        return "有道词典真人发音（本地缓存）+ 系统语音兜底"
    return "离线语音合成"


def _dict_counts() -> dict:
    settings = get_settings()
    path = settings.dict_sqlite_path
    if not path.exists():
        return {"entries": 0, "phrases": 0, "ready": False}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            entries = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            phrases = conn.execute("SELECT COUNT(*) FROM dict_phrases").fetchone()[0]
        finally:
            conn.close()
        return {"entries": int(entries), "phrases": int(phrases), "ready": True}
    except sqlite3.Error:
        return {"entries": 0, "phrases": 0, "ready": False}


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    return {"status": "ok", "app": settings.app_name, "version": __version__, "time": datetime.now(timezone.utc).isoformat()}


@router.get("/stats")
def stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.services.access import visible_videos_clause

    ready = (
        db.query(Video)
        .filter(Video.status == "ready", visible_videos_clause(user))
        .order_by(Video.created_at.desc())
        .all()
    )
    entries = db.query(WordbookEntry).filter(WordbookEntry.user_id == user.id).all()
    recordings = (
        db.query(WordRecording)
        .join(WordbookEntry, WordbookEntry.id == WordRecording.entry_id)
        .filter(WordbookEntry.user_id == user.id)
        .count()
    )
    completed = (
        db.query(JourneySession)
        .filter(JourneySession.user_id == user.id, JourneySession.status == "completed")
        .all()
    )
    active_count = (
        db.query(JourneySession)
        .filter(JourneySession.user_id == user.id, JourneySession.status == "active")
        .count()
    )
    active = (
        db.query(JourneySession)
        .filter(JourneySession.user_id == user.id, JourneySession.status == "active")
        .order_by(JourneySession.updated_at.desc())
        .first()
    )
    continue_video = None
    continue_session = None
    if active is not None:
        v = db.get(Video, active.video_id)
        if v is not None:
            continue_video = serializers.video_to_dict(v)
            continue_session = serializers.session_to_dict(active)
    if continue_video is None and ready:
        # Prefer the newest demo lesson as the featured starting point.
        demo = next((v for v in ready if v.is_demo), None) or ready[0]
        continue_video = serializers.video_to_dict(demo)
    # 7-day activity
    today = datetime.now(timezone.utc).date()
    counts_by_day: dict[str, int] = {}
    for s in completed:
        if s.completed_at:
            day = s.completed_at.astimezone(timezone.utc).date().isoformat()
            counts_by_day[day] = counts_by_day.get(day, 0) + 1
    labels = ["一", "二", "三", "四", "五", "六", "日"]
    activity = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        activity.append(
            {
                "date": day.isoformat(),
                "label": labels[day.weekday()],
                "count": counts_by_day.get(day.isoformat(), 0),
                "is_today": offset == 0,
            }
        )
    minutes = 0
    for s in completed:
        v = db.get(Video, s.video_id)
        minutes += (v.duration_ms if v else 0) / 60000
    return {
        "videos": len(ready),
        "sentences": sum(v.sentences_count for v in ready),
        "words": sum(v.words_count for v in ready),
        "phrases": sum(v.phrases_count for v in ready),
        "wordbook": {
            "total": len(entries),
            "mastered": sum(1 for e in entries if e.status == "mastered"),
            "learning": sum(1 for e in entries if e.status == "learning"),
            "new": sum(1 for e in entries if e.status == "new"),
            "recordings": recordings,
        },
        "journeys": {"completed": len(completed), "active": active_count, "minutes": round(minutes, 1)},
        "continue_video": continue_video,
        "continue_session": continue_session,
        "activity": activity,
    }


@router.get("/meta")
def meta() -> dict:
    settings = get_settings()
    dict_counts = _dict_counts()
    asr_ready = asr.model_available(settings) and importlib.util.find_spec("faster_whisper") is not None
    return {
        "app": settings.app_name,
        "version": __version__,
        "levels": LEVELS,
        "engines": {
            "asr": {
                "ready": asr_ready,
                "label": f"faster-whisper · {settings.asr_model_size}（本地离线）" if asr_ready else "语音识别模型未就绪（可配置云端 ASR）",
                "model": settings.asr_model_size,
            },
            "dictionary": {
                "ready": dict_counts["ready"],
                "entries": dict_counts["entries"],
                "phrases": dict_counts["phrases"],
                "label": f"内置词库 {dict_counts['entries']} 词（四六级 / 专四专八 / 考研 / 雅思 / 托福 / GRE）",
            },
            "word_audio": {
                "source": settings.word_audio_source,
                "online": settings.enable_online_audio,
                "merriam": settings.mw_enabled,
                "label": _word_audio_label(settings),
            },
            "translation": {
                "provider": settings.translate_provider,
                "ai_configured": settings.ai_enabled,
                "label": (
                    f"AI 大模型（{settings.ai_model}）→ MyMemory → Google 公共接口 → 离线关键词"
                    if settings.ai_enabled
                    else "MyMemory → Google 公共接口 → 离线关键词（未配置 AI）"
                ),
            },
            "summary_eval": {
                "ai_configured": settings.ai_enabled,
                "label": (
                    f"AI 大模型点评（{settings.ai_model}），失败自动回退启发式"
                    if settings.ai_enabled
                    else "启发式评分（关键概念覆盖 + 长度 + 英文表达）"
                ),
            },
            "ffmpeg": media.ffmpeg_available(),
            "yt_dlp": importlib.util.find_spec("yt_dlp") is not None,
            "url_import_enabled": settings.url_import_enabled,
        },
        "upload": {
            "max_video_mb": settings.max_upload_mb,
            "max_subtitle_mb": 10,
            "video_exts": sorted(ingest.VIDEO_EXTENSIONS),
            "subtitle_exts": sorted(ingest.SUBTITLE_EXTENSIONS),
        },
        "audio_library_guide": _audio_guide(settings),
    }


# --------------------------------------------------------------------------- admin: AI model switch
@router.get("/system/ai/config")
def ai_config(_admin: User = Depends(require_admin)) -> dict:
    settings = get_settings()
    return {
        "config": ai_settings.public_config(settings),
        "models": ai_settings.fetch_models(settings),
    }


@router.put("/system/ai/config")
def update_ai_config(payload: dict = Body(...), _admin: User = Depends(require_admin)) -> dict:
    settings = get_settings()
    try:
        config = ai_settings.save_config(
            settings,
            base_url=payload.get("base_url") if "base_url" in payload else None,
            api_key=payload.get("api_key") if "api_key" in payload else None,
            model=payload.get("model") if "model" in payload else None,
            enabled=payload.get("enabled") if "enabled" in payload else None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"config": config, "meta": meta()}


@router.get("/system/ai/models")
def ai_models(refresh: bool = False, _admin: User = Depends(require_admin)) -> dict:
    settings = get_settings()
    return ai_settings.fetch_models(settings, force=refresh)


@router.post("/system/ai/test")
def ai_test(payload: dict = Body(default={}), _admin: User = Depends(require_admin)) -> dict:
    settings = get_settings()
    return ai_settings.test_connection(
        settings,
        base_url=payload.get("base_url") if payload else None,
        api_key=payload.get("api_key") if payload else None,
        model=payload.get("model") if payload else None,
    )
