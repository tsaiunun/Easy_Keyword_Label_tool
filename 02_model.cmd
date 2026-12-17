@echo off
setlocal
cd /d "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -X utf8 download_model.py || goto fail
echo Model verified. Next: 03_check.cmd
exit /b 0
:fail
echo Model setup failed. Run 01_setup.cmd first and check network access.
pause
exit /b 1
