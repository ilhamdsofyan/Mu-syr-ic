# Mu(syr)ic 🎵

A sleek Python CLI tool to download full music albums. It uses the **iTunes Search API** to fetch accurate metadata (tracklist, cover art, tags) and **YouTube Music** (via yt-dlp) to download the audio.

Features:
- **Zero Config**: No API keys required for iTunes metadata or lyrics (optional YouTube cookies supported if YouTube asks for sign-in).
- **Interactive Album Picker & Smooth Navigation**: Type just the artist name to browse albums, switch artists anytime, and automatically return to the artist's album list after a download completes.
- **Smart History & Auto-Prune**: Tracks downloaded albums and songs in SQLite (`~/.musyric/history.db`), automatically syncs with disk, and prunes records for files you manually delete.
- **Cross-Album Duplicate Detection**: Detects tracks by the same artist that already exist in another downloaded album, marks them with `[⚡ Already in: <Album>]`, and auto-unchecks them to avoid duplicates.
- **Interactive Track Selection**: Choose specific tracks using interactive checkboxes and see estimated file sizes before downloading.
- **Auto Lyrics**: Fetches lyrics via LRCLIB, embeds tags into `.m4a`, and writes `.lrc` files (synced when available, with plain-lyrics fallback) for players like AIMP, Harmonoid, or Moosync.
- **High Quality & Official Audio Priority**: Downloads audio as M4A (AAC 256kbps) while prioritizing official audio/Topic channels, duration matching, and filtering out covers/karaoke.

## ⚡ One-Click Install

Just clone the repo and run the installer for your OS — **no prior knowledge needed!** The installer handles Python, FFmpeg, virtual environments, and all dependencies for you.

> **Note:** We also recommend having **Node.js** (or **Deno**) installed on your system, as `yt-dlp` uses a JavaScript runtime for full YouTube audio format extraction.

```bash
git clone https://github.com/ilhamdsofyan/Mu-syr-ic.git
cd Mu-syr-ic
```

### 🪟 Windows
Double-click **`install.bat`** or run it from the terminal:
```cmd
install.bat
```

### 🍎 macOS
Double-click **`install.command`** in Finder, or run in Terminal:
```bash
chmod +x install.sh && bash install.sh
```

### 🐧 Linux
```bash
chmod +x install.sh && bash install.sh
```

After installation, **double-click the launcher** to open the app:

| OS | Double-click this file |
|----|----------------------|
| 🪟 Windows | **`start.bat`** |
| 🍎 macOS | **`start.command`** |
| 🐧 Linux | **`start.sh`** |

The app opens as an interactive terminal with a main menu — search artists, pick albums, download, and loop back. No commands to memorize.

You can also use the CLI directly:
```bash
# Windows
musyric.bat download "Coldplay"

# macOS / Linux
./musyric.sh download "Coldplay"
# (or simply: musyric download "Coldplay" if installed globally)
```

## 📖 Manual Installation

<details>
<summary>Click to expand manual setup instructions</summary>

### Prerequisites

- **Python 3.9+**
- **FFmpeg**: Must be installed on your system.
  - Windows: `winget install ffmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `sudo apt install ffmpeg`
- **Node.js (or Deno)**: Required by `yt-dlp` to extract all available YouTube audio formats (Mu(syr)ic auto-detects `node` or `deno` in your `PATH`).
  - Windows: `winget install OpenJS.NodeJS.LTS`
  - macOS: `brew install node`
  - Linux: `sudo apt install nodejs`

### Steps

```bash
# Create virtual environment and install dependencies
python -m venv .venv
# On Windows
.\.venv\Scripts\Activate.ps1
# On macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```
</details>

## Usage

### 1. Interactive Mode (Browse Albums)
Just provide the artist name, browse their discography, and see which albums are already downloaded:
```bash
python -m musyric.cli download "Coldplay"
```

### 2. Direct Mode (Specific Album)
Provide both artist and album to download directly:
```bash
python -m musyric.cli download "Radiohead" "OK Computer"
```

### 3. View Download History
View all albums and tracks you have downloaded:
```bash
python -m musyric.cli history
```

The downloaded album will be saved in your `~/Music` directory by default, organized as `~/Music/Artist/Album/`.

## 🛠️ Troubleshooting

### `Requested format is not available`
1. Make sure **Node.js** (or **Deno**) is installed and available in your `PATH` (check with `node -v`).
2. Upgrade `yt-dlp` inside `.venv` to the latest version:
   ```bash
   # Windows
   .\.venv\Scripts\pip.exe install -U yt-dlp

   # macOS / Linux
   ./.venv/bin/pip install -U yt-dlp
   ```

### `Sign in to confirm you’re not a bot` (YouTube Authentication)
YouTube may occasionally require sign-in verification for certain videos or IP addresses. Mu(syr)ic supports `yt-dlp`'s standard cookie options using your own YouTube session:

#### Option 1 — Cookies file (Recommended on Windows)
1. Sign in to YouTube in your browser and export your cookies in **Netscape format** (`cookies.txt`) using a browser extension such as *Get cookies.txt LOCALLY*.
2. Save the file to `~/.musyric/cookies.txt` (Windows: `C:\Users\<YourName>\.musyric\cookies.txt`). Mu(syr)ic loads it automatically.
3. Or specify a custom file path via the `MUSYRIC_COOKIES` environment variable:
   ```powershell
   # Windows PowerShell
   $env:MUSYRIC_COOKIES="C:\path\to\cookies.txt"
   ```
   ```bash
   # macOS / Linux
   export MUSYRIC_COOKIES="/path/to/cookies.txt"
   ```

#### Option 2 — Load directly from your browser
Set `MUSYRIC_COOKIES_BROWSER` (`firefox`, `chrome`, `edge`, or `brave`) before running Mu(syr)ic:
```powershell
# Windows PowerShell
$env:MUSYRIC_COOKIES_BROWSER="firefox"
```
```bash
# macOS / Linux
export MUSYRIC_COOKIES_BROWSER="firefox"
```
> **Windows tip:** Chromium-based browsers (Chrome/Edge) often lock or encrypt their cookie database while open. Closing the browser first — or using **Option 1 (`cookies.txt`)** / Firefox — is the most reliable setup.

### Updating Mu(syr)ic
```bash
git pull
# Windows
.\.venv\Scripts\pip.exe install -U yt-dlp
# macOS / Linux
./.venv/bin/pip install -U yt-dlp
```
