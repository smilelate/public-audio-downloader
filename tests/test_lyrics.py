import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import lyrics  # noqa: E402


class LyricsTests(unittest.TestCase):
    def setUp(self):
        lyrics.cache_clear()

    def tearDown(self):
        lyrics.cache_clear()

    def test_extracts_song_title_from_common_episode_formats(self):
        self.assertEqual(
            lyrics.extract_search_terms("邵咏麟 - 再见亦是泪", "只爱好声音")[0],
            "再见亦是泪",
        )
        bracket_terms = lyrics.extract_search_terms("绍兴莲花落《万盏灯彩映古城》演唱：胡兆海", "绍兴曲艺")
        self.assertEqual(bracket_terms[0], "万盏灯彩映古城")
        self.assertNotIn("演唱：胡兆海", " ".join(bracket_terms))

    def test_parses_lrc_timestamps_multi_stamps_and_offset(self):
        raw = "\n".join(
            [
                "[ti:测试歌曲]",
                "[ar:测试歌手]",
                "[offset:500]",
                "[00:00.00]作词 : 测试词人",
                "[00:00.50]编曲：测试编曲",
                "[00:01.00]第一行",
                "[00:02.500][00:10.000]重复副歌",
                "[00:04.20]",
            ]
        )
        lines = lyrics.parse_lrc(raw)
        self.assertEqual(
            lines,
            [
                {"time": 1.5, "text": "第一行"},
                {"time": 3.0, "text": "重复副歌"},
                {"time": 10.5, "text": "重复副歌"},
            ],
        )

    def test_prefers_timestamped_netease_result_and_caches_it(self):
        responses = []

        def fake_request(url, headers=None):
            responses.append(url)
            if "search/get" in url:
                return {
                    "result": {
                        "songs": [
                            {
                                "id": 152391,
                                "name": "再见亦是泪",
                                "artists": [{"name": "谭咏麟"}],
                                "duration": 270013,
                            }
                        ]
                    }
                }
            if "/api/song/lyric" in url:
                return {
                    "lrc": {
                        "lyric": "[ti:再见亦是泪]\n[00:15.36]暴雨洒向寂寞汉子\n[00:18.91]人缓步瑟缩冷风里面"
                    }
                }
            return None

        with mock.patch.object(lyrics, "_request_json", side_effect=fake_request):
            first = lyrics.find_synced_lyrics("邵咏麟 - 再见亦是泪", "只爱好声音")
            second = lyrics.find_synced_lyrics("邵咏麟 - 再见亦是泪", "只爱好声音")
        self.assertTrue(first["synced"])
        self.assertEqual(first["source"], "网易云音乐")
        self.assertGreaterEqual(len(first["lines"]), 2)
        self.assertEqual(first["lines"][0]["text"], "暴雨洒向寂寞汉子")
        self.assertEqual(second, first)
        self.assertEqual(len(responses), 2)

    def test_reports_plain_lyrics_without_timestamping_them(self):
        def fake_request(url, headers=None):
            if "search/get" in url or "client_search_cp" in url:
                return {"result": {"songs": []}, "data": {"song": {"list": []}}}
            if "lrclib.net" in url:
                return [
                    {
                        "trackName": "测试曲",
                        "artistName": "测试歌手",
                        "duration": 200,
                        "syncedLyrics": None,
                        "plainLyrics": "只有文本歌词",
                    }
                ]
            return None

        with mock.patch.object(lyrics, "_request_json", side_effect=fake_request):
            result = lyrics.find_synced_lyrics("测试曲", "测试歌手")
        self.assertFalse(result["synced"])
        self.assertEqual(result["lines"], [])
        self.assertTrue(result["plain_available"])


if __name__ == "__main__":
    unittest.main()