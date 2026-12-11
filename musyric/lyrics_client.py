import requests
from typing import Optional
from dataclasses import dataclass
import os
import re

USER_AGENT = "Musyric/0.1.0 (https://github.com/ilhamdsofyan/Mu-syr-ic)"

@dataclass
class LyricsData:
    plain_lyrics: Optional[str] = None
    synced_lyrics: Optional[str] = None

# Synced lyrics are timed to one recording. LRCLIB's own /get matching allows about 2 s; a result
# further off is a different edit (radio, live, extended) whose timestamps will drift.
SYNC_TOLERANCE_S = 3


def _from_result(data: dict, duration_s: Optional[int]) -> Optional[LyricsData]:
    """LyricsData from one LRCLIB record, keeping synced lyrics only when its length fits the audio."""
    plain = data.get("plainLyrics")
    synced = data.get("syncedLyrics")
    length = data.get("duration")
    if synced and duration_s and isinstance(length, (int, float)) and abs(length - duration_s) > SYNC_TOLERANCE_S:
        synced = None
    if not plain and not synced:
        return None
    return LyricsData(plain_lyrics=plain, synced_lyrics=synced)


def clean_track_title(title: str) -> str:
    """Strip common noise from track titles that may prevent lyrics lookup."""
    t = re.sub(r'\(feat\..*?\)', '', title, flags=re.IGNORECASE)
    t = re.sub(r'\[feat\..*?\]', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\(remaster.*?\)', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\[remaster.*?\]', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\(official.*?\)', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\(from\s+".*?"\)', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\s+-\s+.*remaster.*', '', t, flags=re.IGNORECASE)
    return t.strip(' .-_')

def fetch_lyrics(track_name: str, artist_name: str, album_name: Optional[str] = None, duration_s: Optional[int] = None) -> LyricsData:
    """
    Fetches plain and synced lyrics from LRCLIB using multi-tiered fallback.
    App credentials are optional and read only from the environment, never from source code.
    """
    base_url = "https://lrclib.net/api"
    headers = {"User-Agent": USER_AGENT}
    app_id = os.getenv("LRCLIB_APP_ID")
    api_key = os.getenv("LRCLIB_API_KEY")
    if app_id and api_key:
        headers["Lrclib-App-Id"] = app_id
        headers["Lrclib-Api-Key"] = api_key

    cleaned_title = clean_track_title(track_name)
    titles_to_try = [track_name]
    if cleaned_title and cleaned_title.lower() != track_name.lower():
        titles_to_try.append(cleaned_title)

    # 1. Try exact /api/get
    # 1a. With album & duration
    for t in titles_to_try:
        params = {"track_name": t, "artist_name": artist_name}
        if album_name:
            params["album_name"] = album_name
        if duration_s:
            params["duration"] = str(duration_s)
        try:
            resp = requests.get(f"{base_url}/get", params=params, headers=headers, timeout=5)
            if resp.status_code == 200:
                found = _from_result(resp.json(), duration_s)
                if found:
                    return found
        except Exception:
            pass

    # 1b. Without album restriction
    for t in titles_to_try:
        params = {"track_name": t, "artist_name": artist_name}
        if duration_s:
            params["duration"] = str(duration_s)
        try:
            resp = requests.get(f"{base_url}/get", params=params, headers=headers, timeout=5)
            if resp.status_code == 200:
                found = _from_result(resp.json(), duration_s)
                if found:
                    return found
        except Exception:
            pass

    # 1c. Without duration or album restriction (pure track + artist)
    for t in titles_to_try:
        params = {"track_name": t, "artist_name": artist_name}
        try:
            resp = requests.get(f"{base_url}/get", params=params, headers=headers, timeout=5)
            if resp.status_code == 200:
                found = _from_result(resp.json(), duration_s)
                if found:
                    return found
        except Exception:
            pass

    # 2. Try /api/search with specific fields & query
    search_queries = [
        {"track_name": cleaned_title, "artist_name": artist_name},
        {"q": f"{artist_name} {cleaned_title}"},
    ]
    if cleaned_title.lower() != track_name.lower():
        search_queries.append({"q": f"{artist_name} {track_name}"})

    for s_params in search_queries:
        try:
            resp = requests.get(f"{base_url}/search", params=s_params, headers=headers, timeout=5)
            if resp.status_code == 200:
                results = resp.json()
                if results and isinstance(results, list):
                    # Sort candidates: prefer syncedLyrics, then duration proximity
                    # Prefer synced lyrics whose length fits the audio, then the closest length.
                    def sort_key(item):
                        usable = _from_result(item, duration_s)
                        has_synced = 1 if usable and usable.synced_lyrics else 0
                        has_plain = 1 if item.get("plainLyrics") else 0
                        length = item.get("duration")
                        dur_diff = abs(length - duration_s) if duration_s and isinstance(length, (int, float)) else 0
                        return (has_synced, has_plain, -dur_diff)

                    results.sort(key=sort_key, reverse=True)
                    for res in results:
                        found = _from_result(res, duration_s)
                        if found:
                            return found
        except Exception:
            pass

    return LyricsData()
