@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" goto install
if defined PYTHON_EXE (
  "%PYTHON_EXE%" -m venv .venv || goto fail
) else (
  py -3.12 -m venv .venv || python -m venv .venv || goto fail
)
:install
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt || goto fail
echo Ready. Next: 02_model.cmd
exit /b 0
:fail
echo Setup failed. Use 64-bit Python 3.12. See README.md.
pause
exit /b 1
