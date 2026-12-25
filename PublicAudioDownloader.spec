# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-file build for PublicAudioDownloader.

Build from the project root with:
    python -m PyInstaller --clean --noconfirm PublicAudioDownloader.spec
"""

from PyInstaller.utils.hooks import collect_all

ffmpeg_datas, ffmpeg_binaries, ffmpeg_hidden = collect_all("imageio_ffmpeg")

a = Analysis(
    ["scripts/app_entry.py"],
    pathex=[],
    binaries=ffmpeg_binaries,
    datas=ffmpeg_datas + [("web", "web")],
    hiddenimports=ffmpeg_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PublicAudioDownloader",
    icon="assets/app_icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)