# Musyric desktop (Windows)

A Tauri v2 + React app around the Python engine in `../musyric`. The engine runs as a sidecar process
(`../musyric/sidecar.py`, frozen with PyInstaller) and talks JSON lines over stdin/stdout.

## Requirements

- Windows 10/11 with WebView2 (included in Windows 11).
- Rust (stable, via rustup) and the MSVC build tools.
- Node.js 20+ and pnpm.
- Python 3.10+ with the repo's virtual environment: `python -m venv .venv`, then
  `.venv\Scripts\pip install -r requirements.txt` (from the repo root; `pnpm build:sidecar` installs `pyinstaller` automatically if missing).

## Build

From this `desktop` folder:

```powershell
pnpm install
pnpm fetch:ffmpeg      # downloads the pinned LGPL FFmpeg build and checks its SHA-256
pnpm build:sidecar     # freezes the Python engine into src-tauri/binaries
pnpm tauri build       # installer: src-tauri/target/release/bundle/nsis/Musyric_<version>_x64-setup.exe
```

For development: `pnpm tauri dev` (run `fetch:ffmpeg` and `build:sidecar` once first).

## Layout

- `src/components/ui`: UI primitives (buttons, sliders, toasts, coachmark). Feature code does not use raw controls.
- `src/features`: search, downloads, library, player (queue, Now Playing, lyrics), settings, guide, onboarding.
- `src/lib/i18n.tsx`: Indonesian and English texts. A missing translation fails the TypeScript build.
- `src-tauri`: the Rust shell. It owns the sidecar process and lets the player read only the chosen music folder.
- `DESIGN.md`: tokens, motion and screen rules. `MOBILE-PLAN.md`: what a phone build still needs.

## Data

Settings and download history live in `~/.musyric/` (the same folder the terminal app uses).
FFmpeg is LGPL; its license is installed next to the app in `licenses/`.
