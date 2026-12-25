import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import public_audio  # noqa: E402
import web_app  # noqa: E402


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.server = web_app.create_server(0)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path):
        with urllib.request.urlopen(self.base_url + path, timeout=3) as response:
            return response.status, response.headers, response.read()

    def post(self, path, payload):
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def sample_episode(self):
        return {
            "index": 1,
            "title": "翠姐姐回娘家",
            "podcast": "公开测试专辑",
            "author": "测试表演者",
            "feed_url": "https://example.com/feed.xml",
            "page_url": "https://example.com/episode/1",
            "enclosure_url": "https://example.com/audio.m4a",
            "enclosure_type": "audio/x-m4a",
            "declared_length": 2048,
            "pub_date": "",
        }

    def test_config_and_static_page(self):
        status, _, body = self.get("/api/config")
        self.assertEqual(status, 200)
        config = json.loads(body.decode("utf-8"))
        self.assertEqual(config["bitrates"], [96, 128, 192, 320])
        self.assertEqual(config["version"], "0.4.1")
        status, headers, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("天天下载", page.decode("utf-8"))
        self.assertIn("music.163.com", headers.get("Content-Security-Policy", ""))

    def test_detects_existing_local_workbench(self):
        self.assertEqual(
            web_app.existing_service_url(self.server.server_address[1]),
            self.base_url + "/",
        )

    def test_port_conflict_moves_to_next_port_and_finds_running_service(self):
        first_port = self.server.server_address[1]
        self.assertEqual(web_app.find_running_service_url(first_port), self.base_url + "/")
        second = web_app.create_server(first_port)
        try:
            self.assertNotEqual(second.server_address[1], first_port)
        finally:
            second.server_close()

    def test_windows_build_has_no_console_window(self):
        spec = (Path(__file__).parents[1] / "PublicAudioDownloader.spec").read_text(encoding="utf-8")
        self.assertIn("console=False", spec)

    def test_result_ui_shows_current_bitrate_instead_of_source_link(self):
        status, _, page = self.get("/")
        self.assertEqual(status, 200)
        html = page.decode("utf-8")
        self.assertIn("searchView", html)
        self.assertIn("resultsView", html)
        self.assertEqual(html.count('class="app-view"'), 2)
        status, _, body = self.get("/app.js")
        self.assertEqual(status, 200)
        script = body.decode("utf-8")
        self.assertNotIn("原始页面", script)
        self.assertIn("result-bitrate", script)
        self.assertIn("data-bitrate-label", script)
        self.assertIn("updateBitrateLabels", script)
        self.assertIn("auditionLyric", html)
        self.assertIn("/api/lyrics", script)
        self.assertIn("updateAuditionLyric", script)

    def test_playlist_and_search_workbench_ui(self):
        status, _, page = self.get("/")
        self.assertEqual(status, 200)
        html = page.decode("utf-8")
        self.assertIn("playSelectedBtn", html)
        self.assertIn("连播所选", html)
        self.assertIn("auditionPrev", html)
        self.assertIn("auditionNext", html)
        self.assertIn("quick-chip", html)
        self.assertIn("search-workbench", html)
        status, _, body = self.get("/app.js")
        self.assertEqual(status, 200)
        script = body.decode("utf-8")
        self.assertIn("startPlaylist", script)
        self.assertIn("moveInPlaylist", script)
        self.assertIn("handleAuditionEnded", script)
        self.assertIn("queuePos", script)
        status, _, css_body = self.get("/styles.css")
        self.assertEqual(status, 200)
        css = css_body.decode("utf-8")
        self.assertIn(".audition-lyric::after", css)
        self.assertIn("justify-content: center", css)
        self.assertIn("font-weight: 400 !important", css)

    def test_lyrics_endpoint_returns_synced_lines(self):
        fake_result = {
            "synced": True,
            "source": "网易云音乐",
            "lines": [
                {"time": 15.36, "text": "暴雨洒向寂寞汉子"},
                {"time": 18.91, "text": "人缓步瑟缩冷风里面"},
            ],
            "plain_available": False,
        }
        path = (
            "/api/lyrics?title="
            + urllib.parse.quote("邵咏麟 - 再见亦是泪", safe="")
            + "&artist="
            + urllib.parse.quote("只爱好声音", safe="")
            + "&duration=269"
        )
        with mock.patch.object(web_app, "find_synced_lyrics", return_value=fake_result) as lookup:
            status, _, body = self.get(path)
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertTrue(payload["synced"])
        self.assertEqual(payload["source"], "网易云音乐")
        self.assertEqual(payload["lines"][1]["text"], "人缓步瑟缩冷风里面")
        self.assertEqual(lookup.call_args.args[:2], ("邵咏麟 - 再见亦是泪", "只爱好声音"))
        self.assertAlmostEqual(lookup.call_args.args[2], 269.0)

    def test_lyrics_endpoint_requires_title(self):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.get("/api/lyrics?artist=only")
        self.assertEqual(raised.exception.code, 400)

    def test_search_uses_public_collector(self):
        episode = public_audio.Episode(
            index=1,
            title="翠姐姐回娘家",
            podcast="公开测试专辑",
            author="测试表演者",
            feed_url="https://example.com/feed.xml",
            page_url="https://example.com/episode/1",
            enclosure_url="https://example.com/audio.m4a",
            enclosure_type="audio/x-m4a",
            declared_length=2048,
            description="",
            pub_date="",
        )
        with mock.patch.object(web_app, "collect_episodes", return_value=([episode], [])) as collect:
            status, payload = self.post("/api/search", {"query": "翠姐姐回娘家", "artist": "测试"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["episodes"][0]["title"], "翠姐姐回娘家")
        self.assertEqual(collect.call_args.args[0].query, "翠姐姐回娘家")

    def test_multi_source_search_merges_and_reindexes(self):
        rss_episode = public_audio.Episode(
            index=1,
            title="RSS Track",
            podcast="公开测试专辑",
            author="RSS 作者",
            feed_url="https://example.com/feed.xml",
            page_url="https://example.com/episode/1",
            enclosure_url="https://example.com/audio.m4a",
            enclosure_type="audio/x-m4a",
            declared_length=2048,
            description="",
            pub_date="",
        )
        audius_episode = public_audio.Episode(
            index=0,
            title="Audius Track",
            podcast="Audius",
            author="Audius Artist",
            feed_url="",
            page_url="https://audius.co/artist/track",
            enclosure_url="https://cdn.example.com/stream",
            enclosure_type="audio/mpeg",
            declared_length=0,
            description="",
            pub_date="",
            source="audius",
            source_label="Audius",
            cover_url="https://cdn.example.com/cover.jpg",
            download_allowed=False,
            duration=180,
        )
        with mock.patch.object(web_app, "collect_episodes", return_value=([rss_episode], [])) as rss_collect, mock.patch.object(
            web_app, "search_music_source", return_value=[audius_episode]
        ) as api_search:
            status, payload = self.post(
                "/api/search",
                {"query": "lofi", "sources": ["audius", "rss"], "jamendo_client_id": ""},
            )
        self.assertEqual(status, 200)
        self.assertEqual(payload["provider"], "multi")
        self.assertEqual(payload["sources"], ["rss", "audius"])
        self.assertEqual(payload["source_counts"], {"rss": 1, "audius": 1})
        self.assertEqual([item["index"] for item in payload["episodes"]], [1, 2])
        self.assertEqual([item["source"] for item in payload["episodes"]], ["rss", "audius"])
        self.assertEqual(payload["episodes"][1]["source_label"], "Audius")
        self.assertEqual(payload["episodes"][1]["cover_url"], "https://cdn.example.com/cover.jpg")
        self.assertFalse(payload["episodes"][1]["download_allowed"])
        self.assertEqual(payload["episodes"][1]["duration"], 180)
        self.assertEqual(rss_collect.call_args.args[0].query, "lofi")
        self.assertEqual(api_search.call_args.args[:2], ("audius", "lofi"))

    def test_multi_source_search_collects_partial_errors(self):
        with mock.patch.object(web_app, "collect_episodes", return_value=([], ["rss 暂时不可用"])), mock.patch.object(
            web_app, "search_music_source", side_effect=public_audio.AudioDownloaderError("需要凭证")
        ):
            status, payload = self.post("/api/search", {"query": "lofi", "sources": ["rss", "soundcloud"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["episodes"], [])
        self.assertEqual(payload["errors"], ["当前环境下已全部列举"])
        self.assertNotIn("需要凭证", json.dumps(payload, ensure_ascii=False))
        self.assertNotIn("rss 暂时不可用", json.dumps(payload, ensure_ascii=False))

    def test_search_requires_at_least_one_source(self):
        status, payload = self.post("/api/search", {"query": "lofi", "sources": []})
        self.assertEqual(status, 400)
        self.assertIn("音源", payload["error"])

    def test_download_rejects_listen_only_source(self):
        episode = self.sample_episode()
        episode.update({"source": "audius", "source_label": "Audius", "download_allowed": False})
        status, payload = self.post(
            "/api/download",
            {"episode": episode, "bitrate": 128, "output_dir": tempfile.gettempdir()},
        )
        self.assertEqual(status, 400)
        self.assertIn("试听", payload["error"])

    def test_config_and_ui_expose_public_music_apis(self):
        status, _, body = self.get("/api/config")
        self.assertEqual(status, 200)
        config = json.loads(body.decode("utf-8"))
        self.assertEqual(
            config["search_sources"],
            ["rss", "jamendo", "audius", "archive", "soundcloud", "netdisk", "yueting"],
        )
        self.assertIn("jamendo_configured", config)
        self.assertIn("soundcloud_configured", config)
        status, _, page = self.get("/")
        html = page.decode("utf-8")
        for token in (
            "sourcePicker",
            "jamendoClientId",
            "data-source-status",
            "sourceSummary",
            "Internet Archive",
            "SoundCloud",
            "网盘资源",
            "悦听音源",
        ):
            self.assertIn(token, html)
        status, _, script_body = self.get("/app.js")
        script = script_body.decode("utf-8")
        self.assertIn("getSelectedSources", script)
        self.assertIn("jamendo_client_id", script)
        self.assertIn("download_allowed", script)
        self.assertIn("renderSourceSummary", script)
        self.assertIn("renderNetdiskRow", script)
        self.assertIn("fetchNetdiskLink", script)
        self.assertIn("/api/netdisk/link", script)
        self.assertIn("当前环境下已全部列举", script)
        self.assertIn('class="btn btn-primary btn-compact back-to-search"', html)
        self.assertNotIn("audition-timeline", html)
        self.assertNotIn("playerWaveBars", html)
        self.assertNotIn("auditionSeek", script)
        self.assertIn('/guard.js', html)
        status, _, guard_body = self.get("/guard.js")
        self.assertEqual(status, 200)
        guard = guard_body.decode("utf-8")
        self.assertIn("contextmenu", guard)
        self.assertIn("f12", guard)

    def test_netdisk_link_endpoint_returns_only_resolved_url(self):
        with mock.patch.object(
            web_app,
            "fetch_netdisk_url",
            return_value="https://pan.quark.cn/s/31f2f74d1603",
        ) as lookup:
            status, payload = self.post("/api/netdisk/link", {"id": "ztewt9bmgtagppdkv3pxvjgv"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["url"], "https://pan.quark.cn/s/31f2f74d1603")
        lookup.assert_called_once_with("ztewt9bmgtagppdkv3pxvjgv")

    def test_netdisk_link_endpoint_hides_upstream_errors(self):
        with mock.patch.object(
            web_app,
            "fetch_netdisk_url",
            side_effect=public_audio.AudioDownloaderError("接口返回 HTTP 429：https://so.liumingye.cn/detail"),
        ):
            status, payload = self.post("/api/netdisk/link", {"id": "ztewt9bmgtagppdkv3pxvjgv"})
        self.assertEqual(status, 400)
        self.assertIn("暂未获取到网盘链接", payload["error"])
        self.assertNotIn("liumingye", json.dumps(payload, ensure_ascii=False))
        self.assertNotIn("http", json.dumps(payload, ensure_ascii=False))

    def test_preview_streams_public_audio_with_range(self):
        class FakeResponse:
            status = 200
            headers = {
                "Content-Type": "audio/mp4",
                "Content-Length": "9",
                "Accept-Ranges": "bytes",
            }

            def __init__(self):
                self.chunks = [b"audio", b"data"]

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self, size=-1):
                return self.chunks.pop(0) if self.chunks else b""

        captured = {}

        def fake_urlopen(request, timeout=25):
            captured["url"] = request.full_url
            captured["range"] = request.get_header("Range")
            return FakeResponse()

        with mock.patch.object(web_app.urllib.request, "urlopen", side_effect=fake_urlopen):
            connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=3)
            try:
                connection.request(
                    "GET",
                    "/api/preview?url=" + urllib.parse.quote("https://example.com/audio.m4a", safe=""),
                    headers={"Range": "bytes=0-3"},
                )
                response = connection.getresponse()
                body = response.read()
            finally:
                connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(body, b"audiodata")
        self.assertEqual(response.getheader("Content-Type"), "audio/mp4")
        self.assertEqual(response.getheader("Content-Length"), "9")
        self.assertEqual(captured["url"], "https://example.com/audio.m4a")
        self.assertEqual(captured["range"], "bytes=0-3")

    def test_preview_rejects_non_http_url(self):
        path = "/api/preview?url=" + urllib.parse.quote("file:///etc/passwd", safe="")
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.get(path)
        self.assertEqual(raised.exception.code, 400)

    def test_rejects_unsupported_bitrate(self):
        status, payload = self.post(
            "/api/download",
            {"episode": self.sample_episode(), "bitrate": 999, "output_dir": tempfile.gettempdir()},
        )
        self.assertEqual(status, 400)
        self.assertIn("码率", payload["error"])

    def test_download_job_reports_progress_and_completion(self):
        def fake_download(episode, output_dir, bitrate, overwrite, verify, progress):
            progress("downloading", 50, 100)
            progress("converting", 0, 1)
            return {
                "filename": "01_翠姐姐回娘家.mp3",
                "title": episode.title,
                "output_bytes": 12345,
            }

        with tempfile.TemporaryDirectory() as output_dir, mock.patch.object(
            web_app, "download_episode", side_effect=fake_download
        ):
            status, payload = self.post(
                "/api/download",
                {"episode": self.sample_episode(), "bitrate": 192, "output_dir": output_dir},
            )
            self.assertEqual(status, 202)
            job_id = payload["job_id"]
            final = {}
            for _ in range(100):
                _, _, body = self.get(f"/api/job/{job_id}")
                final = json.loads(body.decode("utf-8"))
                if final.get("status") == "complete":
                    break
                time.sleep(0.02)
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["progress"], 100)
        self.assertEqual(final["result"]["output_bytes"], 12345)
        self.assertTrue(final["output_path"].endswith("01_翠姐姐回娘家.mp3"))


if __name__ == "__main__":
    unittest.main()