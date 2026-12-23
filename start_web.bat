@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
echo Stopping any old dashboard on port 3000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Dashboard starting on http://127.0.0.1:3000 (this PC only, log: logs\web.log)
start "" http://127.0.0.1:3000
cd apps\web
call npx next dev -p 3000 -H 127.0.0.1 > ..\..\logs\web.log 2>&1
echo Dashboard stopped with code %errorlevel%
