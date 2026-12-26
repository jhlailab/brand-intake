@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m brand_intake.web --stop
if errorlevel 1 pause
