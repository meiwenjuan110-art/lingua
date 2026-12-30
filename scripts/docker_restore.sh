#!/usr/bin/env bash
# Restore a backup archive created by scripts/docker_backup.sh into the Docker volume.
set -euo pipefail
cd "$(dirname "$0")/.."

TAR="${1:-}"
if [ -z "$TAR" ] || [ ! -f "$TAR" ]; then
  echo "用法：scripts/docker_restore.sh backups/lingua-video-data-YYYYMMDD-HHMMSS.tar.gz" >&2
  exit 1
fi
ABS="$(cd "$(dirname "$TAR")" && pwd)/$(basename "$TAR")"

echo "停止服务并恢复数据：$ABS"
docker compose stop lingua-video || true
docker compose run --rm --no-deps -T \
  -v "$ABS:/restore/backup.tar.gz:ro" \
  --entrypoint sh lingua-video -c '
    set -e
    rm -f /app/data/lingua_video.db /app/data/lingua_video.db-wal /app/data/lingua_video.db-shm
    tar xzf /restore/backup.tar.gz -C /app/data
    if [ -f /app/data/.backup/lingua_video.db ]; then
      mv /app/data/.backup/lingua_video.db /app/data/lingua_video.db
      rm -rf /app/data/.backup
    fi
    rm -f /app/data/lingua_video.db-wal /app/data/lingua_video.db-shm
  '
docker compose up -d lingua-video
echo "恢复完成，服务已重新启动。"
