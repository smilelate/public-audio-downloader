#!/usr/bin/env python3
"""Local web interface for the public audio downloader."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from lyrics import find_synced_lyrics
from music_sources import SOURCE_LABELS, fetch_netdisk_url, search_music_source, soundcloud_configured
from public_audio import (
    AudioDownloaderError,
    Episode,
    collect_episodes,
    download_episode,
    nested_download_candidates,
    request_headers_for,
)

APP_VERSION = "0.4.1"
ALLOWED_BITRATES = (96, 128, 192, 320)
SEARCH_SOURCES = ("rss", "jamendo", "audius", "archive", "soundcloud", "netdisk", "yueting")
MAX_REQUEST_BYTES = 1_000_000
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()


def web_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    base = Path(bundled) if bundled else Path(__file__).resolve().parent.parent
    return base / "web"


def default_output_dir() -> Path:
    desktop = Path.home() / "Desktop"
    if not desktop.is_dir():
        desktop = Path.home()
    return desktop / "SX"


def episode_from_payload(value: object) -> Episode:
    if not isinstance(value, dict):
        raise AudioDownloaderError("音频条目格式无效。")
    try:
        episode = Episode(
            index=max(1, int(value.get("index", 1))),
            title=str(value.get("title", "")).strip(),
            podcast=str(value.get("podcast", "")).strip(),
            author=str(value.get("author", "")).strip(),
            feed_url=str(value.get("feed_url", "")).strip(),
            page_url=str(value.get("page_url", "")).strip(),
            enclosure_url=str(value.get("enclosure_url", "")).strip(),
            enclosure_type=str(value.get("enclosure_type", "")).strip(),
            declared_length=max(0, int(value.get("declared_length") or 0)),
            description="",
            pub_date=str(value.get("pub_date", "")).strip(),
            source=str(value.get("source", "rss")).strip()[:32] or "rss",
            source_label=str(value.get("source_label", "")).strip()[:64] or "公开 RSS",
            license=str(value.get("license", "")).strip()[:600],
            cover_url=str(value.get("cover_url", "")).strip()[:1000],
            download_url=str(value.get("download_url", "")).strip()[:2000],
            download_allowed=value.get("download_allowed") is not False,
            duration=max(0, int(value.get("duration") or 0)),
        )
    except (TypeError, ValueError) as exc:
        raise AudioDownloaderError("音频条目字段无效。") from exc
    if not episode.title:
        raise AudioDownloaderError("音频标题不能为空。")
    if urlparse(episode.enclosure_url).scheme not in {"http", "https"}:
        raise AudioDownloaderError("仅支持公开 HTTP(S) 音频地址。")
    if episode.download_url and urlparse(episode.download_url).scheme not in {"http", "https"}:
        raise AudioDownloaderError("下载地址必须为公开 HTTP(S) 地址。")
    if episode.cover_url and urlparse(episode.cover_url).scheme not in {"http", "https"}:
        episode.cover_url = ""
    if not episode.download_allowed:
        episode.download_url = ""
    return episode


def update_job(job_id: str, **values: object) -> None:
    with JOBS_LOCK:
        JOBS[job_id].update(values)


def run_download_job(job_id: str, episode: Episode, output_dir: Path, bitrate: int, overwrite: bool) -> None:
    def progress(stage: str, current: int, total: int) -> None:
        updates: dict[str, object] = {"status": "running", "stage": stage}
        if stage == "downloading":
            updates["bytes_downloaded"] = current
            updates["bytes_total"] = total
            if total > 0:
                updates["progress"] = min(80, max(1, int(current / total * 80)))
        elif stage == "preparing":
            updates["progress"] = 1
        elif stage == "converting":
            updates["progress"] = 82
        elif stage == "verifying":
            updates["progress"] = 94
        update_job(job_id, **updates)

    try:
        result = download_episode(
            episode,
            output_dir,
            bitrate=f"{bitrate}k",
            overwrite=overwrite,
            verify=True,
            progress=progress,
        )
        output_path = str(output_dir / result["filename"])
        if result.get("skipped"):
            update_job(
                job_id,
                status="skipped",
                stage="skipped",
                progress=100,
                filename=result["filename"],
                output_path=output_path,
                message="同名文件已存在，未覆盖。",
            )
            return
        update_job(
            job_id,
            status="complete",
            stage="complete",
            progress=100,
            filename=result["filename"],
            output_path=output_path,
            result=result,
        )
    except Exception as exc:  # Job failures must be returned to the browser.
        update_job(job_id, status="failed", stage="failed", error=str(exc))


def preview_content_type(value: str, url: str) -> str:
    content_type = (value or "").split(";", 1)[0].strip().casefold()
    if content_type and content_type not in {"application/octet-stream", "binary/octet-stream"}:
        return value
    suffix = Path(urlparse(url).path).suffix.casefold()
    guesses = {
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".aac": "audio/aac",
        ".wav": "audio/wav",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
    }
    return guesses.get(suffix, "audio/mpeg")


def parse_search_sources(payload: dict) -> list[str]:
    raw = payload.get("sources")
    if raw is None:
        raw = payload.get("source")
    if raw is None:
        return ["rss"]
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise AudioDownloaderError("音源参数格式无效。")
    chosen: set[str] = set()
    for item in raw:
        source = str(item).strip().casefold()
        if source in SEARCH_SOURCES:
            chosen.add(source)
    if not chosen:
        raise AudioDownloaderError("请至少选择一个检索音源。")
    return [source for source in SEARCH_SOURCES if source in chosen]


def collect_selected_sources(
    payload: dict,
    query: str,
    artist: str | None,
    album: str | None,
    aliases: list[str],
) -> tuple[list[str], list[Episode], list[str], dict[str, int]]:
    sources = parse_search_sources(payload)
    namespace = argparse.Namespace(
        query=query,
        artist=artist,
        alias=aliases[:10],
        feed=None,
        album=[album] if album else None,
        country="cn",
        limit=20,
        max_results=100,
    )
    jamendo_client_id = str(payload.get("jamendo_client_id", "")).strip()[:200]

    def collect_one(source: str) -> tuple[list[Episode], list[str]]:
        if source == "rss":
            try:
                return collect_episodes(namespace)
            except AudioDownloaderError as exc:
                return [], [str(exc)]
        try:
            episodes = search_music_source(
                source,
                query,
                artist or "",
                jamendo_client_id=jamendo_client_id,
                limit=20,
            )
            return episodes, []
        except AudioDownloaderError as exc:
            return [], [str(exc)]
        except Exception as exc:  # Keep other selected sources working.
            return [], [f"接口异常：{exc}"]

    if len(sources) == 1:
        collected = [collect_one(sources[0])]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(sources))) as pool:
            futures = [pool.submit(collect_one, source) for source in sources]
            collected = [future.result() for future in futures]

    episodes: list[Episode] = []
    errors: list[str] = []
    source_counts: dict[str, int] = {}
    for source, (items, source_errors) in zip(sources, collected):
        label = SOURCE_LABELS.get(source, source)
        source_counts[source] = len(items)
        for episode in items:
            episode.source = source
            episode.source_label = label
            episode.index = len(episodes) + 1
            episodes.append(episode)
        for error in source_errors:
            message = str(error).strip()
            if message and not message.startswith(f"{label}："):
                message = f"{label}：{message}"
            errors.append(message)
    return sources, episodes, errors, source_counts


class AppHandler(BaseHTTPRequestHandler):
    server_version = "PublicAudioWeb/" + APP_VERSION

    def log_message(self, format: str, *args: object) -> None:
        return

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, filename: str) -> None:
        root = web_root().resolve()
        target = (root / filename).resolve()
        if not target.is_file() or not target.is_relative_to(root):
            self.send_error(404)
            return
        body = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".js":
            content_type = "text/javascript"
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if target.suffix == ".html":
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; frame-src https://music.163.com; "
                "connect-src 'self'; base-uri 'none'; form-action 'self'",
            )
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise AudioDownloaderError("请求长度无效。") from exc
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise AudioDownloaderError("请求内容为空或过大。")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AudioDownloaderError("请求不是有效的 JSON。") from exc
        if not isinstance(payload, dict):
            raise AudioDownloaderError("请求格式无效。")
        return payload

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self.send_json({"ok": True, "app": "public-audio-downloader", "version": APP_VERSION})
            return
        if path == "/api/config":
            self.send_json(
                {
                    "version": APP_VERSION,
                    "default_output": str(default_output_dir()),
                    "bitrates": list(ALLOWED_BITRATES),
                    "providers": ["rss", "qq", "netease"],
                    "search_sources": list(SEARCH_SOURCES),
                    "source_labels": {source: SOURCE_LABELS[source] for source in SEARCH_SOURCES},
                    "jamendo_configured": bool(os.environ.get("JAMENDO_CLIENT_ID", "").strip()),
                    "soundcloud_configured": soundcloud_configured(),
                }
            )
            return
        if path == "/api/lyrics":
            try:
                self.handle_lyrics()
            except AudioDownloaderError as exc:
                self.send_json({"error": str(exc)}, 400)
            except Exception as exc:
                self.send_json({"error": f"歌词搜索失败：{exc}"}, 500)
            return
        if path == "/api/preview":
            self.handle_preview()
            return
        if path.startswith("/api/job/"):
            job_id = path.removeprefix("/api/job/")
            with JOBS_LOCK:
                job = dict(JOBS.get(job_id, {}))
            if not job:
                self.send_json({"error": "任务不存在或已过期。"}, 404)
            else:
                self.send_json(job)
            return
        static_files = {
            "/": "index.html",
            "/index.html": "index.html",
            "/styles.css": "styles.css",
            "/app.js": "app.js",
            "/guard.js": "guard.js",
        }
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path in static_files:
            self.send_static(static_files[path])
            return
        self.send_json({"error": "接口或页面不存在。"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self.read_json()
            if path == "/api/search":
                self.handle_search(payload)
            elif path == "/api/download":
                self.handle_download(payload)
            elif path == "/api/netdisk/link":
                self.handle_netdisk_link(payload)
            else:
                self.send_json({"error": "接口不存在。"}, 404)
        except AudioDownloaderError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            self.send_json({"error": f"服务器处理失败：{exc}"}, 500)

    def handle_lyrics(self) -> None:
        query = urllib.parse.parse_qs(urlparse(self.path).query)
        title = (query.get("title") or [""])[0].strip()
        if not title:
            raise AudioDownloaderError("缺少歌词搜索曲名。")
        if len(title) > 200:
            raise AudioDownloaderError("歌词搜索曲名过长。")
        artist = (query.get("artist") or [""])[0].strip()[:120]
        try:
            duration = float((query.get("duration") or ["0"])[0])
        except (TypeError, ValueError):
            duration = 0.0
        if duration < 0 or duration > 24 * 3600:
            duration = 0.0
        payload = find_synced_lyrics(title, artist, duration)
        payload.update({"title": title, "artist": artist})
        self.send_json(payload)

    def handle_preview(self) -> None:
        query = urllib.parse.parse_qs(urlparse(self.path).query)
        source = (query.get("url") or [""])[0].strip()
        if urlparse(source).scheme not in {"http", "https"}:
            self.send_json({"error": "试听地址必须是公开 HTTP(S) 地址。"}, 400)
            return
        last_error = "没有可用的公开音频地址。"
        for candidate in nested_download_candidates(source):
            headers = request_headers_for(candidate, "audio/*,*/*")
            range_header = self.headers.get("Range")
            if range_header:
                headers["Range"] = range_header
            request = urllib.request.Request(candidate, headers=headers)
            try:
                response = urllib.request.urlopen(request, timeout=25)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = str(exc)
                continue
            with response:
                content_type = response.headers.get("Content-Type", "")
                if "text/html" in content_type.casefold() or "xml" in content_type.casefold():
                    last_error = "来源返回的是网页或 XML，而不是音频。"
                    continue
                status = getattr(response, "status", 200)
                self.send_response(206 if status == 206 else 200)
                self.send_header("Content-Type", preview_content_type(content_type, candidate))
                for name in ("Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag"):
                    value = response.headers.get(name)
                    if value:
                        self.send_header(name, value)
                if not response.headers.get("Accept-Ranges"):
                    self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                try:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                return
        self.send_json({"error": f"试听地址暂时不可用：{last_error}"}, 502)

    def handle_search(self, payload: dict) -> None:
        query = str(payload.get("query", "")).strip()
        if not query:
            raise AudioDownloaderError("请输入歌曲、戏曲或曲艺名称。")
        if len(query) > 120:
            raise AudioDownloaderError("搜索关键词过长。")
        artist = str(payload.get("artist", "")).strip()[:120] or None
        album = str(payload.get("album", "")).strip()[:1000] or None
        aliases_value = payload.get("aliases", [])
        if isinstance(aliases_value, str):
            aliases = [part.strip() for part in aliases_value.replace("，", ",").split(",") if part.strip()]
        elif isinstance(aliases_value, list):
            aliases = [str(part).strip()[:120] for part in aliases_value if str(part).strip()]
        else:
            aliases = []
        sources, episodes, errors, source_counts = collect_selected_sources(payload, query, artist, album, aliases)
        # Never expose upstream URLs, hosts or raw exception text in the browser.
        public_errors = ["当前环境下已全部列举"] if errors else []
        self.send_json(
            {
                "provider": sources[0] if len(sources) == 1 else "multi",
                "sources": sources,
                "source_labels": {source: SOURCE_LABELS.get(source, source) for source in sources},
                "source_counts": source_counts,
                "episodes": [episode.public_dict() for episode in episodes],
                "errors": public_errors,
            }
        )

    def handle_netdisk_link(self, payload: dict) -> None:
        resource_id = str(payload.get("id", "")).strip()
        if not resource_id:
            raise AudioDownloaderError("缺少网盘资源标识。")
        try:
            url = fetch_netdisk_url(resource_id)
        except AudioDownloaderError as exc:
            raise AudioDownloaderError("当前环境下暂未获取到网盘链接，请稍后重试。") from exc
        self.send_json({"url": url})

    def handle_download(self, payload: dict) -> None:
        episode = episode_from_payload(payload.get("episode"))
        if not episode.download_allowed:
            raise AudioDownloaderError("该来源未开放下载权限，仅支持在线试听。")
        try:
            bitrate = int(payload.get("bitrate", 128))
        except (TypeError, ValueError) as exc:
            raise AudioDownloaderError("码率无效。") from exc
        if bitrate not in ALLOWED_BITRATES:
            raise AudioDownloaderError("码率仅支持 96、128、192 或 320 kbps。")
        output_value = str(payload.get("output_dir", "")).strip()
        output_dir = Path(output_value or default_output_dir()).expanduser().resolve()
        if output_dir.exists() and not output_dir.is_dir():
            raise AudioDownloaderError("指定输出路径不是文件夹。")
        overwrite = payload.get("overwrite") is True
        job_id = uuid.uuid4().hex
        job = {
            "id": job_id,
            "status": "queued",
            "stage": "queued",
            "progress": 0,
            "title": episode.title,
            "bitrate": bitrate,
            "output_dir": str(output_dir),
            "bytes_downloaded": 0,
            "bytes_total": 0,
        }
        with JOBS_LOCK:
            JOBS[job_id] = job
        thread = threading.Thread(
            target=run_download_job,
            args=(job_id, episode, output_dir, bitrate, overwrite),
            daemon=True,
            name=f"download-{job_id[:8]}",
        )
        thread.start()
        self.send_json({"job_id": job_id, "job": job}, 202)


PORT_SCAN_LIMIT = 20


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 上 SO_REUSEADDR 允许多个进程同时占用同一端口，旧实例会抢走请求导致 404；
    # 这里改为独占绑定，端口被占用时由 create_server 自动换用下一个可用端口。
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
            except OSError:
                pass
        super().server_bind()


def candidate_ports(port: int) -> list[int]:
    if port <= 0:
        return [port]
    return list(range(port, port + PORT_SCAN_LIMIT))


def create_server(port: int = 8765, host: str = "127.0.0.1") -> LocalServer:
    last_error: OSError | None = None
    for candidate in candidate_ports(port):
        try:
            return LocalServer((host, candidate), AppHandler)
        except OSError as exc:
            last_error = exc
    if port == 0 and last_error is not None:
        raise last_error
    try:
        return LocalServer((host, port if port == 0 else 0), AppHandler)
    except OSError:
        if last_error is not None:
            raise last_error
        raise


def existing_service_url(port: int) -> str:
    """Return the local workbench URL when this version is already running."""
    if port <= 0:
        return ""
    probe_url = f"http://127.0.0.1:{port}/api/health"
    try:
        request = urllib.request.Request(probe_url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=0.8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return ""
    if (
        isinstance(payload, dict)
        and payload.get("ok") is True
        and payload.get("app") == "public-audio-downloader"
        and payload.get("version") == APP_VERSION
    ):
        return f"http://127.0.0.1:{port}/"
    return ""


def find_running_service_url(port: int) -> str:
    for candidate in candidate_ports(port):
        url = existing_service_url(candidate)
        if url:
            return url
    return ""


def run_server(port: int = 8765, open_browser: bool = True) -> int:
    if open_browser:
        existing_url = find_running_service_url(port)
        if existing_url:
            try:
                webbrowser.open(existing_url)
            except Exception:
                pass
            return 0
    try:
        server = create_server(port)
    except OSError as exc:
        print(f"无法启动本地网页服务：{exc}", file=sys.stderr)
        return 1
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print("=" * 62)
    print("  公共音频 HTML 工作台已启动")
    print(f"  浏览器访问：{url}")
    print("  仅在本机运行。按 Ctrl+C 或关闭窗口停止服务。")
    print("=" * 62)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在停止服务...")
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动公共音频 HTML 工作台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args(argv)
    return run_server(options.port, not options.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())