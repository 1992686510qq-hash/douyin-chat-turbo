#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"
export PYTHONUTF8=1

echo "=================================================="
echo "  Douyin Chat Turbo - macOS 一键启动"
echo "=================================================="
echo ""

# 1. 查找 Python 3.10+
PY_BIN=""
for cand in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
      PY_BIN="$(command -v "$cand")"
      break
    fi
  fi
done

if [ -z "$PY_BIN" ]; then
  echo "[错误] 未检测到 Python 3.10 或更高版本。"
  echo "请通过以下任一方式安装 Python 3.10+ 后重试："
  echo "  方式 1（Homebrew）：brew install python"
  echo "  方式 2（官网安装包）：https://www.python.org/downloads/macos/"
  read -r -p "按回车键退出..."
  exit 1
fi

# 2. 首次初始化虚拟环境与依赖（已内置前端 dist，无需 Node.js）
if [ ! -x "$DIR/venv/bin/python3" ]; then
  echo "[*] 首次运行：正在创建 Python 虚拟环境..."
  "$PY_BIN" -m venv "$DIR/venv"
fi

if [ ! -f "$DIR/venv/.deps_installed" ]; then
  echo "[*] 首次运行：正在安装 Python 依赖（约 30-60 秒）..."
  "$DIR/venv/bin/python3" -m pip install --upgrade pip --quiet
  "$DIR/venv/bin/python3" -m pip install --prefer-binary -r "$DIR/requirements.txt"
  echo "[*] 正在准备 Playwright Chromium（仅首次扫码登录需要）..."
  "$DIR/venv/bin/python3" -m playwright install chromium
  echo "ok" > "$DIR/venv/.deps_installed"
fi

# 3. 检测端口 8000 是否已运行
if "$DIR/venv/bin/python3" -c "import urllib.request; opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); opener.open('http://127.0.0.1:8000/api/stats', timeout=2)" >/dev/null 2>&1; then
  echo "[+] 服务已在 http://127.0.0.1:8000 运行，直接打开浏览器..."
  open "http://127.0.0.1:8000"
  exit 0
fi

# 4. 后台启动服务并等待就绪
nohup "$DIR/venv/bin/python3" -m uvicorn backend.main:app \
  --host 127.0.0.1 --port 8000 \
  > "$DIR/.server.log" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$DIR/.server.pid"

READY=0
for _ in $(seq 1 20); do
  if "$DIR/venv/bin/python3" -c "import urllib.request; opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); opener.open('http://127.0.0.1:8000/api/stats', timeout=1)" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 0.5
done

if [ "$READY" -eq 1 ]; then
  echo "[+] 服务已启动 (PID $SERVER_PID)"
  echo "    聊天浏览器: http://127.0.0.1:8000"
  echo "    Web控制面板: http://127.0.0.1:8000/panel"
  echo "    如需关闭，请双击 stop.command"
  open "http://127.0.0.1:8000"
else
  echo "[错误] 服务启动失败，请查看日志：$DIR/.server.log"
  tail -n 20 "$DIR/.server.log" || true
  read -r -p "按回车键退出..."
  exit 1
fi
