@echo off
REM Chat with Hermes (CEO agent) in this window. Trader Pro API must be running (start_api.bat).
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\hermes\bin\hermes.cmd" set "PATH=%LOCALAPPDATA%\hermes\bin;%PATH%"
hermes
