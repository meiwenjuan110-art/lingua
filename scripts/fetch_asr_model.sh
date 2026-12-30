#!/usr/bin/env bash
# Download the CTranslate2-converted Whisper base.en model from ModelScope (no HuggingFace access needed).
set -euo pipefail
cd "$(dirname "$0")/.."

REPO="Systran/faster-whisper-base.en"
DEST="data/models/faster-whisper-base.en"
BASE="https://www.modelscope.cn/models/${REPO}/resolve/master"
mkdir -p "$DEST"

for file in config.json tokenizer.json vocabulary.txt model.bin; do
  echo "downloading ${file}..."
  curl -fL --retry 3 -o "${DEST}/${file}" "${BASE}/${file}"
done
ls -lh "$DEST"
echo "Whisper model ready at ${DEST}"
