@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo [*] 正在停止监听 127.0.0.1:8000 的本地服务...
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue; if ($c) { $pids = $c.OwningProcess | Select-Object -Unique; foreach ($p in $pids) { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue; Write-Host ('[+] 已停止进程 PID ' + $p) } } else { Write-Host '[*] 端口 8000 当前没有运行中的服务。' }"
pause
