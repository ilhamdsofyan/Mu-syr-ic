# Downloads the pinned LGPL FFmpeg build (BtbN, linked from ffmpeg.org) and installs ffmpeg.exe as a Tauri
# external binary. Pins an immutable end-of-month BtbN autobuild release rather than the rolling "latest"
# tag, and fails closed if the SHA-256 ever differs.
$ErrorActionPreference = "Stop"
$Url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1.zip"
$Sha256 = "b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536"  # verified 2026-12-12
$Root = "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1/"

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
        $binEntry = $archive.GetEntry($Root + "bin/ffmpeg.exe")
        $licEntry = $archive.GetEntry($Root + "LICENSE.txt")
        if (-not $binEntry -or -not $licEntry) { throw "Expected FFmpeg archive entries were not found under $Root" }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($binEntry, $binDest, $true)
        [IO.Compression.ZipFileExtensions]::ExtractToFile($licEntry, $licDest, $true)
    } finally { $archive.Dispose() }
    Write-Host "Installed $binDest"
} finally {
    if (Test-Path $zip) { Remove-Item -LiteralPath $zip }
}
