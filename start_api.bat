@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
call .venv\Scripts\activate.bat
echo Stopping any old API on port 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Checking Python packages...
python -m pip install -q -r apps\api\requirements.txt >> logs\api.log 2>&1
echo API running on http://127.0.0.1:8000  (auto-reloads when code changes; log: logs\api.log)
python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 5 --reload --reload-dir agents --reload-dir apps --reload-dir packages --reload-dir services >> logs\api.log 2>&1
