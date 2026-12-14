@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

if not exist "venv\Scripts\python.exe" (
    echo [*] 请先双击运行 start.bat 完成首次环境初始化。
    pause
    exit /b 1
)

echo [*] 正在打开浏览器扫码登录抖音...
"venv\Scripts\python.exe" login.py
echo.
pause
