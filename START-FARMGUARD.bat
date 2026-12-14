@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Windows project virtual environment is missing.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" start_farmguard_wsl.py
if errorlevel 1 pause
