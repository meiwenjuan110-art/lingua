from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime configuration. All paths default to the project directory."""

    model_config = SettingsConfigDict(env_file=str(PROJECT_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "LINGUA 精听工坊"
    app_env: str = "local"
    data_dir: str = str(PROJECT_ROOT / "data")
    web_dir: str = str(PROJECT_ROOT / "web")

    # Accounts & authentication
    auth_token_days: int = 30
    admin_email: str = "admin@lingua.local"
    admin_password: str = "lingua123456"
    admin_phone: str = ""
    # WeChat mini program login (wx.login -> code2session)
    wechat_app_id: str = ""
    wechat_app_secret: str = ""

    # Video ingestion
    max_upload_mb: int = 2048  # per-file video upload limit (MB); override with MAX_UPLOAD_MB
    sync_jobs: bool = False  # tests set this to true so background work runs inline
    yt_dlp_cookies_file: str = ""
    yt_dlp_proxy: str = ""
    url_import_enabled: bool = True

    # Translation chain: ai -> mymemory -> lexicon fallback
    translate_provider: str = "auto"
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_disabled: bool = False  # runtime switch from the admin page; keeps the model id but pauses AI calls
    translate_timeout_seconds: float = 8.0

    # Local speech recognition (faster-whisper)
    asr_backend: str = "faster-whisper"
    asr_model_dir: str = ""  # default: <data_dir>/models/faster-whisper-base.en
    asr_model_size: str = "base.en"
    # CPU threads used by faster-whisper. Lower it (e.g. 3-4) to keep the web UI / word lookup
    # responsive while a long video is being transcribed; raise it on a dedicated machine.
    asr_cpu_threads: int = 4

    # Word audio library. auto = Merriam-Webster (US, when keys are set) -> Youdao -> local say.
    word_audio_source: str = "auto"  # auto | mw | youdao | none
    enable_online_audio: bool = True
    enable_dictionaryapi_audio: bool = True
    online_audio_timeout_seconds: float = 8.0

    # Neural TTS (Microsoft Edge read-aloud via the `edge-tts` package, no API key / AppCode needed).
    # Accents listed here try neural voice FIRST, then fall back to Youdao / DictionaryAPI / say.
    # Default "uk": British Youdao TTS often blurs word-final /θ/ (wavelength -> "wave link"),
    # while the neural en-GB voice is clearly understood. Set to "" to disable, or "uk,us" for both.
    edge_tts_accents: str = "uk"
    edge_tts_voice_uk: str = "en-GB-RyanNeural"
    edge_tts_voice_us: str = "en-US-GuyNeural"
    edge_tts_timeout_seconds: float = 10.0

    # Merriam-Webster Dictionary API (https://dictionaryapi.com). Learner's Dictionary is the
    # primary source for US audio / IPA / learner-friendly definitions; Collegiate is the fallback.
    mw_learners_key: str = ""
    mw_collegiate_key: str = ""
    mw_timeout_seconds: float = 6.0

    # Dictionary
    dictionary_path: str = ""  # default: <data_dir>/dict/ecdict.sqlite
    youdao_lookup_fallback: bool = True

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir)

    @property
    def media_path(self) -> Path:
        return self.data_path / "media"

    @property
    def web_path(self) -> Path:
        return Path(self.web_dir)

    @property
    def db_path(self) -> Path:
        return self.data_path / "lingua_video.db"

    @property
    def ai_config_path(self) -> Path:
        """Runtime AI settings saved by the admin page (overrides .env without a restart)."""
        return self.data_path / "ai_config.json"

    @property
    def dict_sqlite_path(self) -> Path:
        return Path(self.dictionary_path) if self.dictionary_path else self.data_path / "dict" / "ecdict.sqlite"

    @property
    def asr_model_path(self) -> Path:
        if self.asr_model_dir:
            return Path(self.asr_model_dir)
        return self.data_path / "models" / f"faster-whisper-{self.asr_model_size}"

    @property
    def audio_words_path(self) -> Path:
        return self.media_path / "audio" / "words"

    @property
    def recordings_path(self) -> Path:
        return self.media_path / "recordings"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_base_url and self.ai_api_key and self.ai_model) and not self.ai_disabled

    @property
    def mw_enabled(self) -> bool:
        return bool(self.mw_learners_key or self.mw_collegiate_key)


def apply_ai_override(settings: Settings) -> Settings:
    """Layer runtime AI settings (data/ai_config.json) on top of environment values."""
    path = settings.ai_config_path
    if not path.exists():
        return settings
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return settings
    if not isinstance(data, dict):
        return settings
    base_url = str(data.get("base_url") or "").strip()
    api_key = str(data.get("api_key") or "").strip()
    model = str(data.get("model") or "").strip()
    if base_url:
        settings.ai_base_url = base_url
    if api_key:
        settings.ai_api_key = api_key
    if model:
        settings.ai_model = model
    if "enabled" in data:
        settings.ai_disabled = not bool(data.get("enabled"))
    return settings


@lru_cache
def get_settings() -> Settings:
    return apply_ai_override(Settings())


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()


def ensure_dirs(settings: Settings | None = None) -> None:
    s = settings or get_settings()
    for path in (
        s.data_path,
        s.media_path,
        s.audio_words_path,
        s.recordings_path,
        s.media_path / "uploads",
        s.media_path / "videos",
        s.media_path / "seed",
        s.data_path / "dict",
        s.data_path / "seed",
    ):
        path.mkdir(parents=True, exist_ok=True)


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
