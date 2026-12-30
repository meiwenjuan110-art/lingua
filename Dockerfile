# LINGUA 精听工坊 — runtime-only image (Python + system tools + pip deps).
# Project files (app/, web/, data/, .env) are bind-mounted at /app at runtime, so updating
# code, dictionary, models, audio, uploaded videos or SQLite data never requires an image rebuild.
# Build (x86 for most servers / Windows Docker Desktop):
#   docker buildx build --platform linux/amd64 -t lingua-video:runtime --load .
ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/app/data \
    DICTIONARY_PATH=/app/data/dict/ecdict.sqlite \
    HOST=0.0.0.0 \
    PORT=8010 \
    TZ=Asia/Shanghai

WORKDIR /app

# PyPI mirror for faster / more reliable builds (override with --build-arg PIP_INDEX_URL=...)
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/

# ffmpeg/ffprobe: transcode + sentence clipping; libgomp1: ctranslate2 (faster-whisper CPU);
# espeak-ng: offline TTS fallback on Linux (macOS `say` is unavailable in the container);
# curl: container healthcheck.
# Use Aliyun Debian mirror inside the image build (faster and more reliable from mainland China).
RUN if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
      sed -i -e 's|http://deb.debian.org|https://mirrors.aliyun.com|g' \
             -e 's|http://security.debian.org|https://mirrors.aliyun.com|g' \
             /etc/apt/sources.list.d/debian.sources; \
    fi \
    && if [ -f /etc/apt/sources.list ]; then \
      sed -i -e 's|http://deb.debian.org|https://mirrors.aliyun.com|g' \
             -e 's|http://security.debian.org|https://mirrors.aliyun.com|g' \
             /etc/apt/sources.list; \
    fi \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg libgomp1 espeak-ng curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-runtime.txt /tmp/requirements-runtime.txt
RUN pip install --no-cache-dir -i "${PIP_INDEX_URL}" -r /tmp/requirements-runtime.txt \
    && rm -f /tmp/requirements-runtime.txt

EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=5 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/api/v1/health" || exit 1

# exec keeps uvicorn as PID 1 so `docker stop` / signals shut down cleanly.
CMD ["sh", "-c", "exec uvicorn app.main:app --host ${HOST} --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
