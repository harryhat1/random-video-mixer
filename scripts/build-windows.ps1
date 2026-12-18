param([string]$Python = 'py')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
function Assert-LastExit { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
& $Python -m pip install -r requirements-build.txt
Assert-LastExit
& $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name RandomVideoMixer --collect-all tkinterdnd2 main.py
Assert-LastExit
$dest = 'dist/RandomVideoMixer'
Copy-Item README.md,THIRD_PARTY_NOTICES.md,Setup-FFmpeg.bat,Setup-FFmpeg.ps1 -Destination $dest -Force
Write-Host "Ready: $dest/RandomVideoMixer.exe"
