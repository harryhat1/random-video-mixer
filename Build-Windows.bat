@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build-windows.ps1"
if errorlevel 1 (
  echo Build failed. See errors above.
  pause
  exit /b 1
)
echo Build ready in dist\RandomVideoMixer
pause
