$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$bin = Join-Path $root 'bin'
if ((Test-Path (Join-Path $bin 'ffmpeg.exe')) -and (Test-Path (Join-Path $bin 'ffprobe.exe'))) {
    & (Join-Path $bin 'ffmpeg.exe') -version
    if ($LASTEXITCODE -eq 0) { exit 0 }
}
Write-Host 'Downloading FFmpeg Essentials for Windows from Gyan.dev...'
Write-Host 'This is a one-time download. The mixer runs offline afterwards.'
$work = Join-Path ([System.IO.Path]::GetTempPath()) ('rvm-ffmpeg-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $zip = Join-Path $work 'ffmpeg.zip'
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip -TimeoutSec 120
    } catch {
        Write-Warning "Gyan.dev download unavailable; trying FFmpeg-Builds on GitHub."
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-gpl-8.1.zip' -OutFile $zip -TimeoutSec 180
    }
    Expand-Archive -LiteralPath $zip -DestinationPath $work
    $ff = Get-ChildItem -LiteralPath $work -Filter ffmpeg.exe -Recurse | Select-Object -First 1
    $fp = Get-ChildItem -LiteralPath $work -Filter ffprobe.exe -Recurse | Select-Object -First 1
    if (-not $ff -or -not $fp) { throw 'FFmpeg files missing from archive.' }
    New-Item -ItemType Directory -Path $bin -Force | Out-Null
    Copy-Item -LiteralPath $ff.FullName -Destination (Join-Path $bin 'ffmpeg.exe') -Force
    Copy-Item -LiteralPath $fp.FullName -Destination (Join-Path $bin 'ffprobe.exe') -Force
    $license = Get-ChildItem -LiteralPath $work -Filter LICENSE -Recurse | Select-Object -First 1
    if ($license) { Copy-Item -LiteralPath $license.FullName -Destination (Join-Path $bin 'FFmpeg-LICENSE.txt') -Force }
    & (Join-Path $bin 'ffmpeg.exe') -version
    if ($LASTEXITCODE -ne 0) { throw 'FFmpeg could not run.' }
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force
}
