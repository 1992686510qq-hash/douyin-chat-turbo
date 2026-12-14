#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PID_FILE="$DIR/.server.pid"
STOPPED=0

if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
    STOPPED=1
    echo "[+] 已停止服务 (PID $PID)"
  fi
  rm -f "$PID_FILE"
fi

if [ "$STOPPED" -eq 0 ] && command -v lsof >/dev/null 2>&1; then
  PIDS="$(lsof -tiTCP:8000 -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$PIDS" ]; then
    for p in $PIDS; do
      kill "$p" 2>/dev/null || true
      echo "[+] 已停止监听 8000 端口的进程 (PID $p)"
    done
    STOPPED=1
  fi
fi

if [ "$STOPPED" -eq 0 ]; then
  echo "[*] 当前没有运行中的本地服务。"
fi
