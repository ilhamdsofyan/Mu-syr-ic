# Downloads the pinned LGPL FFmpeg build (BtbN, linked from ffmpeg.org) and installs ffmpeg.exe as a Tauri
# external binary. Fails closed when the published file no longer matches the reviewed SHA-256: BtbN's
# "latest" release is rolling, so a new hash needs a new review before it is accepted here.
$ErrorActionPreference = "Stop"
$Url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-win64-lgpl-9.1.zip"
$Sha256 = "a7ea5d2422bd625cdbc9234bd8c5c84ad57dd7aec064bb07aeeafe6ef05d89ea"  # reviewed 2026-12-11
$Root = "ffmpeg-n9.1-latest-win64-lgpl-9.1/"

$desktop = Split-Path -Parent $PSScriptRoot
$triple = (& rustc --print host-tuple).Trim()
$binDest = Join-Path $desktop "src-tauri\binaries\ffmpeg-$triple.exe"
$licDest = Join-Path $desktop "src-tauri\licenses\FFMPEG-LICENSE.txt"
if ((Test-Path $binDest) -and (Test-Path $licDest)) { Write-Host "Already present: $binDest"; exit 0 }

$zip = Join-Path ([IO.Path]::GetTempPath()) ("ffmpeg-" + [guid]::NewGuid() + ".zip")
try {
    Invoke-WebRequest -Uri $Url -OutFile $zip -UseBasicParsing
    $actual = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLowerInvariant()
    if ($actual -ne $Sha256) { throw "SHA-256 mismatch: expected $Sha256, got $actual. Review the new build before updating the pin." }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        New-Item -ItemType Directory -Force (Split-Path $binDest), (Split-Path $licDest) | Out-Null
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry($Root + "bin/ffmpeg.exe"), $binDest, $false)
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry($Root + "LICENSE.txt"), $licDest, $false)
    } finally { $archive.Dispose() }
    Write-Host "Installed $binDest"
} finally {
    if (Test-Path $zip) { Remove-Item -LiteralPath $zip }
}
