@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
echo Dashboard starting on http://127.0.0.1:3000 (this PC only)
cd apps\web
call npx next dev -p 3000 -H 127.0.0.1 > ..\..\logs\web_local.log 2>&1
echo Dashboard stopped with code %errorlevel%
