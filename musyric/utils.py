import hashlib
import re
import unicodedata
from pathlib import Path

COMPILATION_ARTIST_KEY = "various-artists"
COMPILATION_DISPLAY_NAME = "Various Artists"
_COMPILATION_ALIASES = frozenset({
    "various artists", "various artist", "various", "va", "v a",
    "compilation", "soundtrack", "original soundtrack", "ost",
    "multi artist", "multi artists",
})
_FEAT_PAREN_RE = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring|with)\s+[^\)\]]*[\)\]]",
    re.IGNORECASE,
)
_FEAT_TAIL_RE = re.compile(
    r"\s+(?:feat\.?|ft\.?|featuring)\s+.+$",
    re.IGNORECASE,
)
_APOSTROPHE_RE = re.compile(r"['\u2018\u2019`]+")
_NON_WORD_RUN_RE = re.compile(r"[\W_]+", re.UNICODE)
_ASCII_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_ALLOWED_IMAGE_EXTS = frozenset({"jpg", "png", "webp"})


def canonical_artist_name(artist: str) -> str:
    """Returns a clean display name for an artist without splitting '&' band names.

    Featured guests in parentheses/brackets or trailing 'feat./ft./featuring' collapse
    onto the primary artist. Compilation aliases normalize to 'Various Artists'.
    """
    collapsed = " ".join((artist or "").split())
    if not collapsed:
        return "Unknown Artist"

    cleaned = _FEAT_PAREN_RE.sub("", collapsed)
    cleaned = _FEAT_TAIL_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split()).strip(" -–—,")
    base = cleaned if cleaned else collapsed

    folded = unicodedata.normalize("NFKD", base)
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn").casefold()
    plain = " ".join(_NON_WORD_RUN_RE.sub(" ", folded).split())
    if plain in _COMPILATION_ALIASES:
        return COMPILATION_DISPLAY_NAME
    return base


def artist_key(artist: str) -> str:
    """Deterministic cross-platform key for an artist name.

    - Case- and Unicode-diacritic-insensitive ('Beyoncé' == 'Beyonce', 'eńau' == 'enau').
    - Normalizes '&' to 'and' without splitting co-billed band names.
    - Strips apostrophes ('Guns N\\' Roses' -> 'guns-n-roses').
    - Collapses compilation aliases to 'various-artists'.
    - Preserves non-Latin Unicode word characters.
    """
    raw = " ".join((artist or "").split())
    if not raw:
        return "unknown-artist"

    canonical = canonical_artist_name(raw)
    folded = unicodedata.normalize("NFKD", canonical)
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn").casefold()
    folded = folded.replace("&", " and ")
    folded = _APOSTROPHE_RE.sub("", folded)
    slug = _NON_WORD_RUN_RE.sub("-", folded).strip("-")

    if not slug:
        digest = hashlib.sha256(raw.casefold().encode("utf-8")).hexdigest()[:12]
        return f"artist-{digest}"

    if slug.replace("-", " ") in _COMPILATION_ALIASES:
        return COMPILATION_ARTIST_KEY
    return slug


def is_compilation_artist(artist: str) -> bool:
    """True when the artist represents a compilation/soundtrack rather than a single act."""
    return artist_key(artist) == COMPILATION_ARTIST_KEY


def artist_image_filename(key: str, ext: str) -> str:
    """Filesystem-safe, deterministic filename for a locally cached artist photo."""
    normalized_ext = ext.lower().lstrip(".")
    if normalized_ext == "jpeg":
        normalized_ext = "jpg"
    if normalized_ext not in _ALLOWED_IMAGE_EXTS:
        raise ValueError(f"Unsupported artist image extension: {ext!r}")
    ascii_prefix = _ASCII_SLUG_RE.sub("-", key.lower()).strip("-")[:40] or "artist"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{ascii_prefix}-{digest}.{normalized_ext}"

def sanitize_filename(name: str) -> str:
    """Removes invalid characters from a string to make it a valid filename."""
    # Remove invalid characters: \ / : * ? " < > |
    sanitized = re.sub(r'[\\/:*?"<>|]', '', name)
    # Remove leading/trailing whitespaces and dots
    sanitized = sanitized.strip().strip('.')
    # Ensure it's not empty
    if not sanitized:
        sanitized = "Unknown"
    return sanitized

def calculate_estimated_size(duration_ms: int, bitrate_kbps: int = 256) -> str:
    """Calculates estimated file size based on duration and bitrate."""
    if not duration_ms:
        return "0.0 MB"
    
    seconds = duration_ms / 1000
    # Bitrate is kilobits per second. Divide by 8 for kilobytes, 1024 for MB.
    size_mb = (seconds * bitrate_kbps) / 8 / 1024
    return f"{size_mb:.1f} MB"

def format_duration(ms: int) -> str:
    """Formats duration in milliseconds to MM:SS string."""
    if not ms:
        return "00:00"
    
    total_seconds = ms // 1000
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes:02d}:{seconds:02d}"

def ensure_dir(path: Path) -> Path:
    """Ensures a directory exists, creates it if not."""
    path.mkdir(parents=True, exist_ok=True)
    return path

def normalize_artist_name(artist: str) -> str:
    """Normalizes artist name for cross-album matching."""
    t = artist.lower()
    t = re.sub(r'[^\w\s]', ' ', t)
    return ' '.join(t.split())

def normalize_track_title(title: str) -> str:
    """Normalizes track title for cross-album duplicate detection."""
    t = title.lower()
    for pattern in (
        r'\((?:feat|ft)\.?\s+[^)]*\)',
        r'\[(?:feat|ft)\.?\s+[^\]]*\]',
        r'\([^)]*remaster[^)]*\)',
        r'\[[^\]]*remaster[^\]]*\]',
        r'\s+-\s+.*remaster.*$',
    ):
        t = re.sub(pattern, '', t, flags=re.IGNORECASE)
    t = re.sub(r'\.', '', t)
    t = t.replace('ch', 'h').replace('dj', 'j').replace('tj', 'c').replace('oe', 'u')
    t = re.sub(r'[^\w\s]', ' ', t)
    return ' '.join(t.split())

def track_filename(track_number: int, title: str, ext: str, disc_number: int = 1, multi_disc: bool = False) -> str:
    """Builds the on-disk track filename. Multi-disc albums get a disc prefix ("2-01 - Title.m4a"),
    because track numbers restart on every disc; single-disc albums keep the original "01 - Title.m4a"."""
    from .config import TRACK_NAMING_TEMPLATE
    name = TRACK_NAMING_TEMPLATE.format(track_number=track_number, title=sanitize_filename(title), ext=ext)
    return f"{disc_number}-{name}" if multi_disc else name
