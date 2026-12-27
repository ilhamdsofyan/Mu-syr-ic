import type { ArtistImageStatus, HistoryEntry, LibraryArtist, LibrarySong } from "../../lib/types";

export const COMPILATION_ARTIST_KEY = "various-artists";
const COMPILATION_DISPLAY_NAME = "Various Artists";
const COMPILATION_ALIASES = new Set([
  "various artists", "various artist", "various", "va", "v a",
  "compilation", "soundtrack", "original soundtrack", "ost",
  "multi artist", "multi artists",
]);
const FEAT_PAREN_RE = /\s*[([](?:feat\.?|ft\.?|featuring|with)\s+[^)\]]*[)\]]/gi;
const FEAT_TAIL_RE = /\s+(?:feat\.?|ft\.?|featuring)\s+.+$/i;
const APOSTROPHE_RE = /['\u2018\u2019`]+/g;
const NON_WORD_RUN_RE = /[^\p{L}\p{N}]+/gu;
const YEAR_RE = /^(\d{4})/;

export type ArtistSummary = {
  artist_key: string;
  display_name: string;
  image_path: string | null;
  image_status: ArtistImageStatus;
  image_source: string | null;
  external_id: string | null;
  image_sha256: string | null;
  fetched_at: string | null;
  updated_at: string | null;
  album_count: number;
  song_count: number;
  fallback_cover: string | null;
  albums: HistoryEntry[];
  songs: LibrarySong[];
};

export function canonicalArtistName(artist: string): string {
  const collapsed = (artist ?? "").trim().replace(/\s+/g, " ");
  if (!collapsed) return "Unknown Artist";
  const cleaned = collapsed
    .replace(FEAT_PAREN_RE, "")
    .replace(FEAT_TAIL_RE, "")
    .replace(/\s+/g, " ")
    .replace(/^[\s\-–—,]+|[\s\-–—,]+$/g, "");
  const base = cleaned || collapsed;
  const folded = base
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();
  const plain = folded.replace(NON_WORD_RUN_RE, " ").trim().replace(/\s+/g, " ");
  return COMPILATION_ALIASES.has(plain) ? COMPILATION_DISPLAY_NAME : base;
}

/**
 * Fallback normalization matching musyric/utils.py::artist_key for server-mode
 * or legacy payloads that omit artist_key.
 */
export function fallbackArtistKey(artist: string): string {
  const raw = (artist ?? "").trim().replace(/\s+/g, " ");
  if (!raw) return "unknown-artist";
  const canonical = canonicalArtistName(raw);
  const folded = canonical
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(APOSTROPHE_RE, "");
  const slug = folded.replace(NON_WORD_RUN_RE, "-").replace(/^-+|-+$/g, "");
  if (!slug) {
    // Stable FNV-1a hex suffix for symbol-only names.
    let h = 2166136261;
    const lower = raw.toLowerCase();
    for (let i = 0; i < lower.length; i++) {
      h ^= lower.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return `artist-${(h >>> 0).toString(16).padStart(8, "0")}`;
  }
  return COMPILATION_ALIASES.has(slug.replace(/-/g, " ")) ? COMPILATION_ARTIST_KEY : slug;
}

export function artistInitials(displayName: string): string {
  const words = (displayName ?? "")
    .normalize("NFKC")
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

export function parseAlbumYear(year: string | null | undefined): number {
  if (!year) return -1;
  const match = YEAR_RE.exec(year.trim());
  if (!match) return -1;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) ? parsed : -1;
}

export function sortArtistAlbums(albums: readonly HistoryEntry[]): HistoryEntry[] {
  return [...albums].sort((a, b) => {
    const ya = parseAlbumYear(a.year);
    const yb = parseAlbumYear(b.year);
    if (ya !== yb) return yb - ya;
    const nameCmp = a.album.toLowerCase().localeCompare(b.album.toLowerCase());
    if (nameCmp !== 0) return nameCmp;
    return a.collection_id - b.collection_id;
  });
}

export function sortArtistSongs(
  songs: readonly LibrarySong[],
  albums?: readonly HistoryEntry[],
): LibrarySong[] {
  const yearByCid = new Map<number, number>();
  if (albums) {
    for (const album of albums) {
      yearByCid.set(album.collection_id, parseAlbumYear(album.year));
    }
  }
  const songYear = (s: LibrarySong): number => {
    const direct = parseAlbumYear(s.year);
    if (direct >= 0) return direct;
    return yearByCid.get(s.collection_id) ?? -1;
  };
  return [...songs].sort((a, b) => {
    const ya = songYear(a);
    const yb = songYear(b);
    if (ya !== yb) return yb - ya;
    const albumCmp = a.album.toLowerCase().localeCompare(b.album.toLowerCase());
    if (albumCmp !== 0) return albumCmp;
    if (a.collection_id !== b.collection_id) return a.collection_id - b.collection_id;
    if (a.disc !== b.disc) return a.disc - b.disc;
    if (a.track !== b.track) return a.track - b.track;
    return a.title.toLowerCase().localeCompare(b.title.toLowerCase());
  });
}

export function buildArtistSummaries(
  albums: readonly HistoryEntry[],
  songs: readonly LibrarySong[],
  backendArtists?: readonly LibraryArtist[],
): ArtistSummary[] {
  const metaByKey = new Map<string, LibraryArtist>();
  if (backendArtists) {
    for (const artist of backendArtists) {
      metaByKey.set(artist.artist_key, artist);
    }
  }

  const albumsByKey = new Map<string, HistoryEntry[]>();
  const songsByKey = new Map<string, LibrarySong[]>();
  const displayByKey = new Map<string, string>();
  const coverByKey = new Map<string, string>();

  for (const album of albums) {
    const key = album.artist_key ?? fallbackArtistKey(album.artist);
    let bucket = albumsByKey.get(key);
    if (!bucket) {
      bucket = [];
      albumsByKey.set(key, bucket);
    }
    bucket.push(album);
    if (!displayByKey.has(key)) displayByKey.set(key, canonicalArtistName(album.artist));
  }

  for (const song of songs) {
    const key = song.artist_key ?? fallbackArtistKey(song.artist);
    let bucket = songsByKey.get(key);
    if (!bucket) {
      bucket = [];
      songsByKey.set(key, bucket);
    }
    bucket.push(song);
    if (!displayByKey.has(key)) displayByKey.set(key, canonicalArtistName(song.artist));
    if (song.cover && !coverByKey.has(key)) coverByKey.set(key, song.cover);
  }

  const allKeys = new Set<string>([...albumsByKey.keys(), ...songsByKey.keys()]);
  const out: ArtistSummary[] = [];

  for (const key of allKeys) {
    const meta = metaByKey.get(key);
    const artistAlbums = sortArtistAlbums(albumsByKey.get(key) ?? []);
    const artistSongs = sortArtistSongs(songsByKey.get(key) ?? [], artistAlbums);
    out.push({
      artist_key: key,
      display_name: meta?.display_name || displayByKey.get(key) || key,
      image_path: meta?.image_path ?? null,
      image_status: meta?.image_status ?? "pending",
      image_source: meta?.image_source ?? null,
      external_id: meta?.external_id ?? null,
      image_sha256: meta?.image_sha256 ?? null,
      fetched_at: meta?.fetched_at ?? null,
      updated_at: meta?.updated_at ?? null,
      album_count: artistAlbums.length,
      song_count: artistSongs.length,
      fallback_cover: meta?.fallback_cover ?? coverByKey.get(key) ?? null,
      albums: artistAlbums,
      songs: artistSongs,
    });
  }

  out.sort((a, b) => {
    const cmp = a.display_name.toLowerCase().localeCompare(b.display_name.toLowerCase());
    if (cmp !== 0) return cmp;
    return a.artist_key.localeCompare(b.artist_key);
  });
  return out;
}
