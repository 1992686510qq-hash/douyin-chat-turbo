#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
export PYTHONUTF8=1

if [ ! -x "$DIR/venv/bin/python3" ]; then
  echo "[*] 请先双击运行 start.command 完成首次环境初始化。"
  read -r -p "按回车键退出..."
  exit 1
fi

echo "[*] 正在打开浏览器扫码登录抖音..."
"$DIR/venv/bin/python3" "$DIR/login.py"
read -r -p "登录流程结束，按回车键关闭窗口..."
