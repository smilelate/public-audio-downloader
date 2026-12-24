import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).parents[1] / "scripts" / "public_audio.py"
SPEC = importlib.util.spec_from_file_location("public_audio", MODULE_PATH)
public_audio = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = public_audio
SPEC.loader.exec_module(public_audio)


SAMPLE_FEED = b"""<?xml version='1.0' encoding='UTF-8'?>
<rss version='2.0' xmlns:itunes='http://www.itunes.com/dtds/podcast-1.0.dtd'>
  <channel>
    <title>Example Podcast</title>
    <itunes:author>Example Uploader</itunes:author>
    <item>
      <title>Example Drama Part 1</title>
      <description>Performed by Example Artist</description>
      <enclosure url='https://example.com/audio.m4a' type='audio/x-m4a' length='12345' />
      <link>https://example.com/episode/1</link>
    </item>
  </channel>
</rss>
"""


class PublicAudioTests(unittest.TestCase):
    def test_parse_feed(self):
        episodes = public_audio.parse_feed("https://example.com/feed.xml", SAMPLE_FEED)
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0].title, "Example Drama Part 1")
        self.assertEqual(episodes[0].declared_length, 12345)
        self.assertEqual(episodes[0].author, "Example Uploader")

    def test_title_alias_and_artist_matching(self):
        episode = public_audio.parse_feed("https://example.com/feed.xml", SAMPLE_FEED)[0]
        self.assertTrue(public_audio.episode_matches(episode, "Drama", [], "Example Artist"))
        self.assertTrue(public_audio.episode_matches(episode, "Alias", ["Part 1"], ""))
        self.assertFalse(public_audio.episode_matches(episode, "Missing", [], ""))
        self.assertFalse(public_audio.episode_matches(episode, "Drama", [], "Another Artist"))

    def test_parse_selection(self):
        self.assertEqual(public_audio.parse_selection("1,3-4", 5), [1, 3, 4])
        self.assertEqual(public_audio.parse_selection("all", 3), [1, 2, 3])
        with self.assertRaises(public_audio.AudioDownloaderError):
            public_audio.parse_selection("0", 3)
        with self.assertRaises(public_audio.AudioDownloaderError):
            public_audio.parse_selection("2-9", 3)

    def test_sanitize_filename(self):
        self.assertEqual(public_audio.sanitize_filename('A:B/C*D?"'), "A_B_C_D__")
        self.assertEqual(public_audio.sanitize_filename("CON"), "_CON")
        self.assertEqual(public_audio.sanitize_filename("..."), "audio")

    def test_nested_download_candidates(self):
        url = "https://example.com/audio.m4a?channel=rss&jt=https%3A%2F%2Fcdn.example.com%2Faudio.m4a"
        self.assertEqual(
            public_audio.nested_download_candidates(url),
            [url, "https://cdn.example.com/audio.m4a"],
        )

    def test_interactive_blank_query_exits(self):
        with mock.patch("builtins.input", return_value=""):
            self.assertEqual(public_audio.run_interactive(), 0)

    def test_full_name_matches_shorter_episode_title(self):
        episode = public_audio.parse_feed("https://example.com/feed.xml", SAMPLE_FEED)[0]
        episode.title = "回娘家"
        self.assertTrue(public_audio.episode_matches(episode, "翠姐姐回娘家", [], ""))

    def test_download_episode_reencodes_mp3_at_selected_bitrate(self):
        episode = public_audio.Episode(
            index=1,
            title="回娘家",
            podcast="公开测试专辑",
            author="测试上传者",
            feed_url="https://example.com/feed.xml",
            page_url="https://example.com/episode/1",
            enclosure_url="https://example.com/audio.mp3",
            enclosure_type="audio/mpeg",
            declared_length=2048,
            description="",
            pub_date="",
        )
        progress_events = []

        def fake_download(url, target_without_suffix, progress=None):
            target_without_suffix.parent.mkdir(parents=True, exist_ok=True)
            source = target_without_suffix.with_suffix(".mp3")
            source.write_bytes(b"ID3" + b"0" * 2048)
            if progress is not None:
                progress("downloading", 2048, 2048)
            return source, url, 2048, "audio/mpeg"

        def fake_convert(source, target, bitrate, title):
            target.write_bytes(b"ID3" + b"1" * 2048)
            return bitrate

        def fake_progress(stage, current, total):
            progress_events.append(stage)

        with tempfile.TemporaryDirectory() as output_dir, tempfile.TemporaryDirectory() as data_dir, mock.patch.dict(
            os.environ, {"PUBLIC_AUDIO_DATA_DIR": data_dir}
        ), mock.patch.object(
            public_audio, "download_source", side_effect=fake_download
        ), mock.patch.object(public_audio, "convert_to_mp3", side_effect=fake_convert) as convert, mock.patch.object(
            public_audio, "verify_audio", return_value=None
        ):
            legacy_manifest = Path(output_dir) / "download_manifest.json"
            legacy_manifest.write_text(
                json.dumps([{"filename": "old.mp3", "title": "旧记录"}], ensure_ascii=False),
                encoding="utf-8",
            )
            result = public_audio.download_episode(
                episode, Path(output_dir), bitrate="192k", overwrite=False, verify=True, progress=fake_progress
            )
            self.assertEqual(convert.call_args.args[2], "192k")
            self.assertEqual(result["output_bitrate"], "192k")
            self.assertTrue((Path(output_dir) / "01_回娘家.mp3").is_file())
            self.assertFalse(legacy_manifest.exists())
            self.assertEqual(
                [path.name for path in Path(output_dir).iterdir() if path.is_file()],
                ["01_回娘家.mp3"],
            )
            manifest_path = public_audio.manifest_path_for(Path(output_dir))
            self.assertTrue(manifest_path.is_file())
            recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual({item["filename"] for item in recorded}, {"old.mp3", "01_回娘家.mp3"})
            self.assertEqual(recorded[-1]["output_dir"], str(Path(output_dir).resolve()))
            self.assertIn("downloading", progress_events)
            self.assertIn("converting", progress_events)
            self.assertIn("verifying", progress_events)

            skipped = public_audio.download_episode(episode, Path(output_dir), bitrate="128k", overwrite=False)
            self.assertTrue(skipped["skipped"])
            self.assertEqual(convert.call_count, 1)

    def test_download_uses_api_download_url_and_rejects_listen_only(self):
        episode = public_audio.Episode(
            index=1,
            title="开放下载曲目",
            podcast="Audius",
            author="测试音乐人",
            feed_url="",
            page_url="https://audius.co/test",
            enclosure_url="https://cdn.example.com/stream",
            enclosure_type="audio/mpeg",
            declared_length=0,
            description="",
            pub_date="",
            source="audius",
            source_label="Audius",
            download_url="https://cdn.example.com/original",
            download_allowed=True,
        )
        requested_urls = []

        def fake_download(url, target_without_suffix, progress=None):
            requested_urls.append(url)
            target_without_suffix.parent.mkdir(parents=True, exist_ok=True)
            source = target_without_suffix.with_suffix(".mp3")
            source.write_bytes(b"ID3" + b"0" * 1024)
            return source, url, 1024, "audio/mpeg"

        def fake_convert(source, target, bitrate, title):
            target.write_bytes(b"ID3" + b"1" * 1024)
            return bitrate

        with tempfile.TemporaryDirectory() as output_dir, tempfile.TemporaryDirectory() as data_dir, mock.patch.dict(
            os.environ, {"PUBLIC_AUDIO_DATA_DIR": data_dir}
        ), mock.patch.object(
            public_audio, "download_source", side_effect=fake_download
        ), mock.patch.object(
            public_audio, "convert_to_mp3", side_effect=fake_convert
        ), mock.patch.object(public_audio, "verify_audio", return_value=None):
            result = public_audio.download_episode(
                episode, Path(output_dir), bitrate="128k", overwrite=False, verify=True
            )
        self.assertEqual(requested_urls, ["https://cdn.example.com/original"])
        self.assertEqual(result["filename"], "01_开放下载曲目.mp3")

        listen_only = public_audio.Episode(
            index=2,
            title="仅试听曲目",
            podcast="Audius",
            author="测试音乐人",
            feed_url="",
            page_url="https://audius.co/test2",
            enclosure_url="https://cdn.example.com/stream2",
            enclosure_type="audio/mpeg",
            declared_length=0,
            description="",
            pub_date="",
            source="audius",
            source_label="Audius",
            download_allowed=False,
        )
        with tempfile.TemporaryDirectory() as output_dir:
            with self.assertRaises(public_audio.AudioDownloaderError) as raised:
                public_audio.download_episode(listen_only, Path(output_dir), bitrate="128k")
        self.assertIn("试听", str(raised.exception))

    def test_ffmpeg_subprocess_is_hidden_on_windows(self):
        if sys.platform != "win32":
            self.skipTest("Windows-specific subprocess flag")
        fake_result = mock.Mock(returncode=0, stderr="")
        with tempfile.TemporaryDirectory() as temp_dir, mock.patch.object(
            public_audio, "ffmpeg_executable", return_value="ffmpeg.exe"
        ), mock.patch.object(public_audio.subprocess, "run", return_value=fake_result) as run:
            target = Path(temp_dir) / "out.mp3"
            target.write_bytes(b"ID3")
            public_audio.verify_audio(Path("sample.mp3"))
            public_audio.convert_to_mp3(Path("sample.m4a"), target, "128k", "测试")
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            kwargs = call.kwargs
            self.assertTrue(kwargs["creationflags"] & public_audio.subprocess.CREATE_NO_WINDOW)
            self.assertTrue(kwargs["startupinfo"].dwFlags & public_audio.subprocess.STARTF_USESHOWWINDOW)
            self.assertEqual(kwargs["startupinfo"].wShowWindow, public_audio.subprocess.SW_HIDE)

    def test_no_arguments_starts_interactive_mode(self):
        with mock.patch.object(public_audio, "run_interactive", return_value=7) as interactive:
            self.assertEqual(public_audio.main([]), 7)
        interactive.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
