param([string]$Python = 'py')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
function Assert-LastExit { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
& $Python -m pip install -r requirements-build.txt
Assert-LastExit
& $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name RandomVideoMixer main.py
Assert-LastExit
$dest = 'dist/RandomVideoMixer'
Copy-Item README.md,THIRD_PARTY_NOTICES.md,Setup-FFmpeg.bat,Setup-FFmpeg.ps1 -Destination $dest -Force
# PySide6 and Qt are dynamically linked. Include the licenses distributed with the wheels.
& $Python -c "import pathlib, importlib.metadata as m, shutil; target=pathlib.Path('dist/RandomVideoMixer/licenses'); target.mkdir(exist_ok=True); [(shutil.copy2(d.locate_file(p), target/(name+'-'+p.name))) for name in ('PySide6-Essentials','shiboken6') for d in (m.distribution(name),) for p in (d.files or []) if ('license' in p.name.lower() or 'copying' in p.name.lower()) and d.locate_file(p).is_file()]"
Assert-LastExit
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
$preview = [System.IO.Path]::ChangeExtension($smoke,'.png')
if (Test-Path -LiteralPath $preview) {
    Copy-Item -LiteralPath $preview -Destination 'dist/GUI-preview.png' -Force
    Remove-Item -LiteralPath $preview
}
Remove-Item -LiteralPath $smoke
$previewNoMusic = Join-Path (Resolve-Path $dest).Path "gui-smoke-no-music.png"
if (Test-Path -LiteralPath $previewNoMusic) { Remove-Item -LiteralPath $previewNoMusic }
Write-Host "Ready: $dest/RandomVideoMixer.exe"
