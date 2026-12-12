# Builds the Python sidecar into src-tauri/binaries/musyric-sidecar-<target-triple>.exe
# Needs the repo's .venv (requirements.txt); installs PyInstaller into that .venv automatically if missing.
$ErrorActionPreference = "Stop"
$desktop = Split-Path -Parent $PSScriptRoot
$repo = Split-Path -Parent $desktop
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Missing $python. Create the venv and install requirements.txt first." }

& $python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "PyInstaller not found in .venv; installing..."
    & $python -m pip install --disable-pip-version-check pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install PyInstaller into .venv" }
}

$triple = (& rustc --print host-tuple).Trim()
if ($LASTEXITCODE -ne 0 -or -not $triple) { throw "rustc --print host-tuple failed" }

$work = Join-Path $desktop "sidecar\build"
$out = Join-Path $desktop "src-tauri\binaries"
New-Item -ItemType Directory -Force $out | Out-Null

& $python -m PyInstaller --noconfirm --clean --onefile --console `
    --name "musyric-sidecar-$triple" `
    --paths $repo `
    --collect-submodules yt_dlp `
    --workpath $work --specpath (Join-Path $desktop "sidecar") --distpath $out `
    (Join-Path $desktop "sidecar\entry.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Built $out\musyric-sidecar-$triple.exe"
