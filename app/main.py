from __future__ import annotations

import hashlib
import logging
import mimetypes
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import ensure_dirs, get_settings

# 纯音频切片 .m4a：Windows 注册表常把 .m4a 识别为 application/octet-stream，显式声明为 audio/mp4
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("audio/mp4", ".mp4a")
from app.db import init_db
from app.routers import analytics as analytics_router
from app.routers import audio as audio_router
from app.routers import auth as auth_router
from app.routers import batch as batch_router
from app.routers import contents as contents_router
from app.routers import digests as digests_router
from app.routers import journey as journey_router
from app.routers import practice as practice_router
from app.routers import review as review_router
from app.routers import subscriptions as subscriptions_router
from app.routers import tutor as tutor_router
from app.routers import system as system_router
from app.routers import videos as video_router
from app.routers import wordbook as wordbook_router
from app.routers import words as words_router
from app.services.recovery import recover_pending_jobs
from app.services import rich_word
from app.services.seed import seed_demo_videos

logger = logging.getLogger("lingua")


_COMPRESSIBLE_PREFIXES = ("/api/", "/assets/")


class _ApiGZipMiddleware:
    """GZip JSON API responses and text-like front-end assets (CSS / JS / JSON / SVG).

    Media files (``/media/`` Range video/audio streams and 206 partial responses) never reach the
    gzip responder, so byte-range playback is untouched. Starlette's GZipMiddleware itself skips
    206 responses, already-encoded bodies, non-text media types and bodies below ``minimum_size``.
    """

    def __init__(self, app, minimum_size: int = 1024):
        self.app = app
        self._gzip = GZipMiddleware(app, minimum_size=minimum_size, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and str(scope.get("path", "")).startswith(_COMPRESSIBLE_PREFIXES):
            await self._gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class _NoCacheStaticFiles(StaticFiles):
    """Serve local front-end assets with revalidation so updates show up without a hard refresh."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


class _ImmutableStaticFiles(_NoCacheStaticFiles):
    """Versioned asset URLs (``/assets/v/<current fingerprint>/...``) never change content, so
    browsers and shared caches may keep them for a year without revalidation."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


class _ProtectedMediaStaticFiles(StaticFiles):
    """Static media with per-user access control for private videos / clips / recordings.

    Public assets (seed demo lessons, shared dictionary word audio) stay accessible. Private paths
    require a valid session token (Authorization Bearer, HttpOnly cookie, or ?access_token= for
    mobile/mini-program media elements) and ownership checks.
    """

    async def get_response(self, path, scope):
        from app.db import get_session_factory
        from app.deps import token_from_headers
        from app.services import auth_service, media_access

        is_public = media_access.is_public_media(path)
        share_cover = False
        if not is_public:
            request = Request(scope)
            token = token_from_headers(request.headers, request.query_params, allow_query=True)
            db = get_session_factory()()
            try:
                # 公开分享课程的封面（仅 cover.jpg）允许匿名访客访问，与 /api/v1/share/lesson/{id} 口径一致；
                # 课程视频 / 切片 / 字幕等私有资源仍走下面的登录 + 所有权校验。
                if media_access.is_public_share_cover(db, path):
                    is_public = True
                    share_cover = True
                else:
                    if not token:
                        return JSONResponse({"detail": "请先登录"}, status_code=401)
                    user = auth_service.user_from_token(db, token)
                    if user is None:
                        return JSONResponse({"detail": "登录已失效，请重新登录"}, status_code=401)
                    if not media_access.can_access_media(db, user, path):
                        return JSONResponse({"detail": "文件不存在或无权访问"}, status_code=404)
            finally:
                db.close()
        response = await super().get_response(path, scope)
        # 私有媒体（用户上传课程 / 切片 / 录音）必须用 private：Cloudflare 等共享缓存会忽略 Cookie，
        # 若按 .mp4 扩展名缓存就会把私有切片发给没登录的人（曾实测无 cookie 返回 200 HIT）。
        # 用 private 后只有浏览器本地缓存（同一用户重听切片、重播句子几乎零等待），CDN 不缓存。
        # 句子切片/单词音频可能被重新生成覆盖（字幕编辑后重切片、重新合成），因此保留 1 天
        # 普通 max-age（允许浏览器/私有缓存复用，重听几乎零等待）；只对确定不会变的路径加
        # immutable。Cloudflare 只对 public 素材缓存，私有仍 private（同用户浏览器本地缓存）。
        if is_public:
            # 分享封面可能在课程撤回公开后失效，给较短的公共缓存时间；演示素材/共享音频仍缓存 1 天。
            response.headers["Cache-Control"] = "public, max-age=600" if share_cover else "public, max-age=86400"
        else:
            response.headers["Cache-Control"] = "private, max-age=86400"
        return response


def _compute_assets_version(assets_dir: Path) -> str:
    """Short fingerprint of web/assets so a deploy changes every JS/CSS URL.

    Cloudflare rewrites origin ``Cache-Control: no-cache`` to ``max-age=14400`` for static assets,
    so browsers may keep old JS for hours. Versioned URLs (``/assets/v/<fingerprint>/...``) make
    every release a fresh URL, and relative ES-module imports inherit the version automatically.
    Fingerprints ``(relative path, mtime_ns, size)`` instead of hashing every file's bytes: it is
    computed per request (1s throttle) and still changes on bind-mounted hot edits without restart.
    """
    h = hashlib.sha256()
    try:
        for p in sorted(assets_dir.rglob("*"), key=lambda x: str(x.relative_to(assets_dir))):
            if p.is_file():
                h.update(str(p.relative_to(assets_dir)).encode("utf-8"))
                h.update(b"\0")
                try:
                    st = p.stat()
                    h.update(f"{st.st_mtime_ns}:{st.st_size}".encode("ascii"))
                except OSError:
                    pass
                h.update(b"\0")
    except OSError:
        pass
    return h.hexdigest()[:12]


def _warm_request_caches() -> None:
    """Populate one-time process caches (CMU index, lexicon, collocations, audio stats) in the
    background right after startup, so the first journey / wordbook request is not slow."""
    try:
        from app.services import confusables

        confusables.ipa_for("warmup")
        confusables.ipa_for_text("on purpose")
        confusables.for_word("example")
    except Exception:
        logger.debug("confusables warmup failed", exc_info=True)
    try:
        from app.db import get_session_factory
        from app.models import JourneySession
        from app.services import journey as journey_service

        db = get_session_factory()()
        try:
            session = db.query(JourneySession).order_by(JourneySession.updated_at.desc()).first()
            if session is not None:
                journey_service.serialize_state(db, session)
        finally:
            db.close()
    except Exception:
        logger.debug("journey warmup failed", exc_info=True)


def create_app() -> FastAPI:
    settings = get_settings()
    ensure_dirs(settings)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs full request URLs at INFO, which would leak API keys (Merriam-Webster ?key=...).
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        try:
            moved = rich_word.migrate_json_cache_to_db()
            if moved:
                logger.info("migrated %s cached word details into SQLite", moved)
        except Exception:
            logger.exception("migrating word detail cache failed")
        try:
            seeded = seed_demo_videos(settings)
            if seeded:
                logger.info("seeded %s demo lessons", seeded)
        except Exception:
            logger.exception("demo seeding failed")
        try:
            from app.services import difficulty as difficulty_service

            updated = difficulty_service.sync_difficulty_columns()
            if updated:
                logger.info("synced difficulty columns for %s videos", updated)
        except Exception:
            logger.exception("syncing difficulty columns failed")
        try:
            resumed = recover_pending_jobs(settings)
            if resumed.get("batches") or resumed.get("videos"):
                logger.info("resumed interrupted jobs: %s", resumed)
        except Exception:
            logger.exception("resuming interrupted jobs failed")
        # Warm one-time caches in the background (never blocks startup / health checks).
        threading.Thread(target=_warm_request_caches, name="lingua-warmup", daemon=True).start()
        try:
            from app.services import digest_scheduler

            digest_scheduler.start_digest_scheduler()
        except Exception:
            logger.exception("starting digest scheduler failed")
        yield

    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "英语精听工具后端：视频上传 / B站·YouTube 导入、字幕生成与翻译、四六级重点词汇与短语、"
            "逐句切片、单词语音库、单词本与录音、听力考试与背诵循环、无字幕精听旅程、批量生成。"
        ),
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(_ApiGZipMiddleware, minimum_size=1024)

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p not in {"body", "query", "path"})
        message = first.get("msg", "请求参数不正确")
        detail = f"请求参数校验失败：{loc + ' ' if loc else ''}{message}"
        return JSONResponse(status_code=422, content={"detail": detail, "error": {"code": "VALIDATION_ERROR", "message": detail}})

    prefix = "/api/v1"
    application.include_router(system_router.router, prefix=prefix)
    application.include_router(auth_router.router, prefix=prefix)
    # analytics_router defines static routes under /videos (e.g. /videos/search) and must be
    # registered BEFORE video_router whose /videos/{video_id} path parameter would shadow them.
    application.include_router(analytics_router.router, prefix=prefix)
    application.include_router(video_router.router, prefix=prefix)
    application.include_router(journey_router.router, prefix=prefix)
    application.include_router(wordbook_router.router, prefix=prefix)
    application.include_router(audio_router.router, prefix=prefix)
    application.include_router(batch_router.router, prefix=prefix)
    application.include_router(words_router.router, prefix=prefix)
    application.include_router(review_router.router, prefix=prefix)
    application.include_router(tutor_router.router, prefix=prefix)
    application.include_router(subscriptions_router.router, prefix=prefix)
    application.include_router(contents_router.router, prefix=prefix)
    application.include_router(digests_router.router, prefix=prefix)
    application.include_router(practice_router.router, prefix=prefix)

    # Static media (videos, clips, thumbnails, word audio, recordings)
    settings.media_path.mkdir(parents=True, exist_ok=True)
    application.mount("/media", _ProtectedMediaStaticFiles(directory=str(settings.media_path)), name="media")

    web_dir = settings.web_path
    assets_dir = web_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    versioned_assets = _NoCacheStaticFiles(directory=str(assets_dir))
    immutable_assets = _ImmutableStaticFiles(directory=str(assets_dir))
    # 按请求计算内容指纹（1 秒内复用），这样热更新前端文件无需重启容器即可让浏览器换 URL。
    _version_cache = {"value": "", "at": 0.0}

    def _current_assets_version() -> str:
        now = time.monotonic()
        if not _version_cache["value"] or now - _version_cache["at"] >= 1.0:
            _version_cache["value"] = _compute_assets_version(assets_dir)
            _version_cache["at"] = now
        return _version_cache["value"]

    def _index_response():
        index_file = web_dir / "index.html"
        if not index_file.exists():
            return JSONResponse({"message": "LINGUA 精听工坊 API 正在运行，前端文件尚未构建。", "docs": "/api/docs"})
        html = index_file.read_text(encoding="utf-8")
        html = html.replace('"/assets/', f'"/assets/v/{_current_assets_version()}/')
        return Response(
            html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store, max-age=0"}
        )

    # 注册顺序很重要：带版本号的静态资源路由要在 /assets 挂载之前，否则会被 Mount 拦截。
    @application.get("/assets/v/{version}/{asset_path:path}", include_in_schema=False)
    async def versioned_asset(version: str, asset_path: str, request: Request):
        # 只有与当前指纹一致的版本号才可长期强缓存（immutable）；旧版本/伪造版本回退到协商缓存。
        files = immutable_assets if version == _current_assets_version() else versioned_assets
        return await files.get_response(asset_path, request.scope)

    application.mount("/assets", _NoCacheStaticFiles(directory=str(assets_dir)), name="assets")

    @application.get("/", include_in_schema=False)
    def index():
        return _index_response()

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon():
        ico = web_dir / "favicon.svg"
        if ico.exists():
            return FileResponse(ico, media_type="image/svg+xml")
        return JSONResponse({}, status_code=204)

    @application.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "media/", "assets/")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        candidate = web_dir / full_path
        if candidate.is_file():
            return FileResponse(candidate)
        if (web_dir / "index.html").exists():
            return _index_response()
        return JSONResponse({"detail": "Not Found"}, status_code=404)

    return application


app = create_app()
