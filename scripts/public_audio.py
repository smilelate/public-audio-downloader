#!/usr/bin/env python3
"""Search public podcasts and download RSS-enclosed audio as MP3.

Only documented podcast search and user-supplied public RSS feeds are used.
No login, DRM removal, paywall bypass, or streaming-page extraction is included.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
USER_AGENT = "AppleCoreMedia/1.0"
REQUEST_TIMEOUT = 45
MIN_AUDIO_BYTES = 1024


class AudioDownloaderError(RuntimeError):
    """Expected, user-facing error."""


@dataclass
class Episode:
    index: int
    title: str
    podcast: str
    author: str
    feed_url: str
    page_url: str
    enclosure_url: str
    enclosure_type: str
    declared_length: int
    description: str
    pub_date: str
    source: str = "rss"
    source_label: str = "公开 RSS"
    license: str = ""
    cover_url: str = ""
    download_url: str = ""
    download_allowed: bool = True
    duration: int = 0
    pan_type: str = ""
    pan_url: str = ""
    pan_id: str = ""
    category: str = ""

    def public_dict(self) -> dict:
        data = asdict(self)
        data.pop("description", None)
        return data


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", html.unescape(value or "")).casefold()
    return "".join(char for char in value if char.isalnum())


def plain_text(value: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def sanitize_filename(value: str, max_length: int = 150) -> str:
    value = unicodedata.normalize("NFKC", value or "").strip()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    if not value:
        value = "audio"
    if value.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        value = f"_{value}"
    return value[:max_length].rstrip(" .") or "audio"


def parse_selection(expression: str, count: int) -> list[int]:
    if count < 1:
        return []
    if expression.strip().casefold() == "all":
        return list(range(1, count + 1))
    selected: set[int] = set()
    for part in expression.split(","):
        part = part.strip()
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not match:
            raise AudioDownloaderError(f"无效编号：{part}；请使用 1、1,3-5 或 all。")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start or end > count:
            raise AudioDownloaderError(f"编号超出范围：{part}；有效范围为 1-{count}。")
        selected.update(range(start, end + 1))
    return sorted(selected)


def nested_download_candidates(url: str) -> list[str]:
    candidates = [url]
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    nested = query.get("jt", [])
    if nested:
        candidate = nested[0]
        parsed = urllib.parse.urlparse(candidate)
        if parsed.scheme in {"http", "https"} and parsed.netloc and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def request_headers_for(url: str, accept: str = "*/*") -> dict[str, str]:
    """Build request headers and attach SoundCloud OAuth only for SoundCloud hosts."""
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    host = (urllib.parse.urlparse(url).hostname or "").casefold()
    token = os.environ.get("SOUNDCLOUD_ACCESS_TOKEN", "").strip()
    if token and (host == "soundcloud.com" or host.endswith(".soundcloud.com")):
        headers["Authorization"] = f"OAuth {token}"
    return headers


def request_bytes(url: str, accept: str = "*/*") -> tuple[bytes, str]:
    if urllib.parse.urlparse(url).scheme not in {"http", "https"}:
        raise AudioDownloaderError(f"仅支持 HTTP(S) 地址：{url}")
    request = urllib.request.Request(url, headers=request_headers_for(url, accept))
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            data = response.read()
            content_type = response.headers.get("Content-Type", "")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AudioDownloaderError(f"访问失败：{url}（{exc}）") from exc
    if not data:
        raise AudioDownloaderError(f"来源返回空内容：{url}")
    return data, content_type


def parse_feed(feed_url: str, data: bytes) -> list[Episode]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise AudioDownloaderError(f"RSS 解析失败：{feed_url}（{exc}）") from exc
    channel = root.find("channel")
    if channel is None:
        raise AudioDownloaderError(f"不是有效的 RSS 2.0 播客源：{feed_url}")

    podcast = (channel.findtext("title") or "未命名专辑").strip()
    channel_artist = (channel.findtext(f"{{{ITUNES_NS}}}author") or "").strip()
    episodes: list[Episode] = []
    for item in channel.findall("item"):
        enclosure = item.find("enclosure")
        if enclosure is None or not enclosure.get("url"):
            continue
        title = (item.findtext("title") or "未命名音频").strip()
        description = plain_text(item.findtext("description") or "")
        author = (item.findtext(f"{{{ITUNES_NS}}}author") or channel_artist).strip()
        try:
            declared_length = int(enclosure.get("length", "0"))
        except ValueError:
            declared_length = 0
        episodes.append(
            Episode(
                index=0,
                title=title,
                podcast=podcast,
                author=author,
                feed_url=feed_url,
                page_url=(item.findtext("link") or "").strip(),
                enclosure_url=enclosure.get("url", ""),
                enclosure_type=enclosure.get("type", ""),
                declared_length=declared_length,
                description=description,
                pub_date=(item.findtext("pubDate") or "").strip(),
            )
        )
    return episodes


def discover_feeds(query: str, artist: str, country: str, limit: int) -> list[str]:
    term = " ".join(part for part in [query.strip(), artist.strip()] if part)
    params = urllib.parse.urlencode(
        {"term": term, "media": "podcast", "entity": "podcast", "country": country, "limit": limit}
    )
    data, _ = request_bytes(f"{ITUNES_SEARCH_URL}?{params}", accept="application/json")
    try:
        results = json.loads(data.decode("utf-8")).get("results", [])
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AudioDownloaderError("播客搜索服务返回了无法解析的数据。") from exc
    feeds: list[str] = []
    for result in results:
        feed = result.get("feedUrl")
        if feed and feed not in feeds:
            feeds.append(feed)
    return feeds


def episode_matches(episode: Episode, query: str, aliases: list[str], artist: str) -> bool:
    title = normalize_text(episode.title)
    terms = [query, *aliases]
    direct_match = any(normalize_text(term) and normalize_text(term) in title for term in terms)
    reverse_match = len(title) >= 2 and title in normalize_text(query)
    if not (direct_match or reverse_match):
        return False
    if artist:
        metadata = normalize_text(" ".join([episode.author, episode.title, episode.podcast, episode.description]))
        if normalize_text(artist) not in metadata:
            return False
    return True


def collect_episodes(args: argparse.Namespace) -> tuple[list[Episode], list[str]]:
    feeds = list(dict.fromkeys(args.feed or []))
    for album in args.album or []:
        album_id = album.strip()
        if album_id.isdigit():
            feed = f"https://www.ximalaya.com/album/{album_id}.xml"
        elif album_id.startswith(("http://", "https://")):
            feed = album_id
        else:
            raise AudioDownloaderError(f"专辑参数应为数字 ID 或 RSS 地址：{album_id}")
        if feed not in feeds:
            feeds.append(feed)
    if not feeds:
        feeds = discover_feeds(args.query, args.artist or "", args.country, args.limit)

    episodes: list[Episode] = []
    errors: list[str] = []
    for feed in feeds:
        try:
            data, _ = request_bytes(feed, accept="application/rss+xml, application/xml, text/xml, */*")
            for episode in parse_feed(feed, data):
                if episode_matches(episode, args.query, args.alias or [], args.artist or ""):
                    episodes.append(episode)
        except AudioDownloaderError as exc:
            errors.append(str(exc))
    episodes = episodes[: args.max_results]
    for index, episode in enumerate(episodes, start=1):
        episode.index = index
    return episodes, errors


def print_episodes(episodes: list[Episode], errors: list[str]) -> None:
    for episode in episodes:
        size = f"{episode.declared_length / 1_000_000:.1f} MB" if episode.declared_length else "大小未知"
        artist = episode.author or "播主未标注"
        print(f"[{episode.index}] {episode.title}")
        print(f"    专辑：{episode.podcast}｜播客作者：{artist}｜{size}｜{episode.enclosure_type or '格式未知'}")
        if episode.page_url:
            print(f"    页面：{episode.page_url}")
    if not episodes:
        print("没有找到匹配的公开 RSS 音频。可尝试 --alias、--feed 或 --album。")
    for error in errors:
        print(f"来源警告：{error}", file=sys.stderr)


def ffmpeg_executable() -> str:
    configured = os.environ.get("FFMPEG_PATH")
    if configured and Path(configured).is_file():
        return configured
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        pass
    installed = shutil.which("ffmpeg")
    if installed:
        return installed
    raise AudioDownloaderError(
        "未找到 FFmpeg。请安装 FFmpeg，或运行 python -m pip install imageio-ffmpeg；"
        "也可用 FFMPEG_PATH 指定程序路径。"
    )


def looks_like_mp3(path: Path) -> bool:
    with path.open("rb") as handle:
        header = handle.read(3)
    return header == b"ID3" or (len(header) >= 2 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0)


def hidden_subprocess_options() -> dict:
    """Prevent child console programs such as FFmpeg from flashing a window on Windows."""
    if sys.platform != "win32":
        return {}
    options: dict = {}
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if creationflags:
        options["creationflags"] = creationflags
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
    startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
    options["startupinfo"] = startupinfo
    return options


def verify_audio(path: Path) -> None:
    command = [ffmpeg_executable(), "-hide_banner", "-nostats", "-v", "error", "-i", str(path), "-f", "null", "-"]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_subprocess_options(),
    )
    if result.returncode != 0:
        raise AudioDownloaderError(f"音频校验失败：{path.name}（{result.stderr.strip()}）")


def convert_to_mp3(source: Path, target: Path, bitrate: str, title: str, album: str = "Public RSS Audio") -> None:
    if not re.fullmatch(r"\d{2,4}k", bitrate):
        raise AudioDownloaderError("码率应采用 96k、128k、192k 等格式。")
    command = [
        ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vn", "-codec:a", "libmp3lame", "-b:a", bitrate, "-ar", "44100",
        "-metadata", f"title={title}", "-metadata", f"album={album}", str(target),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_subprocess_options(),
    )
    if result.returncode != 0 or not target.is_file():
        raise AudioDownloaderError(f"MP3 转换失败：{title}（{result.stderr.strip()}）")


def source_suffix(url: str, content_type: str, path: Path) -> str:
    if "mpeg" in content_type.casefold() or looks_like_mp3(path):
        return ".mp3"
    suffix = Path(urllib.parse.urlparse(url).path).suffix.casefold()
    return suffix if suffix in {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac"} else ".audio"


def download_source(
    url: str,
    target_without_suffix: Path,
    progress: Callable[[str, int, int], None] | None = None,
) -> tuple[Path, str, int, str]:
    errors: list[str] = []
    for candidate in nested_download_candidates(url):
        part = target_without_suffix.with_suffix(".part")
        try:
            request = urllib.request.Request(candidate, headers=request_headers_for(candidate, "audio/*,*/*"))
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response, part.open("wb") as handle:
                content_type = response.headers.get("Content-Type", "")
                if "text/html" in content_type.casefold():
                    raise AudioDownloaderError("返回的是网页而不是音频。")
                try:
                    total = int(response.headers.get("Content-Length") or 0)
                except ValueError:
                    total = 0
                downloaded = 0
                first_chunk = True
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    if first_chunk:
                        stripped = chunk.lstrip().lower()
                        if stripped.startswith((b"<!doctype html", b"<html", b"<rss", b"<?xml")):
                            raise AudioDownloaderError("返回的是网页或 XML，而不是音频。")
                        first_chunk = False
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if progress is not None:
                        progress("downloading", downloaded, total or downloaded)
            size = part.stat().st_size
            if size < MIN_AUDIO_BYTES:
                raise AudioDownloaderError(f"音频文件过小（{size} 字节）。")
            suffix = source_suffix(candidate, content_type, part)
            source = target_without_suffix.with_suffix(suffix)
            os.replace(part, source)
            return source, candidate, size, content_type
        except (urllib.error.URLError, TimeoutError, OSError, AudioDownloaderError) as exc:
            part.unlink(missing_ok=True)
            errors.append(f"{candidate}：{exc}")
    raise AudioDownloaderError("公开音频下载失败；" + "；".join(errors))


def app_data_dir() -> Path:
    """Directory for app metadata kept outside music folders."""
    override = os.environ.get("PUBLIC_AUDIO_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "PublicAudioDownloader"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser() / "public-audio-downloader"
    return Path.home() / ".local" / "share" / "public-audio-downloader"


def manifest_path_for(output_dir: Path) -> Path:
    resolved = output_dir.expanduser().resolve()
    digest = hashlib.sha1(str(resolved).casefold().encode("utf-8")).hexdigest()[:12]
    folder_name = sanitize_filename(resolved.name) or "music"
    return app_data_dir() / "manifests" / f"{digest}_{folder_name[:24]}.json"


def _read_manifest_records(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(loaded, list):
        return []
    return [item for item in loaded if isinstance(item, dict)]


def update_manifest(output_dir: Path, records: list[dict]) -> None:
    resolved = output_dir.expanduser().resolve()
    manifest_path = manifest_path_for(resolved)
    existing = _read_manifest_records(manifest_path)
    legacy_path = resolved / "download_manifest.json"
    legacy_records = _read_manifest_records(legacy_path)

    by_filename: dict[str, dict] = {}
    for record in [*legacy_records, *existing, *records]:
        filename = record.get("filename")
        if filename:
            by_filename[str(filename)] = record

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest_path.with_name(f".{manifest_path.name}.tmp")
    temporary.write_text(json.dumps(list(by_filename.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, manifest_path)

    # Old versions wrote a manifest into the music folder; migrate it once and remove it.
    for stale in (legacy_path, resolved / "download_manifest.tmp"):
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass


def download_episode(
    episode: Episode,
    output_dir: Path,
    bitrate: str = "128k",
    overwrite: bool = False,
    verify: bool = True,
    progress: Callable[[str, int, int], None] | None = None,
) -> dict:
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if not getattr(episode, "download_allowed", True):
        raise AudioDownloaderError("该来源未开放下载权限，仅支持在线试听。")
    download_source_url = getattr(episode, "download_url", "") or episode.enclosure_url
    filename = f"{episode.index:02d}_{sanitize_filename(episode.title)}.mp3"
    destination = output_dir / filename
    if destination.exists() and not overwrite:
        return {"skipped": True, "filename": filename, "output_path": str(destination)}
    if progress is not None:
        progress("preparing", 0, 1)
    with tempfile.TemporaryDirectory(prefix=".public-audio-", dir=output_dir) as temporary_dir:
        temporary_root = Path(temporary_dir)
        source, resolved_url, source_bytes, content_type = download_source(
            download_source_url,
            temporary_root / f"episode_{episode.index:04d}",
            progress=progress,
        )
        partial_target = output_dir / f".{filename}.part.mp3"
        try:
            if progress is not None:
                progress("converting", 0, 1)
            convert_to_mp3(source, partial_target, bitrate, episode.title)
            if verify:
                if progress is not None:
                    progress("verifying", 0, 1)
                verify_audio(partial_target)
            if partial_target.stat().st_size < MIN_AUDIO_BYTES:
                raise AudioDownloaderError(f"输出文件过小：{filename}")
            os.replace(partial_target, destination)
        finally:
            partial_target.unlink(missing_ok=True)
            source.unlink(missing_ok=True)
    record = {
        "filename": filename,
        "output_dir": str(output_dir),
        "title": episode.title,
        "podcast": episode.podcast,
        "podcast_author": episode.author,
        "page_url": episode.page_url,
        "feed_url": episode.feed_url,
        "enclosure_url": episode.enclosure_url,
        "download_url": download_source_url,
        "source": episode.source,
        "source_label": episode.source_label,
        "license": episode.license,
        "resolved_audio_url": resolved_url,
        "source_content_type": content_type,
        "source_bytes": source_bytes,
        "output_bytes": destination.stat().st_size,
        "output_bitrate": bitrate,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
    }
    update_manifest(output_dir, [record])
    return record


def download_episodes(episodes: list[Episode], selected: list[int], args: argparse.Namespace) -> list[dict]:
    output_dir = Path(args.output).expanduser().resolve()
    records: list[dict] = []
    for index in selected:
        episode = episodes[index - 1]
        print(f"下载：[{episode.index}] {episode.title}")
        result = download_episode(
            episode,
            output_dir,
            bitrate=args.bitrate,
            overwrite=args.overwrite,
            verify=not args.no_verify,
        )
        if result.get("skipped"):
            print(f"跳过已存在文件：{result['filename']}")
            continue
        records.append(result)
        print(f"完成：{result['filename']}（{result['output_bytes'] / 1_000_000:.1f} MB，{args.bitrate}）")
    return records


def run_interactive() -> int:
    print("=" * 58)
    print("  公共音频搜索与下载器")
    print("  仅搜索公开播客 RSS，并保存为 MP3")
    print("=" * 58)
    while True:
        try:
            query = input("\n请输入歌曲、戏曲或曲艺名称（直接回车退出）：").strip()
            if not query:
                print("已退出。")
                return 0
            artist = input("演唱者或表演者关键词（可留空）：").strip()
            album = input("公开专辑 ID 或 RSS 地址（可留空自动搜索）：").strip()
            alias_text = input("曲目别名（可留空，多个用逗号分隔）：").strip()
            aliases = [part.strip() for part in re.split(r"[,，]", alias_text) if part.strip()]
            default_output = str(Path.home() / "Desktop" / "SX")
            args = argparse.Namespace(
                query=query,
                artist=artist or None,
                alias=aliases,
                feed=None,
                album=[album] if album else None,
                country="cn",
                limit=20,
                max_results=100,
                json=False,
                select="",
                output=default_output,
                bitrate="128k",
                overwrite=False,
                no_verify=False,
            )
            print("\n正在搜索公开播客，请稍候...\n")
            episodes, errors = collect_episodes(args)
            print_episodes(episodes, errors)
            if not episodes:
                continue
            selection = input("\n请输入要下载的编号（如 1、1,3-5；直接回车返回）：").strip()
            if not selection:
                continue
            selected = parse_selection(selection, len(episodes))
            output = input(f"保存目录（直接回车使用 {default_output}）：").strip() or default_output
            overwrite = input("遇到同名文件是否覆盖？[y/N]：").strip().casefold() in {"y", "yes"}
            args.output = output
            args.overwrite = overwrite
            print("\n开始下载；大文件需要较长时间，请保持窗口打开。\n")
            records = download_episodes(episodes, selected, args)
            resolved_output = Path(output).expanduser().resolve()
            if records:
                print(f"\n完成：本次新增 {len(records)} 个 MP3，保存在：{resolved_output}")
            else:
                print("\n没有新增文件：所选文件均已存在，或未选择可下载的文件。")
            again = input("\n继续搜索其他曲目？[Y/n]：").strip().casefold()
            if again in {"n", "no"}:
                print("已退出。")
                return 0
        except AudioDownloaderError as exc:
            print(f"\n错误：{exc}\n", file=sys.stderr)
            retry = input("是否返回搜索菜单？[Y/n]：").strip().casefold()
            if retry in {"n", "no"}:
                return 1
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            return 130


def add_search_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("query", help="音乐、歌曲、戏曲或曲艺名称，例如：回娘家")
    parser.add_argument("--artist", help="可选演唱者/表演者过滤词；仅按公开元数据匹配")
    parser.add_argument("--alias", action="append", help="曲目别名，可重复使用，例如 --alias 智擒章如安")
    parser.add_argument("--feed", action="append", help="公开播客 RSS 地址，可重复使用")
    parser.add_argument("--album", action="append", help="喜马拉雅公开专辑 ID 或 RSS 地址，可重复使用")
    parser.add_argument("--country", default="cn", help="Apple 播客搜索地区，默认 cn")
    parser.add_argument("--limit", type=int, default=20, help="播客搜索最多返回的专辑数，默认 20")
    parser.add_argument("--max-results", type=int, default=100, help="最多列出的匹配音频数，默认 100")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出搜索结果")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="搜索公开播客，并将 RSS 音频下载为 MP3。")
    subparsers = parser.add_subparsers(dest="command", required=True)
    search = subparsers.add_parser("search", help="只搜索并列出版本，不下载")
    add_search_arguments(search)
    download = subparsers.add_parser("download", help="下载明确选择的音频编号")
    add_search_arguments(download)
    download.add_argument("--select", required=True, help="搜索结果的编号：1、1,3-5 或 all")
    download.add_argument("--output", required=True, help="MP3 输出目录")
    download.add_argument("--bitrate", default="128k", help="非 MP3 来源的转码码率，默认 128k")
    download.add_argument("--overwrite", action="store_true", help="覆盖同名输出文件")
    download.add_argument("--no-verify", action="store_true", help="跳过完整解码校验")
    return parser


def configure_stdio() -> None:
    """Keep redirected Windows output in UTF-8 instead of the legacy code page."""
    if sys.platform != "win32":
        return
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        return run_interactive()
    parser = build_parser()
    args = parser.parse_args(arguments)
    try:
        episodes, errors = collect_episodes(args)
        if args.command == "search":
            if args.json:
                print(json.dumps({"episodes": [episode.public_dict() for episode in episodes], "errors": errors}, ensure_ascii=False, indent=2))
            else:
                print_episodes(episodes, errors)
            return 0 if episodes else 2
        selected = parse_selection(args.select, len(episodes))
        if not episodes:
            print_episodes(episodes, errors)
            return 2
        records = download_episodes(episodes, selected, args)
        print(f"本次新增 {len(records)} 个 MP3；输出目录：{Path(args.output).expanduser().resolve()}")
        return 0 if records or selected else 1
    except AudioDownloaderError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("操作已取消。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
