#!/usr/bin/env bash
# 启动 LINGUA 精听工坊（FastAPI 后端 + 静态前端）。
set -euo pipefail
cd "$(dirname "$0")"

# 如果从 WorkBuddy 等沙箱环境启动，清掉注入的 PYTHONPATH，避免文件读取经过会过期的沙箱代理。
unset PYTHONPATH

if [ ! -d ".venv" ]; then
  echo "未找到 .venv，请先执行："
  echo "  python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8010}"

if [ ! -f "data/dict/ecdict.sqlite" ]; then
  echo "[setup] 词典不存在，正在从内置词书重建..."
  .venv/bin/python scripts/build_dictionary.py
fi

if [ ! -f "data/models/faster-whisper-base.en/model.bin" ]; then
  echo "[setup] 本地 Whisper 模型不存在，正在下载（ModelScope，约 138 MB）..."
  bash scripts/fetch_asr_model.sh || echo "[warn] 模型下载失败：无字幕视频听写会不可用，其余功能不受影响。"
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[warn] 未检测到 ffmpeg，请先安装（macOS: brew install ffmpeg），否则无法转码与逐句切片。"
fi

echo "LINGUA 精听工坊 正在启动： http://${HOST}:${PORT}"
echo "API 文档： http://${HOST}:${PORT}/api/docs"
exec .venv/bin/uvicorn app.main:app --host "${HOST}" --port "${PORT}"
