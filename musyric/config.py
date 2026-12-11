from pathlib import Path
import os
from typing import Optional

# Default output directory: ~/Music
DEFAULT_MUSIC_DIR = Path.home() / "Music"
DEFAULT_DATA_DIR = Path.home() / ".musyric"

# File format settings
AUDIO_FORMAT = "m4a"
AUDIO_BITRATE = "256k"

# Naming template for tracks
TRACK_NAMING_TEMPLATE = "{track_number:02d} - {title}.{ext}"

def get_output_dir() -> Path:
    """Returns the base output directory for downloaded music."""
    return DEFAULT_MUSIC_DIR

def get_db_path() -> Path:
    """Returns the SQLite database path."""
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_DATA_DIR / "history.db"

def get_cookies_path() -> Optional[Path]:
    """Returns path to a Netscape cookies.txt file if configured or present in DEFAULT_DATA_DIR."""
    env_path = os.getenv("MUSYRIC_COOKIES")
    if env_path:
        p = Path(env_path.strip())
        if p.is_file():
            return p

    default_cookies = DEFAULT_DATA_DIR / "cookies.txt"
    if default_cookies.is_file():
        return default_cookies

    return None

def get_cookies_browser() -> Optional[str]:
    """Returns configured browser name for yt-dlp --cookies-from-browser if set."""
    browser = os.getenv("MUSYRIC_COOKIES_BROWSER")
    if browser and browser.strip():
        return browser.strip().lower()
    return None
