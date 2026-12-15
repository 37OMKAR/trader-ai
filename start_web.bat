@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
echo Stopping any old dashboard on port 3000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Dashboard starting on http://localhost:3000  (log: logs\web.log)
start "" http://localhost:3000
call npm run dev:web >> logs\web.log 2>&1
