@echo off
setlocal
cd /d "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -X utf8 check_env.py
set "rc=%errorlevel%"
if not "%~1"=="--quiet" pause
exit /b %rc%
