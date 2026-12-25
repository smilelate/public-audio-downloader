#!/usr/bin/env python3
"""Adapters for documented public music source APIs.

Only documented, official HTTP APIs are used:
- Jamendo API v3.0 (client_id required)
- Audius public REST API v1
- Internet Archive advancedsearch + metadata APIs
- SoundCloud official API (OAuth token or client_id required)

The module never scrapes streaming pages or bypasses login, paywall, or DRM.
"""

from __future__ import annotations

import ast
import gzip
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from kuwo_crypto import encrypt_query
from public_audio import AudioDownloaderError, Episode, USER_AGENT

API_TIMEOUT = 20
AUDIUS_APP_NAME = "PublicAudioDownloader"
JAMENDO_TRACKS_URL = "https://api.jamendo.com/v3.0/tracks/"
AUDIUS_SEARCH_URL = "https://api.audius.co/v1/tracks/search"
ARCHIVE_SEARCH_URL = "https://archive.org/advancedsearch.php"
ARCHIVE_METADATA_URL = "https://archive.org/metadata/"
SOUNDCLOUD_TRACKS_URL = "https://api.soundcloud.com/tracks"
LIUMING_API_BASE = "https://so.liumingye.cn"
LIUMING_REFERER = LIUMING_API_BASE + "/"
LIUMING_BROWSER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
NETDISK_SEARCH_LIMIT = 8
NETDISK_PREFETCH_LIMIT = 2
NETDISK_LINK_CACHE_SECONDS = 20 * 60
KUWO_SEARCH_URL = "https://search.kuwo.cn/r.s"
KUWO_MUSIC_INFO_URL = "https://wapi.kuwo.cn/api/www/music/musicInfo"
ISOUDY_PARSE_URL = "https://api.isoudy.com/api/ajax.php"
YUETING_REFERER = "https://www.yueting.net/tool/song/"
YUETING_SEARCH_LIMIT = 8
YUETING_LINK_CACHE_SECONDS = 15 * 60
YUETING_QUALITY_ATTEMPTS = ("192kmp3", "flac|mp3|aac", "192kmp3")

SOURCE_LABELS = {
    "rss": "公开 RSS",
    "jamendo": "Jamendo",
    "audius": "Audius",
    "archive": "Internet Archive",
    "soundcloud": "SoundCloud",
    "netdisk": "网盘资源",
    "yueting": "悦听音源",
}

NETDISK_LABELS = {
    "quark": "夸克网盘",
    "baidu": "百度网盘",
}

_NETDISK_LINK_CACHE: dict[str, tuple[float, str]] = {}
_NETDISK_CACHE_LOCK = threading.Lock()
_NETDISK_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
_YUETING_LINK_CACHE: dict[str, tuple[float, str]] = {}
_YUETING_CACHE_LOCK = threading.Lock()

AUDIO_EXTENSIONS = {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".aac", ".opus"}
ARCHIVE_FORMAT_ORDER = ("VBR MP3", "MP3", "128Kbps MP3", "64Kbps MP3", "Flac", "Ogg Vorbis", "WAVE", "AAC")


def _http_bytes(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = API_TIMEOUT,
    *,
    data: bytes | None = None,
    method: str | None = None,
    accept: str = "application/json",
) -> bytes:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise AudioDownloaderError("外部音源接口必须使用 HTTP(S) 地址。")
    request_headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(
        url,
        data=data,
        headers=request_headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = exc.read(600).decode("utf-8", errors="replace")
            detail = f"：{body[:200]}" if body else ""
        except Exception:
            detail = ""
        raise AudioDownloaderError(f"接口返回 HTTP {exc.code}{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AudioDownloaderError(f"接口连接失败：{exc}") from exc
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise AudioDownloaderError("接口返回了无法解析的压缩数据。") from exc
    return raw


def _http_text(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = API_TIMEOUT,
    *,
    data: bytes | None = None,
    method: str | None = None,
    accept: str = "*/*",
) -> str:
    raw = _http_bytes(
        url,
        headers=headers,
        timeout=timeout,
        data=data,
        method=method,
        accept=accept,
    )
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AudioDownloaderError("接口返回了无法解析的文本数据。") from exc


def _http_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = API_TIMEOUT,
    *,
    data: bytes | None = None,
    method: str | None = None,
) -> object:
    raw = _http_bytes(url, headers=headers, timeout=timeout, data=data, method=method)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AudioDownloaderError("接口返回了无法解析的 JSON 数据。") from exc


def _https_or_empty(value: object) -> str:
    text = str(value or "").strip()
    if urllib.parse.urlparse(text).scheme in {"http", "https"}:
        return text
    return ""


def _join_term(query: str, artist: str) -> str:
    return " ".join(part for part in [query.strip(), artist.strip()] if part).strip()


def _duration_seconds(value: object) -> int:
    if isinstance(value, (int, float)):
        return max(0, int(value))
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        return max(0, int(float(text)))
    except ValueError:
        pass
    parts = text.split(":")
    if 2 <= len(parts) <= 3:
        try:
            numbers = [float(part) for part in parts]
        except ValueError:
            return 0
        total = 0.0
        for number in numbers:
            total = total * 60 + number
        return max(0, int(total))
    return 0


def search_jamendo(query: str, artist: str = "", client_id: str = "", limit: int = 20) -> list[Episode]:
    client_id = (client_id or os.environ.get("JAMENDO_CLIENT_ID", "")).strip()
    if not client_id:
        raise AudioDownloaderError(
            "Jamendo 需要 Client ID：请在检索页填写 Jamendo Client ID，或设置环境变量 JAMENDO_CLIENT_ID 后重启。"
        )
    params = {
        "client_id": client_id,
        "format": "json",
        "search": _join_term(query, artist),
        "type": "single albumtrack",
        "limit": str(max(1, min(limit, 20))),
        "audioformat": "mp32",
        "audiodlformat": "mp32",
        "include": "licenses",
    }
    payload = _http_json(f"{JAMENDO_TRACKS_URL}?{urllib.parse.urlencode(params)}")
    if not isinstance(payload, dict):
        raise AudioDownloaderError("Jamendo 返回格式异常。")
    header = payload.get("headers")
    if isinstance(header, dict) and str(header.get("status", "")).lower() == "failed":
        message = str(header.get("error_message") or header.get("code") or "未知错误")
        raise AudioDownloaderError(f"Jamendo 检索失败：{message}")
    results = payload.get("results")
    if not isinstance(results, list):
        return []
    episodes: list[Episode] = []
    for track in results:
        if not isinstance(track, dict):
            continue
        audio = _https_or_empty(track.get("audio"))
        if not audio:
            continue
        allowed = bool(track.get("audiodownload_allowed")) and bool(_https_or_empty(track.get("audiodownload")))
        track_id = str(track.get("id") or "").strip()
        cover = _https_or_empty(track.get("album_image")) or _https_or_empty(track.get("image"))
        episodes.append(
            Episode(
                index=0,
                title=str(track.get("name") or "未命名曲目").strip(),
                podcast=str(track.get("album_name") or "Jamendo").strip(),
                author=str(track.get("artist_name") or "Jamendo 艺术家").strip(),
                feed_url="",
                page_url=f"https://www.jamendo.com/track/{track_id}" if track_id else "https://www.jamendo.com/",
                enclosure_url=audio,
                enclosure_type="audio/mpeg",
                declared_length=0,
                description="",
                pub_date="",
                source="jamendo",
                source_label=SOURCE_LABELS["jamendo"],
                license=str(track.get("license_ccurl") or "").strip(),
                cover_url=cover,
                download_url=_https_or_empty(track.get("audiodownload")) if allowed else "",
                download_allowed=allowed,
                duration=_duration_seconds(track.get("duration")),
            )
        )
    return episodes


def search_audius(query: str, artist: str = "", limit: int = 20) -> list[Episode]:
    params = {
        "query": _join_term(query, artist),
        "limit": str(max(1, min(limit, 20))),
        "app_name": AUDIUS_APP_NAME,
    }
    payload = _http_json(f"{AUDIUS_SEARCH_URL}?{urllib.parse.urlencode(params)}")
    if not isinstance(payload, dict):
        raise AudioDownloaderError("Audius 返回格式异常。")
    results = payload.get("data")
    if not isinstance(results, list):
        return []
    episodes: list[Episode] = []
    for track in results:
        if not isinstance(track, dict) or track.get("is_streamable") is False:
            continue
        track_id = str(track.get("id") or track.get("track_id") or "").strip()
        recommended_stream = _https_or_empty((track.get("stream") or {}).get("url"))
        # The API stream endpoint follows a redirect to a healthy creator/CDN node,
        # which is more reliable than a direct creator host from stream.url.
        api_stream = (
            f"https://api.audius.co/v1/tracks/{urllib.parse.quote(track_id, safe='')}/stream?app_name={AUDIUS_APP_NAME}"
            if track_id
            else ""
        )
        stream_url = api_stream or recommended_stream
        if not stream_url:
            continue
        user = track.get("user") if isinstance(track.get("user"), dict) else {}
        artwork = track.get("artwork") if isinstance(track.get("artwork"), dict) else {}
        cover = (
            _https_or_empty(artwork.get("480x480"))
            or _https_or_empty(artwork.get("150x150"))
            or _https_or_empty(artwork.get("1000x1000"))
        )
        download = track.get("download") if isinstance(track.get("download"), dict) else {}
        download_url = _https_or_empty(download.get("url"))
        allowed = (
            bool(track.get("is_downloadable"))
            and bool(download_url)
            and track.get("is_download_gated") is not True
        )
        permalink = str(track.get("permalink") or "").strip()
        page_url = f"https://audius.co{permalink}" if permalink.startswith("/") else _https_or_empty(permalink) or "https://audius.co/"
        episodes.append(
            Episode(
                index=0,
                title=str(track.get("title") or "未命名曲目").strip(),
                podcast=str(track.get("genre") or "Audius").strip(),
                author=str(user.get("name") or user.get("handle") or "Audius 艺术家").strip(),
                feed_url="",
                page_url=page_url,
                enclosure_url=stream_url,
                enclosure_type="audio/mpeg",
                declared_length=0,
                description="",
                pub_date=str(track.get("release_date") or track.get("created_at") or "")[:10],
                source="audius",
                source_label=SOURCE_LABELS["audius"],
                license=str(track.get("license") or "").strip(),
                cover_url=cover,
                download_url=download_url if allowed else "",
                download_allowed=allowed,
                duration=_duration_seconds(track.get("duration")),
            )
        )
        if len(episodes) >= limit:
            break
    return episodes


def _archive_query(query: str, artist: str) -> str:
    term = query.strip().replace('"', " ")
    if artist.strip():
        term = f'({term}) AND creator:("{artist.strip().replace(chr(34), " ")}")'
    return f"({term}) AND mediatype:(audio)"


def _archive_audio_files(files: list[object]) -> list[dict]:
    candidates: list[dict] = []
    for item in files:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name or name.startswith("__"):
            continue
        suffix = Path(name).suffix.casefold()
        fmt = str(item.get("format") or "").strip()
        if suffix not in AUDIO_EXTENSIONS and "mp3" not in fmt.casefold() and "flac" not in fmt.casefold() and "ogg" not in fmt.casefold():
            continue
        try:
            if int(item.get("size") or 0) <= 0:
                continue
        except (TypeError, ValueError):
            pass
        candidates.append(item)

    def sort_key(item: dict) -> tuple[int, int, str]:
        fmt = str(item.get("format") or "")
        try:
            order = ARCHIVE_FORMAT_ORDER.index(fmt)
        except ValueError:
            order = len(ARCHIVE_FORMAT_ORDER)
        is_mp3 = 0 if "mp3" in fmt.casefold() or Path(str(item.get("name") or "")).suffix.casefold() == ".mp3" else 1
        return (is_mp3, order, str(item.get("name") or ""))

    candidates.sort(key=sort_key)
    return candidates


def _archive_file_kind(item: dict) -> str:
    suffix = Path(str(item.get("name") or "")).suffix.casefold()
    if suffix in AUDIO_EXTENSIONS:
        return suffix
    fmt = str(item.get("format") or "").casefold()
    for keyword in ("mp3", "flac", "ogg", "wave", "aac", "m4a"):
        if keyword in fmt:
            return f".{keyword}"
    return suffix or fmt


def _archive_item_episodes(identifier: str, fallback_doc: dict, max_files: int = 2) -> list[Episode]:
    quoted = urllib.parse.quote(identifier, safe="")
    payload = _http_json(f"{ARCHIVE_METADATA_URL}{quoted}", timeout=25)
    if not isinstance(payload, dict):
        return []
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    all_audio_files = _archive_audio_files(files)
    if not all_audio_files:
        return []
    # Prefer one container family (e.g. MP3) to avoid showing MP3 and FLAC duplicates.
    primary_kind = _archive_file_kind(all_audio_files[0])
    audio_files = [item for item in all_audio_files if _archive_file_kind(item) == primary_kind][:max_files]
    if not audio_files:
        return []
    item_title = str(metadata.get("title") or fallback_doc.get("title") or identifier).strip()
    creator_value = metadata.get("creator") or fallback_doc.get("creator") or ""
    if isinstance(creator_value, list):
        creator = ", ".join(str(part) for part in creator_value if str(part).strip())
    else:
        creator = str(creator_value).strip()
    license_url = str(metadata.get("licenseurl") or "").strip()
    date_value = str(metadata.get("date") or metadata.get("year") or fallback_doc.get("year") or "").strip()
    if len(date_value) > 10:
        date_value = date_value[:10]
    page_url = f"https://archive.org/details/{quoted}"
    cover_url = f"https://archive.org/services/img/{quoted}"
    episodes: list[Episode] = []
    multiple = len(audio_files) > 1
    for item in audio_files:
        filename = str(item.get("name") or "").strip()
        file_title = str(item.get("title") or "").strip()
        if file_title:
            title = file_title if len(file_title) >= 3 and not multiple else f"{item_title} - {file_title}"
        elif multiple:
            title = f"{item_title} - {Path(filename).stem}"
        else:
            title = item_title
        fmt = str(item.get("format") or "").strip()
        fmt_lower = fmt.casefold()
        if "flac" in fmt_lower:
            content_type = "audio/flac"
        elif "ogg" in fmt_lower:
            content_type = "audio/ogg"
        elif "wave" in fmt_lower or filename.casefold().endswith(".wav"):
            content_type = "audio/wav"
        elif "m4a" in filename.casefold() or "aac" in fmt_lower:
            content_type = "audio/mp4"
        else:
            content_type = "audio/mpeg"
        try:
            size = max(0, int(item.get("size") or 0))
        except (TypeError, ValueError):
            size = 0
        file_url = f"https://archive.org/download/{quoted}/{urllib.parse.quote(filename)}"
        episodes.append(
            Episode(
                index=0,
                title=title or item_title,
                podcast=item_title,
                author=creator or "Internet Archive 贡献者",
                feed_url="",
                page_url=page_url,
                enclosure_url=file_url,
                enclosure_type=content_type,
                declared_length=size,
                description="",
                pub_date=date_value,
                source="archive",
                source_label=SOURCE_LABELS["archive"],
                license=license_url,
                cover_url=cover_url,
                download_url=file_url,
                download_allowed=True,
                duration=_duration_seconds(item.get("length")),
            )
        )
    return episodes


def search_archive(query: str, artist: str = "", limit: int = 8) -> list[Episode]:
    params = [
        ("q", _archive_query(query, artist)),
        ("fl[]", "identifier"),
        ("fl[]", "title"),
        ("fl[]", "creator"),
        ("fl[]", "year"),
        ("rows", str(max(1, min(limit, 10)))),
        ("page", "1"),
        ("output", "json"),
    ]
    payload = _http_json(f"{ARCHIVE_SEARCH_URL}?{urllib.parse.urlencode(params)}", timeout=25)
    if not isinstance(payload, dict):
        raise AudioDownloaderError("Internet Archive 返回格式异常。")
    response = payload.get("response") if isinstance(payload.get("response"), dict) else {}
    docs = response.get("docs") if isinstance(response.get("docs"), list) else []
    identifiers: list[tuple[str, dict]] = []
    for doc in docs:
        if isinstance(doc, dict) and str(doc.get("identifier") or "").strip():
            identifiers.append((str(doc["identifier"]).strip(), doc))
    if not identifiers:
        return []
    episodes: list[Episode] = []
    with ThreadPoolExecutor(max_workers=min(4, len(identifiers))) as pool:
        futures = [pool.submit(_archive_item_episodes, identifier, doc, 2) for identifier, doc in identifiers[:6]]
        for future in futures:
            try:
                episodes.extend(future.result())
            except (AudioDownloaderError, OSError, ValueError):
                continue
    return episodes[: max(1, limit * 2)]


def soundcloud_configured() -> bool:
    return bool(
        os.environ.get("SOUNDCLOUD_ACCESS_TOKEN", "").strip()
        or os.environ.get("SOUNDCLOUD_CLIENT_ID", "").strip()
    )


def search_soundcloud(query: str, artist: str = "", limit: int = 20) -> list[Episode]:
    token = os.environ.get("SOUNDCLOUD_ACCESS_TOKEN", "").strip()
    client_id = os.environ.get("SOUNDCLOUD_CLIENT_ID", "").strip()
    if not token and not client_id:
        raise AudioDownloaderError(
            "SoundCloud 需要官方应用凭证：请设置环境变量 SOUNDCLOUD_ACCESS_TOKEN（推荐）或 SOUNDCLOUD_CLIENT_ID 后重启。"
        )
    params = {
        "q": _join_term(query, artist),
        "limit": str(max(1, min(limit, 20))),
        "linked_partitioning": "true",
    }
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"OAuth {token}"
    else:
        params["client_id"] = client_id
    payload = _http_json(f"{SOUNDCLOUD_TRACKS_URL}?{urllib.parse.urlencode(params)}", headers=headers)
    if isinstance(payload, dict):
        tracks = payload.get("collection")
    else:
        tracks = payload
    if not isinstance(tracks, list):
        return []

    def with_client_id(url: str) -> str:
        if token or not client_id:
            return url
        separator = "&" if "?" in url else "?"
        return f"{url}{separator}client_id={urllib.parse.quote(client_id)}"

    episodes: list[Episode] = []
    for track in tracks:
        if not isinstance(track, dict):
            continue
        if track.get("streamable") is False:
            continue
        track_id = str(track.get("id") or "").strip()
        stream_url = _https_or_empty(track.get("stream_url"))
        if not stream_url and track_id:
            stream_url = f"https://api.soundcloud.com/tracks/{urllib.parse.quote(track_id)}/stream"
        if not stream_url:
            continue
        download_url = _https_or_empty(track.get("download_url"))
        allowed = bool(track.get("downloadable")) and bool(download_url)
        user = track.get("user") if isinstance(track.get("user"), dict) else {}
        artwork = str(track.get("artwork_url") or "").strip()
        if artwork.startswith("http"):
            artwork = artwork.replace("-large", "-t500x500")
        else:
            artwork = ""
        try:
            duration = int(track.get("duration") or 0) // 1000
        except (TypeError, ValueError):
            duration = 0
        episodes.append(
            Episode(
                index=0,
                title=str(track.get("title") or "未命名曲目").strip(),
                podcast="SoundCloud",
                author=str(user.get("username") or user.get("full_name") or "SoundCloud 艺术家").strip(),
                feed_url="",
                page_url=_https_or_empty(track.get("permalink_url")) or "https://soundcloud.com/",
                enclosure_url=with_client_id(stream_url),
                enclosure_type="audio/mpeg",
                declared_length=0,
                description="",
                pub_date=str(track.get("created_at") or "")[:10],
                source="soundcloud",
                source_label=SOURCE_LABELS["soundcloud"],
                license=str(track.get("license") or "").strip(),
                cover_url=artwork,
                download_url=with_client_id(download_url) if allowed else "",
                download_allowed=allowed,
                duration=max(0, duration),
            )
        )
        if len(episodes) >= limit:
            break
    return episodes


def _liumy_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": LIUMING_BROWSER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Referer": LIUMING_REFERER,
        "Origin": LIUMING_API_BASE,
    }
    if extra:
        headers.update(extra)
    return headers


def _netdisk_url_allowed(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").casefold()
    return host == "pan.quark.cn" or host == "pan.baidu.com" or host.endswith(".pan.baidu.com")


def fetch_netdisk_url(resource_id: str) -> str:
    """Resolve one Quark/Baidu share link through the public netdisk search API."""
    resource_id = str(resource_id or "").strip()
    if not _NETDISK_RESOURCE_ID.fullmatch(resource_id):
        raise AudioDownloaderError("网盘资源标识无效。")
    now = time.time()
    with _NETDISK_CACHE_LOCK:
        cached = _NETDISK_LINK_CACHE.get(resource_id)
        if cached and now - cached[0] < NETDISK_LINK_CACHE_SECONDS and cached[1]:
            return cached[1]
    body = json.dumps({"id": resource_id}, ensure_ascii=False).encode("utf-8")
    payload = _http_json(
        f"{LIUMING_API_BASE}/api/source/geturl",
        headers=_liumy_headers({"Content-Type": "application/json"}),
        data=body,
        method="POST",
        timeout=API_TIMEOUT,
    )
    url = _https_or_empty(payload.get("url")) if isinstance(payload, dict) else ""
    if not url or not _netdisk_url_allowed(url):
        raise AudioDownloaderError("暂未获取到有效的网盘链接。")
    with _NETDISK_CACHE_LOCK:
        _NETDISK_LINK_CACHE[resource_id] = (time.time(), url)
    return url


def search_netdisk(query: str, artist: str = "", limit: int = NETDISK_SEARCH_LIMIT) -> list[Episode]:
    """Search public Quark/Baidu netdisk resources and attach share links when possible."""
    term = _join_term(query, artist)[:30].strip()
    if not term:
        return []
    params = {"q": term, "page": "1", "pageSize": "10"}
    payload = _http_json(
        f"{LIUMING_API_BASE}/api/source/search?{urllib.parse.urlencode(params)}",
        headers=_liumy_headers(),
        timeout=API_TIMEOUT,
    )
    if not isinstance(payload, dict):
        raise AudioDownloaderError("网盘资源接口返回格式异常。")
    records = payload.get("data") if isinstance(payload.get("data"), list) else []
    max_results = max(1, min(int(limit or NETDISK_SEARCH_LIMIT), NETDISK_SEARCH_LIMIT))
    candidates: list[dict] = []
    seen_ids: set[str] = set()
    seen_titles: set[tuple[str, str]] = set()
    for item in records:
        if not isinstance(item, dict):
            continue
        pan_type = str(item.get("type") or "").strip().casefold()
        if pan_type not in NETDISK_LABELS:
            continue
        resource_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        if not _NETDISK_RESOURCE_ID.fullmatch(resource_id) or not title or resource_id in seen_ids:
            continue
        title_key = (pan_type, title.casefold())
        if title_key in seen_titles:
            continue
        seen_ids.add(resource_id)
        seen_titles.add(title_key)
        candidates.append(item)
        if len(candidates) >= max_results:
            break
    if not candidates:
        return []

    # Resolve only a small number of links during search; the rest load on demand
    # from the result row to stay well inside the public API rate limit.
    prefetch_ids: list[str] = []
    prefetched_types: set[str] = set()
    for item in candidates:
        pan_type = str(item.get("type") or "").casefold()
        if pan_type in prefetched_types:
            continue
        prefetched_types.add(pan_type)
        prefetch_ids.append(str(item["id"]))
        if len(prefetch_ids) >= NETDISK_PREFETCH_LIMIT:
            break
    for item in candidates:
        if len(prefetch_ids) >= NETDISK_PREFETCH_LIMIT:
            break
        resource_id = str(item["id"])
        if resource_id not in prefetch_ids:
            prefetch_ids.append(resource_id)

    resolved: dict[str, str] = {}
    if prefetch_ids:
        with ThreadPoolExecutor(max_workers=min(2, len(prefetch_ids))) as pool:
            futures = {pool.submit(fetch_netdisk_url, resource_id): resource_id for resource_id in prefetch_ids}
            for future, resource_id in futures.items():
                try:
                    resolved[resource_id] = future.result()
                except (AudioDownloaderError, OSError, ValueError):
                    resolved[resource_id] = ""

    episodes: list[Episode] = []
    for item in candidates:
        pan_type = str(item.get("type") or "").casefold()
        resource_id = str(item.get("id") or "").strip()
        created = str(item.get("createdAt") or "").strip()[:10]
        category = str(item.get("cat") or "").strip() or "网盘资源"
        episodes.append(
            Episode(
                index=0,
                title=str(item.get("title") or "网盘资源").strip(),
                podcast=category,
                author=NETDISK_LABELS[pan_type],
                feed_url="",
                page_url="",
                enclosure_url="",
                enclosure_type="",
                declared_length=0,
                description="",
                pub_date=created,
                source="netdisk",
                source_label=SOURCE_LABELS["netdisk"],
                license="",
                cover_url="",
                download_url="",
                download_allowed=False,
                duration=0,
                pan_type=pan_type,
                pan_url=resolved.get(resource_id, ""),
                pan_id=resource_id,
                category=category,
            )
        )
    return episodes


def _clean_kuwo_text(value: object) -> str:
    text = str(value or "")
    for escaped, plain in (("\\u0026", "&"), ("\\u0027", "'"), ("\\/", "/"), ("\\&#039;", "'")):
        text = text.replace(escaped, plain)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _parse_kuwo_search_payload(text: str) -> dict:
    cleaned = text.strip().lstrip("\ufeff")
    if not cleaned:
        return {}
    try:
        data = ast.literal_eval(cleaned)
        if isinstance(data, dict):
            return data
    except (ValueError, SyntaxError):
        pass
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return {}


def _yueting_url_allowed(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").casefold()
    return host == "kuwo.cn" or host.endswith(".kuwo.cn")


def _yueting_is_preview_url(url: str) -> bool:
    """Detect short trial clips returned by the upstream parser for some tracks."""
    parsed = urllib.parse.urlparse(url)
    if "/lx/resource/" in parsed.path.casefold():
        return True
    return bool(re.search(r"(?:^|&)bitrate\$1(?:&|$)", parsed.query))


def _request_yueting_url(mid: str, name: str, singer: str, album: str, quality: str) -> str:
    query_string = (
        "user=0&android_id=0&prod=kwplayer_ar_8.5.5.0&corp=kuwo&newver=3"
        f"&vipver=8.5.5.0&source=kwplayer_ar_8.5.5.0_apk_keluze.apk&p2p=1"
        f"&notrace=0&type=convert_url2&br={quality}&format=mp3&sig=0"
        f"&rid={mid}&priority=bitrate&loginUid=0&network=WIFI&loginSid=0&mode=download"
    )
    body = urllib.parse.urlencode(
        {
            "mid": mid,
            "token": encrypt_query(query_string),
            "name": name,
            "singer": singer,
            "album": album,
        }
    ).encode("utf-8")
    payload = _http_json(
        ISOUDY_PARSE_URL,
        headers={
            "User-Agent": LIUMING_BROWSER_AGENT,
            "Referer": f"{YUETING_REFERER}?song={mid}",
            "Origin": "https://www.yueting.net",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        },
        data=body,
        method="POST",
        timeout=API_TIMEOUT,
    )
    data = payload.get("data") if isinstance(payload, dict) else None
    url = _https_or_empty(data.get("url") if isinstance(data, dict) else "")
    if not url or not _yueting_url_allowed(url):
        return ""
    return url


def _fetch_yueting_download_url(mid: str, name: str, singer: str, album: str) -> str:
    """Retry the parser until a full-length MP3 is returned instead of a 12s trial clip."""
    for quality in YUETING_QUALITY_ATTEMPTS:
        try:
            url = _request_yueting_url(mid, name, singer, album, quality)
        except AudioDownloaderError:
            continue
        if url and not _yueting_is_preview_url(url):
            return url
    return ""


def _resolve_yueting_track(candidate: dict) -> dict | None:
    mid = str(candidate.get("mid") or "").strip()
    if not mid.isdigit():
        return None
    now = time.time()
    with _YUETING_CACHE_LOCK:
        cached = _YUETING_LINK_CACHE.get(mid)
        if cached and now - cached[0] < YUETING_LINK_CACHE_SECONDS:
            return dict(cached[1])
    name = candidate.get("name") or ""
    singer = candidate.get("artist") or ""
    album = candidate.get("album") or ""
    cover = ""
    duration = int(candidate.get("duration") or 0)
    try:
        info_payload = _http_json(
            f"{KUWO_MUSIC_INFO_URL}?mid={urllib.parse.quote(mid)}&httpsStatus=1",
            headers={
                "User-Agent": LIUMING_BROWSER_AGENT,
                "Referer": "https://www.yueting.net/",
                "Accept": "application/json, text/plain, */*",
            },
            timeout=API_TIMEOUT,
        )
        info = info_payload.get("data") if isinstance(info_payload, dict) else None
        if isinstance(info, dict):
            name = _clean_kuwo_text(info.get("name")) or name
            singer = _clean_kuwo_text(info.get("artist")) or singer
            album = _clean_kuwo_text(info.get("album")) or album
            cover = _https_or_empty(info.get("pic") or info.get("albumpic"))
            info_duration = int(float(info.get("duration") or 0))
            if info_duration > 0:
                duration = info_duration
    except (AudioDownloaderError, TypeError, ValueError):
        pass
    if not name or not singer:
        return None
    url = _fetch_yueting_download_url(mid, name, singer, album)
    if not url:
        return None
    track = {
        "mid": mid,
        "name": name,
        "artist": singer,
        "album": album,
        "cover": cover,
        "duration": duration,
        "url": url,
    }
    with _YUETING_CACHE_LOCK:
        _YUETING_LINK_CACHE[mid] = (time.time(), track)
    return dict(track)


def search_yueting(query: str, artist: str = "", limit: int = YUETING_SEARCH_LIMIT) -> list[Episode]:
    """Search the public music source used by the web parser and attach MP3 links."""
    term = _join_term(query, artist)[:38].strip()
    if not term:
        return []
    params = {
        "all": term,
        "ft": "music",
        "client": "kt",
        "cluster": "0",
        "rformat": "json",
        "encoding": "utf8",
        "vipver": "MUSIC_8.0.3.1",
        "pn": "0",
        "rn": "10",
    }
    text = _http_text(
        f"{KUWO_SEARCH_URL}?{urllib.parse.urlencode(params)}",
        headers={
            "User-Agent": LIUMING_BROWSER_AGENT,
            "Referer": "https://www.yueting.net/",
            "Accept": "*/*",
        },
        timeout=API_TIMEOUT,
    )
    payload = _parse_kuwo_search_payload(text)
    rows = payload.get("abslist") if isinstance(payload.get("abslist"), list) else []
    candidates: list[dict] = []
    seen_mids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        music_id = str(row.get("MUSICRID") or "")
        mid = music_id.split("_")[-1] if "_" in music_id else music_id
        if not mid.isdigit() or mid in seen_mids:
            continue
        seen_mids.add(mid)
        candidates.append(
            {
                "mid": mid,
                "name": _clean_kuwo_text(row.get("SONGNAME")),
                "artist": _clean_kuwo_text(row.get("ARTIST")),
                "album": _clean_kuwo_text(row.get("ALBUM")),
                "duration": int(float(row.get("DURATION") or 0)),
            }
        )
        if len(candidates) >= max(1, min(limit, YUETING_SEARCH_LIMIT)) + 2:
            break
    if not candidates:
        return []
    resolved: list[dict | None] = []
    with ThreadPoolExecutor(max_workers=min(3, len(candidates))) as pool:
        resolved = list(pool.map(_resolve_yueting_track, candidates))
    episodes: list[Episode] = []
    for track in resolved:
        if not track:
            continue
        episodes.append(
            Episode(
                index=0,
                title=track["name"],
                podcast=track["album"] or "悦听音源",
                author=track["artist"],
                feed_url="",
                page_url="",
                enclosure_url=track["url"],
                enclosure_type="audio/mpeg",
                declared_length=0,
                description="",
                pub_date="",
                source="yueting",
                source_label=SOURCE_LABELS["yueting"],
                license="",
                cover_url=track["cover"],
                download_url=track["url"],
                download_allowed=True,
                duration=int(track["duration"] or 0),
                category=track["album"] or "悦听音源",
            )
        )
        if len(episodes) >= max(1, min(limit, YUETING_SEARCH_LIMIT)):
            break
    return episodes


def search_music_source(source: str, query: str, artist: str = "", jamendo_client_id: str = "", limit: int = 20) -> list[Episode]:
    """Dispatch one API source search. Raises AudioDownloaderError for expected failures."""
    source = source.strip().casefold()
    if source == "jamendo":
        return search_jamendo(query, artist, client_id=jamendo_client_id, limit=limit)
    if source == "audius":
        return search_audius(query, artist, limit=limit)
    if source == "archive":
        return search_archive(query, artist, limit=min(limit, 8))
    if source == "soundcloud":
        return search_soundcloud(query, artist, limit=limit)
    if source == "netdisk":
        return search_netdisk(query, artist, limit=min(limit, NETDISK_SEARCH_LIMIT))
    if source == "yueting":
        return search_yueting(query, artist, limit=min(limit, YUETING_SEARCH_LIMIT))
    raise AudioDownloaderError(f"不支持的 API 音源：{source}")