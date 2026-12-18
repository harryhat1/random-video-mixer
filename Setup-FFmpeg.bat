@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-FFmpeg.ps1"
if errorlevel 1 (
  echo FFmpeg setup failed. See the error above.
  pause
  exit /b 1
)
echo FFmpeg is ready. You may open RandomVideoMixer.exe.
pause
