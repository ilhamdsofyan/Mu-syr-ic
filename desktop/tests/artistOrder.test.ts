import assert from "node:assert/strict";
import { test } from "node:test";
import {
  artistInitials,
  buildArtistSummaries,
  COMPILATION_ARTIST_KEY,
  fallbackArtistKey,
  sortArtistAlbums,
  sortArtistSongs,
} from "../src/features/library/artistOrder.ts";
import type { HistoryEntry, LibrarySong } from "../src/lib/types.ts";

function makeAlbum(cid: number, artist: string, album: string, year: string | null): HistoryEntry {
  return {
    collection_id: cid,
    artist,
    album,
    year,
    track_count: 10,
    folder_path: null,
    downloaded_tracks: 2,
  };
}

function makeSong(
  cid: number,
  artist: string,
  album: string,
  year: string | null,
  disc: number,
  track: number,
  title: string,
  cover: string | null = null,
): LibrarySong {
  return {
    collection_id: cid,
    artist,
    album,
    year,
    disc,
    track,
    title,
    path: `/${artist}/${album}/${disc}-${track} - ${title}.m4a`,
    cover,
    has_lyrics: false,
    duration: 200,
  };
}

test("sortArtistAlbums orders by year desc, missing year last, then album asc", () => {
  const albums = [
    makeAlbum(1, "Sheila On 7", "Kisah Klasik", "2000"),
    makeAlbum(2, "Sheila On 7", "Unknown Year", null),
    makeAlbum(3, "Sheila On 7", "07 Des", "2002"),
    makeAlbum(4, "Sheila On 7", "Bonus 2002", "2002"),
  ];
  const sorted = sortArtistAlbums(albums);
  assert.deepEqual(
    sorted.map((a) => a.album),
    ["07 Des", "Bonus 2002", "Kisah Klasik", "Unknown Year"],
  );
});

test("sortArtistSongs orders deterministically by year desc -> disc asc -> track asc", () => {
  const albums = [
    makeAlbum(10, "Iwan Fals", "Sugali", "1984"),
    makeAlbum(20, "Iwan Fals", "Raya", "2013"),
  ];
  const songs = [
    makeSong(10, "Iwan Fals", "Sugali", "1984", 1, 2, "Rindu Tebal"),
    makeSong(20, "Iwan Fals", "Raya", null, 2, 1, "Disc 2 Track 1"),
    makeSong(20, "Iwan Fals", "Raya", null, 1, 2, "Disc 1 Track 2"),
    makeSong(20, "Iwan Fals", "Raya", null, 1, 1, "Disc 1 Track 1"),
    makeSong(10, "Iwan Fals", "Sugali", "1984", 1, 1, "Sugali"),
  ];
  const sorted = sortArtistSongs(songs, albums);
  assert.deepEqual(
    sorted.map((s) => `${s.album}:${s.disc}-${s.track}`),
    ["Raya:1-1", "Raya:1-2", "Raya:2-1", "Sugali:1-1", "Sugali:1-2"],
  );
});

test("fallbackArtistKey and artistInitials handle accents, punctuation, feat., and compilations", () => {
  assert.equal(fallbackArtistKey("Beyoncé"), "beyonce");
  assert.equal(fallbackArtistKey("eńau"), "enau");
  assert.equal(fallbackArtistKey(".Feast"), "feast");
  assert.equal(fallbackArtistKey("Coldplay (feat. BTS)"), "coldplay");
  assert.equal(fallbackArtistKey("Iwan Fals & Swami"), "iwan-fals-and-swami");
  assert.equal(fallbackArtistKey("Various Artists"), COMPILATION_ARTIST_KEY);
  assert.equal(artistInitials(".Feast"), "FE");
  assert.equal(artistInitials("Sheila On 7"), "SO");
  assert.equal(artistInitials("Tulus"), "TU");
});

test("buildArtistSummaries works without backendArtists (server-mode fallback)", () => {
  const albums = [
    makeAlbum(1, "Beyoncé", "Lemonade", "2016"),
    makeAlbum(2, "Beyonce", "Renaissance", "2022"),
  ];
  const songs = [
    makeSong(1, "Beyoncé", "Lemonade", "2016", 1, 1, "Pray You Catch Me", "/cover1.jpg"),
    makeSong(2, "Beyonce", "Renaissance", "2022", 1, 1, "I'm That Girl"),
  ];
  const summaries = buildArtistSummaries(albums, songs);
  assert.equal(summaries.length, 1);
  assert.equal(summaries[0].artist_key, "beyonce");
  assert.equal(summaries[0].album_count, 2);
  assert.equal(summaries[0].song_count, 2);
  assert.equal(summaries[0].fallback_cover, "/cover1.jpg");
  assert.deepEqual(summaries[0].songs.map((s) => s.title), ["I'm That Girl", "Pray You Catch Me"]);
});
