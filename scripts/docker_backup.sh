#!/usr/bin/env bash
# Backup runtime data (consistent SQLite snapshot + uploaded/generated videos + recordings
# + ai_config + cache) from the running Docker Compose service into a tar.gz archive.
# Built-in assets (dictionary, 19k word audio, Whisper model, demo lessons) come with the image
# and are not duplicated in the archive.
set -euo pipefail
cd "$(dirname "$0")/.."

OUT_DIR="${1:-backups}"
mkdir -p "$OUT_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$OUT_DIR/lingua-video-data-$STAMP.tar.gz"

if ! docker compose ps --status running --services 2>/dev/null | grep -qx "lingua-video"; then
  echo "容器 lingua-video 未运行，请先执行：docker compose up -d" >&2
  exit 1
fi

echo "正在生成数据库一致性快照并打包数据..."
docker compose exec -T lingua-video python - <<'PY' > "$OUT"
import pathlib, sqlite3, sys, tarfile

base = pathlib.Path("/app/data")
backup_db = base / ".backup" / "lingua_video.db"
backup_db.parent.mkdir(parents=True, exist_ok=True)
src = base / "lingua_video.db"
if src.exists():
    if backup_db.exists():
        backup_db.unlink()
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(backup_db))
    s.backup(d)
    d.close()
    s.close()

paths = [
    ".backup/lingua_video.db",
    "media/uploads",
    "media/videos",
    "media/recordings",
    "ai_config.json",
    "cache",
]
with tarfile.open(fileobj=sys.stdout.buffer, mode="w:gz") as tf:
    for rel in paths:
        p = base / rel
        if p.exists():
            tf.add(p, arcname=rel)
PY
docker compose exec -T lingua-video rm -rf /app/data/.backup
echo "已备份到：$OUT"
