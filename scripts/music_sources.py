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

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from public_audio import AudioDownloaderError, Episode, USER_AGENT

API_TIMEOUT = 20
AUDIUS_APP_NAME = "PublicAudioDownloader"
JAMENDO_TRACKS_URL = "https://api.jamendo.com/v3.0/tracks/"
AUDIUS_SEARCH_URL = "https://api.audius.co/v1/tracks/search"
ARCHIVE_SEARCH_URL = "https://archive.org/advancedsearch.php"
ARCHIVE_METADATA_URL = "https://archive.org/metadata/"
SOUNDCLOUD_TRACKS_URL = "https://api.soundcloud.com/tracks"

SOURCE_LABELS = {
    "rss": "公开 RSS",
    "jamendo": "Jamendo",
    "audius": "Audius",
    "archive": "Internet Archive",
    "soundcloud": "SoundCloud",
}

AUDIO_EXTENSIONS = {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".aac", ".opus"}
ARCHIVE_FORMAT_ORDER = ("VBR MP3", "MP3", "128Kbps MP3", "64Kbps MP3", "Flac", "Ogg Vorbis", "WAVE", "AAC")


def _http_json(url: str, headers: dict[str, str] | None = None, timeout: int = API_TIMEOUT) -> object:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise AudioDownloaderError("外部音源接口必须使用 HTTP(S) 地址。")
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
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
    raise AudioDownloaderError(f"不支持的 API 音源：{source}")