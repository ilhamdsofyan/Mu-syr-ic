"""Unit tests for artist identity normalization, DB migration, image client security, and sync."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from musyric import artist_image_client, config, db, service, sidecar, utils


FAKE_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 512
FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 512
FAKE_WEBP = b"RIFF\x00\x02\x00\x00WEBP" + b"\x00" * 512


class _FakeResponse:
    def __init__(self, status_code=200, *, json_data=None, chunks=(), headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self._chunks = list(chunks)
        self.headers = headers or {}
        self.closed = False

    def json(self):
        return self._json_data

    def iter_content(self, chunk_size=32768):
        for chunk in self._chunks:
            yield chunk

    def close(self):
        self.closed = True


class ArtistIdentityTests(unittest.TestCase):
    def test_case_whitespace_and_diacritics(self):
        self.assertEqual(utils.artist_key("  Sheila   On 7 "), "sheila-on-7")
        self.assertEqual(utils.artist_key("Beyoncé"), utils.artist_key("Beyonce"))
        self.assertEqual(utils.artist_key("eńau"), "enau")
        self.assertEqual(utils.artist_key(".Feast"), "feast")
        self.assertEqual(utils.artist_key("HIVI!"), "hivi")
        self.assertEqual(utils.artist_key("Guns N' Roses"), "guns-n-roses")

    def test_collaborations_and_ampersands(self):
        self.assertEqual(utils.artist_key("Coldplay (feat. Beyoncé)"), "coldplay")
        self.assertEqual(utils.artist_key("Iwan Fals ft. Swami"), "iwan-fals")
        self.assertEqual(utils.artist_key("Iwan Fals & Swami"), "iwan-fals-and-swami")
        self.assertNotEqual(utils.artist_key("Iwan Fals & Swami"), utils.artist_key("Iwan Fals"))
        self.assertEqual(utils.artist_key("Simon & Garfunkel"), utils.artist_key("Simon and Garfunkel"))

    def test_compilations(self):
        for name in ("Various Artists", "various artist", "VA", "V.A.", "Original Soundtrack", "OST"):
            self.assertEqual(utils.artist_key(name), utils.COMPILATION_ARTIST_KEY, name)
            self.assertTrue(utils.is_compilation_artist(name))
            self.assertEqual(utils.canonical_artist_name(name), utils.COMPILATION_DISPLAY_NAME)

    def test_non_latin_key_and_safe_filename(self):
        key = utils.artist_key("宇多田ヒカル")
        self.assertTrue(key)
        filename = utils.artist_image_filename(key, "jpeg")
        self.assertTrue(filename.endswith(".jpg"))
        self.assertRegex(filename, r"^[a-z0-9-]+-[0-9a-f]{12}\.jpg$")
        with self.assertRaises(ValueError):
            utils.artist_image_filename("coldplay", "svg")


class ArtistDbMigrationTests(unittest.TestCase):
    def test_legacy_db_migration_is_additive_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            music_dir = Path(tmp) / "music"
            data_dir.mkdir()
            music_dir.mkdir()
            db_path = data_dir / "history.db"

            # Create a legacy v3 DB without the artists table.
            with closing(sqlite3.connect(str(db_path))) as conn, conn:
                conn.execute("""
                    CREATE TABLE albums (
                        collection_id INTEGER PRIMARY KEY,
                        artist TEXT NOT NULL,
                        album TEXT NOT NULL,
                        track_count INTEGER,
                        year TEXT,
                        folder_path TEXT,
                        last_downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("""
                    CREATE TABLE tracks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        collection_id INTEGER NOT NULL,
                        disc_number INTEGER NOT NULL DEFAULT 1,
                        track_number INTEGER NOT NULL,
                        title TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        duration REAL,
                        downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(collection_id, disc_number, track_number)
                    )
                """)
                conn.executemany(
                    "INSERT INTO albums (collection_id, artist, album, track_count, year, folder_path) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (1, "Sheila On 7", "07 Des", 14, "2002", str(music_dir / "Sheila On 7" / "07 Des")),
                        (2, "Beyoncé", "Lemonade", 12, "2016", str(music_dir / "Beyonce" / "Lemonade")),
                        (3, ".Feast", "Multiverses", 11, "2017", str(music_dir / ".Feast" / "Multiverses")),
                    ],
                )

            with config.user_folders(data_dir, music_dir):
                db._initialized_db_paths.discard(db_path)
                db.init_db()
                artists = {a["artist_key"]: a for a in db.get_all_artists()}
                self.assertIn("sheila-on-7", artists)
                self.assertIn("beyonce", artists)
                self.assertIn("feast", artists)
                self.assertEqual(artists["feast"]["display_name"], ".Feast")

                # Update one row and re-run migration directly to prove idempotency.
                db.update_artist_image(
                    "sheila-on-7",
                    image_path="/fake/sheila.jpg",
                    image_source="deezer",
                    external_id="12345",
                    image_status="matched",
                    image_sha256="abc123",
                )
                db._create_schema(db_path)
                after = db.get_artist("sheila-on-7")
                self.assertIsNotNone(after)
                assert after is not None
                self.assertEqual(after["image_status"], "matched")
                self.assertEqual(after["image_path"], "/fake/sheila.jpg")
                self.assertEqual(after["image_sha256"], "abc123")


class ArtistImageSecurityAndDisambiguationTests(unittest.TestCase):
    def test_url_allowlist_and_placeholder_rejection(self):
        good = "https://cdn-images.dzcdn.net/images/artist/0123456789abcdef0123456789abcdef/500x500-000000-80-0-0.jpg"
        self.assertTrue(artist_image_client.is_allowed_artist_image_url(good))
        self.assertFalse(artist_image_client.is_placeholder_artist_image_url(good))

        for bad in (
            "http://cdn-images.dzcdn.net/images/artist/0123456789abcdef0123456789abcdef/500x500.jpg",
            "https://evil.example/images/artist/0123456789abcdef0123456789abcdef/500x500.jpg",
            "https://127.0.0.1/secret.jpg",
            "https://169.254.169.254/latest/meta-data",
            "https://user:pass@cdn-images.dzcdn.net/images/artist/0123456789abcdef0123456789abcdef/500x500.jpg",
            "https://cdn-images.dzcdn.net:8443/images/artist/0123456789abcdef0123456789abcdef/500x500.jpg",
        ):
            self.assertFalse(artist_image_client.is_allowed_artist_image_url(bad), bad)

        for placeholder in (
            "",
            "https://cdn-images.dzcdn.net/images/artist//500x500-000000-80-0-0.jpg",
            f"https://cdn-images.dzcdn.net/images/artist/{artist_image_client.DEEZER_EMPTY_MD5}/500x500.jpg",
            "https://cdn-images.dzcdn.net/images/artist/default/500x500.jpg",
            "https://cdn-images.dzcdn.net/images/misc/no_picture.jpg",
        ):
            self.assertTrue(artist_image_client.is_placeholder_artist_image_url(placeholder), placeholder)

    def test_download_rejects_redirect_oversize_and_non_image(self):
        good_url = "https://cdn-images.dzcdn.net/images/artist/0123456789abcdef0123456789abcdef/500x500-000000-80-0-0.jpg"
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "artists"
            fake_req = mock.MagicMock()
            fake_req.exceptions.ConnectionError = ConnectionError
            fake_req.exceptions.Timeout = TimeoutError
            fake_req.exceptions.RequestException = Exception

            with mock.patch.object(artist_image_client, "requests", fake_req):
                # Redirect must be rejected and allow_redirects=False enforced.
                fake_req.get.return_value = _FakeResponse(302, headers={"Location": "https://evil.example/x.jpg"})
                with self.assertRaises(ValueError):
                    artist_image_client.download_artist_image(good_url, dest, "coldplay")
                self.assertIs(fake_req.get.call_args.kwargs.get("allow_redirects"), False)

                # Oversized Content-Length header rejected.
                fake_req.get.return_value = _FakeResponse(
                    200,
                    chunks=[FAKE_JPEG],
                    headers={"Content-Length": str(artist_image_client.MAX_IMAGE_BYTES + 1)},
                )
                with self.assertRaises(ValueError):
                    artist_image_client.download_artist_image(good_url, dest, "coldplay")

                # Oversized streamed body rejected without header.
                big_chunk = b"\xff\xd8\xff" + b"\x00" * (artist_image_client.MAX_IMAGE_BYTES + 10)
                fake_req.get.return_value = _FakeResponse(200, chunks=[big_chunk])
                with self.assertRaises(ValueError):
                    artist_image_client.download_artist_image(good_url, dest, "coldplay")

                # HTML / SVG / tiny payload rejected and leaves no .part file.
                for corrupt in (b"<html><body>not an image</body></html>" * 20, b"<svg></svg>" * 40, b"\xff\xd8\xfftiny"):
                    fake_req.get.return_value = _FakeResponse(200, chunks=[corrupt])
                    with self.assertRaises(ValueError):
                        artist_image_client.download_artist_image(good_url, dest, "coldplay")

                self.assertEqual(list(dest.glob("*.part")) if dest.exists() else [], [])

                # Valid JPEG, PNG, and WebP succeed atomically with exact SHA-256.
                for payload, expected_ext in ((FAKE_JPEG, ".jpg"), (FAKE_PNG, ".png"), (FAKE_WEBP, ".webp")):
                    fake_req.get.return_value = _FakeResponse(200, chunks=[payload])
                    saved, sha256 = artist_image_client.download_artist_image(good_url, dest, "coldplay")
                    self.assertTrue(saved.is_file())
                    self.assertTrue(saved.name.endswith(expected_ext))
                    self.assertEqual(sha256, hashlib.sha256(payload).hexdigest())

    def test_disambiguation_album_crosscheck_and_short_name_strictness(self):
        pic_a = "https://cdn-images.dzcdn.net/images/artist/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/500x500.jpg"
        pic_b = "https://cdn-images.dzcdn.net/images/artist/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/500x500.jpg"
        candidates = [
            {"id": 100, "name": "Iwan Fals", "nb_fan": 90000, "nb_album": 5, "picture_big": pic_a},
            {"id": 200, "name": "Iwan Fals", "nb_fan": 1200, "nb_album": 2, "picture_big": pic_b},
        ]
        best_default = artist_image_client.pick_best_candidate("Iwan Fals", candidates)
        assert best_default is not None
        self.assertEqual(best_default["id"], "100")

        best_with_album = artist_image_client.pick_best_candidate(
            "Iwan Fals",
            candidates,
            known_albums=["Album Khusus B"],
            fetch_albums=lambda cid: ["Album Khusus B"] if cid == "200" else ["Other Album"],
        )
        assert best_with_album is not None
        self.assertEqual(best_with_album["id"], "200")

        # Short Indonesian name must not fuzzy-match a longer different band.
        near_miss = [{"id": 999, "name": "Hivi Band", "nb_fan": 5000, "picture_big": pic_a}]
        self.assertIsNone(artist_image_client.pick_best_candidate("HIVI!", near_miss))

    def test_negative_caching_ttl_and_manual_protection(self):
        now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
        self.assertFalse(artist_image_client.should_fetch_artist({
            "artist_key": "enau",
            "image_status": "not_found",
            "fetched_at": (now - timedelta(days=3)).isoformat(),
        }, now=now))
        self.assertTrue(artist_image_client.should_fetch_artist({
            "artist_key": "enau",
            "image_status": "not_found",
            "fetched_at": (now - timedelta(days=8)).isoformat(),
        }, now=now))
        self.assertFalse(artist_image_client.should_fetch_artist({
            "artist_key": "enau",
            "image_status": "error",
            "fetched_at": (now - timedelta(hours=2)).isoformat(),
        }, now=now))
        self.assertTrue(artist_image_client.should_fetch_artist({
            "artist_key": "enau",
            "image_status": "error",
            "fetched_at": (now - timedelta(hours=7)).isoformat(),
        }, now=now))
        self.assertFalse(artist_image_client.should_fetch_artist({
            "artist_key": "tulus",
            "image_status": "manual",
            "fetched_at": (now - timedelta(days=90)).isoformat(),
        }, force=False, now=now))
        self.assertTrue(artist_image_client.should_fetch_artist({
            "artist_key": "tulus",
            "image_status": "manual",
            "fetched_at": (now - timedelta(days=90)).isoformat(),
        }, force=True, now=now))
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "tulus.jpg"
            photo.write_bytes(FAKE_JPEG)
            self.assertFalse(artist_image_client.should_fetch_artist({
                "artist_key": "tulus",
                "image_status": "matched",
                "image_path": str(photo),
            }, now=now))
            self.assertTrue(artist_image_client.should_fetch_artist({
                "artist_key": "tulus",
                "image_status": "matched",
                "image_path": str(Path(tmp) / "missing.jpg"),
            }, now=now))


class ArtistDeleteAndWorkerTests(unittest.TestCase):
    def test_partial_and_full_album_delete_preserve_artist_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            music_dir = Path(tmp) / "music"
            data_dir.mkdir()
            music_dir.mkdir()
            with config.user_folders(data_dir, music_dir):
                db.init_db()
                alb1 = music_dir / "Tulus" / "Gajah"
                alb2 = music_dir / "Tulus" / "Manusia"
                alb1.mkdir(parents=True)
                alb2.mkdir(parents=True)
                f1 = alb1 / "01 - Gajah.m4a"
                f2 = alb2 / "01 - Hati-Hati di Jalan.m4a"
                f1.write_bytes(b"audio1")
                f2.write_bytes(b"audio2")

                db.record_download(101, "Tulus", "Gajah", 1, "2014", alb1, 1, "Gajah", f1, duration=200.0)
                db.record_download(102, "Tulus", "Manusia", 1, "2022", alb2, 1, "Hati-Hati di Jalan", f2, duration=240.0)

                artists_dir = config.artist_images_dir()
                artists_dir.mkdir(parents=True, exist_ok=True)
                photo = artists_dir / utils.artist_image_filename("tulus", "jpg")
                photo.write_bytes(FAKE_JPEG)
                sha = hashlib.sha256(FAKE_JPEG).hexdigest()
                db.update_artist_image(
                    "tulus",
                    display_name="Tulus",
                    image_path=str(photo),
                    image_source="deezer",
                    external_id="1619043",
                    image_status="matched",
                    image_sha256=sha,
                )

                # Deleting 1 of 2 albums keeps artist record and photo intact.
                service.delete_album(101)
                self.assertTrue(photo.is_file())
                rec = db.get_artist("tulus")
                self.assertIsNotNone(rec)
                assert rec is not None
                self.assertEqual(rec["image_status"], "matched")

                # Deleting the last album also leaves cached artist photo untouched.
                service.delete_album(102)
                self.assertTrue(photo.is_file())
                rec2 = db.get_artist("tulus")
                self.assertIsNotNone(rec2)
                assert rec2 is not None
                self.assertEqual(rec2["image_sha256"], sha)

    def test_sidecar_worker_emits_updates_and_stops_on_offline(self):
        emitted = []
        targets = [
            {"artist_key": "a", "display_name": "Artist A", "known_albums": [], "external_id": None},
            {"artist_key": "b", "display_name": "Artist B", "known_albums": [], "external_id": None},
            {"artist_key": "c", "display_name": "Artist C", "known_albums": [], "external_id": None},
        ]

        def fake_sync(akey, force=False):
            if akey == "b":
                raise artist_image_client.ArtistImageNetworkError("DNS failed")
            return {"artist_key": akey, "display_name": f"Artist {akey.upper()}", "image_status": "matched"}

        worker = sidecar.ArtistSyncWorker()
        with mock.patch.object(sidecar, "_emit", side_effect=emitted.append), \
                mock.patch.object(sidecar.service, "list_artists_for_sync", return_value=targets), \
                mock.patch.object(sidecar.service, "sync_artist_image_one", side_effect=fake_sync), \
                mock.patch.object(sidecar, "ARTIST_SYNC_DELAY_S", 0):
            res = worker.start(force=False)
            self.assertTrue(res["started"])
            self.assertEqual(res["total"], 3)
            deadline = time.monotonic() + 3.0
            while worker._running and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertFalse(worker._running)

        updated_events = [e["data"] for e in emitted if e["event"] == "artist_image_updated"]
        sync_events = [e["data"] for e in emitted if e["event"] == "artist_sync"]
        self.assertEqual(len(updated_events), 1)
        self.assertEqual(updated_events[0]["artist_key"], "a")
        self.assertEqual(sync_events[-1]["state"], "offline")
        self.assertTrue(sync_events[-1]["offline"])
        self.assertEqual(sync_events[-1]["matched"], 1)


if __name__ == "__main__":
    unittest.main()
