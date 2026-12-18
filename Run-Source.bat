@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.12 from python.org, or use the portable release.
  pause
  exit /b 1
)
py -3 main.py
if errorlevel 1 pause
