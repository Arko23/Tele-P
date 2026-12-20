# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for Tele-P (Windows onefile .exe / Linux onedir for AppImage).

Security guarantee: explicitly excludes .env, credentials, keys, pid files, settings.json,
and documentation previews from every bundled artifact.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent  # type: ignore[name-defined]
IS_WINDOWS = sys.platform == "win32"

_FORBIDDEN_NAMES = frozenset({".env", "settings.json", "tele-p.pid"})
_FORBIDDEN_SUFFIXES = (".env", ".key", ".pem", ".p12", ".pfx", ".pid", ".pyc")


def _is_forbidden_entry(dest: str, src: str = "") -> bool:
    for raw in (dest, src):
        if not raw:
            continue
        p = Path(str(raw).replace("\\", "/"))
        name = p.name.lower()
        parts_lower = {part.lower() for part in p.parts}
        if name in _FORBIDDEN_NAMES:
            return True
        if name.startswith(".env") and name != ".env.example":
            return True
        if name.endswith(_FORBIDDEN_SUFFIXES):
            return True
        if "docs" in parts_lower or "__pycache__" in parts_lower or ".git" in parts_lower:
            return True
    return False


def _collect_safe_dir(subdir: str) -> list[tuple[str, str]]:
    base = ROOT / subdir
    entries: list[tuple[str, str]] = []
    if not base.is_dir():
        return entries
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if _is_forbidden_entry(str(rel), str(path)):
            continue
        entries.append((str(path), str(rel.parent)))
    return entries


bundled_datas = _collect_safe_dir("assets") + _collect_safe_dir("fonts")

hidden_imports = [
    "companion",
    "copilot",
    "settings",
    "google.genai",
    "google.genai.types",
    "google.genai.errors",
    "websockets",
    "websockets.client",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "PyQt6.QtSvg",
]
if IS_WINDOWS:
    hidden_imports.append("pyaudiowpatch")

icon_path = ROOT / "assets" / "tele-p.ico"
exe_icon = str(icon_path) if (IS_WINDOWS and icon_path.is_file()) else None

a = Analysis(  # type: ignore[name-defined]
    [str(ROOT / "gui.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=bundled_datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "pandas",
        "scipy",
        "PIL",
        "IPython",
        "pytest",
    ],
    noarchive=False,
    optimize=0,
)

# Defense in depth: strip any forbidden file that PyInstaller hooks may discover.
a.datas = [entry for entry in a.datas if not _is_forbidden_entry(entry[0], entry[1])]
a.binaries = [entry for entry in a.binaries if not _is_forbidden_entry(entry[0], entry[1])]

pyz = PYZ(a.pure)  # type: ignore[name-defined]

if IS_WINDOWS:
    exe = EXE(  # type: ignore[name-defined]
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="Tele-P",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=exe_icon,
    )
else:
    exe = EXE(  # type: ignore[name-defined]
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Tele-P",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=None,
    )
    coll = COLLECT(  # type: ignore[name-defined]
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="Tele-P",
    )
