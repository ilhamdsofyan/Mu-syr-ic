import re
import shutil
import threading
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple, Callable

from . import config

_dl_state = threading.local()
_RATE_LIMIT_MARKERS = ("http error 429", "too many requests", "status code 429", "error 429")
_BOT_CHECK_MARKERS = (
    "sign in to confirm",
    "not a bot",
    "use --cookies",
    "use --cookies-from-browser",
    "login required",
)
_COOKIE_LOCK_MARKERS = (
    "could not copy chrome cookie database",
    "could not copy edge cookie database",
    "failed to decrypt with dpapi",
    "cookie database",
    "cookies database",
)


def classify_youtube_error(err: Any) -> Optional[str]:
    """Classifies a yt-dlp error into 'rate_limit', 'bot_check', 'cookie_lock', or None."""
    text = str(err or "").lower()
    if any(marker in text for marker in _COOKIE_LOCK_MARKERS):
        return "cookie_lock"
    if any(marker in text for marker in _RATE_LIMIT_MARKERS):
        return "rate_limit"
    if any(marker in text for marker in _BOT_CHECK_MARKERS):
        return "bot_check"
    return None


def _set_last_download_error(kind: Optional[str]) -> None:
    _dl_state.last_error = kind


def last_download_error() -> Optional[str]:
    """Returns the classified failure reason of the last download_audio() call on this thread."""
    return getattr(_dl_state, "last_error", None)


def _load_yt_dlp() -> Any:
    import yt_dlp as _yt_dlp
    globals()["yt_dlp"] = _yt_dlp
    return _yt_dlp


def _load_fuzz() -> Any:
    from thefuzz import fuzz as _fuzz
    globals()["fuzz"] = _fuzz
    return _fuzz


def __getattr__(name: str) -> Any:
    if name == "yt_dlp":
        return _load_yt_dlp()
    if name == "fuzz":
        return _load_fuzz()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

BAD_KEYWORDS = [
    'cover', 'karaoke', 'live', 'tribute', 'remix', 'parodi', 'parody',
    'reaction', 'tutorial', 'chord', 'sped up', 'slowed', 'reverb',
    'ai cover', 'instrumental', 'guitar lesson', 'drum cover', 'vocal cover',
    'acoustic session', 'radio session'
]

# Music videos often carry an intro, outro or skit that the album version does not, which shifts
# every synced-lyric timestamp. Penalised unless the track title itself contains the words.
VIDEO_KEYWORDS = {
    'official video': 30.0, 'music video': 30.0, 'official mv': 30.0, 'mv': 30.0, 'm v': 30.0,
    'video clip': 30.0, 'videoclip': 30.0, 'lyric video': 10.0, 'lyrics video': 10.0, 'visualizer': 10.0,
}

# Synced lyrics (LRCLIB) are timed to the album recording; a file more than this many seconds off
# the album length is a different edit and its lyrics will drift.
DURATION_TOLERANCE_S = 3

def normalize_text(text: str) -> str:
    """Normalize text and common Indonesian historical orthography variations."""
    t = text.lower()
    t = t.replace('ch', 'h').replace('dj', 'j').replace('tj', 'c').replace('oe', 'u')
    t = re.sub(r'[^\w\s]', ' ', t)
    return ' '.join(t.split())

def score_candidate(entry: Dict[str, Any], artist: str, track: str, expected_duration_s: Optional[int] = None) -> float:
    """
    Score a YouTube search result candidate based on:
    - Title match ratio
    - Artist presence in channel or title
    - Official release indicators (Topic, VEVO, Official Audio)
    - Penalty for cover, live, remix, karaoke
    - Duration proximity to the official track duration
    """
    title = entry.get('title', '')
    channel = entry.get('channel') or entry.get('uploader') or ''
    # YouTube Music lists credited artists separately; count them as the channel for matching.
    channel = ' '.join([channel, *(entry.get('artists') or [])]).strip()
    dur = entry.get('duration') or 0

    norm_artist = normalize_text(artist)
    norm_track = normalize_text(track)
    norm_title = normalize_text(title)
    norm_channel = normalize_text(channel)

    score = 0.0

    fuzz_mod = globals().get("fuzz") or _load_fuzz()

    # 1. Title matching with track
    track_ratio = fuzz_mod.token_set_ratio(norm_track, norm_title)
    score += track_ratio * 0.4

    # 2. Artist presence in Title or Channel
    artist_in_channel = fuzz_mod.partial_ratio(norm_artist, norm_channel) >= 80 or norm_artist in norm_channel
    artist_in_title = fuzz_mod.partial_ratio(norm_artist, norm_title) >= 80 or norm_artist in norm_title

    if artist_in_channel:
        score += 30.0
    if artist_in_title:
        score += 15.0

    # 3. Official / Topic Channel Indicators
    if 'topic' in norm_channel:
        score += 25.0
    if 'vevo' in norm_channel:
        score += 25.0
    if 'official' in norm_channel or 'official' in norm_title:
        score += 15.0
    if 'audio' in norm_title:
        score += 10.0

    # 4. Bad keyword penalties (covers, karaoke, live, etc.)
    for kw in BAD_KEYWORDS:
        if kw in norm_title and kw not in norm_track:
            score -= 50.0
        if kw in norm_channel and kw not in norm_artist:
            score -= 50.0

    padded_title = f' {norm_title} '
    for kw, penalty in VIDEO_KEYWORDS.items():
        if f' {kw} ' in padded_title and f' {kw} ' not in f' {norm_track} ':
            score -= penalty
            break

    # 5. Duration match (essential for studio version vs live / covers)
    if expected_duration_s and dur > 0:
        diff = abs(dur - expected_duration_s)
        if diff <= 3:
            score += 35.0
        elif diff <= 7:
            score += 25.0
        elif diff <= 15:
            score += 10.0
        elif diff > 60:
            score -= 50.0
        elif diff > 30:
            score -= 20.0

    return score

def _get_js_runtimes() -> Dict[str, Dict[str, Optional[str]]]:
    """Detects available JS runtimes (deno/node) for yt-dlp YouTube extraction."""
    runtimes: Dict[str, Dict[str, Optional[str]]] = {}
    for runtime in ("deno", "node"):
        path = shutil.which(runtime)
        if path:
            runtimes[runtime] = {"path": path}
    return runtimes or {"deno": {"path": None}}

def _build_base_ydl_opts() -> Dict[str, Any]:
    """Builds shared yt-dlp options using detected JS runtimes and optional user cookies."""
    opts: Dict[str, Any] = {
        'quiet': True,
        'no_warnings': True,
        'js_runtimes': _get_js_runtimes(),
        'remote_components': ['ejs:github'],
        'socket_timeout': 30,
        'retries': 3,
        'fragment_retries': 3,
    }

    ffmpeg_dir = config.get_ffmpeg_location()
    if ffmpeg_dir:
        opts['ffmpeg_location'] = str(ffmpeg_dir)

    cookies_file = config.get_cookies_path()
    if cookies_file:
        opts['cookiefile'] = str(cookies_file)
    else:
        browser = config.get_cookies_browser()
        if browser:
            opts['cookiesfrombrowser'] = (browser, None, None, None)

    return opts

CONFIDENT_SCORE = 50.0
MUSIC_SONG_BONUS = 20.0
MUSIC_RESOLVE_LIMIT = 3  # each YouTube Music hit costs one extra request (~1 s) to learn its length


class SearchError(Exception):
    """Every YouTube search query failed, so "no match" cannot be concluded."""


@dataclass
class SearchMatch:
    url: str
    score: float
    confident: bool
    # Seconds the match is longer (+) or shorter (-) than the album version; None when unknown.
    duration_diff: Optional[int] = None


def _entry_url(entry: Dict[str, Any]) -> Optional[str]:
    url = entry.get('url') or entry.get('webpage_url')
    if url and not url.startswith('http'):
        url = f"https://www.youtube.com/watch?v={url}"
    return url


def _duration_diff(entry: Dict[str, Any], expected_duration_s: Optional[int]) -> Optional[int]:
    dur = entry.get('duration')
    if not expected_duration_s or not dur:
        return None
    return int(round(dur - expected_duration_s))


def _best_match(scored: List[Tuple[float, Dict[str, Any]]], expected_duration_s: Optional[int]) -> Optional[SearchMatch]:
    """Highest-scoring candidate. It is confident only when it scores well AND (when the album length
    is known) its length is within DURATION_TOLERANCE_S, so a music video with a long intro can no
    longer win as a "confident" match."""
    ranked = sorted(scored, key=lambda x: x[0], reverse=True)
    fallback: Optional[SearchMatch] = None
    for score, entry in ranked:
        url = _entry_url(entry)
        if not url:
            continue
        diff = _duration_diff(entry, expected_duration_s)
        fits = expected_duration_s is None or (diff is not None and abs(diff) <= DURATION_TOLERANCE_S)
        if score >= CONFIDENT_SCORE and fits:
            return SearchMatch(url, score, True, diff)
        if fallback is None:
            fallback = SearchMatch(url, score, False, diff)
    return fallback


def _search_music(ydl: Any, artist: str, track: str, expected_duration_s: Optional[int]) -> List[Tuple[float, Dict[str, Any]]]:
    """YouTube Music "Songs" results: album audio (the same recording iTunes describes), not videos.
    The flat search gives no length or artist, so the few best title matches are looked up one by one."""
    query = urllib.parse.quote_plus(f"{artist} {track}")
    info = ydl.extract_info(f"https://music.youtube.com/search?q={query}#songs", download=False)
    entries = [e for e in (info or {}).get('entries') or [] if e and e.get('id')]
    norm_track = normalize_text(track)
    fuzz_mod = globals().get("fuzz") or _load_fuzz()
    entries.sort(key=lambda e: fuzz_mod.token_set_ratio(norm_track, normalize_text(e.get('title') or '')), reverse=True)
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for idx, e in enumerate(entries[:MUSIC_RESOLVE_LIMIT]):
        if idx > 0:
            time.sleep(0.35)  # avoid hammering YouTube with back-to-back lookups
        try:
            full = ydl.extract_info(f"https://www.youtube.com/watch?v={e['id']}", download=False, process=False)
        except Exception as err:
            if classify_youtube_error(err) in ("rate_limit", "bot_check", "cookie_lock"):
                raise SearchError(str(err)) from err
            continue  # one unplayable hit must not sink the others
        if not full:
            continue
        entry = {
            'url': f"https://www.youtube.com/watch?v={e['id']}",
            'title': full.get('title') or e.get('title') or '',
            'channel': full.get('channel') or full.get('uploader') or '',
            'artists': full.get('artists') or [],
            'duration': full.get('duration'),
        }
        scored.append((score_candidate(entry, artist, track, expected_duration_s) + MUSIC_SONG_BONUS, entry))
        best = _best_match(scored, expected_duration_s)
        if best and best.confident:
            break  # good enough: skip the remaining lookups
    return scored


def search_track(artist: str, track: str, expected_duration_s: Optional[int] = None) -> Optional[SearchMatch]:
    """Find the album recording on YouTube: YouTube Music songs first, then regular YouTube search.

    Returns None only when every search ran and found nothing. Raises SearchError when nothing
    was found and any search failed (network, bot check, extractor breakage), because then
    "not found" cannot be concluded.
    A best guess that is weak or the wrong length is still returned, flagged confident=False, so the
    caller can ask the user to check it.
    """
    ydl_opts = {
        **_build_base_ydl_opts(),
        'format': 'bestaudio/best',
        'noplaylist': True,
        'extract_flat': 'in_playlist',
        'default_search': 'ytsearch10',
    }

    queries = [
        f"{artist} {track} audio",
        f"{artist} {track}"
    ]

    all_scored: List[Tuple[float, Dict[str, Any]]] = []
    errors: List[Exception] = []

    yt_dlp_mod = globals().get("yt_dlp") or _load_yt_dlp()
    with yt_dlp_mod.YoutubeDL(ydl_opts) as ydl:
        try:
            all_scored.extend(_search_music(ydl, artist, track, expected_duration_s))
        except Exception as e:
            if classify_youtube_error(e) in ("rate_limit", "bot_check", "cookie_lock"):
                raise SearchError(str(e)) from e
            errors.append(e)
        best = _best_match(all_scored, expected_duration_s)
        if best and best.confident:
            return best

        for q in queries:
            try:
                info = ydl.extract_info(q, download=False)
            except Exception as e:
                if classify_youtube_error(e) in ("rate_limit", "bot_check", "cookie_lock"):
                    raise SearchError(str(e)) from e
                errors.append(e)
                continue
            entries = [e for e in (info or {}).get('entries') or [] if e]
            for entry in entries:
                all_scored.append((score_candidate(entry, artist, track, expected_duration_s), entry))
            best = _best_match(all_scored, expected_duration_s)
            if best and best.confident:
                return best

    best = _best_match(all_scored, expected_duration_s)
    if best:
        return best
    if errors:
        raise SearchError(str(errors[-1]))
    return None

def _download_opts(
    output_path: Path,
    trim_offtopic: bool,
    progress_hooks: Optional[List[Callable[[Dict[str, Any]], None]]] = None,
) -> Dict[str, Any]:
    postprocessors: List[Dict[str, Any]] = []
    if trim_offtopic:
        # SponsorBlock marks a video's non-music parts (intro talk, skits); ModifyChapters cuts them.
        postprocessors.append({'key': 'SponsorBlock', 'categories': ['music_offtopic'], 'when': 'after_filter'})
    postprocessors.append({
        'key': 'FFmpegExtractAudio',
        'preferredcodec': 'm4a',
        'preferredquality': config.get_audio_quality(),
    })
    if trim_offtopic:
        postprocessors.append({'key': 'ModifyChapters', 'remove_sponsor_segments': ['music_offtopic']})
    opts: Dict[str, Any] = {
        **_build_base_ydl_opts(),
        'format': 'bestaudio[ext=m4a]/bestaudio/best',
        'outtmpl': str(output_path.with_suffix('')),
        'postprocessors': postprocessors,
    }
    if progress_hooks:
        opts['progress_hooks'] = progress_hooks
    return opts


def _build_progress_hook(
    on_progress: Callable[[Dict[str, Any]], None],
    min_interval_s: float = 0.2,
) -> Callable[[Dict[str, Any]], None]:
    """Wraps yt-dlp progress dicts into throttled, normalized TransferProgress payloads."""
    last_emit = 0.0
    last_percent = -1.0

    def hook(data: Dict[str, Any]) -> None:
        nonlocal last_emit, last_percent
        status = data.get('status')
        if status not in ('downloading', 'finished'):
            return
        now = time.monotonic()
        downloaded_raw = data.get('downloaded_bytes')
        downloaded = int(downloaded_raw) if isinstance(downloaded_raw, (int, float)) and downloaded_raw >= 0 else 0
        total_raw = data.get('total_bytes') or data.get('total_bytes_estimate')
        total = int(total_raw) if isinstance(total_raw, (int, float)) and total_raw > 0 else None
        speed_raw = data.get('speed')
        speed = float(speed_raw) if isinstance(speed_raw, (int, float)) and speed_raw >= 0 else None
        eta_raw = data.get('eta')
        eta = float(eta_raw) if isinstance(eta_raw, (int, float)) and eta_raw >= 0 else None

        if status == 'finished':
            total = total or downloaded or None
            percent: Optional[float] = 100.0
            eta = 0.0
        elif total and total > 0:
            percent = round(min(max((downloaded / total) * 100.0, 0.0), 100.0), 1)
        else:
            percent = None

        percent_jumped = percent is not None and abs(percent - last_percent) >= 1.0
        if status != 'finished' and (now - last_emit) < min_interval_s and not percent_jumped:
            return
        last_emit = now
        if percent is not None:
            last_percent = percent

        try:
            on_progress({
                'percent': percent,
                'downloaded_bytes': downloaded,
                'total_bytes': total,
                'speed_bps': round(speed, 1) if speed is not None else None,
                'eta_seconds': round(eta, 1) if eta is not None else None,
            })
        except Exception:
            pass  # never abort a real download over a UI progress listener

    return hook


def download_audio(
    url: str,
    output_path: Path,
    trim_offtopic: bool = False,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> bool:
    """Download and convert to m4a. trim_offtopic cuts SponsorBlock "non-music" sections, for
    matches that are longer than the album version (a music video with an intro). If SponsorBlock
    cannot be reached, the download goes ahead untrimmed."""
    max_attempts = 3
    _set_last_download_error(None)
    hooks = [_build_progress_hook(on_progress)] if on_progress is not None else None
    for attempt in range(max_attempts):
        ydl_opts = _download_opts(output_path, trim_offtopic, progress_hooks=hooks)
        yt_dlp_mod = globals().get("yt_dlp") or _load_yt_dlp()
        with yt_dlp_mod.YoutubeDL(ydl_opts) as ydl:
            try:
                ydl.download([url])
                _set_last_download_error(None)
                return True
            except Exception as e:
                print(f"Download attempt {attempt + 1} failed: {e}")
                err_lower = str(e).lower()
                if trim_offtopic and "sponsorblock" in err_lower:
                    trim_offtopic = False  # the trim is optional; never lose the song over it
                kind = classify_youtube_error(e)
                if kind == "cookie_lock":
                    _set_last_download_error("cookie_lock")
                    return False
                if kind == "rate_limit":
                    _set_last_download_error("rate_limit")
                    return False
                if kind == "bot_check":
                    _set_last_download_error("bot_check")
                    print(
                        "YouTube requires authentication cookies. "
                        f"Place a Netscape cookies.txt at {config.data_dir() / 'cookies.txt'} "
                        "or set MUSYRIC_COOKIES / MUSYRIC_COOKIES_BROWSER."
                    )
                    return False
                _set_last_download_error("generic")
                if attempt < max_attempts - 1:
                    time.sleep(2 ** (attempt + 1))  # 2s, 4s, 8s backoff

    return False
