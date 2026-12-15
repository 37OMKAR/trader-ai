@echo off
REM Starts the API and the dashboard in their own windows, then opens the portal.
cd /d "%~dp0"
start "Trader Pro API" cmd /k start_api.bat
timeout /t 8 /nobreak >nul
start "Trader Pro Dashboard" cmd /k start_web.bat
