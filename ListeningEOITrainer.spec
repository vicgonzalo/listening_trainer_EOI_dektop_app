# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Listening EOI Trainer v11.
Build in onedir mode for reliability. On macOS it also creates a .app bundle.
"""

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, collect_dynamic_libs

block_cipher = None
ROOT = Path.cwd()
SCRIPT = ROOT / "listening_eoi_trainer_v11.py"


def safe_collect_submodules(package_name):
    try:
        return collect_submodules(package_name)
    except Exception:
        return []


def safe_collect_data_files(package_name):
    try:
        return collect_data_files(package_name)
    except Exception:
        return []


def safe_collect_dynamic_libs(package_name):
    try:
        return collect_dynamic_libs(package_name)
    except Exception:
        return []

hiddenimports = []
for pkg in [
    "yt_dlp",
    "yt_dlp.compat",
    "yt_dlp.extractor",
    "yt_dlp.postprocessor",
    "requests",
    "urllib3",
    "certifi",
    "mutagen",
    "brotli",
    "Cryptodome",
    "faster_whisper",
    "ctranslate2",
    "huggingface_hub",
    "tokenizers",
    "av",
    "imageio_ffmpeg",
    "reportlab",
    "feedparser",
]:
    hiddenimports += safe_collect_submodules(pkg)

# Some yt-dlp imports are lazy and may not be discovered in all environments.
hiddenimports += [
    "yt_dlp.compat._legacy",
    "yt_dlp.compat._deprecated",
    "yt_dlp.utils._legacy",
    "yt_dlp.utils._deprecated",
    "requests.adapters",
    "requests.sessions",
    "urllib3.contrib.pyopenssl",
    "urllib3.contrib.socks",
]

# Remove duplicates while preserving order.
hiddenimports = list(dict.fromkeys(hiddenimports))

datas = []
for pkg in ["imageio_ffmpeg", "faster_whisper", "huggingface_hub", "tokenizers", "certifi", "reportlab"]:
    datas += safe_collect_data_files(pkg)

binaries = []
for pkg in ["ctranslate2", "av", "imageio_ffmpeg"]:
    binaries += safe_collect_dynamic_libs(pkg)

# Remove duplicates.
datas = list(dict.fromkeys(datas))
binaries = list(dict.fromkeys(binaries))


a = Analysis(
    [str(SCRIPT)],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ListeningEOITrainer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ListeningEOITrainer",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Listening EOI Trainer.app",
        icon=None,
        bundle_identifier="com.local.listening-eoi-trainer",
        info_plist={
            "NSHighResolutionCapable": "True",
            "NSRequiresAquaSystemAppearance": "False",
        },
    )
