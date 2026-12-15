@echo off
REM Trader Pro - one-time setup on Windows
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r apps\api\requirements.txt
if not exist .env copy .env.example .env
where npm >nul 2>nul && (call npm install) || echo Node.js not found - install it from https://nodejs.org to run the dashboard.
echo.
echo Setup done. Put your LONGCAT_API_KEY in .env, then run: python scripts\live_check.py
pause
