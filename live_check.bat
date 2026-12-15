@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
call .venv\Scripts\activate.bat
python scripts\live_check.py > logs\live_check.log 2>&1
type logs\live_check.log
pause
