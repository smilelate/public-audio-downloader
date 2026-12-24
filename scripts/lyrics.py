#!/usr/bin/env python3
"""Online synced-lyrics lookup for the local audition player.

Only lyric text and timestamps are retrieved from public lyric endpoints.
No commercial-platform audio is fetched or stored here.
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from typing import Any

USER_AGENT = "PublicAudioDownloader/0.3.7 (local desktop lyrics lookup)"
REQUEST_TIMEOUT = 2.8
MAX_LYRIC_BYTES = 1_500_000
CACHE_TTL_SECONDS = 6 * 60 * 60
EMPTY_CACHE_TTL_SECONDS = 10 * 60
MAX_CACHE_ENTRIES = 160

_LRC_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_OFFSET_TAG = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_CREDIT_SUFFIX = re.compile(
    r"\s*(?:演唱|原唱|翻唱|作者|歌手|主播|播讲|表演者?|片尾曲|主题曲)\s*[:：].*$"
)
_CREDIT_INLINE = re.compile(
    r"(?:演唱|原唱|作者|歌手)\s*[:：]\s*([^\s,，;；|/]{1,30})"
)
_CREDIT_LINE = re.compile(
    r"^(?:作词|作曲|编曲|填词|谱曲|制作人|监制|混音|母带|录音|和声|出品|发行|策划|统筹|"
    r"吉他|贝斯|鼓|键盘|弦乐|词|曲|演唱|原唱|op|sp|publisher|produced|composed|lyrics|"
    r"arranged|mixed|mastered)\s*[:：]",
    re.IGNORECASE,
)

_CACHE: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()


def normalize_for_match(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s\W_]+", "", text)


def parse_lrc(raw: str) -> list[dict[str, object]]:
    """Parse timestamped LRC text into a sorted, de-duplicated line list."""
    if not raw:
        return []
    text = html.unescape(str(raw)).replace("\r\n", "\n").replace("\r", "\n")
    offset_match = _OFFSET_TAG.search(text)
    offset_seconds = int(offset_match.group(1)) / 1000 if offset_match else 0.0

    lines: list[dict[str, object]] = []
    seen: set[tuple[float, str]] = set()
    for raw_line in text.split("\n"):
        stamps = list(_LRC_TIMESTAMP.finditer(raw_line))
        if not stamps:
            continue
        lyric_text = _LRC_TIMESTAMP.sub("", raw_line).strip()
        lyric_text = re.sub(r"\s+", " ", lyric_text)
        if not lyric_text or _CREDIT_LINE.match(lyric_text):
            continue
        for stamp in stamps:
            minutes = int(stamp.group(1))
            seconds = int(stamp.group(2))
            fraction = stamp.group(3) or ""
            fractional = int(fraction) / (10 ** len(fraction)) if fraction else 0.0
            moment = max(0.0, round(minutes * 60 + seconds + fractional + offset_seconds, 3))
            key = (moment, lyric_text)
            if key in seen:
                continue
            seen.add(key)
            lines.append({"time": moment, "text": lyric_text})
    lines.sort(key=lambda item: (float(item["time"]), str(item["text"])))
    return lines


def extract_search_terms(title: str, artist: str = "") -> list[str]:
    """Build ordered song-title search terms from a podcast episode title."""
    raw = unicodedata.normalize("NFKC", str(title or "")).strip()
    if not raw:
        return []
    base = _CREDIT_SUFFIX.sub("", raw).strip() or raw
    terms: list[str] = []

    def add(value: str) -> None:
        cleaned = re.sub(r"\s+", " ", str(value or "")).strip(" -—–－_|｜")
        cleaned = cleaned.strip("《》【】\"'“”‘’")
        if cleaned and len(cleaned) <= 90 and cleaned not in terms:
            terms.append(cleaned)

    bracket = re.search(r"《([^《》]{1,80})》", base) or re.search(r"【([^【】]{1,80})】", base)
    if bracket:
        add(bracket.group(1))

    parts = [part.strip() for part in re.split(r"\s*[-—–－]\s*", base) if part.strip()]
    if len(parts) >= 2:
        add(parts[-1])

    add(base)
    if not bracket and len(parts) >= 2:
        add(parts[0])

    # If the title is only a performer credit, fall back to the given artist.
    if not terms and artist:
        add(artist)
    return terms[:3]


def _candidate_score(
    terms: list[str],
    raw_title: str,
    artist_hint: str,
    duration: float,
    candidate_name: str,
    candidate_artist: str,
    candidate_duration: float,
) -> int:
    norm_name = normalize_for_match(candidate_name)
    if not norm_name:
        return 0
    best_title = 0
    for term in terms:
        norm_term = normalize_for_match(term)
        if not norm_term:
            continue
        if norm_term == norm_name:
            score = 100
        elif norm_term in norm_name or norm_name in norm_term:
            score = 76
        else:
            ratio = SequenceMatcher(None, norm_term, norm_name).ratio()
            score = int(ratio * 72) if ratio >= 0.55 else 0
        best_title = max(best_title, score)
    if best_title < 34:
        return 0

    score = best_title
    norm_artist = normalize_for_match(artist_hint)
    norm_candidate_artist = normalize_for_match(candidate_artist)
    if norm_artist and norm_candidate_artist and (
        norm_artist in norm_candidate_artist or norm_candidate_artist in norm_artist
    ):
        score += 22
    if duration > 0 and candidate_duration > 0:
        difference = abs(duration - candidate_duration)
        if difference <= 3:
            score += 9
        elif difference <= 8:
            score += 4

    provider_title = normalize_for_match(raw_title)
    penalized = ("伴奏", "纯音乐", "卡拉ok", "instrumental", "karaoke")
    if any(token in norm_name for token in penalized) and not any(
        token in provider_title for token in penalized
    ):
        score -= 24
    return max(0, score)


def _request_json(url: str, headers: dict[str, str] | None = None) -> Any | None:
    request_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            raw = response.read(MAX_LYRIC_BYTES)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    if not raw:
        return None
    text = raw.decode("utf-8-sig", errors="replace").strip()
    if text.startswith("{") or text.startswith("["):
        try:
            return json.loads(text)
        except ValueError:
            pass
    wrapped = re.match(r"^[A-Za-z0-9_$.]+\((.*)\)\s*;?$", text, re.DOTALL)
    if wrapped:
        try:
            return json.loads(wrapped.group(1))
        except ValueError:
            pass
    try:
        return json.loads(raw.decode("gb18030", errors="replace"))
    except (UnicodeDecodeError, ValueError):
        return None


def _ranked(
    candidates: list[dict[str, Any]],
    terms: list[str],
    raw_title: str,
    artist: str,
    duration: float,
    limit: int = 2,
) -> list[dict[str, Any]]:
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for order, candidate in enumerate(candidates):
        score = _candidate_score(
            terms,
            raw_title,
            artist,
            duration,
            str(candidate.get("name") or ""),
            str(candidate.get("artist") or ""),
            float(candidate.get("duration") or 0),
        )
        if score >= 34:
            scored.append((score, -order, candidate))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:limit]]


def _search_netease(
    term: str,
    terms: list[str],
    raw_title: str,
    artist: str,
    duration: float,
) -> dict[str, Any] | None:
    headers = {"Referer": "https://music.163.com/"}
    url = "https://music.163.com/api/search/get/web?" + urllib.parse.urlencode(
        {"s": term, "type": 1, "limit": 6, "offset": 0}
    )
    data = _request_json(url, headers)
    if not isinstance(data, dict):
        return None
    songs = (data.get("result") or {}).get("songs") or []
    candidates: list[dict[str, Any]] = []
    for song in songs:
        if not isinstance(song, dict) or not song.get("id"):
            continue
        singers = song.get("artists") or song.get("ar") or []
        artist_name = " / ".join(
            str(item.get("name") or "")
            for item in singers
            if isinstance(item, dict) and item.get("name")
        )
        raw_duration = song.get("duration") or song.get("dt") or 0
        candidates.append(
            {
                "id": song.get("id"),
                "name": str(song.get("name") or ""),
                "artist": artist_name,
                "duration": float(raw_duration) / 1000 if raw_duration else 0.0,
            }
        )
    for candidate in _ranked(candidates, terms, raw_title, artist, duration):
        lyric_url = "https://music.163.com/api/song/lyric?" + urllib.parse.urlencode(
            {"id": candidate["id"], "lv": 1, "kv": 1, "tv": -1}
        )
        lyric_data = _request_json(lyric_url, headers)
        if not isinstance(lyric_data, dict):
            continue
        lines = parse_lrc(str((lyric_data.get("lrc") or {}).get("lyric") or ""))
        if lines:
            return {
                "synced": True,
                "source": "网易云音乐",
                "lines": lines,
                "plain_available": False,
            }
    return None


def _search_qq(
    term: str,
    terms: list[str],
    raw_title: str,
    artist: str,
    duration: float,
) -> dict[str, Any] | None:
    headers = {"Referer": "https://y.qq.com/"}
    url = "https://c.y.qq.com/soso/fcgi-bin/client_search_cp?" + urllib.parse.urlencode(
        {"w": term, "format": "json", "p": 1, "n": 6}
    )
    data = _request_json(url, headers)
    if not isinstance(data, dict):
        return None
    songs = ((data.get("data") or {}).get("song") or {}).get("list") or []
    candidates: list[dict[str, Any]] = []
    for song in songs:
        if not isinstance(song, dict) or not song.get("songmid"):
            continue
        singers = song.get("singer") or []
        artist_name = " / ".join(
            str(item.get("name") or "")
            for item in singers
            if isinstance(item, dict) and item.get("name")
        )
        candidates.append(
            {
                "id": song.get("songmid"),
                "name": str(song.get("songname") or ""),
                "artist": artist_name,
                "duration": float(song.get("interval") or 0),
            }
        )
    for candidate in _ranked(candidates, terms, raw_title, artist, duration):
        lyric_url = "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?" + urllib.parse.urlencode(
            {"songmid": candidate["id"], "format": "json", "nobase64": 1}
        )
        lyric_data = _request_json(lyric_url, headers)
        if not isinstance(lyric_data, dict):
            continue
        lines = parse_lrc(str(lyric_data.get("lyric") or ""))
        if lines:
            return {
                "synced": True,
                "source": "QQ 音乐",
                "lines": lines,
                "plain_available": False,
            }
    return None


def _search_lrclib(
    term: str,
    terms: list[str],
    raw_title: str,
    artist: str,
    duration: float,
) -> tuple[dict[str, Any] | None, bool]:
    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": term})
    data = _request_json(url)
    if not isinstance(data, list):
        return None, False
    candidates: list[dict[str, Any]] = []
    plain_available = False
    for item in data:
        if not isinstance(item, dict):
            continue
        raw_synced = item.get("syncedLyrics")
        raw_plain = item.get("plainLyrics")
        if not raw_synced and raw_plain:
            plain_available = True
        if not raw_synced:
            continue
        candidates.append(
            {
                "name": str(item.get("trackName") or ""),
                "artist": str(item.get("artistName") or ""),
                "duration": float(item.get("duration") or 0),
                "lines": parse_lrc(str(raw_synced)),
            }
        )
    for candidate in _ranked(candidates, terms, raw_title, artist, duration):
        if candidate.get("lines"):
            return (
                {
                    "synced": True,
                    "source": "LRCLIB",
                    "lines": candidate["lines"],
                    "plain_available": plain_available,
                },
                plain_available,
            )
    return None, plain_available


def _cache_get(key: tuple[str, str, int]) -> dict[str, Any] | None:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if expires_at < time.time():
            _CACHE.pop(key, None)
            return None
        return dict(payload)


def _cache_put(key: tuple[str, str, int], payload: dict[str, Any]) -> None:
    ttl = CACHE_TTL_SECONDS if payload.get("lines") else EMPTY_CACHE_TTL_SECONDS
    with _CACHE_LOCK:
        _CACHE[key] = (time.time() + ttl, dict(payload))
        if len(_CACHE) > MAX_CACHE_ENTRIES:
            oldest = sorted(_CACHE.items(), key=lambda item: item[1][0])[: len(_CACHE) - MAX_CACHE_ENTRIES]
            for old_key, _ in oldest:
                _CACHE.pop(old_key, None)


def empty_lyrics_result() -> dict[str, Any]:
    return {"synced": False, "source": "", "lines": [], "plain_available": False}


def find_synced_lyrics(title: str, artist: str = "", duration: float = 0.0) -> dict[str, Any]:
    """Search online lyric providers and return timestamped lyric lines."""
    terms = extract_search_terms(title, artist)
    if not terms:
        return empty_lyrics_result()
    if not artist:
        credit = _CREDIT_INLINE.search(str(title or ""))
        if credit:
            artist = credit.group(1)

    try:
        safe_duration = max(0.0, min(float(duration or 0.0), 24 * 3600.0))
    except (TypeError, ValueError):
        safe_duration = 0.0
    key = (normalize_for_match(title), normalize_for_match(artist), int(round(safe_duration)))
    cached = _cache_get(key)
    if cached is not None:
        return cached

    primary_terms = terms[:2]
    plain_seen = False
    for index, term in enumerate(primary_terms):
        for provider in (_search_netease, _search_qq):
            result = provider(term, terms, title, artist, safe_duration)
            if result:
                _cache_put(key, result)
                return result
        if index == 0:
            lrclib_result, lrclib_plain = _search_lrclib(term, terms, title, artist, safe_duration)
            plain_seen = plain_seen or lrclib_plain
            if lrclib_result:
                _cache_put(key, lrclib_result)
                return lrclib_result

    payload = empty_lyrics_result()
    payload["plain_available"] = plain_seen
    _cache_put(key, payload)
    return payload


def cache_clear() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()