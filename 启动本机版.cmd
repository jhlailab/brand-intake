@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please follow README.md to install the Python environment first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m brand_intake.local
if errorlevel 1 echo See README.md for setup instructions.
pause
