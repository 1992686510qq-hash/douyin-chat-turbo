@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "PYTHONUTF8=1"

echo ==================================================
echo   Douyin Chat Turbo - Windows 一键启动
echo ==================================================
echo.

:: 1. 查找 Python 3.10+
set "PY_CMD="
for %%P in ("py -3" "python" "python3") do (
    if not defined PY_CMD (
        %%~P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if !errorlevel! equ 0 set "PY_CMD=%%~P"
    )
)

if not defined PY_CMD (
    echo [错误] 未检测到 Python 3.10 或更高版本。
    echo 请先安装 Python 3.10+（安装时勾选 "Add Python to PATH"）：
    echo   https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

:: 2. 首次初始化虚拟环境与依赖（已内置前端 dist，无需 Node.js）
if not exist "venv\Scripts\python.exe" (
    echo [*] 首次运行：正在创建 Python 虚拟环境...
    %PY_CMD% -m venv venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
)

if not exist "venv\.deps_installed" (
    echo [*] 首次运行：正在安装 Python 依赖（约 30-60 秒）...
    "venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
    "venv\Scripts\python.exe" -m pip install --prefer-binary -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络后重试。
        pause
        exit /b 1
    )
    echo [*] 正在准备 Playwright Chromium（仅首次扫码登录需要）...
    "venv\Scripts\python.exe" -m playwright install chromium
    echo ok > "venv\.deps_installed"
)

:: 3. 检测端口 8000 是否已启动
"venv\Scripts\python.exe" -c "import urllib.request; opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); opener.open('http://127.0.0.1:8000/api/stats', timeout=2)" >nul 2>&1
if %errorlevel% equ 0 (
    echo [+] 服务已在 http://127.0.0.1:8000 运行，直接打开浏览器...
    start "" "http://127.0.0.1:8000"
    exit /b 0
)

:: 4. 延迟 2 秒后自动打开浏览器，并在当前窗口运行服务
echo [+] 正在启动服务：
echo     聊天浏览器: http://127.0.0.1:8000
echo     Web控制面板: http://127.0.0.1:8000/panel
echo     按 Ctrl+C 或运行 stop.bat 停止服务
echo.
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8000"
"venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
