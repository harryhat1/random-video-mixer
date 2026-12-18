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
$smoke = Join-Path (Resolve-Path $dest).Path 'gui-smoke.txt'
if (Test-Path -LiteralPath $smoke) { Remove-Item -LiteralPath $smoke }
$exe = Join-Path (Resolve-Path $dest).Path 'RandomVideoMixer.exe'
$proc = Start-Process -FilePath $exe -ArgumentList @('--smoke-test', ('"' + $smoke + '"')) -PassThru
if (-not $proc.WaitForExit(60000)) {
    $proc.Kill()
    throw 'GUI startup smoke test timed out.'
}
if (Test-Path -LiteralPath $smoke) { Get-Content -LiteralPath $smoke }
if ($proc.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $smoke) -or -not ((Get-Content -LiteralPath $smoke -Raw).StartsWith('PASS:'))) {
    throw "Packaged GUI startup smoke test failed."
}
Remove-Item -LiteralPath $smoke
Write-Host "Ready: $dest/RandomVideoMixer.exe"
