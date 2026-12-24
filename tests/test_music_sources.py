import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import music_sources  # noqa: E402
from public_audio import AudioDownloaderError  # noqa: E402


class MusicSourcesTests(unittest.TestCase):
    def test_jamendo_maps_fields_and_download_permission(self):
        payload = {
            "headers": {"status": "success"},
            "results": [
                {
                    "id": "1001",
                    "name": "Lofi Rain",
                    "artist_name": "Test Artist",
                    "album_name": "Test Album",
                    "album_image": "https://cdn.example.com/cover.jpg",
                    "duration": 185,
                    "audio": "https://cdn.example.com/track.mp3",
                    "audiodownload": "https://cdn.example.com/track-download.mp3",
                    "audiodownload_allowed": True,
                    "license_ccurl": "https://creativecommons.org/licenses/by/4.0/",
                },
                {
                    "id": "1002",
                    "name": "No Download Track",
                    "artist_name": "Test Artist",
                    "album_name": "Test Album",
                    "audio": "https://cdn.example.com/track2.mp3",
                    "audiodownload": "https://cdn.example.com/ignored.mp3",
                    "audiodownload_allowed": False,
                },
            ],
        }
        with mock.patch.object(music_sources, "_http_json", return_value=payload) as request:
            episodes = music_sources.search_jamendo("lofi", client_id="demo-client")
        self.assertEqual(len(episodes), 2)
        first, second = episodes
        self.assertEqual(first.title, "Lofi Rain")
        self.assertEqual(first.source, "jamendo")
        self.assertEqual(first.duration, 185)
        self.assertTrue(first.download_allowed)
        self.assertEqual(first.download_url, "https://cdn.example.com/track-download.mp3")
        self.assertEqual(first.page_url, "https://www.jamendo.com/track/1001")
        self.assertEqual(first.cover_url, "https://cdn.example.com/cover.jpg")
        self.assertIn("creativecommons.org", first.license)
        self.assertFalse(second.download_allowed)
        self.assertEqual(second.download_url, "")
        url = request.call_args.args[0]
        self.assertIn("api.jamendo.com/v3.0/tracks/", url)
        self.assertIn("client_id=demo-client", url)
        self.assertIn("audiodlformat=mp32", url)
        self.assertIn("include=licenses", url)

    def test_jamendo_requires_client_id(self):
        with mock.patch.dict(os.environ, {"JAMENDO_CLIENT_ID": ""}, clear=False):
            with self.assertRaises(AudioDownloaderError) as raised:
                music_sources.search_jamendo("lofi", client_id="")
        self.assertIn("Client ID", str(raised.exception))

    def test_audius_requires_open_download_url(self):
        payload = {
            "data": [
                {
                    "id": "abc",
                    "title": "Downloadable Track",
                    "duration": 120,
                    "genre": "Electronic",
                    "permalink": "/artist/downloadable-track",
                    "is_streamable": True,
                    "is_downloadable": True,
                    "user": {"name": "Artist A", "handle": "artista"},
                    "artwork": {"480x480": "https://cdn.example.com/art.jpg"},
                    "stream": {"url": "https://cdn.example.com/stream"},
                    "download": {"url": "https://cdn.example.com/original"},
                },
                {
                    "id": "def",
                    "title": "Preview Only",
                    "duration": 90,
                    "is_streamable": True,
                    "is_downloadable": True,
                    "user": {"name": "Artist B"},
                    "stream": {"url": "https://cdn.example.com/stream2"},
                    "download": None,
                },
                {"id": "ghi", "title": "Not Streamable", "is_streamable": False},
            ]
        }
        with mock.patch.object(music_sources, "_http_json", return_value=payload) as request:
            episodes = music_sources.search_audius("lofi", limit=10)
        self.assertEqual(len(episodes), 2)
        first, second = episodes
        self.assertEqual(first.source, "audius")
        self.assertTrue(first.download_allowed)
        self.assertEqual(first.download_url, "https://cdn.example.com/original")
        self.assertEqual(first.page_url, "https://audius.co/artist/downloadable-track")
        self.assertEqual(first.author, "Artist A")
        self.assertEqual(first.cover_url, "https://cdn.example.com/art.jpg")
        self.assertIn("api.audius.co/v1/tracks/abc/stream", first.enclosure_url)
        self.assertIn("app_name=PublicAudioDownloader", first.enclosure_url)
        self.assertFalse(second.download_allowed)
        self.assertEqual(second.download_url, "")
        self.assertIn("api.audius.co/v1/tracks/search", request.call_args.args[0])

    def test_archive_metadata_selects_public_audio_file(self):
        search_payload = {
            "response": {
                "docs": [
                    {"identifier": "test-item", "title": "Test Recording", "creator": "Tester", "year": "2020"}
                ]
            }
        }
        metadata_payload = {
            "metadata": {
                "title": "Test Recording",
                "creator": "Tester",
                "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/",
                "date": "2020-05-01",
            },
            "files": [
                {"name": "cover.jpg", "format": "JPEG", "size": "1000"},
                {"name": "recording.flac", "format": "Flac", "size": "5000000", "length": "3:05"},
                {"name": "recording.mp3", "format": "VBR MP3", "size": "2000000", "length": "185.5"},
                {"name": "__ia_thumb.jpg", "format": "JPEG", "size": "10"},
            ],
        }

        def fake_json(url, headers=None, timeout=20):
            if "advancedsearch.php" in url:
                return search_payload
            if "archive.org/metadata/test-item" in url:
                return metadata_payload
            raise AssertionError(url)

        with mock.patch.object(music_sources, "_http_json", side_effect=fake_json) as request:
            episodes = music_sources.search_archive("lofi", limit=3)
        self.assertEqual(len(episodes), 1)
        episode = episodes[0]
        self.assertEqual(episode.source, "archive")
        self.assertEqual(episode.title, "Test Recording")
        self.assertEqual(episode.duration, 185)
        self.assertEqual(episode.enclosure_type, "audio/mpeg")
        self.assertEqual(
            episode.download_url,
            "https://archive.org/download/test-item/recording.mp3",
        )
        self.assertTrue(episode.download_allowed)
        self.assertEqual(episode.cover_url, "https://archive.org/services/img/test-item")
        self.assertEqual(episode.pub_date, "2020-05-01")
        first_url = request.call_args_list[0].args[0]
        self.assertIn("mediatype", first_url)

    def test_soundcloud_requires_credentials(self):
        with mock.patch.dict(os.environ, {"SOUNDCLOUD_ACCESS_TOKEN": "", "SOUNDCLOUD_CLIENT_ID": ""}, clear=False):
            with self.assertRaises(AudioDownloaderError) as raised:
                music_sources.search_soundcloud("lofi")
        self.assertIn("SOUNDCLOUD_ACCESS_TOKEN", str(raised.exception))

    def test_soundcloud_maps_tracks_and_headers(self):
        payload = {
            "collection": [
                {
                    "id": 1,
                    "title": "SC Track",
                    "duration": 125000,
                    "streamable": True,
                    "downloadable": True,
                    "stream_url": "https://api.soundcloud.com/tracks/1/stream",
                    "download_url": "https://api.soundcloud.com/tracks/1/download",
                    "permalink_url": "https://soundcloud.com/artist/sc-track",
                    "artwork_url": "https://i1.sndcdn.com/art-large.jpg",
                    "user": {"username": "SC Artist"},
                },
                {
                    "id": 2,
                    "title": "Stream Only",
                    "duration": 60000,
                    "streamable": True,
                    "downloadable": False,
                    "stream_url": "https://api.soundcloud.com/tracks/2/stream",
                    "user": {"username": "SC Artist"},
                },
            ]
        }
        env = {"SOUNDCLOUD_ACCESS_TOKEN": "token-123", "SOUNDCLOUD_CLIENT_ID": ""}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            music_sources, "_http_json", return_value=payload
        ) as request:
            episodes = music_sources.search_soundcloud("lofi")
        self.assertEqual(len(episodes), 2)
        first, second = episodes
        self.assertEqual(first.author, "SC Artist")
        self.assertEqual(first.duration, 125)
        self.assertTrue(first.download_allowed)
        self.assertEqual(first.download_url, "https://api.soundcloud.com/tracks/1/download")
        self.assertEqual(first.cover_url, "https://i1.sndcdn.com/art-t500x500.jpg")
        self.assertFalse(second.download_allowed)
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "OAuth token-123")

    def test_soundcloud_client_id_appends_to_media_urls(self):
        payload = [
            {
                "id": 9,
                "title": "Client ID Track",
                "streamable": True,
                "downloadable": True,
                "stream_url": "https://api.soundcloud.com/tracks/9/stream",
                "download_url": "https://api.soundcloud.com/tracks/9/download",
            }
        ]
        env = {"SOUNDCLOUD_ACCESS_TOKEN": "", "SOUNDCLOUD_CLIENT_ID": "cid-demo"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            music_sources, "_http_json", return_value=payload
        ):
            episodes = music_sources.search_soundcloud("lofi")
        self.assertEqual(len(episodes), 1)
        self.assertIn("client_id=cid-demo", episodes[0].enclosure_url)
        self.assertIn("client_id=cid-demo", episodes[0].download_url)

    def test_dispatch_unknown_source(self):
        with self.assertRaises(AudioDownloaderError):
            music_sources.search_music_source("unknown", "lofi")


if __name__ == "__main__":
    unittest.main()