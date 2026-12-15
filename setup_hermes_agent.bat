@echo off
REM Connects the real Nous Research Hermes Agent to Trader Pro (brain = LongCat 2.5).
cd /d "%~dp0"
where hermes >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\hermes\bin\hermes.cmd" (
    set "PATH=%LOCALAPPDATA%\hermes\bin;%PATH%"
  ) else (
    echo Hermes Agent is not installed yet.
    echo It will be installed with the official installer from hermes-agent.nousresearch.com
    choice /M "Install Hermes Agent now"
    if errorlevel 2 exit /b 1
    powershell -NoProfile -ExecutionPolicy Bypass -Command "iex (irm https://hermes-agent.nousresearch.com/install.ps1)"
    set "PATH=%LOCALAPPDATA%\hermes\bin;%PATH%"
  )
)
call .venv\Scripts\activate.bat
python -m pip install -q "mcp>=1.9,<2" pyyaml
python hermes\setup_hermes.py
pause
