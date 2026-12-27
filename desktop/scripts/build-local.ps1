# Builds the desktop app locally without requiring TAURI_SIGNING_PRIVATE_KEY.
# Release signing remains enabled in CI (.github/workflows/release.yml) and whenever
# TAURI_SIGNING_PRIVATE_KEY is already set in the environment.
param(
    [switch]$SkipSidecar
)
$ErrorActionPreference = "Stop"
$desktop = Split-Path -Parent $PSScriptRoot

Push-Location $desktop
try {
    if (-not $SkipSidecar) {
        Write-Host "Building Python sidecar..."
        & (Join-Path $PSScriptRoot "build-sidecar.ps1")
        if ($LASTEXITCODE -ne 0) { throw "Sidecar build failed" }
    }

    if ([string]::IsNullOrWhiteSpace($env:TAURI_SIGNING_PRIVATE_KEY)) {
        Write-Host "TAURI_SIGNING_PRIVATE_KEY not set; building local installer without updater signing."
        pnpm tauri build --config src-tauri/tauri.local.conf.json
    } else {
        Write-Host "TAURI_SIGNING_PRIVATE_KEY detected; building signed installer."
        pnpm tauri build
    }
    if ($LASTEXITCODE -ne 0) { throw "Tauri build failed" }
} finally {
    Pop-Location
}
