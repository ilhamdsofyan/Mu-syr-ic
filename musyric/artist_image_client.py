"""Artist photo lookup and safe local downloader backed by the Deezer Public Artist API.

Provider choice
---------------
Apple's public iTunes Search API (`entity=musicArtist`) does not return artist portraits.
This module uses the public Deezer Artist API (`https://api.deezer.com/search/artist` and
`/artist/{id}/albums` for tie-breaking), which requires no API key, covers global and
Indonesian catalogs well, and serves 500x500 JPEG portraits directly over HTTPS from
`cdn-images.dzcdn.net` without HTTP redirects.

Local storage & future server/mobile sync contract
--------------------------------------------------
- Local desktop path: `<data_dir>/artists/<ascii-slug>-<sha256_12>.<ext>` (outside
  `music_dir`, so album deletion and `remote.rs` empty-folder cleanup never touch it).
- SQLite table `artists` stores `artist_key`, `display_name`, `image_path`,
  `image_source`, `external_id`, `image_status`, `image_sha256`, `fetched_at`, and
  `updated_at`.
- Future Go server / mobile sync contract: identify records by `artist_key` and
  content-address uploaded images in object storage at
  `artists/{artist_key}/{image_sha256}.{ext}` using the hex SHA-256 computed here.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import time
from typing import Any, Callable, Collection, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from . import utils

PROVIDER_NAME = "deezer"
DEEZER_API_HOST = "api.deezer.com"
ALLOWED_IMAGE_HOSTS = frozenset({
    "cdn-images.dzcdn.net",
    "e-cdns-images.dzcdn.net",
    "cdns-images.dzcdn.net",
})
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MiB
MIN_IMAGE_BYTES = 256
REQUEST_TIMEOUT_S = 10
NOT_FOUND_TTL_SECONDS = 7 * 24 * 3600  # 7 days
ERROR_TTL_SECONDS = 6 * 3600  # 6 hours
RATE_LIMIT_BACKOFFS = (1.0, 2.5)
DEEZER_EMPTY_MD5 = "d41d8cd98f00b204e9800998ecf8427e"
USER_AGENT = "Musyric/1.0 (Desktop Artist Sync)"

_DEEZER_HASH_RE = re.compile(r"/images/artist/([^/]*)/")
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_IMAGE_EXTS = ("jpg", "png", "webp")


def __getattr__(name: str) -> Any:
    """Lazy-load optional heavy dependencies so idle sidecar startup stays lean."""
    if name == "requests":
        import requests as _requests
        globals()["requests"] = _requests
        return _requests
    if name == "fuzz":
        from thefuzz import fuzz as _fuzz
        globals()["fuzz"] = _fuzz
        return _fuzz
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _lazy(name: str) -> Any:
    return globals()[name] if name in globals() else __getattr__(name)


class ArtistImageNetworkError(RuntimeError):
    """Raised on DNS, connection, or timeout errors so batch sync can stop cleanly offline."""


class ArtistImageRateLimitError(RuntimeError):
    """Raised on HTTP 429 or Deezer quota errors."""


@dataclass(frozen=True)
class ArtistFetchResult:
    artist_key: str
    status: str  # matched | not_found | error | skipped
    image_path: Optional[str]
    image_source: Optional[str]
    external_id: Optional[str]
    image_sha256: Optional[str]
    error: Optional[str] = None


def is_allowed_artist_image_url(url: str) -> bool:
    """HTTPS-only allowlist check against Deezer CDN hosts (blocks SSRF/redirects/creds)."""
    if not isinstance(url, str) or not url.strip():
        return False
    parts = urlsplit(url.strip())
    if parts.scheme.lower() != "https":
        return False
    if parts.username or parts.password:
        return False
    try:
        port = parts.port
    except ValueError:
        return False
    if port not in (None, 443):
        return False
    host = (parts.hostname or "").lower()
    return host in ALLOWED_IMAGE_HOSTS


def is_placeholder_artist_image_url(url: str) -> bool:
    """Rejects known Deezer blank/default artist portrait URLs."""
    if not isinstance(url, str):
        return True
    cleaned = url.strip().lower()
    if not cleaned:
        return True
    if "/images/artist//" in cleaned or "/default" in cleaned or "no_picture" in cleaned:
        return True
    if DEEZER_EMPTY_MD5 in cleaned:
        return True
    match = _DEEZER_HASH_RE.search(cleaned)
    if match is not None:
        token = match.group(1)
        if not _HEX32_RE.match(token) or token == DEEZER_EMPTY_MD5:
            return True
    return False


def detect_image_format(data: bytes) -> Optional[str]:
    """Validates image magic bytes and returns canonical extension ('jpg', 'png', 'webp')."""
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _parse_timestamp(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def should_fetch_artist(
    record: Optional[Dict[str, Any]],
    *,
    force: bool = False,
    now: Optional[datetime] = None,
) -> bool:
    """Determines whether an artist should be queried now, respecting TTL and manual lock."""
    if record is None:
        return True
    status = str(record.get("image_status") or "pending")
    if status == "manual":
        return force
    if record.get("artist_key") == utils.COMPILATION_ARTIST_KEY:
        return force
    if force:
        return True
    if status == "matched":
        image_path = record.get("image_path")
        return not (isinstance(image_path, str) and image_path and Path(image_path).is_file())
    if status == "pending":
        return True

    fetched_dt = _parse_timestamp(record.get("fetched_at"))
    if fetched_dt is None:
        return True
    current = now if now is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    elapsed_s = (current - fetched_dt).total_seconds()
    if status == "not_found":
        return elapsed_s >= NOT_FOUND_TTL_SECONDS
    if status == "error":
        return elapsed_s >= ERROR_TTL_SECONDS
    return True


def _candidate_image_url(item: Dict[str, Any]) -> Optional[str]:
    for field in ("picture_big", "picture_xl", "picture_medium"):
        raw = item.get(field)
        if isinstance(raw, str) and is_allowed_artist_image_url(raw) and not is_placeholder_artist_image_url(raw):
            return raw.strip()
    return None


def _normalize_album_title(title: str) -> str:
    return utils.normalize_track_title(title or "")


def pick_best_candidate(
    display_name: str,
    candidates: List[Dict[str, Any]],
    *,
    known_albums: Sequence[str] = (),
    exclude_ids: Collection[str] = (),
    fetch_albums: Optional[Callable[[str], List[str]]] = None,
) -> Optional[Dict[str, Any]]:
    """Selects the best Deezer artist candidate with strict rules for short names and ties."""
    target_key = utils.artist_key(display_name)
    folded_target = utils.normalize_artist_name(utils.canonical_artist_name(display_name))
    excluded = {str(x) for x in exclude_ids if x is not None}
    known_norm = {_normalize_album_title(a) for a in known_albums if _normalize_album_title(a)}

    scored: List[Dict[str, Any]] = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("id")
        if raw_id is None:
            continue
        cid = str(raw_id)
        if cid in excluded:
            continue
        cand_name = item.get("name")
        if not isinstance(cand_name, str) or not cand_name.strip():
            continue
        image_url = _candidate_image_url(item)
        if image_url is None:
            continue

        cand_key = utils.artist_key(cand_name)
        if cand_key == target_key:
            tier = 2
        else:
            # Short names (e.g. 'HIVI!', 'Tulus', 'eńau') require an exact normalized key.
            if len(folded_target) < 4:
                continue
            folded_cand = utils.normalize_artist_name(utils.canonical_artist_name(cand_name))
            ratio = _lazy("fuzz").ratio(folded_target, folded_cand)
            if ratio < 88:
                continue
            tier = 1

        nb_fan = int(item.get("nb_fan") or 0) if isinstance(item.get("nb_fan"), (int, float)) else 0
        nb_album = int(item.get("nb_album") or 0) if isinstance(item.get("nb_album"), (int, float)) else 0
        scored.append({
            "id": cid,
            "name": cand_name,
            "image_url": image_url,
            "tier": tier,
            "nb_fan": nb_fan,
            "nb_album": nb_album,
            "overlap": 0,
        })

    if not scored:
        return None

    scored.sort(key=lambda c: (c["tier"], c["nb_fan"], c["nb_album"]), reverse=True)
    top_tier = scored[0]["tier"]
    top_candidates = [c for c in scored if c["tier"] == top_tier]
    if len(top_candidates) > 1 and known_norm and fetch_albums is not None:
        for cand in top_candidates[:3]:
            try:
                titles = fetch_albums(cand["id"])
            except (ArtistImageNetworkError, ArtistImageRateLimitError):
                raise
            except Exception:
                continue
            cand_norm = {_normalize_album_title(t) for t in titles if _normalize_album_title(t)}
            cand["overlap"] = len(known_norm & cand_norm)

    scored.sort(key=lambda c: (c["tier"], c["overlap"], c["nb_fan"], c["nb_album"]), reverse=True)
    return scored[0]


def _deezer_get_json(
    path: str,
    params: Optional[Dict[str, Any]] = None,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    req = _lazy("requests")
    url = f"https://{DEEZER_API_HOST}{path}"
    attempts = len(RATE_LIMIT_BACKOFFS) + 1
    for attempt in range(attempts):
        try:
            resp = req.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT_S,
                allow_redirects=False,
                headers={"User-Agent": USER_AGENT},
            )
        except (req.exceptions.ConnectionError, req.exceptions.Timeout) as err:
            raise ArtistImageNetworkError(str(err) or "Network error") from err
        except req.exceptions.RequestException as err:
            raise ArtistImageNetworkError(str(err) or "Request error") from err

        if 300 <= resp.status_code < 400:
            raise ValueError(f"Unexpected redirect ({resp.status_code}) from Deezer API")
        if resp.status_code == 429:
            if attempt < len(RATE_LIMIT_BACKOFFS):
                sleep_fn(RATE_LIMIT_BACKOFFS[attempt])
                continue
            raise ArtistImageRateLimitError("Deezer API rate limit exceeded (HTTP 429)")
        if resp.status_code != 200:
            raise RuntimeError(f"Deezer API returned HTTP {resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as err:
            raise RuntimeError("Invalid JSON response from Deezer API") from err
        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected JSON payload from Deezer API")

        error_obj = payload.get("error")
        if isinstance(error_obj, dict) and error_obj.get("code") == 4:
            if attempt < len(RATE_LIMIT_BACKOFFS):
                sleep_fn(RATE_LIMIT_BACKOFFS[attempt])
                continue
            raise ArtistImageRateLimitError("Deezer API quota exceeded")
        return payload

    raise ArtistImageRateLimitError("Deezer API rate limit exceeded")


def _fetch_deezer_album_titles(
    external_id: str,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[str]:
    if not str(external_id).isdigit():
        return []
    payload = _deezer_get_json(f"/artist/{external_id}/albums", params={"limit": 25}, sleep_fn=sleep_fn)
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    return [str(item["title"]) for item in data if isinstance(item, dict) and isinstance(item.get("title"), str)]


def search_deezer_artist(
    display_name: str,
    *,
    known_albums: Sequence[str] = (),
    exclude_ids: Collection[str] = (),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Optional[Dict[str, Any]]:
    """Queries Deezer artist search and returns the best validated candidate, or None."""
    payload = _deezer_get_json("/search/artist", params={"q": display_name, "limit": 8}, sleep_fn=sleep_fn)
    data = payload.get("data")
    if not isinstance(data, list) or not data:
        return None
    return pick_best_candidate(
        display_name,
        data,
        known_albums=known_albums,
        exclude_ids=exclude_ids,
        fetch_albums=lambda cid: _fetch_deezer_album_titles(cid, sleep_fn=sleep_fn),
    )


def download_artist_image(url: str, dest_dir: Path, artist_key: str) -> Tuple[Path, str]:
    """Safely downloads and validates an artist portrait, writing atomically via .part."""
    if not is_allowed_artist_image_url(url):
        raise ValueError("Artist image URL is not allowed.")
    if is_placeholder_artist_image_url(url):
        raise ValueError("Artist image URL is a placeholder.")

    req = _lazy("requests")
    try:
        resp = req.get(
            url,
            timeout=REQUEST_TIMEOUT_S,
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": USER_AGENT},
        )
    except (req.exceptions.ConnectionError, req.exceptions.Timeout) as err:
        raise ArtistImageNetworkError(str(err) or "Network error") from err
    except req.exceptions.RequestException as err:
        raise ArtistImageNetworkError(str(err) or "Request error") from err

    try:
        if 300 <= resp.status_code < 400:
            raise ValueError(f"Redirect rejected ({resp.status_code}) while downloading artist image.")
        if resp.status_code == 429:
            raise ArtistImageRateLimitError("Rate limited while downloading artist image.")
        if resp.status_code != 200:
            raise ValueError(f"Artist image download returned HTTP {resp.status_code}.")

        raw_len = resp.headers.get("Content-Length") if hasattr(resp, "headers") and resp.headers else None
        if raw_len:
            try:
                if int(raw_len) > MAX_IMAGE_BYTES:
                    raise ValueError("Artist image exceeds maximum allowed size.")
            except ValueError as err:
                if "maximum allowed size" in str(err):
                    raise

        buf = bytearray()
        for chunk in resp.iter_content(chunk_size=32 * 1024):
            if not chunk:
                continue
            buf.extend(chunk)
            if len(buf) > MAX_IMAGE_BYTES:
                raise ValueError("Artist image exceeds maximum allowed size.")
    finally:
        close = getattr(resp, "close", None)
        if callable(close):
            close()

    data = bytes(buf)
    if len(data) < MIN_IMAGE_BYTES:
        raise ValueError("Artist image file is too small.")

    ext = detect_image_format(data)
    if ext is None:
        raise ValueError("Downloaded artist image is not a valid JPEG, PNG, or WebP file.")

    sha256 = hashlib.sha256(data).hexdigest()
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / utils.artist_image_filename(artist_key, ext)
    part = target.with_name(f"{target.name}.part")
    try:
        with open(part, "wb") as fh:
            fh.write(data)
        os.replace(part, target)
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    for other_ext in _IMAGE_EXTS:
        if other_ext == ext:
            continue
        stale = dest_dir / utils.artist_image_filename(artist_key, other_ext)
        if stale != target and stale.is_file():
            try:
                stale.unlink(missing_ok=True)
            except OSError:
                pass

    return target, sha256


def fetch_artist_image(
    artist_key: str,
    display_name: str,
    dest_dir: Path,
    *,
    known_albums: Sequence[str] = (),
    exclude_ids: Collection[str] = (),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ArtistFetchResult:
    """Looks up and downloads the best portrait for one artist."""
    if artist_key == utils.COMPILATION_ARTIST_KEY:
        return ArtistFetchResult(
            artist_key=artist_key,
            status="not_found",
            image_path=None,
            image_source=PROVIDER_NAME,
            external_id=None,
            image_sha256=None,
        )

    candidate = search_deezer_artist(
        display_name,
        known_albums=known_albums,
        exclude_ids=exclude_ids,
        sleep_fn=sleep_fn,
    )
    if candidate is None:
        return ArtistFetchResult(
            artist_key=artist_key,
            status="not_found",
            image_path=None,
            image_source=PROVIDER_NAME,
            external_id=None,
            image_sha256=None,
        )

    try:
        path, sha256 = download_artist_image(candidate["image_url"], dest_dir, artist_key)
    except (ArtistImageNetworkError, ArtistImageRateLimitError):
        raise
    except Exception as err:
        return ArtistFetchResult(
            artist_key=artist_key,
            status="error",
            image_path=None,
            image_source=PROVIDER_NAME,
            external_id=candidate["id"],
            image_sha256=None,
            error=str(err),
        )

    return ArtistFetchResult(
        artist_key=artist_key,
        status="matched",
        image_path=str(path),
        image_source=PROVIDER_NAME,
        external_id=candidate["id"],
        image_sha256=sha256,
    )
