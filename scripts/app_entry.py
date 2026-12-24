#!/usr/bin/env python3
"""Launcher for the HTML workbench and the legacy command-line interface."""

from __future__ import annotations

import argparse
import sys

APP_VERSION = "0.3.8"

HELP_TEXT = f"""PublicAudioDownloader {APP_VERSION}

用法：
  PublicAudioDownloader.exe                       启动 HTML 交互工作台
  PublicAudioDownloader.exe serve [--port 8765]   仅启动本地网页服务
  PublicAudioDownloader.exe search "曲名" ...      命令行搜索公开播客
  PublicAudioDownloader.exe download "曲名" ...    命令行下载并转码
  PublicAudioDownloader.exe interactive           启动旧版终端交互模式

HTML 工作台默认打开 http://127.0.0.1:8765/，仅监听本机。
详细参数请运行：PublicAudioDownloader.exe search --help
"""


def attach_parent_console() -> None:
    """Make command-line modes usable from a terminal in the windowless EXE."""
    if sys.platform != "win32" or sys.stdout is not None:
        return
    try:
        import ctypes

        if not ctypes.windll.kernel32.AttachConsole(-1):
            return
        sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    except Exception:
        return


def main(argv: list[str] | None = None) -> int:
    from public_audio import configure_stdio, main as cli_main, run_interactive
    from web_app import run_server

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        attach_parent_console()
    configure_stdio()
    if not arguments:
        return run_server()

    command = arguments[0]
    if command in {"search", "download"}:
        return cli_main(arguments)
    if command == "interactive":
        return run_interactive()
    if command == "serve":
        parser = argparse.ArgumentParser(prog="PublicAudioDownloader.exe serve")
        parser.add_argument("--port", type=int, default=8765)
        parser.add_argument("--no-browser", action="store_true")
        options = parser.parse_args(arguments[1:])
        return run_server(port=options.port, open_browser=not options.no_browser)
    if command in {"--help", "-h", "help"}:
        print(HELP_TEXT)
        return 0
    if command in {"--version", "version"}:
        print(APP_VERSION)
        return 0
    print(f"未知命令：{command}\n", file=sys.stderr)
    print(HELP_TEXT, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())