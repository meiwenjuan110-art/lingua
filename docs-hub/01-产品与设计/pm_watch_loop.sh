#!/usr/bin/env bash
# LINGUA 产品经理板块 · 每分钟检测 Vikunja 看板变动
# 凭据只从环境变量读取（VIKUNJA_API_TOKEN 或 VIKUNJA_USERNAME + VIKUNJA_PASSWORD）。
# 输出写入 .pm_watch_loop.log；最近一次变动写入 .pm_last_change.json。
set -u
cd "$(dirname "$0")" || exit 1
LOG=".pm_watch_loop.log"
mkdir -p "$(dirname "$LOG")" 2>/dev/null || true
while true; do
  ts=$(date '+%Y-%m-%d %H:%M:%S')
  out=$(python lingua_pm_watch.py check 2>&1)
  rc=$?
  case "$rc" in
    0)  echo "[$ts] $out" >> "$LOG" ;;
    10) echo "[$ts] $out" >> "$LOG" ;;
    *)  echo "[$ts] 检测失败 rc=$rc: $out" >> "$LOG" ;;
  esac
  # 防止日志无限增长：保留最近 2000 行
  if [ -f "$LOG" ]; then
    lines=$(wc -l < "$LOG")
    if [ "$lines" -gt 2000 ]; then
      tail -n 1000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
    fi
  fi
  sleep 60
done
