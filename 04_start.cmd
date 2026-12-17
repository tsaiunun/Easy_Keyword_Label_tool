@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Run 01_setup.cmd first.
  pause
  exit /b 1
)
echo ---- %date% %time% ---- >>"player.log"
".venv\Scripts\python.exe" -X utf8 app.py %* 2>>"player.log"
if errorlevel 1 (
  echo See "%~dp0player.log" for details.
  pause
  exit /b 1
)
