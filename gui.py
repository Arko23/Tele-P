#!/usr/bin/env python3
"""Tele-P (টেলি-P) Minimal UI — PyQt6 Bangla live conversation teleprompter."""

from __future__ import annotations

import asyncio
import glob
import html
import os
import signal
import sys
import time
from contextlib import suppress
from datetime import datetime

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import companion
import copilot
import settings as app_settings

# Resolve bundled read-only assets cleanly both from source and PyInstaller bundles.
APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
FONTS_DIR = os.path.join(APP_DIR, "fonts")
ICON_PATH = os.path.join(APP_DIR, "assets", "tele-p.svg")

MAX_HISTORY_CARDS = 25
DEFAULT_BASE_PT = 15  # 15 pt = 20 px; Point = 1.3x = 26 px
MIN_BASE_PT = 11
MAX_BASE_PT = 24

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#F3F3F1",
        "card": "#FFFFFF",
        "field": "#F3F3F1",
        "line": "#E4E4E1",
        "text": "#111111",
        "text2": "#555555",
        "text3": "#6B6B6B",
        "ink": "#111111",
        "on_ink": "#FFFFFF",
        "rec": "#0096FF",
        "ok": "#1A7F37",
        "err": "#B3261E",
        "err_bg": "#FDEDEC",
        "ring": "",
    },
    "dark": {
        "bg": "#0F0F0F",
        "card": "#1A1A1A",
        "field": "#242424",
        "line": "#2B2B2B",
        "text": "#F2F2F2",
        "text2": "#B0B0B0",
        "text3": "#8C8C8C",
        "ink": "#F2F2F2",
        "on_ink": "#111111",
        "rec": "#0096FF",
        "ok": "#5BC27A",
        "err": "#FF8A80",
        "err_bg": "#2A1715",
        "ring": "#3A3A3A",
    },
}

# Exact 7x8 dot-matrix "Boom-Mic P" logo in 36x36 viewBox (reads as both 'P' and studio mic).
_LOGO_DOT_R = 1.08
_LOGO_COLS = 7
_LOGO_ROWS = 8


def _logo_pt(c: int, r: int) -> tuple[float, float]:
    return (round(8.2 + c * (19.6 / 6.0), 2), round(6.6 + r * (22.8 / 7.0), 2))


_LOGO_LIT_CELLS: tuple[tuple[int, int], ...] = (
    # Red P stem / mic stand + foot + shock-mount cradle (ordered for sequential light-up)
    (0, 7), (1, 7), (2, 7),
    (1, 6), (1, 5), (1, 4), (1, 3), (1, 2), (1, 1), (1, 0),
    (2, 4), (3, 4), (4, 4), (5, 3),
)
_LOGO_CAPSULE_CELLS: tuple[tuple[int, int], ...] = (
    # White rounded condenser mic capsule protruding from P stem
    (2, 0), (3, 0), (4, 0), (5, 0),
    (2, 1), (5, 1), (6, 1),
    (2, 2), (5, 2), (6, 2),
    (2, 3), (3, 3), (4, 3),
)
_LOGO_GRILLE_CELLS: tuple[tuple[int, int], ...] = (
    # Soft inner condenser mesh dots (animate softly like live mic levels on splash)
    (3, 1), (4, 1), (3, 2), (4, 2),
)
_LOGO_ACTIVE_SET = frozenset(_LOGO_LIT_CELLS) | frozenset(_LOGO_CAPSULE_CELLS) | frozenset(_LOGO_GRILLE_CELLS)

_LOGO_UNLIT_DOTS: tuple[tuple[float, float], ...] = tuple(
    _logo_pt(c, r)
    for r in range(_LOGO_ROWS)
    for c in range(_LOGO_COLS)
    if (c, r) not in _LOGO_ACTIVE_SET
)
_LOGO_LIT_DOTS: tuple[tuple[float, float], ...] = tuple(_logo_pt(c, r) for c, r in _LOGO_LIT_CELLS)
_LOGO_CAPSULE_DOTS: tuple[tuple[float, float], ...] = tuple(_logo_pt(c, r) for c, r in _LOGO_CAPSULE_CELLS)
_LOGO_GRILLE_DOTS: tuple[tuple[float, float], ...] = tuple(_logo_pt(c, r) for c, r in _LOGO_GRILLE_CELLS)


def get_pid_file_path() -> str:
    import tempfile

    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        return os.path.join(base, "tele-p.pid")
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isdir(runtime_dir):
        return os.path.join(runtime_dir, "tele-p.pid")
    return os.path.join(tempfile.gettempdir(), f"tele-p-{os.getuid()}.pid")


def load_bundled_fonts() -> dict[str, str]:
    """Load bundled Hind Siliguri & Inter TTF fonts and return resolved Qt family names."""
    if os.path.isdir(FONTS_DIR):
        for ttf_path in sorted(glob.glob(os.path.join(FONTS_DIR, "*.ttf"))):
            QFontDatabase.addApplicationFont(ttf_path)

    available = set(QFontDatabase.families())
    ui_family = "Inter" if "Inter" in available else QApplication.font().family()
    bn_regular = (
        "Hind Siliguri"
        if "Hind Siliguri" in available
        else ("Noto Sans Bengali" if "Noto Sans Bengali" in available else ui_family)
    )
    bn_medium = "Hind Siliguri Medium" if "Hind Siliguri Medium" in available else bn_regular
    bn_semibold = (
        "Hind Siliguri SemiBold"
        if "Hind Siliguri SemiBold" in available
        else bn_medium
    )
    return {
        "ui": ui_family,
        "bn_regular": bn_regular,
        "bn_medium": bn_medium,
        "bn_semibold": bn_semibold,
    }


def _detect_system_theme() -> str:
    hints = QApplication.styleHints()
    if hints is not None:
        with suppress(Exception):
            if hints.colorScheme() == Qt.ColorScheme.Dark:
                return "dark"
            if hints.colorScheme() == Qt.ColorScheme.Light:
                return "light"
    return "light"


def _make_icon_pixmap(kind: str, color: str, size: int = 16) -> QPixmap:
    """Render crisp vector icons matching the exact SVGs in Tele-P_Preview.html."""
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    qcolor = QColor(color)

    if kind == "pin":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawEllipse(QPointF(8.0 * s, 6.0 * s), 3.0 * s, 3.0 * s)
        painter.drawLine(QPointF(8.0 * s, 9.0 * s), QPointF(8.0 * s, 14.0 * s))
    elif kind == "trash":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawLine(QPointF(3.0 * s, 4.5 * s), QPointF(13.0 * s, 4.5 * s))
        path = QPainterPath()
        path.moveTo(6.5 * s, 4.5 * s)
        path.lineTo(6.5 * s, 3.0 * s)
        path.lineTo(9.5 * s, 3.0 * s)
        path.lineTo(9.5 * s, 4.5 * s)
        painter.drawPath(path)
        body = QPainterPath()
        body.moveTo(4.5 * s, 4.5 * s)
        body.lineTo(5.1 * s, 12.5 * s)
        body.lineTo(10.9 * s, 12.5 * s)
        body.lineTo(11.5 * s, 4.5 * s)
        painter.drawPath(body)
    elif kind == "refresh":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        rect = QRectF(2.5 * s, 2.5 * s, 11.0 * s, 11.0 * s)
        # Open arc leaving top-right arrowhead gap
        painter.drawArc(rect, 45 * 16, 315 * 16)
        head = QPainterPath()
        head.moveTo(13.5 * s, 2.5 * s)
        head.lineTo(13.5 * s, 5.5 * s)
        head.lineTo(10.5 * s, 5.5 * s)
        painter.drawPath(head)
    elif kind == "chevron":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        s = size / 12.0
        path = QPainterPath()
        path.moveTo(3.0 * s, 4.5 * s)
        path.lineTo(6.0 * s, 7.5 * s)
        path.lineTo(9.0 * s, 4.5 * s)
        painter.drawPath(path)
    elif kind == "play":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor)
        s = size / 12.0
        path = QPainterPath()
        path.moveTo(2.5 * s, 1.0 * s)
        path.lineTo(2.5 * s, 11.0 * s)
        path.lineTo(10.5 * s, 6.0 * s)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "pause":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor)
        s = size / 12.0
        painter.drawRoundedRect(QRectF(2.0 * s, 1.0 * s, 3.0 * s, 10.0 * s), 0.5 * s, 0.5 * s)
        painter.drawRoundedRect(QRectF(7.0 * s, 1.0 * s, 3.0 * s, 10.0 * s), 0.5 * s, 0.5 * s)
    elif kind == "sun":
        import math

        pen = QPen(qcolor, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = size / 2.0
        r_core = size * 0.19
        r_in = size * 0.31
        r_out = size * 0.40
        painter.drawEllipse(QPointF(c, c), r_core, r_core)
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            painter.drawLine(
                QPointF(c + r_in * math.cos(rad), c + r_in * math.sin(rad)),
                QPointF(c + r_out * math.cos(rad), c + r_out * math.sin(rad)),
            )
    elif kind == "moon":
        s = size / 16.0
        outer = QPainterPath()
        outer.addEllipse(QRectF(2.5 * s, 2.5 * s, 11.0 * s, 11.0 * s))
        cut = QPainterPath()
        cut.addEllipse(QRectF(6.2 * s, 1.2 * s, 9.6 * s, 9.6 * s))
        crescent = outer.subtracted(cut)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor)
        painter.drawPath(crescent)
    elif kind == "float":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawRoundedRect(QRectF(2.0 * s, 3.0 * s, 12.0 * s, 10.0 * s), 2.0 * s, 2.0 * s)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor)
        painter.drawRoundedRect(QRectF(4.5 * s, 4.8 * s, 7.0 * s, 2.6 * s), 1.0 * s, 1.0 * s)
    elif kind == "lock":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawRoundedRect(QRectF(3.5 * s, 7.0 * s, 9.0 * s, 6.5 * s), 1.8 * s, 1.8 * s)
        arc = QPainterPath()
        arc.moveTo(5.5 * s, 7.0 * s)
        arc.lineTo(5.5 * s, 5.0 * s)
        arc.arcTo(QRectF(5.5 * s, 2.5 * s, 5.0 * s, 5.0 * s), 180.0, -180.0)
        arc.lineTo(10.5 * s, 7.0 * s)
        painter.drawPath(arc)
    elif kind == "unlock":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawRoundedRect(QRectF(3.5 * s, 7.0 * s, 9.0 * s, 6.5 * s), 1.8 * s, 1.8 * s)
        arc = QPainterPath()
        arc.moveTo(5.5 * s, 7.0 * s)
        arc.lineTo(5.5 * s, 5.0 * s)
        arc.arcTo(QRectF(5.5 * s, 2.5 * s, 5.0 * s, 5.0 * s), 180.0, -120.0)
        painter.drawPath(arc)
    elif kind == "guide":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        s = size / 16.0
        painter.drawLine(QPointF(3.0 * s, 4.0 * s), QPointF(13.0 * s, 4.0 * s))
        painter.drawLine(QPointF(3.0 * s, 8.0 * s), QPointF(10.5 * s, 8.0 * s))
        painter.drawLine(QPointF(3.0 * s, 12.0 * s), QPointF(12.0 * s, 12.0 * s))
    elif kind == "radar":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawArc(QRectF(4.5 * s, 7.5 * s, 7.0 * s, 7.0 * s), 45 * 16, 90 * 16)
        painter.drawArc(QRectF(2.0 * s, 5.0 * s, 12.0 * s, 12.0 * s), 45 * 16, 90 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor)
        painter.drawEllipse(QPointF(8.0 * s, 11.0 * s), 1.5 * s, 1.5 * s)
    elif kind == "bridge":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        bubble = QPainterPath()
        bubble.addRoundedRect(QRectF(2.0 * s, 2.5 * s, 12.0 * s, 8.5 * s), 2.5 * s, 2.5 * s)
        painter.drawPath(bubble)
        tail = QPainterPath()
        tail.moveTo(5.0 * s, 11.0 * s)
        tail.lineTo(4.5 * s, 14.0 * s)
        tail.lineTo(8.0 * s, 11.0 * s)
        painter.drawPath(tail)
        painter.drawLine(QPointF(5.0 * s, 5.6 * s), QPointF(11.0 * s, 5.6 * s))
        painter.drawLine(QPointF(5.0 * s, 8.0 * s), QPointF(9.0 * s, 8.0 * s))
    elif kind == "eye_off":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        top = QPainterPath()
        top.moveTo(2.0 * s, 8.0 * s)
        top.quadTo(8.0 * s, 2.8 * s, 14.0 * s, 8.0 * s)
        top.quadTo(8.0 * s, 13.2 * s, 2.0 * s, 8.0 * s)
        painter.drawPath(top)
        painter.drawEllipse(QPointF(8.0 * s, 8.0 * s), 2.1 * s, 2.1 * s)
        painter.drawLine(QPointF(3.0 * s, 13.0 * s), QPointF(13.0 * s, 3.0 * s))
    elif kind == "phone":
        pen = QPen(qcolor, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = size / 16.0
        painter.drawRoundedRect(QRectF(4.2 * s, 2.0 * s, 7.6 * s, 12.0 * s), 1.6 * s, 1.6 * s)
        painter.drawLine(QPointF(7.0 * s, 11.7 * s), QPointF(9.0 * s, 11.7 * s))

    painter.end()
    return pm


WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
_MIN_WIN_EXCLUDE_BUILD = 19041


def _apply_window_capture_exclusion(
    hwnd: int,
    enabled: bool,
    *,
    user32: object | None = None,
    win_build: int | None = None,
    platform_name: str | None = None,
) -> tuple[bool, str]:
    """Exclude or restore a window in OS screen capture (Windows 10 2004+/11 via ctypes)."""
    plat = sys.platform if platform_name is None else platform_name
    if plat != "win32":
        return (
            False,
            "Linux Wayland/X11 cannot exclude a visible window from full-desktop capture. "
            "Share a single Window/Tab, use Ctrl+Shift+H, or open Phone view.",
        )

    build = win_build
    if build is None:
        try:
            build = int(sys.getwindowsversion().build)  # type: ignore[attr-defined]
        except Exception:
            build = 0

    if enabled and build < _MIN_WIN_EXCLUDE_BUILD:
        return (False, "Requires Windows 10 2004+ (build 19041+) to hide cleanly.")
    if hwnd <= 0:
        return (False, "Window handle not ready yet.")

    try:
        u32 = user32
        if u32 is None:
            import ctypes

            u32 = ctypes.windll.user32  # type: ignore[attr-defined]
            with suppress(Exception):
                u32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                u32.SetWindowDisplayAffinity.restype = ctypes.c_int
        affinity = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
        ok = bool(u32.SetWindowDisplayAffinity(int(hwnd), affinity))  # type: ignore[attr-defined]
    except Exception:
        return (False, "OS declined screen-share exclusion.")

    if not ok:
        return (False, "OS declined screen-share exclusion.")
    return (True, "Hidden from screen share" if enabled else "Visible on screen share")


def _kwin_available() -> bool:
    import shutil

    app = QApplication.instance()
    if app is not None and app.platformName().lower() != "wayland":
        return False
    return (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        and "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        and shutil.which("qdbus6") is not None
    )


import threading

_KWIN_LOCK = threading.Lock()
_KWIN_SEQ = 0


def _apply_kwin_window_state(
    keep_above: bool,
    *,
    top_center: bool = False,
    width: int | None = None,
    height: int | None = None,
    top_margin: int = 12,
    unlock_pill_offset: tuple[int, int, int, int] | None = None,
) -> bool:
    """Use KDE Plasma 6's official KWin D-Bus scripting API to set keepAbove, geometry & unlock pill."""
    if not _kwin_available():
        return False

    import subprocess
    import tempfile
    import time as _t

    global _KWIN_SEQ
    pid = os.getpid()
    keep_js = "true" if keep_above else "false"
    place_js = ""
    if top_center and width is not None and height is not None:
        place_js = f"""
        var area = workspace.clientArea(KWin.MaximizeArea, w);
        var tw = Math.min({int(width)}, area.width - 24);
        var th = Math.min({int(height)}, area.height - 24);
        w.frameGeometry = {{
            x: Math.round(area.x + (area.width - tw) / 2),
            y: Math.round(area.y + {int(top_margin)}),
            width: tw,
            height: th
        }};
        """

    pill_js = ""
    if unlock_pill_offset is not None:
        dx, dy, pw, ph = unlock_pill_offset
        pill_js = f"""
    if (mainWin && pillWin) {{
        pillWin.keepAbove = true;
        pillWin.frameGeometry = {{
            x: Math.round(mainWin.frameGeometry.x + {int(dx)}),
            y: Math.round(mainWin.frameGeometry.y + {int(dy)}),
            width: {int(pw)},
            height: {int(ph)}
        }};
        if (typeof workspace.raiseWindow === "function") {{
            workspace.raiseWindow(pillWin);
        }}
    }}
        """

    # Match strictly by this process PID so multiple Tele-P instances never interfere.
    script_body = f"""
(function() {{
    var list = workspace.windowList();
    var mainWin = null;
    var pillWin = null;
    for (var i = 0; i < list.length; i++) {{
        var w = list[i];
        if (w.pid !== {pid}) continue;
        if (w.caption === "Tele-P Unlock") {{
            pillWin = w;
        }} else if (w.normalWindow) {{
            mainWin = w;
            w.keepAbove = {keep_js};
            {place_js}
        }}
    }}
    {pill_js}
}})();
"""
    with _KWIN_LOCK:
        _KWIN_SEQ += 1
        seq = _KWIN_SEQ
    plugin_name = f"tele-p-win-{pid}-{seq}"
    fd, script_path = tempfile.mkstemp(prefix="tele-p-kwin-", suffix=".js")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(script_body)
    except OSError:
        with suppress(OSError):
            os.remove(script_path)
        return False

    def _run() -> None:
        with _KWIN_LOCK:
            try:
                load = subprocess.run(
                    ["qdbus6", "org.kde.KWin", "/Scripting", "loadScript", script_path, plugin_name],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=2,
                )
                if load.returncode != 0:
                    return
                subprocess.run(
                    ["qdbus6", "org.kde.KWin", "/Scripting", "start"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=2,
                )
                _t.sleep(0.10)
                subprocess.run(
                    ["qdbus6", "org.kde.KWin", "/Scripting", "unloadScript", plugin_name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=2,
                )
            except Exception:
                pass
            finally:
                with suppress(OSError):
                    os.remove(script_path)

    threading.Thread(target=_run, daemon=True).start()
    return True


FLOAT_RADIUS = 16


class RoundedPanelWidget(QWidget):
    """Central container that paints an antialiased rounded translucent panel in Float mode."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._floating = False
        self._dark = False
        self._opacity_pct = 62
        self._solid_bg = QColor(THEMES["light"]["bg"])

    def set_appearance(
        self,
        floating: bool,
        dark: bool,
        solid_bg: str,
        opacity_pct: int = 62,
    ) -> None:
        self._floating = floating
        self._dark = dark
        self._opacity_pct = max(40, min(100, int(opacity_pct)))
        self._solid_bg = QColor(solid_bg)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, not floating)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._floating:
            # Scale panel opacity cleanly from slider (default 62 -> ~142 dark / ~136 light).
            scale = self._opacity_pct / 62.0
            a_dark = max(80, min(250, int(round(142 * scale))))
            a_light = max(80, min(250, int(round(136 * scale))))
            fill = QColor(15, 15, 15, a_dark) if self._dark else QColor(243, 243, 241, a_light)
            border = QColor(255, 255, 255, 42) if self._dark else QColor(17, 17, 17, 36)
            rect = QRectF(0.5, 0.5, max(0.0, self.width() - 1.0), max(0.0, self.height() - 1.0))
            painter.setBrush(fill)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(rect, float(FLOAT_RADIUS), float(FLOAT_RADIUS))
        else:
            painter.fillRect(self.rect(), self._solid_bg)
        painter.end()


class DraggableBarFrame(QFrame):
    """Minimal header frame with top-rounded translucent paint and native Wayland/X11 drag."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dark = False
        self._opacity_pct = 62

    def set_dark(self, dark: bool, opacity_pct: int = 62) -> None:
        clamped = max(40, min(100, int(opacity_pct)))
        if self._dark != dark or self._opacity_pct != clamped:
            self._dark = dark
            self._opacity_pct = clamped
            self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        r = float(FLOAT_RADIUS - 1)
        # Inset 1px from outer panel border on left/top/right so corners stay crisp.
        path = QPainterPath()
        path.moveTo(1.0, h)
        path.lineTo(1.0, 1.0 + r)
        path.arcTo(QRectF(1.0, 1.0, r * 2.0, r * 2.0), 180.0, -90.0)
        path.lineTo(w - 1.0 - r, 1.0)
        path.arcTo(QRectF(w - 1.0 - r * 2.0, 1.0, r * 2.0, r * 2.0), 90.0, -90.0)
        path.lineTo(w - 1.0, h)
        path.closeSubpath()

        scale = self._opacity_pct / 62.0
        a_dark = max(120, min(252, int(round(178 * scale))))
        a_light = max(120, min(252, int(round(184 * scale))))
        fill = QColor(26, 26, 26, a_dark) if self._dark else QColor(255, 255, 255, a_light)
        divider = QColor(255, 255, 255, 26) if self._dark else QColor(17, 17, 17, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(path)

        painter.setPen(QPen(divider, 1.0))
        painter.drawLine(QPointF(1.0, h - 0.5), QPointF(w - 1.0, h - 0.5))
        painter.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win is not None and win.windowHandle() is not None:
                win.windowHandle().startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)


def _float_card_alpha(opacity_pct: int, is_dark: bool) -> int:
    """Compute legible translucent card alpha from the user's Float opacity percentage."""
    scale = max(40, min(100, int(opacity_pct))) / 62.0
    base = 170 if is_dark else 176
    return max(115, min(252, int(round(base * scale))))


def _short_model_badge(model_name: str, key_label: str) -> str:
    """Format a compact slot pill like 'K1 · 3.1-flash'."""
    key_short = key_label.replace("Key ", "K") if key_label else "K1"
    m = (model_name or copilot.DEFAULT_MODEL).replace("gemini-", "")
    m = m.replace("-preview", "").replace("-native-audio-latest", "-native")
    if len(m) > 16:
        m = m[:15] + "…"
    return f"{key_short} · {m}"


class _WindowsHotkeyListener:
    """Pure-ctypes global Win32 hotkey listener (Pause and Ctrl+Alt+Space) with zero extra deps."""

    _MOD_ALT = 0x0001
    _MOD_CONTROL = 0x0002
    _MOD_NOREPEAT = 0x4000
    _VK_PAUSE = 0x13
    _VK_SPACE = 0x20
    _WM_HOTKEY = 0x0312
    _WM_QUIT = 0x0012
    _ID_PAUSE = 0x5450
    _ID_COMBO = 0x5451

    def __init__(self, on_trigger, user32=None, kernel32=None) -> None:
        self._on_trigger = on_trigger
        self._user32 = user32
        self._kernel32 = kernel32
        self._thread = None
        self._thread_id: int = 0
        self._registered: list[int] = []
        self._did_register: bool = False

    def start(self) -> bool:
        import threading

        if self._thread is not None:
            return bool(self._registered)
        if self._user32 is None or self._kernel32 is None:
            if sys.platform != "win32":
                return False
            try:
                import ctypes

                self._user32 = ctypes.windll.user32
                self._kernel32 = ctypes.windll.kernel32
            except Exception:
                return False

        ready = threading.Event()

        def _worker() -> None:
            import ctypes
            from ctypes import wintypes

            self._thread_id = int(self._kernel32.GetCurrentThreadId())
            if self._user32.RegisterHotKey(None, self._ID_PAUSE, self._MOD_NOREPEAT, self._VK_PAUSE):
                self._registered.append(self._ID_PAUSE)
            if self._user32.RegisterHotKey(
                None,
                self._ID_COMBO,
                self._MOD_CONTROL | self._MOD_ALT | self._MOD_NOREPEAT,
                self._VK_SPACE,
            ):
                self._registered.append(self._ID_COMBO)
            self._did_register = bool(self._registered)
            ready.set()
            if not self._did_register:
                return

            msg = wintypes.MSG()
            try:
                while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == self._WM_HOTKEY and msg.wParam in (self._ID_PAUSE, self._ID_COMBO):
                        with suppress(Exception):
                            self._on_trigger()
            finally:
                for hk_id in list(self._registered):
                    with suppress(Exception):
                        self._user32.UnregisterHotKey(None, hk_id)
                self._registered.clear()

        self._thread = threading.Thread(target=_worker, name="tele-p-win-hotkey", daemon=True)
        self._thread.start()
        ready.wait(timeout=1.0)
        return self._did_register

    def stop(self) -> None:
        if self._thread is None:
            return
        if self._user32 is not None and self._thread_id:
            with suppress(Exception):
                self._user32.PostThreadMessageW(self._thread_id, self._WM_QUIT, 0, 0)
        self._thread.join(timeout=1.5)
        self._thread = None


def _cubic_bezier(x1: float, y1: float, x2: float, y2: float, x: float) -> float:
    """Evaluate CSS cubic-bezier(x1, y1, x2, y2) at normalized progress x in [0, 1]."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ax = 1.0 - 3.0 * x2 + 3.0 * x1
    bx = 3.0 * x2 - 6.0 * x1
    cx = 3.0 * x1
    ay = 1.0 - 3.0 * y2 + 3.0 * y1
    by = 3.0 * y2 - 6.0 * y1
    cy = 3.0 * y1
    t = x
    for _ in range(6):
        dx = ((3.0 * ax * t + 2.0 * bx) * t + cx)
        if abs(dx) < 1e-6:
            break
        err = ((ax * t + bx) * t + cx) * t - x
        t -= err / dx
        if t < 0.0:
            t = 0.0
        elif t > 1.0:
            t = 1.0
    return ((ay * t + by) * t + cy) * t


def _js_imul(a: int, b: int) -> int:
    return ((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)) & 0xFFFFFFFF


def _mulberry32(seed: int):
    """Exact port of JS mulberry32 PRNG matching Tele-P_Splash.html."""
    state = [seed & 0xFFFFFFFF]

    def _next() -> float:
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        t = state[0]
        t = _js_imul(t ^ (t >> 15), 1 | t)
        t = (t + _js_imul(t ^ (t >> 7), 61 | t)) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    return _next


class _VeinNode:
    __slots__ = ("x", "y", "edges")

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
        self.edges: list[_VeinEdge] = []


class _VeinEdge:
    __slots__ = ("a", "b", "length", "qx", "qy", "mx", "my", "g", "w")

    def __init__(self, a: _VeinNode, b: _VeinNode, length: float, qx: float, qy: float, g: int, w: float) -> None:
        self.a = a
        self.b = b
        self.length = length
        self.qx = qx
        self.qy = qy
        self.mx = 0.25 * a.x + 0.5 * qx + 0.25 * b.x
        self.my = 0.25 * a.y + 0.5 * qy + 0.25 * b.y
        self.g = g
        self.w = w


class _VeinPulse:
    __slots__ = ("edge", "dir", "t", "v", "tr", "dead", "x", "y")

    def __init__(self, edge: _VeinEdge, direction: int, t: float, v: float) -> None:
        self.edge = edge
        self.dir = direction
        self.t = t
        self.v = v
        self.tr: list[tuple[float, float, float]] = []
        self.dead = False
        self.x = 0.0
        self.y = 0.0


class SplashOverlay(QWidget):
    """Animated start/splash screen matching Tele-P_Splash.html with zero CPU after unmount."""

    finished = pyqtSignal()

    _RV = 270.0
    _TRAIL = 0.45

    def __init__(self, fonts: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fonts = fonts
        self.setObjectName("SplashOverlay")
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

        self._rnd_pulse = _mulberry32(99)
        self._nodes: list[_VeinNode] = []
        self._edges: list[_VeinEdge] = []
        self._pulses: list[_VeinPulse] = []
        self._waves: list[tuple[float, float, float, float, float, float]] = []
        self._spawn_acc = 0.0

        self._tx = -9999.0
        self._ty = -9999.0
        self._mx = -9999.0
        self._my = -9999.0
        self._mvx = 0.0
        self._mvy = 0.0
        self._active = False
        self._strength = 0.0

        self._running = False
        self._start_time = 0.0
        self._last_time = 0.0
        self._opening_wave_sent = False
        self._leaving = False
        self._leave_time = 0.0
        self._hole_x = 0.0
        self._hole_y = 0.0
        self._hole_max_r = 0.0
        self._unmounted = False

        self._hop_hovered = False
        self._hop_pressed = False
        self._hop_focused = False
        self._hop_rect = QRectF()

        # Invisible native button over the painted "Hop On" rect for accessible focus & clicks.
        self._hop_btn = QPushButton(self)
        self._hop_btn.setObjectName("SplashHopHit")
        self._hop_btn.setAccessibleName("Hop On")
        self._hop_btn.setFlat(True)
        self._hop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hop_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hop_btn.setMouseTracking(True)
        self._hop_btn.setStyleSheet("QPushButton#SplashHopHit { background: transparent; border: none; }")
        self._hop_btn.clicked.connect(self.trigger_hop_on)
        self._hop_btn.installEventFilter(self)
        self._hop_btn.hide()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)

    def start_animation(self) -> None:
        if self._unmounted or self._running:
            return
        import time

        now = time.monotonic()
        self._start_time = now
        self._last_time = now
        self._running = True
        self._rebuild_network()
        self._layout_hop_hit()
        self._timer.start()
        self.update()

    def stop_and_unmount(self) -> None:
        """Stop animation timer, release network memory, and schedule widget removal."""
        if self._unmounted:
            return
        self._unmounted = True
        self._running = False
        self._timer.stop()
        self._nodes.clear()
        self._edges.clear()
        self._pulses.clear()
        self._waves.clear()
        self._hop_btn.hide()
        self.hide()
        self.finished.emit()
        self.deleteLater()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_leaving(self) -> bool:
        return self._leaving

    def elapsed_seconds(self) -> float:
        import time

        return max(0.0, time.monotonic() - self._start_time) if self._start_time > 0 else 0.0

    def trigger_hop_on(self) -> None:
        """Trigger the outward red vessel ripple and circular expand reveal into Tele-P."""
        if self._leaving or self._unmounted:
            return
        import math
        import time

        now = time.monotonic()
        self._leaving = True
        self._leave_time = now
        self._hop_btn.setEnabled(False)
        self._hop_btn.hide()
        self._layout_hop_hit()
        self._hole_x = self._hop_rect.center().x()
        self._hole_y = self._hop_rect.center().y()
        w = float(max(1, self.width()))
        h = float(max(1, self.height()))
        self._hole_max_r = math.hypot(
            max(self._hole_x, w - self._hole_x),
            max(self._hole_y, h - self._hole_y),
        ) + 24.0
        self._add_wave(self._hole_x, self._hole_y, 1500.0, 2.2, 90.0, now)
        self.update()

    def _add_wave(
        self,
        x: float,
        y: float,
        speed: float,
        life: float,
        width: float = 80.0,
        now: float | None = None,
    ) -> None:
        import time

        t0 = time.monotonic() if now is None else now
        self._waves.append((x, y, t0, speed, life, width))

    def _rebuild_network(self) -> None:
        """Build calm 'Vocal Flow Streams' converging smoothly toward the centered টেলি-P logo."""
        import math

        w = float(self.width())
        h = float(self.height())
        if w <= 2.0 or h <= 2.0:
            return
        rnd = _mulberry32(42)
        cx = w * 0.5
        cy = h * 0.5
        num_streams = max(15, min(23, int(round(h / 40.0))))
        cols = max(24, min(36, int(round(w / 42.0))))
        sigma_x = max(180.0, w * 0.24)
        span_y = h * 0.96

        nodes: list[_VeinNode] = []
        edges: list[_VeinEdge] = []
        streams: list[list[_VeinNode]] = []

        def _stream_y(base_off: float, x: float, amp1: float, f1: float, ph1: float, amp2: float, f2: float, ph2: float) -> float:
            # Gentle harmonic vocal wave that narrows subtly toward the centered logo
            # (like incoming voices converging into one calm teleprompter focus).
            dx = x - cx
            pinch = 1.0 - 0.34 * math.exp(-(dx * dx) / (2.0 * sigma_x * sigma_x))
            envelope = 0.55 + 0.45 * min(1.0, abs(dx) / (w * 0.38))
            wave = (
                amp1 * math.sin(x * f1 + ph1)
                + amp2 * math.sin(x * f2 + ph2)
            ) * envelope
            return cy + base_off * pinch + wave

        for s in range(num_streams):
            u = (s / max(1, num_streams - 1)) * 2.0 - 1.0  # -1..+1
            # Slightly denser clustering around the vertical midline where voice energy lives.
            shaped = math.copysign(abs(u) ** 1.18, u)
            base_off = shaped * (span_y * 0.5)
            center_weight = 1.0 - abs(u) * 0.55

            amp1 = (11.0 + rnd() * 14.0) * (0.6 + 0.6 * center_weight)
            f1 = (0.0042 + rnd() * 0.0028)
            ph1 = rnd() * math.tau + s * 0.35
            amp2 = (3.5 + rnd() * 6.5)
            f2 = (0.011 + rnd() * 0.006)
            ph2 = rnd() * math.tau

            # Hairline weight slightly richer on inner voice streams.
            line_w = 0.55 + 0.52 * (center_weight ** 1.4) + rnd() * 0.14
            grey = int(round(36.0 + (1.0 - center_weight) * 58.0 + rnd() * 18.0))

            row: list[_VeinNode] = []
            x_start = -28.0
            x_end = w + 28.0
            step_x = (x_end - x_start) / cols
            for i in range(cols + 1):
                nx = x_start + i * step_x
                ny = _stream_y(base_off, nx, amp1, f1, ph1, amp2, f2, ph2)
                nd = _VeinNode(nx, ny)
                row.append(nd)
                nodes.append(nd)

            for i in range(cols):
                a, b = row[i], row[i + 1]
                mx_raw = (a.x + b.x) * 0.5
                y_mid = _stream_y(base_off, mx_raw, amp1, f1, ph1, amp2, f2, ph2)
                # Quadratic control point that passes through the exact smooth wave midpoint.
                qy = 2.0 * y_mid - 0.5 * (a.y + b.y)
                length = max(1e-4, math.hypot(b.x - a.x, b.y - a.y) * 1.03)
                e = _VeinEdge(a, b, length, mx_raw, qy, grey, line_w)
                a.edges.append(e)
                b.edges.append(e)
                edges.append(e)
            streams.append(row)

        # Add sparse organic capillary cross-bridges so pulses occasionally slip between streams
        # (never forming a boxy grid).
        for s in range(num_streams - 1):
            r_top = streams[s]
            r_bot = streams[s + 1]
            for i in range(2, cols - 2):
                if abs((i + s) - cols * 0.5) < 2.2:
                    continue
                if rnd() > 0.075:
                    continue
                # Gentle forward-sloping vascular bifurcation spanning 2 columns (no steep crossings).
                j = i + 2
                if j >= cols - 1:
                    continue
                a, b = r_top[i], r_bot[j]
                if len(a.edges) >= 3 or len(b.edges) >= 3:
                    continue
                dist = math.hypot(b.x - a.x, b.y - a.y)
                if dist < 24.0 or dist > 160.0:
                    continue
                mxp = (a.x + b.x) * 0.5
                myp = (a.y + b.y) * 0.5
                nx_perp = -(b.y - a.y) / dist
                ny_perp = (b.x - a.x) / dist
                bend = (rnd() - 0.5) * dist * 0.22
                e = _VeinEdge(
                    a,
                    b,
                    dist * 1.06,
                    mxp + nx_perp * bend,
                    myp + ny_perp * bend,
                    round(62.0 + rnd() * 42.0),
                    0.50 + rnd() * 0.28,
                )
                a.edges.append(e)
                b.edges.append(e)
                edges.append(e)

        self._nodes = nodes
        self._edges = edges
        self._pulses.clear()

    # Nothing OS-style dot-matrix coordinates for "ON" on the "Hop On" button.
    _HOP_O_DOTS: tuple[tuple[int, int], ...] = (
        (1, 0), (2, 0), (3, 0), (4, 0), (5, 0),
        (0, 1), (6, 1),
        (0, 2), (6, 2),
        (0, 3), (6, 3),
        (0, 4), (6, 4),
        (0, 5), (6, 5),
        (1, 6), (2, 6), (3, 6), (4, 6), (5, 6),
    )
    _HOP_N_DOTS: tuple[tuple[float, float], ...] = (
        (0, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6),
        (1, 1.5), (2, 3.0), (3, 4.5),
        (4, 0), (4, 1), (4, 2), (4, 3), (4, 4), (4, 5), (4, 6),
    )
    _HOP_PITCH = 3.0
    _HOP_DOT_R = 1.05
    _HOP_BTN_H = 40.0
    _HOP_GAP_WORD = 7.0
    _HOP_GAP_CHAR = 5.0

    def _hop_metrics(self) -> tuple[float, float, float, float]:
        """Return (hop_word_w, o_outer_w, n_outer_w, total_btn_w) for the Hop On button."""
        from PyQt6.QtGui import QFontMetricsF

        btn_font = QFont(self._fonts["ui"])
        btn_font.setPixelSize(15)
        btn_font.setWeight(QFont.Weight.Medium)
        fm = QFontMetricsF(btn_font)
        word_w = fm.horizontalAdvance("Hop")
        o_w = 6.0 * self._HOP_PITCH + 2.0 * self._HOP_DOT_R
        n_w = 4.0 * self._HOP_PITCH + 2.0 * self._HOP_DOT_R
        content_w = word_w + self._HOP_GAP_WORD + o_w + self._HOP_GAP_CHAR + n_w
        return word_w, o_w, n_w, content_w + 42.0

    def _layout_hop_hit(self) -> None:
        _, _, _, btn_w = self._hop_metrics()
        btn_h = self._HOP_BTN_H
        # Hero block: 108 logo + 18 gap + ~44 title + 26 gap + 40 button = 236px
        title_h = 44.0
        total_h = 108.0 + 18.0 + title_h + 26.0 + btn_h
        top_y = (self.height() - total_h) * 0.5
        btn_y = top_y + 108.0 + 18.0 + title_h + 26.0
        btn_x = (self.width() - btn_w) * 0.5
        self._hop_rect = QRectF(btn_x, btn_y, btn_w, btn_h)
        self._hop_btn.setGeometry(
            int(round(btn_x)),
            int(round(btn_y)),
            int(round(btn_w)),
            int(round(btn_h)),
        )

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if not self._unmounted:
            self._rebuild_network()
            self._layout_hop_hit()

    def _update_cursor(self, x: float, y: float, snap: bool = False) -> None:
        self._tx = x
        self._ty = y
        if snap or not self._active:
            self._mx = x
            self._my = y
            self._active = True

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position()
        self._update_cursor(pos.x(), pos.y())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position()
        self._update_cursor(pos.x(), pos.y(), snap=True)
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._active = False
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self._hop_btn:
            et = event.type()
            if et == QEvent.Type.Enter:
                self._hop_hovered = True
                self.update()
            elif et == QEvent.Type.Leave:
                self._hop_hovered = False
                self._hop_pressed = False
                self.update()
            elif et == QEvent.Type.MouseButtonPress:
                self._hop_pressed = True
                pt = self._hop_btn.mapTo(self, event.position().toPoint())
                self._update_cursor(float(pt.x()), float(pt.y()), snap=True)
                self.update()
            elif et == QEvent.Type.MouseButtonRelease:
                self._hop_pressed = False
                self.update()
            elif et == QEvent.Type.MouseMove:
                pt = self._hop_btn.mapTo(self, event.position().toPoint())
                self._update_cursor(float(pt.x()), float(pt.y()))
            elif et == QEvent.Type.FocusIn:
                self._hop_focused = True
                self.update()
            elif et == QEvent.Type.FocusOut:
                self._hop_focused = False
                self.update()
        return super().eventFilter(watched, event)

    def _hero_fade(self, x: float, y: float) -> float:
        """Keep voice lines gracefully soft behind the centered logo, title, and Hop ON button."""
        import math

        cx = float(self.width()) * 0.5
        cy = float(self.height()) * 0.5
        rx = 148.0
        ry = 162.0
        d = math.hypot((x - cx) / rx, (y - cy) / ry)
        if d >= 1.55:
            return 1.0
        if d <= 0.72:
            return 0.0
        u = (d - 0.72) / 0.83
        return u * u * (3.0 - 2.0 * u)

    def _reveal(self, x: float, y: float, now: float) -> float:
        import math

        # Gentle breathing baseline along horizontal voice flow so the launch screen feels alive
        # even before cursor movement, while cursor & ripple waves bring vessels into crisp focus.
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        dy_norm = abs(y - h * 0.5) / (h * 0.52)
        dx_norm = abs(x - w * 0.5) / (w * 0.58)
        a = max(0.0, 0.14 * (1.0 - min(1.0, dy_norm * 0.92)) * (0.65 + 0.35 * min(1.0, dx_norm)))

        if self._strength > 0.01:
            d = math.hypot(x - self._mx, y - self._my)
            if d < self._RV:
                k = 1.0 - d / self._RV
                a += (k ** 1.55) * self._strength * 0.92
        for wx, wy, t0, speed, life, width in self._waves:
            age = now - t0
            if age > life:
                continue
            dd = abs(math.hypot(x - wx, y - wy) - age * speed)
            if dd < width * 2.4:
                a += math.exp(-(dd * dd) / (width * width)) * (1.0 - age / life) * 0.95
        a = 1.0 if a > 1.0 else a
        return a * self._hero_fade(x, y)

    def _near_reveal(self, x: float, y: float, pad: float, now: float) -> bool:
        import math

        h = max(1.0, float(self.height()))
        if abs(y - h * 0.5) < h * 0.50 + pad:
            return True
        if self._strength > 0.01 and math.hypot(x - self._mx, y - self._my) < self._RV + pad:
            return True
        for wx, wy, t0, speed, _life, width in self._waves:
            if abs(math.hypot(x - wx, y - wy) - (now - t0) * speed) < width * 2.4 + pad:
                return True
        return False

    def _spawn_pulse(self, edge: _VeinEdge | None) -> None:
        if edge is None or len(self._pulses) > 140:
            return
        cx = float(self.width()) * 0.5
        # Flow predominantly inward toward টেলি-P (incoming voices converging into cues).
        inward = 1 if edge.mx < cx else -1
        direction = inward if self._rnd_pulse() < 0.88 else -inward
        speed = 115.0 + self._rnd_pulse() * 145.0
        self._pulses.append(_VeinPulse(edge, direction, self._rnd_pulse(), speed))

    @staticmethod
    def _edge_pt(e: _VeinEdge, t: float) -> tuple[float, float]:
        u = 1.0 - t
        return (
            u * u * e.a.x + 2.0 * u * t * e.qx + t * t * e.b.x,
            u * u * e.a.y + 2.0 * u * t * e.qy + t * t * e.b.y,
        )

    def _step_pulse(self, p: _VeinPulse, dt: float, now: float) -> None:
        if not p.dead:
            p.t += p.dir * p.v * dt / p.edge.length
            while p.t > 1.0 or p.t < 0.0:
                up = p.t > 1.0
                over = (p.t - 1.0) if up else -p.t
                nd = p.edge.b if up else p.edge.a
                opts = [ed for ed in nd.edges if ed is not p.edge]
                if not opts:
                    p.dead = True
                    p.t = 1.0 if up else 0.0
                    break
                # Continue smoothly along the streamline most of the time; slip onto a branch occasionally.
                if len(opts) > 1:
                    cx = float(self.width()) * 0.5
                    want_right = nd.x < cx
                    forward = [
                        ed for ed in opts
                        if ((ed.b.x if ed.a is nd else ed.a.x) > nd.x) == want_right
                    ]
                    if forward and self._rnd_pulse() < 0.82:
                        opts = forward
                ne = opts[int(self._rnd_pulse() * len(opts))]
                p.edge = ne
                p.dir = 1 if ne.a is nd else -1
                p.t = over if p.dir > 0 else (1.0 - over)
            p.x, p.y = self._edge_pt(p.edge, p.t)
            p.tr.append((p.x, p.y, now))
        while p.tr and (now - p.tr[0][2]) > self._TRAIL:
            p.tr.pop(0)

    def _step_simulation(self, now: float) -> None:
        import math

        dt = min(0.05, max(0.001, now - self._last_time))
        self._last_time = now
        elapsed = now - self._start_time

        if not self._opening_wave_sent and elapsed >= 0.30:
            self._opening_wave_sent = True
            self._add_wave(self.width() * 0.5, self.height() * 0.5, 800.0, 2.6, 80.0, now)

        if not self._leaving and elapsed >= 1.95 and not self._hop_btn.isVisible():
            self._layout_hop_hit()
            self._hop_btn.show()
            self._hop_btn.raise_()

        self._mvx = (self._tx - self._mx) * 0.22
        self._mvy = (self._ty - self._my) * 0.22
        self._mx += self._mvx
        self._my += self._mvy
        self._strength += ((1.0 if self._active else 0.0) - self._strength) * 0.07
        self._waves = [w for w in self._waves if (now - w[2]) < w[4]]

        if self._edges:
            target = round(self.width() * self.height() / 9000.0)
            alive = sum(1 for p in self._pulses if not p.dead)
            while alive < target:
                self._spawn_pulse(self._edges[int(self._rnd_pulse() * len(self._edges))])
                alive += 1
            sp = math.hypot(self._mvx, self._mvy)
            if self._active and self._strength > 0.3:
                self._spawn_acc += dt * (4.0 + min(sp, 20.0) * 0.5)
                while self._spawn_acc >= 1.0:
                    self._spawn_acc -= 1.0
                    cands = [
                        ed
                        for ed in self._edges
                        if math.hypot(ed.mx - self._mx, ed.my - self._my) < self._RV * 0.85
                    ]
                    if cands:
                        self._spawn_pulse(cands[int(self._rnd_pulse() * len(cands))])

        next_pulses: list[_VeinPulse] = []
        for p in self._pulses:
            self._step_pulse(p, dt, now)
            if p.dead and not p.tr:
                continue
            next_pulses.append(p)
        self._pulses = next_pulses

    def _on_tick(self) -> None:
        import time

        if not self._running or self._unmounted:
            return
        now = time.monotonic()
        self._step_simulation(now)
        if self._leaving and (now - self._leave_time) >= 1.25:
            self.stop_and_unmount()
            return
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        import math
        import time

        if self._unmounted:
            return
        now = time.monotonic()
        elapsed = max(0.0, now - self._start_time) if self._start_time > 0 else 0.0
        w = float(self.width())
        h = float(self.height())

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Circular expand reveal hole punched out of the splash overlay once "Hop On" is clicked.
        if self._leaving:
            leave_age = now - self._leave_time
            if leave_age > 0.15:
                u = min(1.0, (leave_age - 0.15) / 0.95)
                r = _cubic_bezier(0.65, 0.0, 0.2, 1.0, u) * self._hole_max_r
                clip_path = QPainterPath()
                clip_path.setFillRule(Qt.FillRule.OddEvenFill)
                clip_path.addRect(QRectF(0.0, 0.0, w, h))
                clip_path.addEllipse(QPointF(self._hole_x, self._hole_y), r, r)
                painter.setClipPath(clip_path)

        # Crisp #FFFFFF splash background
        painter.fillRect(self.rect(), QColor("#FFFFFF"))

        # --- Vessel network (thin grey curved capillaries around cursor & waves) ---
        painter.setBrush(Qt.BrushStyle.NoBrush)
        v_pen = QPen()
        v_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        v_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        v_col = QColor(0, 0, 0)
        p0 = QPointF()
        p1 = QPointF()
        for e in self._edges:
            if not self._near_reveal(e.mx, e.my, e.length * 0.7, now):
                continue
            segs = max(2, min(4, math.ceil(e.length / 18.0)))
            v_pen.setWidthF(e.w)
            px0, py0 = e.a.x, e.a.y
            g = e.g
            inv_segs = 1.0 / segs
            for k in range(1, segs + 1):
                tk = k * inv_segs
                tm = (k - 0.5) * inv_segs
                u = 1.0 - tm
                pmx = u * u * e.a.x + 2.0 * u * tm * e.qx + tm * tm * e.b.x
                pmy = u * u * e.a.y + 2.0 * u * tm * e.qy + tm * tm * e.b.y
                a = self._reveal(pmx, pmy, now)
                uk = 1.0 - tk
                px1 = uk * uk * e.a.x + 2.0 * uk * tk * e.qx + tk * tk * e.b.x
                py1 = uk * uk * e.a.y + 2.0 * uk * tk * e.qy + tk * tk * e.b.y
                if a > 0.012:
                    v_col.setRgb(g, g, g, min(255, int(a * 229.5)))
                    v_pen.setColor(v_col)
                    painter.setPen(v_pen)
                    p0.setX(px0)
                    p0.setY(py0)
                    p1.setX(px1)
                    p1.setY(py1)
                    painter.drawLine(p0, p1)
                px0, py0 = px1, py1

        # Tiny junction beads only at true capillary branch points (keeps wave lines silky)
        painter.setPen(Qt.PenStyle.NoPen)
        b_col = QColor(30, 30, 30)
        for nd in self._nodes:
            if len(nd.edges) < 3 or not self._near_reveal(nd.x, nd.y, 4.0, now):
                continue
            ra = self._reveal(nd.x, nd.y, now)
            if ra < 0.06:
                continue
            b_col.setAlpha(min(255, int(ra * 178.5)))
            painter.setBrush(b_col)
            p0.setX(nd.x)
            p0.setY(nd.y)
            painter.drawEllipse(p0, 1.15, 1.15)

        # --- Flowing bright-blue vocal pulses (#0096FF) ---
        inv_trail = 1.0 / self._TRAIL
        r_col = QColor(0, 150, 255)
        for p in self._pulses:
            tr = p.tr
            tr_len = len(tr)
            if tr_len > 1:
                for k in range(1, tr_len):
                    ax, ay, _at = tr[k - 1]
                    bx, by, bt = tr[k]
                    f = (now - bt) * inv_trail
                    if f >= 1.0:
                        continue
                    pa = self._reveal(bx, by, now) * ((1.0 - f) ** 1.4)
                    if pa < 0.015:
                        continue
                    p0.setX(ax)
                    p0.setY(ay)
                    p1.setX(bx)
                    p1.setY(by)
                    r_col.setAlpha(min(255, int(pa * 35.7)))
                    v_pen.setColor(r_col)
                    v_pen.setWidthF(5.0 * (1.0 - f) + 1.5)
                    painter.setPen(v_pen)
                    painter.drawLine(p0, p1)
                    r_col.setAlpha(min(255, int(pa * 255.0)))
                    v_pen.setColor(r_col)
                    v_pen.setWidthF(0.8 + 1.4 * (1.0 - f))
                    painter.setPen(v_pen)
                    painter.drawLine(p0, p1)

            if not p.dead and tr_len:
                hx, hy, _ht = tr[-1]
                hr = self._reveal(hx, hy, now)
                if hr > 0.03:
                    painter.setPen(Qt.PenStyle.NoPen)
                    p0.setX(hx)
                    p0.setY(hy)
                    r_col.setAlpha(min(255, int(hr * 35.7)))
                    painter.setBrush(r_col)
                    painter.drawEllipse(p0, 8.0, 8.0)
                    r_col.setAlpha(min(255, int(hr * 242.25)))
                    painter.setBrush(r_col)
                    painter.drawEllipse(p0, 1.9, 1.9)

        # --- Centered hero: 108px dot-matrix P logo + টেলি-P + Hop On button ---
        hero_opacity = 1.0
        hero_dy = 0.0
        hero_scale = 1.0
        if self._leaving:
            la = now - self._leave_time
            hero_opacity = 1.0 - _cubic_bezier(0.25, 0.1, 0.25, 1.0, min(1.0, la / 0.45))
            p_move = _cubic_bezier(0.4, 0.0, 0.2, 1.0, min(1.0, la / 0.60))
            hero_dy = -12.0 * p_move
            hero_scale = 1.0 - 0.04 * p_move

        if hero_opacity > 0.005:
            painter.save()
            painter.setOpacity(hero_opacity)
            painter.translate(w * 0.5, h * 0.5 + hero_dy)
            painter.scale(hero_scale, hero_scale)
            painter.translate(-w * 0.5, -h * 0.5)

            total_h = 108.0 + 18.0 + 44.0 + 26.0 + self._HOP_BTN_H
            top_y = (h - total_h) * 0.5
            logo_x = (w - 108.0) * 0.5
            logo_y = top_y

            # 1. Black rounded tile (pop: 0..0.6s, scale 0.6->1.0, cubic-bezier(.2,.9,.3,1.2))
            if elapsed > 0.0:
                tile_u = min(1.0, elapsed / 0.60)
                tile_op = max(0.0, min(1.0, tile_u))
                tile_sc = 0.6 + 0.4 * _cubic_bezier(0.2, 0.9, 0.3, 1.2, tile_u)
                painter.save()
                painter.setOpacity(hero_opacity * tile_op)
                painter.translate(logo_x + 54.0, logo_y + 54.0)
                painter.scale(tile_sc, tile_sc)
                painter.scale(3.0, 3.0)
                painter.translate(-18.0, -18.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#0A0A0A"))
                painter.drawRoundedRect(QRectF(0.0, 0.0, 36.0, 36.0), 10.0, 10.0)
                painter.restore()

            # 2. Unlit dots (#262626 fadeIn 0.45s, delay 0.30 + i*0.010)
            painter.setPen(Qt.PenStyle.NoPen)
            base_r = _LOGO_DOT_R * 3.0
            for idx, (cx, cy) in enumerate(_LOGO_UNLIT_DOTS):
                d_age = elapsed - (0.30 + idx * 0.010)
                if d_age <= 0.0:
                    continue
                d_op = _cubic_bezier(0.25, 0.1, 0.25, 1.0, min(1.0, d_age / 0.45))
                painter.setBrush(QColor(38, 38, 38, int(round(d_op * 255))))
                painter.drawEllipse(QPointF(logo_x + cx * 3.0, logo_y + cy * 3.0), base_r, base_r)

            def _dot_pop(delay: float) -> tuple[float, float] | None:
                d_age = elapsed - delay
                if d_age <= 0.0:
                    return None
                u = min(1.0, d_age / 0.50)
                if u < 0.55:
                    sub = u / 0.55
                    e_sub = _cubic_bezier(0.2, 0.9, 0.3, 1.4, sub)
                    return max(0.0, min(1.0, sub)), 0.1 + 1.55 * e_sub
                sub = (u - 0.55) / 0.45
                return 1.0, 1.65 - 0.65 * _cubic_bezier(0.2, 0.9, 0.3, 1.0, sub)

            # 3a. Red P stand, stem & shock-mount cradle (sequential light-up; tip LED beats)
            for idx, (cx, cy) in enumerate(_LOGO_LIT_DOTS):
                pop = _dot_pop(0.65 + idx * 0.048)
                if pop is None:
                    continue
                dot_op, dot_sc = pop
                if idx == len(_LOGO_LIT_DOTS) - 1 and elapsed >= 2.8:
                    phase = ((elapsed - 2.8) % 2.2) / 2.2
                    b_u = (phase * 2.0) if phase < 0.5 else ((phase - 0.5) * 2.0)
                    wave = 0.5 - 0.5 * math.cos(math.pi * b_u)
                    dot_op *= (1.0 - 0.72 * wave) if phase < 0.5 else (0.28 + 0.72 * wave)
                painter.setBrush(QColor(0, 150, 255, min(255, int(round(dot_op * 255)))))
                rr = base_r * dot_sc
                painter.drawEllipse(QPointF(logo_x + cx * 3.0, logo_y + cy * 3.0), rr, rr)

            # 3b. White condenser microphone capsule shell
            for idx, (cx, cy) in enumerate(_LOGO_CAPSULE_DOTS):
                pop = _dot_pop(0.95 + idx * 0.036)
                if pop is None:
                    continue
                dot_op, dot_sc = pop
                painter.setBrush(QColor(242, 242, 242, min(255, int(round(dot_op * 255)))))
                rr = base_r * dot_sc
                painter.drawEllipse(QPointF(logo_x + cx * 3.0, logo_y + cy * 3.0), rr, rr)

            # 3c. Inner silver mic grille dots with gentle voice-level shimmer
            for idx, (cx, cy) in enumerate(_LOGO_GRILLE_DOTS):
                pop = _dot_pop(1.22 + idx * 0.045)
                if pop is None:
                    continue
                dot_op, dot_sc = pop
                lum = 158
                if elapsed >= 2.0:
                    pulse = 0.5 + 0.5 * math.sin((elapsed - 2.0) * 3.6 + idx * 1.15)
                    lum = int(round(115 + pulse * 135))
                    dot_sc *= 0.90 + pulse * 0.22
                painter.setBrush(QColor(lum, lum, lum, min(255, int(round(dot_op * 255)))))
                rr = base_r * dot_sc
                painter.drawEllipse(QPointF(logo_x + cx * 3.0, logo_y + cy * 3.0), rr, rr)

            # 4. Brand title: টেলি-P (36px Hind Siliguri SemiBold, P in #0096FF; rise 0.7s @ 1.55s)
            name_age = elapsed - 1.55
            if name_age > 0.0:
                nu = min(1.0, name_age / 0.70)
                ne = _cubic_bezier(0.2, 0.7, 0.2, 1.0, nu)
                n_op = max(0.0, min(1.0, ne))
                n_dy = 10.0 * (1.0 - ne)
                painter.save()
                painter.setOpacity(hero_opacity * n_op)
                from PyQt6.QtGui import QFontMetricsF

                title_font = QFont(self._fonts["bn_semibold"])
                title_font.setPixelSize(36)
                title_font.setWeight(QFont.Weight.DemiBold)
                painter.setFont(title_font)
                fm_t = QFontMetricsF(title_font)
                prefix = "টেলি-"
                suffix = "P"
                pw = fm_t.horizontalAdvance(prefix)
                sw = fm_t.horizontalAdvance(suffix)
                tx0 = (w - (pw + sw)) * 0.5
                title_top = top_y + 108.0 + 18.0 + n_dy
                baseline_y = title_top + (44.0 - fm_t.height()) * 0.5 + fm_t.ascent()
                painter.setPen(QColor("#111111"))
                painter.drawText(QPointF(tx0, baseline_y), prefix)
                painter.setPen(QColor("#0096FF"))
                painter.drawText(QPointF(tx0 + pw, baseline_y), suffix)
                painter.restore()

            # 5. Rounded red "Hop [O(;)] [N]" button (rise 0.7s @ 1.95s, height 40px, radius 10px)
            hop_age = elapsed - 1.95
            if hop_age > 0.0:
                from PyQt6.QtGui import QFontMetricsF

                hu = min(1.0, hop_age / 0.70)
                he = _cubic_bezier(0.2, 0.7, 0.2, 1.0, hu)
                h_op = max(0.0, min(1.0, he))
                h_dy = 10.0 * (1.0 - he)
                self._layout_hop_hit()
                br = QRectF(self._hop_rect)
                br.translate(0.0, h_dy)
                painter.save()
                painter.setOpacity(hero_opacity * h_op)
                if self._hop_pressed:
                    painter.translate(br.center())
                    painter.scale(0.96, 0.96)
                    painter.translate(-br.center())

                if self._hop_focused:
                    painter.setPen(QPen(QColor("#111111"), 2.0))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(br.adjusted(-4.0, -4.0, 4.0, 4.0), 13.0, 13.0)

                btn_color = QColor("#007AD6") if self._hop_hovered else QColor("#0096FF")
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(btn_color)
                painter.drawRoundedRect(br, 10.0, 10.0)

                word_w, o_w, n_w, _ = self._hop_metrics()
                content_w = word_w + self._HOP_GAP_WORD + o_w + self._HOP_GAP_CHAR + n_w
                cx_start = br.left() + (br.width() - content_w) * 0.5
                cy_mid = br.center().y()

                # "Hop" in crisp Inter Medium
                btn_font = QFont(self._fonts["ui"])
                btn_font.setPixelSize(15)
                btn_font.setWeight(QFont.Weight.Medium)
                painter.setFont(btn_font)
                fm_b = QFontMetricsF(btn_font)
                painter.setPen(QColor("#FFFFFF"))
                baseline = cy_mid + (fm_b.capHeight() * 0.5)
                painter.drawText(QPointF(cx_start, baseline), "Hop")

                # Nothing OS dotted "O" (7x7 rounded ring) with upright blinking/winking face inside
                pitch = self._HOP_PITCH
                dot_r = self._HOP_DOT_R
                o_x0 = cx_start + word_w + self._HOP_GAP_WORD + dot_r
                glyph_h = 6.0 * pitch
                g_y0 = cy_mid - glyph_h * 0.5
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#FFFFFF"))
                for gx, gy in self._HOP_O_DOTS:
                    painter.drawEllipse(QPointF(o_x0 + gx * pitch, g_y0 + gy * pitch), dot_r, dot_r)

                # Upright centered ;) blinking/winking face inside O (NOT sideways)
                ocx = o_x0 + 3.0 * pitch
                ocy = g_y0 + 3.0 * pitch
                eye_dx = 3.1
                eye_y = ocy - 2.0
                # Smooth 2.4s wink loop: right eye winks shut into a horizontal stroke
                wink_phase = (max(0.0, elapsed - 2.15) % 2.4) / 2.4
                if wink_phase < 0.56:
                    right_open = 1.0
                elif wink_phase < 0.62:
                    right_open = 1.0 - (wink_phase - 0.56) / 0.06
                elif wink_phase < 0.86:
                    right_open = 0.0
                elif wink_phase < 0.92:
                    right_open = (wink_phase - 0.86) / 0.06
                else:
                    right_open = 1.0

                # Left eye (upright open dot)
                painter.drawEllipse(QPointF(ocx - eye_dx, eye_y), 1.15, 1.15)

                # Right eye (smoothly blinks/winks between open dot and crisp horizontal bar)
                if right_open > 0.15:
                    painter.drawEllipse(QPointF(ocx + eye_dx, eye_y), 1.15, 1.15 * right_open)
                else:
                    w_pen = QPen(QColor("#FFFFFF"), 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                    painter.setPen(w_pen)
                    painter.drawLine(QPointF(ocx + eye_dx - 1.45, eye_y), QPointF(ocx + eye_dx + 1.45, eye_y))
                    painter.setPen(Qt.PenStyle.NoPen)

                # Centered upright gentle smile
                smile = QPainterPath()
                smile.moveTo(ocx - 3.6, ocy + 1.15)
                smile.quadTo(ocx, ocy + 4.35, ocx + 3.6, ocy + 1.15)
                s_pen = QPen(QColor("#FFFFFF"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(s_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(smile)

                # Nothing OS dotted "N" (5x7 Ndot grid matching O height & dot pitch)
                n_x0 = cx_start + word_w + self._HOP_GAP_WORD + o_w + self._HOP_GAP_CHAR + dot_r
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#FFFFFF"))
                for gx, gy in self._HOP_N_DOTS:
                    painter.drawEllipse(QPointF(n_x0 + gx * pitch, g_y0 + gy * pitch), dot_r, dot_r)

                painter.restore()

            painter.restore()

        painter.end()


class DotMatrixLogo(QWidget):
    """Dot-matrix P tile matching the Tele-P brand spec (36px sidebar / 28px pinned)."""

    def __init__(self, size_px: int = 36, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size_px = size_px
        self._dark = False
        self.setFixedSize(size_px, size_px)

    def set_dark(self, dark: bool) -> None:
        if self._dark != dark:
            self._dark = dark
            self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale = self._size_px / 36.0
        painter.scale(scale, scale)

        # Black tile (rx=10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0A0A0A"))
        painter.drawRoundedRect(QRectF(0.0, 0.0, 36.0, 36.0), 10.0, 10.0)

        # 1px #3A3A3A ring in dark mode only
        if self._dark:
            painter.setPen(QPen(QColor("#3A3A3A"), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.5, 0.5, 35.0, 35.0), 9.5, 9.5)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#262626"))
        for cx, cy in _LOGO_UNLIT_DOTS:
            painter.drawEllipse(QPointF(cx, cy), _LOGO_DOT_R, _LOGO_DOT_R)

        painter.setBrush(QColor("#0096FF"))
        for cx, cy in _LOGO_LIT_DOTS:
            painter.drawEllipse(QPointF(cx, cy), _LOGO_DOT_R, _LOGO_DOT_R)

        painter.setBrush(QColor("#F2F2F2"))
        for cx, cy in _LOGO_CAPSULE_DOTS:
            painter.drawEllipse(QPointF(cx, cy), _LOGO_DOT_R, _LOGO_DOT_R)

        painter.setBrush(QColor("#A6A6A6"))
        for cx, cy in _LOGO_GRILLE_DOTS:
            painter.drawEllipse(QPointF(cx, cy), _LOGO_DOT_R, _LOGO_DOT_R)

        painter.end()


class StatusDot(QWidget):
    """8x8 circular status indicator (rec / text-3 / err)."""

    def __init__(self, color: str = "#6B6B6B", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(8, 8)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(0.0, 0.0, 8.0, 8.0))
        painter.end()


class TogglePill(QWidget):
    """32x18 minimalist toggle switch used on the sidebar Pin on top row."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = False
        self._border_color = QColor("#6B6B6B")
        self._ink_color = QColor("#111111")
        self._on_ink_color = QColor("#FFFFFF")
        self.setFixedSize(32, 18)

    def set_state(self, checked: bool, border: str, ink: str, on_ink: str) -> None:
        self._checked = checked
        self._border_color = QColor(border)
        self._ink_color = QColor(ink)
        self._on_ink_color = QColor(on_ink)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._ink_color)
            painter.drawRoundedRect(QRectF(0.0, 0.0, 32.0, 18.0), 9.0, 9.0)
            painter.setBrush(self._on_ink_color)
            painter.drawEllipse(QRectF(17.5, 3.5, 11.0, 11.0))
        else:
            painter.setPen(QPen(self._border_color, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.75, 0.75, 30.5, 16.5), 8.25, 8.25)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._border_color)
            painter.drawEllipse(QRectF(3.5, 3.5, 11.0, 11.0))
        painter.end()


class ThemeTogglePill(QPushButton):
    """Minimal rounded Sun / Moon theme toggle pill matching Tele-P design tokens."""

    def __init__(self, width: int = 56, height: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dark = False
        self._pos = 0.0  # 0.0 = light (left), 1.0 = dark (right)
        self._theme = THEMES["light"]
        self._hovered = False
        self._icon_size = 13 if height <= 26 else 14

        self.setFixedSize(width, height)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)

    def _on_anim_value(self, val: object) -> None:
        self._pos = float(val)  # type: ignore[arg-type]
        self.update()

    def set_theme_state(self, dark: bool, theme: dict[str, str], animate: bool = True) -> None:
        self._theme = theme
        target = 1.0 if dark else 0.0
        self.setToolTip("Switch to light theme (Ctrl+Shift+D)" if dark else "Switch to dark theme (Ctrl+Shift+D)")
        if dark != self._dark:
            self._dark = dark
            self._anim.stop()
            if animate and self.isVisible():
                self._anim.setStartValue(self._pos)
                self._anim.setEndValue(target)
                self._anim.start()
            else:
                self._pos = target
        else:
            self._pos = target
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        t = self._theme
        w = float(self.width())
        h = float(self.height())
        r = h / 2.0

        # Outer rounded capsule
        bg = QColor(t["field"])
        border = QColor(t["text3"] if self._hovered else t["line"])
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), r - 0.5, r - 0.5)

        # Sliding circular active thumb
        pad = 3.0
        thumb_d = h - pad * 2.0
        travel = w - pad * 2.0 - thumb_d
        tx = pad + travel * self._pos
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t["ink"]))
        painter.drawEllipse(QRectF(tx, pad, thumb_d, thumb_d))

        # Crisp monochrome Sun (left) and Moon (right) logos
        left_cx = pad + thumb_d / 2.0
        right_cx = w - pad - thumb_d / 2.0
        cy = h / 2.0
        isz = self._icon_size

        sun_color = t["on_ink"] if self._pos < 0.5 else t["text3"]
        moon_color = t["on_ink"] if self._pos >= 0.5 else t["text3"]

        sun_pm = _make_icon_pixmap("sun", sun_color, isz)
        moon_pm = _make_icon_pixmap("moon", moon_color, isz)
        painter.drawPixmap(int(round(left_cx - isz / 2.0)), int(round(cy - isz / 2.0)), sun_pm)
        painter.drawPixmap(int(round(right_cx - isz / 2.0)), int(round(cy - isz / 2.0)), moon_pm)
        painter.end()


class MinimalComboBox(QComboBox):
    """32px clean select box with right-elided text, tooltip, and custom vector chevron."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._chevron_color = "#6B6B6B"
        self._popup_theme: dict[str, str] | None = None
        self._popup_font = "Inter"
        popup_view = QListView(self)
        popup_view.setUniformItemSizes(True)
        popup_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setView(popup_view)
        self.setFixedHeight(32)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)
        self.currentTextChanged.connect(self.setToolTip)

    def set_chevron_color(self, color: str) -> None:
        self._chevron_color = color
        self.update()

    def apply_popup_theme(self, theme: dict[str, str], ui_font: str = "Inter") -> None:
        """Force explicit popup colors on Breeze/Wayland so light mode never paints dark OS menus."""
        self._popup_theme = dict(theme)
        self._popup_font = ui_font
        self._sync_popup_styles()

    def _sync_popup_styles(self) -> None:
        t = self._popup_theme
        if t is None:
            return
        bg = QColor(t["card"])
        fg = QColor(t["text"])
        sel_bg = QColor(t["field"])
        muted = QColor(t["text3"])

        view = self.view()
        if view is None:
            return
        pal = view.palette()
        for role in (
            QPalette.ColorRole.Window,
            QPalette.ColorRole.Base,
            QPalette.ColorRole.Button,
            QPalette.ColorRole.AlternateBase,
        ):
            pal.setColor(role, bg)
        for role in (
            QPalette.ColorRole.Text,
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.ButtonText,
        ):
            pal.setColor(QPalette.ColorGroup.All, role, fg)
            pal.setColor(QPalette.ColorGroup.Disabled, role, muted)
        pal.setColor(QPalette.ColorRole.Highlight, sel_bg)
        pal.setColor(QPalette.ColorRole.HighlightedText, fg)

        view.setPalette(pal)
        view.setAutoFillBackground(True)
        vp = view.viewport()
        if vp is not None:
            vp.setPalette(pal)
            vp.setAutoFillBackground(True)
        view.setStyleSheet(
            f"""
            QListView {{
                background-color: {t['card']};
                color: {t['text']};
                border: none;
                outline: none;
                padding: 3px 0px;
                font-family: '{self._popup_font}', sans-serif;
                font-size: 13px;
            }}
            QListView::item {{
                background-color: {t['card']};
                color: {t['text']};
                padding: 5px 10px;
                min-height: 22px;
            }}
            QListView::item:hover, QListView::item:selected {{
                background-color: {t['field']};
                color: {t['text']};
            }}
            QListView::item:disabled {{
                background-color: {t['card']};
                color: {t['text3']};
            }}
            """
        )
        view.setAutoFillBackground(True)
        if vp is not None:
            vp.setAutoFillBackground(True)
        container = view.parentWidget()
        if container is not None and container is not self:
            container.setPalette(pal)
            container.setStyleSheet(
                f"background-color: {t['card']}; border: 1px solid {t['line']};"
            )
            container.setAutoFillBackground(True)

    def showPopup(self) -> None:  # type: ignore[override]
        self._sync_popup_styles()
        super().showPopup()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        from PyQt6.QtWidgets import QStyle, QStyleOptionComboBox, QStylePainter

        painter = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        full_text = opt.currentText
        opt.currentText = ""
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)

        # Draw elided text cleanly inside left padding leaving room for the chevron.
        text_rect = self.rect().adjusted(10, 0, -28, 0)
        fm = painter.fontMetrics()
        elided = fm.elidedText(full_text, Qt.TextElideMode.ElideRight, max(10, text_rect.width()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )

        # Draw custom minimalist chevron
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pm = _make_icon_pixmap("chevron", self._chevron_color, 12)
        x = self.width() - 22
        y = (self.height() - 12) // 2
        painter.drawPixmap(x, y, pm)
        painter.end()


class AudioLevelMeter(QWidget):
    """4px minimal audio meter (track=line, fill=ink, radius=2px)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._track = QColor("#E4E4E1")
        self._fill = QColor("#111111")
        self.setFixedHeight(4)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: float) -> None:
        clamped = max(0.0, min(1.0, value))
        if abs(clamped - self._value) > 0.005:
            self._value = clamped
            self.update()

    def set_colors(self, track: str, fill: str) -> None:
        self._track = QColor(track)
        self._fill = QColor(fill)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._track)
        painter.drawRoundedRect(QRectF(0.0, 0.0, w, h), 2.0, 2.0)
        if self._value > 0.001:
            fw = max(4.0, w * self._value)
            painter.setBrush(self._fill)
            painter.drawRoundedRect(QRectF(0.0, 0.0, min(w, fw), h), 2.0, 2.0)
        painter.end()


class TopFadeOverlay(QWidget):
    """Top 96px (72px pinned) scroll fade matching mask-image: linear-gradient(transparent, black)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bg_color = QColor("#F3F3F1")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def set_bg_color(self, color: str) -> None:
        self._bg_color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        opaque = QColor(self._bg_color)
        opaque.setAlpha(255)
        transparent = QColor(self._bg_color)
        transparent.setAlpha(0)
        grad.setColorAt(0.0, opaque)
        grad.setColorAt(1.0, transparent)
        painter.fillRect(self.rect(), grad)
        painter.end()


class ActionDock(QWidget):
    """Bottom-centred primary action dock with animated red recpulse ring while listening."""

    clicked = pyqtSignal()

    def __init__(self, ui_family: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ui_family = ui_family
        self._theme = THEMES["light"]
        self._mode = "idle"  # idle | connecting | listening | paused
        self._pinned = False
        self._pulse_progress = 0.0

        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setDuration(1800)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.valueChanged.connect(self._on_pulse_tick)

        self._layout = QHBoxLayout(self)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._btn = QPushButton()
        self._btn.setObjectName("MainActionBtn")
        self._btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(self.clicked.emit)

        btn_layout = QHBoxLayout(self._btn)
        btn_layout.setContentsMargins(20, 0, 20, 0)
        btn_layout.setSpacing(12)
        btn_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._btn_layout = btn_layout

        self._icon_lbl = QLabel()
        self._icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        btn_layout.addWidget(self._icon_lbl)

        self._text_lbl = QLabel("Start")
        self._text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        btn_layout.addWidget(self._text_lbl)

        self._kbd_lbl = QLabel("Space")
        self._kbd_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        btn_layout.addWidget(self._kbd_lbl)

        self._layout.addWidget(self._btn)
        self._apply_geometry()
        self._apply_appearance()

    def _on_pulse_tick(self, val: object) -> None:
        self._pulse_progress = float(val)  # type: ignore[arg-type]
        self.update()

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self._apply_appearance()

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = pinned
        self._apply_geometry()
        self._apply_appearance()

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode == "listening":
            if self._pulse_anim.state() != QVariantAnimation.State.Running:
                self._pulse_anim.start()
        else:
            self._pulse_anim.stop()
            self._pulse_progress = 0.0
            self.update()
        self._apply_appearance()

    def _apply_geometry(self) -> None:
        if self._pinned:
            # Spec: pinned button 56 high, 20 above bottom edge, width 260, radius 14
            self._layout.setContentsMargins(16, 14, 16, 20)
            self._btn.setFixedHeight(56)
            self._btn.setFixedWidth(260)
            self._btn_layout.setSpacing(10)
        else:
            # Spec: normal button 64 high, 32 above bottom edge, width 340, radius 16
            self._layout.setContentsMargins(32, 16, 32, 32)
            self._btn.setFixedHeight(64)
            self._btn.setFixedWidth(340)
            self._btn_layout.setSpacing(12)

    def _apply_appearance(self) -> None:
        t = self._theme
        radius = 14 if self._pinned else 16
        icon_size = 14 if self._pinned else 16
        show_kbd = (not self._pinned) and self._mode in ("listening", "paused")

        if self._mode == "listening":
            bg = t["rec"]
            bg_hover = "#007AD6"
            fg = "#FFFFFF"
            kbd_border = "rgba(255, 255, 255, 0.6)"
            self._btn.setEnabled(True)
            self._icon_lbl.setPixmap(_make_icon_pixmap("pause", fg, icon_size))
            self._icon_lbl.show()
            self._text_lbl.setText("Pause")
        elif self._mode == "paused":
            bg = t["ink"]
            bg_hover = "#242424" if bg == "#111111" else "#E0E0E0"
            fg = t["on_ink"]
            kbd_border = fg
            self._btn.setEnabled(True)
            self._icon_lbl.setPixmap(_make_icon_pixmap("play", fg, icon_size))
            self._icon_lbl.show()
            self._text_lbl.setText("Continue")
        elif self._mode == "connecting":
            bg = t["ink"]
            bg_hover = bg
            fg = t["on_ink"]
            kbd_border = fg
            self._btn.setEnabled(False)
            self._icon_lbl.hide()
            self._text_lbl.setText("Connecting…")
        else:  # idle / error
            bg = t["ink"]
            bg_hover = "#242424" if bg == "#111111" else "#E0E0E0"
            fg = t["on_ink"]
            kbd_border = fg
            self._btn.setEnabled(True)
            self._icon_lbl.setPixmap(_make_icon_pixmap("play", fg, icon_size))
            self._icon_lbl.show()
            self._text_lbl.setText("Start")

        self.setStyleSheet(f"background-color: {t['bg']};")
        self._btn.setStyleSheet(
            f"""
            QPushButton#MainActionBtn {{
                background-color: {bg};
                color: {fg};
                border: none;
                border-radius: {radius}px;
            }}
            QPushButton#MainActionBtn:hover:!disabled {{
                background-color: {bg_hover};
            }}
            QPushButton#MainActionBtn:disabled {{
                background-color: {t['text3']};
            }}
            """
        )
        self._text_lbl.setStyleSheet(
            f"background: transparent; color: {fg}; font-family: '{self._ui_family}', sans-serif; "
            f"font-size: 15px; font-weight: 600;"
        )
        self._icon_lbl.setStyleSheet("background: transparent;")
        self._kbd_lbl.setStyleSheet(
            f"background: transparent; color: {fg}; font-family: '{self._ui_family}', sans-serif; "
            f"font-size: 11px; font-weight: 500; border: 1px solid {kbd_border}; "
            f"border-radius: 4px; padding: 1px 6px; margin-left: 6px;"
        )
        self._kbd_lbl.setVisible(show_kbd)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        if self._mode != "listening" or self._pulse_progress <= 0.001:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        max_spread = 12.0 if self._pinned else 14.0
        spread = max_spread * self._pulse_progress
        alpha = int(round(0.45 * (1.0 - self._pulse_progress) * 255))
        if alpha > 0:
            r = self._btn.geometry()
            radius = (14.0 if self._pinned else 16.0) + spread * 0.65
            rect = QRectF(
                r.x() - spread / 2.0,
                r.y() - spread / 2.0,
                r.width() + spread,
                r.height() + spread,
            )
            ring_color = QColor("#0096FF")
            ring_color.setAlpha(alpha)
            painter.setPen(QPen(ring_color, max(1.0, spread)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class PreflightWorker(QThread):
    """Runs non-blocking API latency + loopback audio level check before a live call."""

    finished_check = pyqtSignal(object)

    def __init__(
        self,
        api_keys: list[tuple[str, str]],
        monitor_source: str,
        model: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api_keys = api_keys
        self._monitor_source = monitor_source
        self._model = model

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            res = loop.run_until_complete(
                copilot.run_preflight(self._api_keys, self._monitor_source, model=self._model)
            )
        except Exception as exc:
            msg = str(exc)
            for _, secret in self._api_keys:
                if secret and secret in msg:
                    msg = msg.replace(secret, "[REDACTED]")
            res = copilot.PreflightResult(
                ok=False,
                latency_ms=0,
                model=self._model,
                key_label="",
                api_detail=msg[:80],
                audio_ok=False,
                audio_peak=0.0,
                audio_detail="Check failed",
            )
        finally:
            pending = asyncio.all_tasks(loop)
            for t in pending:
                t.cancel()
            if pending:
                with suppress(Exception):
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()
        self.finished_check.emit(res)


class CopilotWorker(QThread):
    """Runs the asyncio PipeWire / WASAPI + Gemini Live engine on a background thread."""

    status_changed = pyqtSignal(str, str)
    chunk_received = pyqtSignal(str)
    turn_completed = pyqtSignal(bool)
    audio_level = pyqtSignal(float)
    pause_changed = pyqtSignal(bool)
    model_changed = pyqtSignal(str)
    slot_changed = pyqtSignal(str, str)
    retry_notice = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    session_stopped = pyqtSignal()

    def __init__(
        self,
        api_keys: list[tuple[str, str]],
        monitor_source: str,
        model: str,
        *,
        language: str = "bangla",
        tone: str = "natural",
        pronoun: str = "apni",
        topic: str = "",
        call_mode: str = "babel",
        custom_prompt: str = "",
        cue_trigger: str = "manual",
        babel_stage: str = "auto",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api_keys = api_keys
        self._monitor_source = monitor_source
        self._model = model
        self._language = language
        self._tone = tone
        self._pronoun = pronoun
        self._topic = topic
        self._call_mode = call_mode
        self._custom_prompt = custom_prompt
        self._cue_trigger = cue_trigger
        self._babel_stage = babel_stage
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._controller: copilot.SessionController | None = None
        self._session_active = [False]
        self._main_task: asyncio.Task[None] | None = None
        self._stop_requested = False

    def request_toggle_pause(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def _toggle() -> None:
            if self._controller is not None:
                self._controller.toggle_pause()

        with suppress(RuntimeError):
            loop.call_soon_threadsafe(_toggle)

    def request_refinement(self, mode: str) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def _refine() -> None:
            if self._controller is not None:
                self._controller.request_refinement(mode)

        with suppress(RuntimeError):
            loop.call_soon_threadsafe(_refine)

    def request_babel_stage(self, stage: str) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def _set_stage() -> None:
            if self._controller is not None:
                self._controller.set_babel_stage(stage)

        with suppress(RuntimeError):
            loop.call_soon_threadsafe(_set_stage)

    def request_stop(self) -> None:
        self._stop_requested = True
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def _trigger() -> None:
            if self._stop_event is not None:
                self._stop_event.set()
            if not self._session_active[0] and self._main_task is not None:
                self._main_task.cancel()

        with suppress(RuntimeError):
            loop.call_soon_threadsafe(_trigger)

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._run_async())
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                with suppress(Exception):
                    loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
            loop.close()
            self._loop = None
            self._controller = None
            self.session_stopped.emit()

    async def _run_async(self) -> None:
        self._stop_event = asyncio.Event()
        self._controller = copilot.SessionController(babel_stage=self._babel_stage)
        if self._stop_requested:
            self._stop_event.set()
            return

        self._main_task = asyncio.current_task()
        callbacks = copilot.SessionCallbacks(
            on_status=lambda state, msg: self.status_changed.emit(state, msg),
            on_chunk=lambda text: self.chunk_received.emit(text),
            on_turn_complete=lambda interrupted: self.turn_completed.emit(interrupted),
            on_audio_level=lambda level: self.audio_level.emit(level),
            on_pause_changed=lambda paused: self.pause_changed.emit(paused),
            on_model_changed=lambda active_model: self.model_changed.emit(active_model),
            on_slot_changed=lambda active_model, key_lbl: self.slot_changed.emit(active_model, key_lbl),
            on_retry_notice=lambda text: self.retry_notice.emit(text),
        )

        try:
            await copilot.run_with_fallback(
                api_key=self._api_keys[0][1],
                api_keys=self._api_keys,
                monitor_source=self._monitor_source,
                stop_event=self._stop_event,
                session_active=self._session_active,
                callbacks=callbacks,
                controller=self._controller,
                model=self._model,
                language=self._language,
                tone=self._tone,
                pronoun=self._pronoun,
                topic=self._topic,
                call_mode=self._call_mode,
                custom_prompt=self._custom_prompt,
                cue_trigger=self._cue_trigger,
                babel_stage=self._babel_stage,
            )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if not self._stop_requested:
                msg = str(exc)
                for _, secret in self._api_keys:
                    if secret and secret in msg:
                        msg = msg.replace(secret, "[REDACTED]")
                self.error_occurred.emit(msg)


def _split_cue_sentences(text: str) -> list[str]:
    """Split a spoken paragraph cleanly on Bangla/Hindi danda or Western sentence endings."""
    import re

    parts = [p.strip() for p in re.split(r"(?<=[।?!.])\s+", text.strip()) if p.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


class CueCard(QFrame):
    """Minimal neutral cue card with localized headings, refine pills, and pacing highlight."""

    refine_requested = pyqtSignal(str)

    def __init__(
        self,
        fonts: dict[str, str],
        theme: dict[str, str],
        base_pt: int,
        view_mode: str = "normal",
        timestamp: str | None = None,
        *,
        language: str = "bangla",
        call_mode: str = "babel",
        float_opacity: int = 62,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fonts = fonts
        self._theme = theme
        self._base_pt = base_pt
        self._view_mode = view_mode  # normal | pinned | float
        self._pinned = view_mode == "pinned"
        self._language = language if language in copilot.SECTION_TITLES else "bangla"
        self._call_mode = call_mode
        self._float_opacity = max(40, min(100, int(float_opacity)))
        self._raw_text = ""
        self._rendered_cache: dict[str, str] = {}
        self._is_newest = True
        self._can_refine = False
        self._highlight_idx = -1  # -1 = off; 0..N-1 = active sentence highlighted while paused
        self._timestamp = timestamp or datetime.now().strftime("%H:%M:%S")
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.timeout.connect(self._restore_copy_btn)

        self.setObjectName("CueCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self._root = QVBoxLayout(self)

        # Header row: timestamp left, optional Shorter/Warmer/Fresh pills + Copy right
        self._header_widget = QWidget()
        self._header_widget.setObjectName("CueInner")
        self._header_widget.setAutoFillBackground(False)
        header = QHBoxLayout(self._header_widget)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self._time_label = QLabel(self._timestamp)
        self._time_label.setObjectName("CardTime")
        header.addWidget(self._time_label)
        header.addStretch(1)

        self._refine_btns: list[QPushButton] = []
        for label_txt, mode, key_hint in (
            ("Shorter", "shorter", "1"),
            ("Warmer", "warmer", "2"),
            ("Fresh", "fresh", "3"),
        ):
            rb = QPushButton(label_txt)
            rb.setObjectName("RefineBtn")
            rb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            rb.setCursor(Qt.CursorShape.PointingHandCursor)
            rb.setToolTip(f"Regenerate cue: {label_txt.lower()} (key {key_hint})")
            rb.clicked.connect(lambda _=False, m=mode: self.refine_requested.emit(m))
            rb.hide()
            header.addWidget(rb)
            self._refine_btns.append(rb)

        self._copy_btn = QPushButton("Copy")
        self._copy_btn.setObjectName("CopyBtn")
        self._copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.clicked.connect(self._copy_text)
        header.addWidget(self._copy_btn)
        self._root.addWidget(self._header_widget)

        # Fallback unparsed stream container (shown before labels arrive)
        self._raw_label = self._make_body_label()
        self._raw_label.hide()
        self._root.addWidget(self._raw_label)

        r_title, p_title, q_title = copilot.section_titles(self._language, self._call_mode)
        self._reaction_box, self._reaction_title, self._reaction_label = self._make_section(r_title)
        self._root.addWidget(self._reaction_box)

        self._point_box, self._point_title, self._point_label = self._make_section(p_title)
        self._root.addWidget(self._point_box)

        self._question_box, self._question_title, self._question_label = self._make_section(q_title)
        self._root.addWidget(self._question_box)

        self._apply_layout_metrics()
        self._apply_theme_styles()

    def _make_body_label(self) -> QLabel:
        label = QLabel()
        label.setObjectName("CueBodyLabel")
        label.setAutoFillBackground(False)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return label

    def _make_section(self, title: str) -> tuple[QWidget, QLabel, QLabel]:
        container = QWidget()
        container.setObjectName("CueInner")
        container.setAutoFillBackground(False)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        lbl = QLabel(title)
        lbl.setObjectName("CueSectionLabel")
        layout.addWidget(lbl)

        body = self._make_body_label()
        layout.addWidget(body)
        container.hide()
        return container, lbl, body

    def _computed_sizes_px(self) -> tuple[int, int]:
        """Compute exact px sizes: default 15pt -> 20/26 (normal), 18/22 (pinned), 16/19 (float)."""
        base_px = round(self._base_pt * (4.0 / 3.0))
        if self._view_mode == "pinned":
            r_px = max(13, round(base_px * 0.9))
            p_px = max(16, round(base_px * 1.1))
            return r_px, p_px
        if self._view_mode == "float":
            r_px = max(13, round(base_px * 0.80))
            p_px = max(15, round(base_px * 0.95))
            return r_px, p_px
        return base_px, round(base_px * 1.3)

    def _apply_layout_metrics(self) -> None:
        if self._view_mode == "float":
            self._root.setContentsMargins(18, 9, 18, 10)
            self._root.setSpacing(7)
            self._header_widget.setFixedHeight(20)
            self._copy_btn.setFixedHeight(20)
            for rb in self._refine_btns:
                rb.setFixedHeight(20)
            gap = 1
        elif self._view_mode == "pinned":
            self._root.setContentsMargins(18, 16, 18, 20)
            self._root.setSpacing(18)
            self._header_widget.setFixedHeight(24)
            self._copy_btn.setFixedHeight(24)
            for rb in self._refine_btns:
                rb.setFixedHeight(22)
            gap = 4
        else:
            self._root.setContentsMargins(28, 24, 28, 28)
            self._root.setSpacing(22)
            self._header_widget.setFixedHeight(28)
            self._copy_btn.setFixedHeight(28)
            for rb in self._refine_btns:
                rb.setFixedHeight(26)
            gap = 6

        for box in (self._reaction_box, self._point_box, self._question_box):
            box.layout().setSpacing(gap)

    def _apply_theme_styles(self) -> None:
        t = self._theme
        is_float = self._view_mode == "float"
        is_dark = t["bg"] == "#0F0F0F"
        radius = 12 if self._view_mode in ("pinned", "float") else 14
        copy_pad = "0px 8px" if self._view_mode in ("pinned", "float") else "0px 10px"
        lbl_size = 12 if is_float else 13
        ui = self._fonts["ui"]
        bn_med = self._fonts["bn_medium"]
        if is_float:
            alpha = _float_card_alpha(self._float_opacity, is_dark)
            card_bg = f"rgba(26, 26, 26, {alpha})" if is_dark else f"rgba(255, 255, 255, {alpha})"
            card_border = "rgba(255, 255, 255, 30)" if is_dark else "rgba(17, 17, 17, 28)"
            copy_hover = "rgba(255, 255, 255, 26)" if is_dark else "rgba(17, 17, 17, 18)"
        else:
            card_bg = t["card"]
            card_border = t["line"]
            copy_hover = t["field"]

        section_accent = t["rec"]

        self.setStyleSheet(
            f"""
            QFrame#CueCard {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: {radius}px;
            }}
            QWidget#CueInner, QLabel#CueBodyLabel {{
                background: transparent;
                border: none;
            }}
            QLabel#CardTime {{
                background: transparent;
                color: {t['text3']};
                font-family: '{ui}', sans-serif;
                font-size: 12px;
                font-weight: 400;
            }}
            QLabel#CueSectionLabel {{
                background: transparent;
                color: {section_accent};
                font-family: '{bn_med}', '{self._fonts['bn_regular']}', 'Noto Sans Bengali', sans-serif;
                font-size: {lbl_size}px;
                font-weight: 500;
            }}
            QPushButton#CopyBtn, QPushButton#RefineBtn {{
                background: transparent;
                color: {t['text2']};
                border: 1px solid {card_border};
                border-radius: 6px;
                padding: {copy_pad};
                font-family: '{ui}', sans-serif;
                font-size: 12px;
                font-weight: 400;
            }}
            QPushButton#RefineBtn {{
                font-size: 11px;
                padding: 0px 7px;
            }}
            QPushButton#CopyBtn:hover, QPushButton#RefineBtn:hover {{
                background-color: {copy_hover};
                color: {t['text']};
            }}
            """
        )

    def _format_rich_text(
        self,
        text: str,
        family: str,
        size_px: int,
        color: str,
        line_height_pct: int,
        *,
        highlight_idx: int = -1,
    ) -> str:
        fam = html.escape(family)
        bn_fb = html.escape(self._fonts["bn_regular"])
        is_dark = self._theme["bg"] == "#0F0F0F"
        if highlight_idx >= 0:
            sentences = _split_cue_sentences(text)
            if sentences:
                hl_i = highlight_idx % len(sentences)
                hl_bg = "rgba(0, 150, 255, 0.22)" if is_dark else "rgba(0, 150, 255, 0.14)"
                parts = []
                for idx, sent in enumerate(sentences):
                    esc = html.escape(sent).replace("\n", "<br/>")
                    if idx == hl_i:
                        parts.append(f'<span style="background-color: {hl_bg};">{esc}</span>')
                    else:
                        parts.append(esc)
                body_html = " ".join(parts)
                return (
                    f"<div style=\"font-family: '{fam}', '{bn_fb}', 'Noto Sans Bengali', sans-serif; "
                    f"font-size: {size_px}px; color: {color}; line-height: {line_height_pct}%;\">"
                    f"{body_html}</div>"
                )
        escaped = html.escape(text.strip()).replace("\n", "<br/>")
        return (
            f"<div style=\"font-family: '{fam}', '{bn_fb}', 'Noto Sans Bengali', sans-serif; "
            f"font-size: {size_px}px; color: {color}; line-height: {line_height_pct}%;\">"
            f"{escaped}</div>"
        )

    def append_chunk(self, chunk: str) -> None:
        self._raw_text += chunk
        self._render_sections()

    def set_text(self, full_text: str) -> None:
        self._raw_text = full_text
        self._rendered_cache.clear()
        self._render_sections()

    def set_newest(self, is_newest: bool) -> None:
        if self._is_newest != is_newest:
            self._is_newest = is_newest
            if not is_newest:
                self._highlight_idx = -1
            self._sync_refine_visibility()
            self._rendered_cache.clear()
            self._render_sections()

    def set_can_refine(self, allowed: bool) -> None:
        if self._can_refine != allowed:
            self._can_refine = allowed
            self._sync_refine_visibility()

    def _sync_refine_visibility(self) -> None:
        show = self._is_newest and self._can_refine and self._view_mode != "pinned"
        for rb in self._refine_btns:
            rb.setVisible(show)

    def set_language(self, language: str) -> None:
        lang = language if language in copilot.SECTION_TITLES else "bangla"
        if lang != self._language:
            self._language = lang
            self._refresh_section_titles()

    def set_call_mode(self, call_mode: str) -> None:
        if call_mode != self._call_mode:
            self._call_mode = call_mode
            self._refresh_section_titles()

    def _refresh_section_titles(self) -> None:
        r_t, p_t, q_t = copilot.section_titles(self._language, self._call_mode)
        self._reaction_title.setText(r_t)
        self._point_title.setText(p_t)
        self._question_title.setText(q_t)

    def set_float_opacity(self, opacity_pct: int) -> None:
        clamped = max(40, min(100, int(opacity_pct)))
        if clamped != self._float_opacity:
            self._float_opacity = clamped
            if self._view_mode == "float":
                self._apply_theme_styles()

    def set_highlight_index(self, idx: int) -> None:
        if self._highlight_idx != idx:
            self._highlight_idx = idx
            self._rendered_cache.pop("point", None)
            self._render_sections()

    def advance_highlight(self) -> None:
        parsed = copilot.parse_cue_sections(self._raw_text)
        sents = _split_cue_sentences(parsed["point"])
        if not sents:
            return
        self.set_highlight_index((self._highlight_idx + 1) % len(sents))

    def set_base_pt(self, base_pt: int) -> None:
        if self._base_pt != base_pt:
            self._base_pt = base_pt
            self._rendered_cache.clear()
            self._render_sections()

    def set_view_mode(self, view_mode: str) -> None:
        if self._view_mode != view_mode:
            self._view_mode = view_mode
            self._pinned = view_mode == "pinned"
            self._rendered_cache.clear()
            self._apply_layout_metrics()
            self._apply_theme_styles()
            self._sync_refine_visibility()
            self._render_sections()
            self.refresh_geometry()

    def refresh_geometry(self) -> None:
        for lbl in (self._raw_label, self._reaction_label, self._point_label, self._question_label):
            lbl.updateGeometry()
        for box in (self._reaction_box, self._point_box, self._question_box):
            box.updateGeometry()
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()
        self.updateGeometry()

    def set_pinned(self, pinned: bool) -> None:
        self.set_view_mode("pinned" if pinned else "normal")

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self._rendered_cache.clear()
        self._apply_theme_styles()
        self._render_sections()

    def _render_sections(self) -> None:
        parsed = copilot.parse_cue_sections(self._raw_text)
        t = self._theme
        body_color = t["text"] if self._is_newest else t["text3"]
        r_px, p_px = self._computed_sizes_px()
        has_structured = bool(parsed["reaction"] or parsed["point"] or parsed["question"])

        def _sync(
            key: str,
            text: str,
            box: QWidget,
            label: QLabel,
            family: str,
            size_px: int,
            lh_pct: int,
            *,
            hl_idx: int = -1,
        ) -> None:
            if text:
                cache_key = f"{text}|{hl_idx}"
                if self._rendered_cache.get(key) != cache_key:
                    label.setText(
                        self._format_rich_text(
                            text, family, size_px, body_color, lh_pct, highlight_idx=hl_idx
                        )
                    )
                    self._rendered_cache[key] = cache_key
                if box.isHidden():
                    box.show()
            else:
                self._rendered_cache.pop(key, None)
                if not box.isHidden():
                    box.hide()

        is_float = self._view_mode == "float"
        lh_rq = 94 if is_float else 100
        lh_pt = 98 if is_float else 112
        raw_text = parsed["raw"] if (parsed["raw"] and not has_structured) else ""
        _sync("raw", raw_text, self._raw_label, self._raw_label, self._fonts["bn_regular"], r_px, 96 if is_float else 102)
        _sync(
            "reaction",
            parsed["reaction"],
            self._reaction_box,
            self._reaction_label,
            self._fonts["bn_medium"],
            r_px,
            lh_rq,
        )
        _sync(
            "point",
            parsed["point"],
            self._point_box,
            self._point_label,
            self._fonts["bn_regular"],
            p_px,
            lh_pt,
            hl_idx=(self._highlight_idx if self._is_newest else -1),
        )
        _sync(
            "question",
            parsed["question"],
            self._question_box,
            self._question_label,
            self._fonts["bn_medium"],
            r_px,
            lh_rq,
        )

    def _copy_text(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None and self._raw_text.strip():
            clipboard.setText(self._raw_text.strip())
            self._copy_btn.setText("Copied")
            copy_pad = "0px 8px" if self._view_mode in ("pinned", "float") else "0px 10px"
            self._copy_btn.setStyleSheet(
                f"background: transparent; color: {self._theme['ok']}; "
                f"border: 1px solid {self._theme['line']}; border-radius: 6px; "
                f"padding: {copy_pad}; "
                f"font-family: '{self._fonts['ui']}', sans-serif; font-size: 12px;"
            )
            self._copy_timer.start(1200)

    def _restore_copy_btn(self) -> None:
        self._copy_btn.setText("Copy")
        self._copy_btn.setStyleSheet("")


class TurnRadarChip(QWidget):
    """Calm pulsing 'Your turn' pill shown when the other speaker leaves a natural gap."""

    def __init__(self, ui_family: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ui = ui_family
        self._theme = THEMES["light"]
        self._compact = False
        self._active = False
        self._pulse = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1400)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)
        sp = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sp.setRetainSizeWhenHidden(True)
        self.setSizePolicy(sp)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setToolTip("Speaker paused — a natural moment to jump in")
        self._apply_size()
        self.hide()

    @property
    def is_active(self) -> bool:
        return self._active

    def _text(self) -> str:
        return "Your turn" if self._compact else "Your turn · jump in"

    def _font(self) -> QFont:
        f = QFont(self._ui)
        f.setPixelSize(11 if self._compact else 12)
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def _apply_size(self) -> None:
        import math

        from PyQt6.QtGui import QFontMetricsF

        h = 22 if self._compact else 26
        text_w = QFontMetricsF(self._font()).horizontalAdvance(self._text())
        self.setFixedSize(int(math.ceil(text_w)) + h + 12, h)
        self.update()

    def _on_tick(self, val: object) -> None:
        self._pulse = float(val)  # type: ignore[arg-type]
        self.update()

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self.update()

    def set_compact(self, compact: bool) -> None:
        if compact != self._compact:
            self._compact = compact
            self._apply_size()

    def set_active(self, active: bool) -> None:
        if active == self._active:
            return
        self._active = active
        if active:
            self.show()
            self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 0.0
            self.hide()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        is_dark = self._theme["bg"] == "#0F0F0F"
        accent = QColor("#0096FF")
        w = float(self.width())
        h = float(self.height())
        bg = QColor(6, 26, 44, 200) if is_dark else QColor(accent)
        if not is_dark:
            bg.setAlpha(30)
        border = QColor(accent)
        border.setAlpha(185 if is_dark else 160)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), h / 2.0 - 0.5, h / 2.0 - 0.5)

        cx = h / 2.0 + 1.0
        cy = h / 2.0
        halo = QColor(accent)
        halo.setAlpha(int(120 * (1.0 - self._pulse)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        hr = 3.5 + 4.5 * self._pulse
        painter.drawEllipse(QPointF(cx, cy), hr, hr)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(cx, cy), 3.5, 3.5)

        painter.setPen(accent)
        painter.setFont(self._font())
        painter.drawText(
            QRectF(h + 1.0, 0.0, w - h - 4.0, h),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text(),
        )
        painter.end()


class BridgeCard(QFrame):
    """Large, glanceable display of the selected offline bridge phrase (click to dismiss)."""

    dismissed = pyqtSignal()

    def __init__(self, fonts: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fonts = fonts
        self._theme = THEMES["light"]
        self._size_px = 22
        self._floating = False
        self._opacity = 62
        self._kind = ""
        self._key = ""
        self._text = ""
        self.setObjectName("BridgeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to dismiss")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 9, 16, 11)
        lay.setSpacing(3)
        self._kind_lbl = QLabel()
        self._kind_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self._kind_lbl)
        self._text_lbl = QLabel()
        self._text_lbl.setWordWrap(True)
        self._text_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self._text_lbl)
        self.hide()

    @property
    def phrase(self) -> str:
        return self._text

    def set_phrase(self, kind_label: str, key_label: str, text: str) -> None:
        self._kind, self._key, self._text = kind_label, key_label, text
        self._render()

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self._render()

    def set_metrics(self, size_px: int, floating: bool, opacity: int) -> None:
        self._size_px = size_px
        self._floating = floating
        self._opacity = opacity
        self._render()

    def _render(self) -> None:
        t = self._theme
        is_dark = t["bg"] == "#0F0F0F"
        accent = t["rec"]
        if self._floating:
            a = _float_card_alpha(self._opacity, is_dark)
            bg = f"rgba(26, 26, 26, {a})" if is_dark else f"rgba(255, 255, 255, {a})"
            border = "rgba(255, 255, 255, 30)" if is_dark else "rgba(17, 17, 17, 28)"
        else:
            bg, border = t["card"], t["line"]
        self.setStyleSheet(
            f"QFrame#BridgeCard {{ background-color: {bg}; border: 1px solid {border}; border-radius: 12px; }} "
            f"QFrame#BridgeCard QLabel {{ background: transparent; border: none; }}"
        )
        self._kind_lbl.setStyleSheet(
            f"color: {accent}; font-family: '{self._fonts['ui']}', sans-serif; font-size: 11px; font-weight: 600;"
        )
        self._kind_lbl.setText(f"{self._key} · Bridge · {self._kind}" if self._key else "Bridge")
        fam = html.escape(self._fonts["bn_medium"])
        fb = html.escape(self._fonts["bn_regular"])
        self._text_lbl.setText(
            f"<div style=\"font-family: '{fam}', '{fb}', 'Noto Sans Bengali', sans-serif; "
            f"font-size: {int(self._size_px)}px; color: {t['text']}; line-height: 104%;\">"
            f"{html.escape(self._text)}</div>"
        )

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.dismissed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class FloatUnlockPill(QWidget):
    """Tiny clickable overlay sitting over the Float padlock while the main bar is click-through."""

    unlocked = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Tele-P Unlock")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(28, 28)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        self._btn = QPushButton()
        self._btn.setFixedSize(26, 26)
        self._btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setToolTip("Unlock Float bar (Ctrl+Shift+L)")
        self._btn.clicked.connect(self.unlocked.emit)
        layout.addWidget(self._btn)
        self.set_appearance(dark=True, rec_color="#0096FF")

    def set_appearance(self, dark: bool, rec_color: str) -> None:
        bg = "rgba(32, 32, 32, 232)" if dark else "rgba(255, 255, 255, 238)"
        hov = "rgba(48, 48, 48, 245)" if dark else "rgba(240, 240, 238, 248)"
        border = "rgba(0, 150, 255, 190)"
        self._btn.setIcon(QIcon(_make_icon_pixmap("lock", rec_color, 14)))
        self._btn.setIconSize(QSize(14, 14))
        self._btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; border: 1px solid {border}; border-radius: 8px; }} "
            f"QPushButton:hover {{ background-color: {hov}; }}"
        )


class TelePWindow(QMainWindow):
    """Tele-P (টেলি-P) desktop window implementing all 5 Tele-P_Preview.html boards."""

    def __init__(
        self,
        fonts: dict[str, str],
        theme_name: str | None = None,
        *,
        show_splash: bool = True,
        persist_settings: bool = True,
    ) -> None:
        super().__init__()
        self._fonts = fonts
        self._persist_enabled = persist_settings
        self._settings = app_settings.load_settings() if persist_settings else app_settings.AppSettings()

        resolved_theme = theme_name or (self._settings.theme if self._settings.theme in THEMES else _detect_system_theme())
        self._theme_name = resolved_theme
        self._theme = THEMES[self._theme_name]
        self._base_pt = self._settings.base_pt
        self._language = self._settings.language
        self._tone = self._settings.tone
        self._pronoun = self._settings.pronoun
        self._call_mode = self._settings.call_mode
        self._cue_trigger = self._settings.cue_trigger
        self._custom_prompt = self._settings.custom_prompt
        self._topic = self._settings.topic
        self._babel_stage_user_picked = False
        self._babel_stage = self._default_babel_stage()
        self._float_opacity = self._settings.float_opacity
        self._float_locked = False
        self._reading_highlight = self._settings.reading_highlight
        self._turn_radar = self._settings.turn_radar
        self._bridge_enabled = self._settings.bridge_bar
        self._hide_from_capture = self._settings.hide_from_capture
        self._capture_exclude_ok = False
        self._capture_exclude_msg = ""
        self._panic_hidden = False
        self._companion: companion.CompanionServer | None = None
        self._bridge_active_idx = -1
        self._bridge_current_label = ""
        self._bridge_current_text = ""
        self._turn_detector = copilot.TurnTakingDetector()
        self._call_minutes = self._settings.call_minutes
        self._call_remaining_sec = self._call_minutes * 60
        self._active_slot_model = self._settings.model or copilot.MODEL
        self._active_slot_key = "Key 1"
        self._retry_notice_text = ""
        self._deferred_view_mode = self._settings.view_mode if (persist_settings and show_splash) else "normal"
        self._in_view_mode_switch = False

        self._worker: CopilotWorker | None = None
        self._preflight_worker: PreflightWorker | None = None
        self._splash: SplashOverlay | None = None
        self._tray: QSystemTrayIcon | None = None
        self._unlock_pill: FloatUnlockPill | None = None
        self._active_card: CueCard | None = None
        self._cards: list[CueCard] = []
        self._restart_after_stop = False
        self._view_mode = "normal"  # normal | pinned | float
        self._is_pinned = False
        self._is_floating = False
        self._is_paused = False
        self._state = "idle"  # idle | connecting | listening | paused | error
        self._status_tooltip = ""
        self._saved_normal_geometry = None
        self._follow_bottom = True

        self._kwin_timer = QTimer(self)
        self._kwin_timer.setSingleShot(True)
        self._kwin_timer.timeout.connect(self._apply_pending_kwin_state)
        self._kwin_retry_timer = QTimer(self)
        self._kwin_retry_timer.setSingleShot(True)
        self._kwin_retry_timer.timeout.connect(self._apply_pending_kwin_state)
        self._pending_kwin_args: tuple[bool, bool, int | None, int | None, tuple[int, int, int, int] | None] | None = None

        self._call_timer = QTimer(self)
        self._call_timer.setInterval(1000)
        self._call_timer.timeout.connect(self._on_call_timer_tick)

        self._pacing_timer = QTimer(self)
        self._pacing_timer.setInterval(3200)
        self._pacing_timer.timeout.connect(self._on_pacing_tick)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._flush_settings)

        self._bridge_hide_timer = QTimer(self)
        self._bridge_hide_timer.setSingleShot(True)
        self._bridge_hide_timer.setInterval(8000)
        self._bridge_hide_timer.timeout.connect(self._hide_bridge_card)

        self._phone_copy_timer = QTimer(self)
        self._phone_copy_timer.setSingleShot(True)
        self._phone_copy_timer.setInterval(1200)
        self._phone_copy_timer.timeout.connect(self._restore_phone_copy_btn)

        self.setWindowTitle("Tele-P")
        if os.path.isfile(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        # Enable an 8-bit ARGB Wayland surface from creation so toggling Float mode
        # produces true transparent rounded corners (toggling WA_TranslucentBackground
        # after initial QWindow creation leaves Qt6 Wayland with alphaBufferSize=0).
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1180, 860)
        self.setMinimumSize(720, 560)

        self._build_ui()
        self._apply_settings_to_controls()
        self._apply_theme()
        self._bind_shortcuts()
        self._refresh_monitors(select_default=not bool(self._settings.output_source))
        self._sync_ui_state()
        if persist_settings:
            self._init_tray()

        if show_splash:
            self._splash = SplashOverlay(fonts=self._fonts, parent=self._root_panel)
            self._splash.setGeometry(self._root_panel.rect())
            self._splash.finished.connect(self._on_splash_finished)
            self._splash.raise_()
            self._root_panel.installEventFilter(self)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            hints = app.styleHints()
            if hints is not None:
                with suppress(Exception):
                    hints.colorSchemeChanged.connect(self._on_system_theme_changed)

    def _build_ui(self) -> None:
        central = RoundedPanelWidget()
        central.setObjectName("RootContainer")
        self._root_panel = central
        self.setCentralWidget(central)

        # Outer vertical box holds Pinned Header (hidden in normal mode) + Body (Sidebar + Main)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Pinned narrow header (56px, Board 5) ---
        self._pinned_header = self._build_pinned_header()
        self._pinned_header.hide()
        outer.addWidget(self._pinned_header)

        # --- Floating top-center teleprompter bar header (46px, draggable) ---
        self._float_header = self._build_float_header()
        self._float_header.hide()
        outer.addWidget(self._float_header)

        # --- Body split: Sidebar (248px) + Main column ---
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self._sidebar = self._build_sidebar()
        body_layout.addWidget(self._sidebar)

        self._main_col = self._build_main_area()
        body_layout.addWidget(self._main_col, 1)

        outer.addWidget(body, 1)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(260)
        outer_sb = QVBoxLayout(sidebar)
        outer_sb.setContentsMargins(0, 0, 0, 0)
        outer_sb.setSpacing(0)

        sb_scroll = QScrollArea()
        sb_scroll.setObjectName("SidebarScroll")
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_scroll.viewport().setStyleSheet("background: transparent;")

        sb_inner = QWidget()
        sb_inner.setObjectName("SidebarInner")
        layout = QVBoxLayout(sb_inner)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(0)

        # 1. Brand header (36px logo + টেলি-P + live subtitle)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(12)
        brand_row.setContentsMargins(0, 0, 0, 0)

        self._sidebar_logo = DotMatrixLogo(36)
        brand_row.addWidget(self._sidebar_logo)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        brand_text.setContentsMargins(0, 0, 0, 0)

        self._brand_name = QLabel()
        self._brand_name.setTextFormat(Qt.TextFormat.RichText)
        brand_text.addWidget(self._brand_name)

        self._brand_sub = QLabel("Live call teleprompter")
        self._brand_sub.setObjectName("BrandSub")
        brand_text.addWidget(self._brand_sub)

        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)

        # 2. Status indicator + Call countdown timer + active key/model slot badge
        layout.addSpacing(14)
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        status_row.setContentsMargins(0, 0, 0, 0)

        self._sidebar_dot = StatusDot()
        status_row.addWidget(self._sidebar_dot)

        self._sidebar_status_lbl = QLabel("Idle")
        self._sidebar_status_lbl.setObjectName("StatusText")
        status_row.addWidget(self._sidebar_status_lbl, 1)

        self._sidebar_timer_btn = QPushButton("07:00")
        self._sidebar_timer_btn.setObjectName("TimerBtn")
        self._sidebar_timer_btn.setFixedHeight(22)
        self._sidebar_timer_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sidebar_timer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_timer_btn.setToolTip("Call timer (click to cycle 5 / 7 / 10 / 15 / 30 min)")
        self._sidebar_timer_btn.clicked.connect(self._cycle_call_duration)
        status_row.addWidget(self._sidebar_timer_btn)
        layout.addLayout(status_row)

        self._sidebar_slot_lbl = QLabel(_short_model_badge(self._active_slot_model, self._active_slot_key))
        self._sidebar_slot_lbl.setObjectName("SlotBadge")
        self._sidebar_slot_lbl.setContentsMargins(16, 2, 0, 0)
        layout.addWidget(self._sidebar_slot_lbl)

        # 3. Stop session button (hidden when Idle/Error)
        self._stop_session_wrap = QWidget()
        self._stop_session_wrap.setObjectName("SidebarInner")
        stop_wrap_layout = QVBoxLayout(self._stop_session_wrap)
        stop_wrap_layout.setContentsMargins(0, 10, 0, 0)
        stop_wrap_layout.setSpacing(0)

        self._stop_btn = QPushButton("Stop session")
        self._stop_btn.setObjectName("StopSessionBtn")
        self._stop_btn.setFixedHeight(38)
        self._stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.clicked.connect(self.stop_listening)
        stop_wrap_layout.addWidget(self._stop_btn)
        layout.addWidget(self._stop_session_wrap)

        # 4. View nav section
        layout.addSpacing(12)
        nav_frame = QFrame()
        nav_frame.setObjectName("SidebarSection")
        nav_layout = QVBoxLayout(nav_frame)
        nav_layout.setContentsMargins(0, 8, 0, 0)
        nav_layout.setSpacing(1)

        # Row: Text size  A−  15  A+
        ts_row_w = QWidget()
        ts_row_w.setObjectName("SidebarInner")
        ts_row_w.setFixedHeight(36)
        ts_row = QHBoxLayout(ts_row_w)
        ts_row.setContentsMargins(10, 0, 2, 0)
        ts_row.setSpacing(0)

        self._ts_label = QLabel("Text size")
        self._ts_label.setObjectName("NavText")
        ts_row.addWidget(self._ts_label, 1)

        self._font_dec_btn = QPushButton("A−")
        self._font_dec_btn.setObjectName("GhostIconBtn")
        self._font_dec_btn.setFixedSize(30, 30)
        self._font_dec_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._font_dec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._font_dec_btn.setToolTip("Decrease text size (Ctrl+-)")
        self._font_dec_btn.clicked.connect(lambda: self.adjust_font_size(-1))
        ts_row.addWidget(self._font_dec_btn)

        self._font_val_lbl = QLabel(str(self._base_pt))
        self._font_val_lbl.setObjectName("FontValLbl")
        self._font_val_lbl.setMinimumWidth(26)
        self._font_val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ts_row.addWidget(self._font_val_lbl)

        self._font_inc_btn = QPushButton("A+")
        self._font_inc_btn.setObjectName("GhostIconBtn")
        self._font_inc_btn.setFixedSize(30, 30)
        self._font_inc_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._font_inc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._font_inc_btn.setToolTip("Increase text size (Ctrl++)")
        self._font_inc_btn.clicked.connect(lambda: self.adjust_font_size(+1))
        ts_row.addWidget(self._font_inc_btn)

        nav_layout.addWidget(ts_row_w)

        # Row: Theme  [Sun | Moon]
        theme_row_w = QWidget()
        theme_row_w.setObjectName("SidebarInner")
        theme_row_w.setFixedHeight(36)
        theme_row = QHBoxLayout(theme_row_w)
        theme_row.setContentsMargins(10, 0, 10, 0)
        theme_row.setSpacing(8)

        self._theme_label = QLabel("Theme")
        self._theme_label.setObjectName("NavText")
        theme_row.addWidget(self._theme_label, 1)

        self._sidebar_theme_btn = ThemeTogglePill(width=52, height=26)
        self._sidebar_theme_btn.clicked.connect(self.toggle_theme)
        theme_row.addWidget(self._sidebar_theme_btn)

        nav_layout.addWidget(theme_row_w)

        # Row: Float bar
        self._float_row_btn = QPushButton()
        self._float_row_btn.setObjectName("NavRowBtn")
        self._float_row_btn.setFixedHeight(36)
        self._float_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_row_btn.setToolTip("Float top-center bar over any window (Ctrl+Shift+F)")
        self._float_row_btn.clicked.connect(lambda: self.set_floating(not self._is_floating))

        float_row = QHBoxLayout(self._float_row_btn)
        float_row.setContentsMargins(10, 0, 10, 0)
        float_row.setSpacing(10)

        self._float_icon_lbl = QLabel()
        self._float_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        float_row.addWidget(self._float_icon_lbl)

        self._float_text_lbl = QLabel("Float bar")
        self._float_text_lbl.setObjectName("NavText")
        self._float_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        float_row.addWidget(self._float_text_lbl, 1)

        self._float_pill = TogglePill()
        self._float_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        float_row.addWidget(self._float_pill)

        nav_layout.addWidget(self._float_row_btn)

        # Row: Pin on top
        self._pin_row_btn = QPushButton()
        self._pin_row_btn.setObjectName("NavRowBtn")
        self._pin_row_btn.setFixedHeight(36)
        self._pin_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pin_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_row_btn.clicked.connect(lambda: self.set_pinned(not self._is_pinned))

        pin_row = QHBoxLayout(self._pin_row_btn)
        pin_row.setContentsMargins(10, 0, 10, 0)
        pin_row.setSpacing(10)

        self._pin_icon_lbl = QLabel()
        self._pin_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pin_row.addWidget(self._pin_icon_lbl)

        self._pin_text_lbl = QLabel("Pin on top")
        self._pin_text_lbl.setObjectName("NavText")
        self._pin_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pin_row.addWidget(self._pin_text_lbl, 1)

        self._pin_pill = TogglePill()
        self._pin_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pin_row.addWidget(self._pin_pill)

        nav_layout.addWidget(self._pin_row_btn)

        # Row: Reading guide (sentence pacing highlight while paused)
        self._guide_row_btn = QPushButton()
        self._guide_row_btn.setObjectName("NavRowBtn")
        self._guide_row_btn.setFixedHeight(36)
        self._guide_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._guide_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._guide_row_btn.setToolTip("Highlight current sentence gently while paused")
        self._guide_row_btn.clicked.connect(self._toggle_reading_highlight)

        guide_row = QHBoxLayout(self._guide_row_btn)
        guide_row.setContentsMargins(10, 0, 10, 0)
        guide_row.setSpacing(10)

        self._guide_icon_lbl = QLabel()
        self._guide_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        guide_row.addWidget(self._guide_icon_lbl)

        self._guide_text_lbl = QLabel("Reading guide")
        self._guide_text_lbl.setObjectName("NavText")
        self._guide_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        guide_row.addWidget(self._guide_text_lbl, 1)

        self._guide_pill = TogglePill()
        self._guide_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        guide_row.addWidget(self._guide_pill)

        nav_layout.addWidget(self._guide_row_btn)

        # Row: Jump-in radar (turn-taking gap indicator)
        self._radar_row_btn = QPushButton()
        self._radar_row_btn.setObjectName("NavRowBtn")
        self._radar_row_btn.setFixedHeight(36)
        self._radar_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._radar_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._radar_row_btn.setToolTip("Show a calm 'Your turn' cue when the speaker pauses")
        self._radar_row_btn.clicked.connect(self._toggle_turn_radar)
        radar_row = QHBoxLayout(self._radar_row_btn)
        radar_row.setContentsMargins(10, 0, 10, 0)
        radar_row.setSpacing(10)
        self._radar_icon_lbl = QLabel()
        self._radar_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        radar_row.addWidget(self._radar_icon_lbl)
        self._radar_text_lbl = QLabel("Jump-in radar")
        self._radar_text_lbl.setObjectName("NavText")
        self._radar_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        radar_row.addWidget(self._radar_text_lbl, 1)
        self._radar_pill = TogglePill()
        self._radar_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        radar_row.addWidget(self._radar_pill)
        nav_layout.addWidget(self._radar_row_btn)

        # Row: Bridge phrases (F1–F4 instant offline fillers)
        self._bridge_row_btn = QPushButton()
        self._bridge_row_btn.setObjectName("NavRowBtn")
        self._bridge_row_btn.setFixedHeight(36)
        self._bridge_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._bridge_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._bridge_row_btn.setToolTip("Instant offline rescue phrases on F1–F4 during a call")
        self._bridge_row_btn.clicked.connect(self._toggle_bridge_bar)
        bridge_row = QHBoxLayout(self._bridge_row_btn)
        bridge_row.setContentsMargins(10, 0, 10, 0)
        bridge_row.setSpacing(10)
        self._bridge_icon_lbl = QLabel()
        self._bridge_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        bridge_row.addWidget(self._bridge_icon_lbl)
        self._bridge_text_lbl = QLabel("Bridge phrases")
        self._bridge_text_lbl.setObjectName("NavText")
        self._bridge_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        bridge_row.addWidget(self._bridge_text_lbl, 1)
        self._bridge_pill = TogglePill()
        self._bridge_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        bridge_row.addWidget(self._bridge_pill)
        nav_layout.addWidget(self._bridge_row_btn)

        # Row: Hide on share (Win32 SetWindowDisplayAffinity; honest OS hint on Linux)
        self._stealth_row_btn = QPushButton()
        self._stealth_row_btn.setObjectName("NavRowBtn")
        self._stealth_row_btn.setFixedHeight(36)
        self._stealth_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._stealth_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stealth_row_btn.setToolTip(
            "Exclude Tele-P from screen share on Windows 10 2004+/11. "
            "On Linux Wayland, share a single Window/Tab or press Ctrl+Shift+H."
        )
        self._stealth_row_btn.clicked.connect(lambda: self.toggle_hide_from_capture())
        stealth_row = QHBoxLayout(self._stealth_row_btn)
        stealth_row.setContentsMargins(10, 0, 10, 0)
        stealth_row.setSpacing(10)
        self._stealth_icon_lbl = QLabel()
        self._stealth_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        stealth_row.addWidget(self._stealth_icon_lbl)
        self._stealth_text_lbl = QLabel("Hide on share")
        self._stealth_text_lbl.setObjectName("NavText")
        self._stealth_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        stealth_row.addWidget(self._stealth_text_lbl, 1)
        self._stealth_pill = TogglePill()
        self._stealth_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        stealth_row.addWidget(self._stealth_pill)
        nav_layout.addWidget(self._stealth_row_btn)

        self._stealth_hint_lbl = QLabel()
        self._stealth_hint_lbl.setObjectName("PrivacyHint")
        self._stealth_hint_lbl.setWordWrap(True)
        self._stealth_hint_lbl.setContentsMargins(36, 0, 8, 4)
        self._stealth_hint_lbl.hide()
        nav_layout.addWidget(self._stealth_hint_lbl)

        # Row: Phone view (off by default; read-only local LAN companion page)
        self._phone_row_btn = QPushButton()
        self._phone_row_btn.setObjectName("NavRowBtn")
        self._phone_row_btn.setFixedHeight(44)
        self._phone_row_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._phone_row_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._phone_row_btn.setToolTip(
            "Beta — open a read-only companion page on your phone (off by default, random session token)"
        )
        self._phone_row_btn.clicked.connect(lambda: self.toggle_phone_view())
        phone_row = QHBoxLayout(self._phone_row_btn)
        phone_row.setContentsMargins(10, 4, 10, 4)
        phone_row.setSpacing(10)
        self._phone_icon_lbl = QLabel()
        self._phone_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        phone_row.addWidget(self._phone_icon_lbl)
        phone_text_col = QVBoxLayout()
        phone_text_col.setContentsMargins(0, 0, 0, 0)
        phone_text_col.setSpacing(0)
        self._phone_text_lbl = QLabel("Phone view")
        self._phone_text_lbl.setObjectName("NavText")
        self._phone_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        phone_text_col.addWidget(self._phone_text_lbl)
        self._phone_beta_lbl = QLabel("BETA")
        self._phone_beta_lbl.setObjectName("BetaTag")
        self._phone_beta_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        phone_text_col.addWidget(self._phone_beta_lbl)
        phone_row.addLayout(phone_text_col, 1)
        self._phone_pill = TogglePill()
        self._phone_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        phone_row.addWidget(self._phone_pill)
        nav_layout.addWidget(self._phone_row_btn)

        self._phone_info_wrap = QWidget()
        self._phone_info_wrap.setObjectName("SidebarInner")
        phone_info_col = QVBoxLayout(self._phone_info_wrap)
        phone_info_col.setContentsMargins(2, 2, 2, 6)
        phone_info_col.setSpacing(4)
        phone_url_row = QHBoxLayout()
        phone_url_row.setContentsMargins(0, 0, 0, 0)
        phone_url_row.setSpacing(6)
        self._phone_url_input = QLineEdit()
        self._phone_url_input.setObjectName("PhoneUrlInput")
        self._phone_url_input.setReadOnly(True)
        self._phone_url_input.setFixedHeight(28)
        self._phone_url_input.setMinimumWidth(0)
        self._phone_url_input.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._phone_url_input.setToolTip("Open this link on your phone on the same Wi-Fi")
        phone_url_row.addWidget(self._phone_url_input, 1)
        self._phone_copy_btn = QPushButton("Copy")
        self._phone_copy_btn.setObjectName("PreflightBtn")
        self._phone_copy_btn.setFixedSize(44, 28)
        self._phone_copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._phone_copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._phone_copy_btn.clicked.connect(self._copy_phone_url)
        phone_url_row.addWidget(self._phone_copy_btn)
        phone_info_col.addLayout(phone_url_row)
        self._phone_note_lbl = QLabel("Same Wi-Fi · token resets each session")
        self._phone_note_lbl.setObjectName("PrivacyHint")
        self._phone_note_lbl.setWordWrap(True)
        phone_info_col.addWidget(self._phone_note_lbl)
        self._phone_info_wrap.hide()
        nav_layout.addWidget(self._phone_info_wrap)

        # Row: Clear cues
        self._clear_btn = QPushButton()
        self._clear_btn.setObjectName("NavRowBtn")
        self._clear_btn.setFixedHeight(36)
        self._clear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self.clear_cards)

        clear_row = QHBoxLayout(self._clear_btn)
        clear_row.setContentsMargins(10, 0, 10, 0)
        clear_row.setSpacing(10)

        self._clear_icon_lbl = QLabel()
        self._clear_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        clear_row.addWidget(self._clear_icon_lbl)

        self._clear_text_lbl = QLabel("Clear cues")
        self._clear_text_lbl.setObjectName("NavText")
        self._clear_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        clear_row.addWidget(self._clear_text_lbl, 1)

        nav_layout.addWidget(self._clear_btn)
        layout.addWidget(nav_frame)

        # 5. Flex spacer pushing settings to bottom
        layout.addStretch(1)

        # 6. Bottom settings (Mode, Custom rules, Topic, Language/Tone/Pronoun, Output, Model, Audio + Test)
        settings_frame = QFrame()
        settings_frame.setObjectName("SidebarSection")
        settings_layout = QVBoxLayout(settings_frame)
        settings_layout.setContentsMargins(0, 8, 0, 0)
        settings_layout.setSpacing(6)

        # Call Mode bundle selector (6 presets: Babel Audio, Interview, Zoom/Meet, Presentation, Podcast, Custom)
        mode_group = QVBoxLayout()
        mode_group.setSpacing(3)
        mode_lbl = QLabel("Mode")
        mode_lbl.setObjectName("FieldLabel")
        mode_group.addWidget(mode_lbl)

        self._mode_combo = MinimalComboBox()
        self._mode_combo.setObjectName("MinimalSelect")
        for key, label_txt, tip in copilot.CALL_MODES:
            self._mode_combo.addItem(label_txt, key)
            idx = self._mode_combo.count() - 1
            self._mode_combo.setItemData(idx, tip, Qt.ItemDataRole.ToolTipRole)
        self._mode_combo.currentIndexChanged.connect(self._on_call_mode_changed)
        mode_group.addWidget(self._mode_combo)
        settings_layout.addLayout(mode_group)

        # Custom scenario instructions (visible only when Mode == Custom)
        self._custom_prompt_wrap = QWidget()
        self._custom_prompt_wrap.setObjectName("SidebarInner")
        custom_layout = QVBoxLayout(self._custom_prompt_wrap)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_layout.setSpacing(3)
        custom_lbl = QLabel("Custom rules")
        custom_lbl.setObjectName("FieldLabel")
        custom_layout.addWidget(custom_lbl)
        self._custom_prompt_input = QLineEdit()
        self._custom_prompt_input.setObjectName("TopicInput")
        self._custom_prompt_input.setMaxLength(app_settings.MAX_CUSTOM_PROMPT_LEN)
        self._custom_prompt_input.setPlaceholderText("e.g. Short answers, skip questions…")
        self._custom_prompt_input.textChanged.connect(self._on_custom_prompt_changed)
        self._custom_prompt_input.returnPressed.connect(self._on_custom_prompt_submitted)
        custom_layout.addWidget(self._custom_prompt_input)
        self._custom_prompt_wrap.hide()
        settings_layout.addWidget(self._custom_prompt_wrap)

        # Topic seed (sanitized context)
        topic_group = QVBoxLayout()
        topic_group.setSpacing(3)
        topic_lbl = QLabel("Topic")
        topic_lbl.setObjectName("FieldLabel")
        topic_group.addWidget(topic_lbl)

        self._topic_input = QLineEdit()
        self._topic_input.setObjectName("TopicInput")
        self._topic_input.setMaxLength(app_settings.MAX_TOPIC_LEN)
        self._topic_input.setPlaceholderText("Optional call topic…")
        self._topic_input.textChanged.connect(self._on_topic_changed)
        topic_group.addWidget(self._topic_input)
        settings_layout.addLayout(topic_group)

        # Language & Tone compact row
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)

        lang_col = QVBoxLayout()
        lang_col.setSpacing(4)
        lang_lbl = QLabel("Language")
        lang_lbl.setObjectName("FieldLabel")
        lang_col.addWidget(lang_lbl)
        self._lang_combo = MinimalComboBox()
        self._lang_combo.setObjectName("MinimalSelect")
        self._lang_combo.setMinimumContentsLength(2)
        self._lang_combo.setMinimumWidth(92)
        for label_txt, key in (("Bangla", "bangla"), ("English", "english"), ("Hindi", "hindi")):
            self._lang_combo.addItem(label_txt, key)
        self._lang_combo.currentIndexChanged.connect(self._on_language_changed)
        lang_col.addWidget(self._lang_combo)
        preset_row.addLayout(lang_col, 1)

        tone_col = QVBoxLayout()
        tone_col.setSpacing(4)
        tone_lbl = QLabel("Tone")
        tone_lbl.setObjectName("FieldLabel")
        tone_col.addWidget(tone_lbl)
        self._tone_combo = MinimalComboBox()
        self._tone_combo.setObjectName("MinimalSelect")
        self._tone_combo.setMinimumContentsLength(2)
        self._tone_combo.setMinimumWidth(92)
        for label_txt, key in (
            ("Natural", "natural"),
            ("Casual", "casual"),
            ("Formal", "semi_formal"),
            ("Banglish", "banglish"),
        ):
            self._tone_combo.addItem(label_txt, key)
        self._tone_combo.currentIndexChanged.connect(self._on_tone_changed)
        tone_col.addWidget(self._tone_combo)
        preset_row.addLayout(tone_col, 1)
        settings_layout.addLayout(preset_row)

        # Pronoun switch (আপনি / তুমি — hidden for English)
        self._pronoun_wrap = QWidget()
        self._pronoun_wrap.setObjectName("SidebarInner")
        pro_row = QHBoxLayout(self._pronoun_wrap)
        pro_row.setContentsMargins(0, 0, 0, 0)
        pro_row.setSpacing(6)
        pro_lbl = QLabel("Address")
        pro_lbl.setObjectName("FieldLabel")
        pro_row.addWidget(pro_lbl)
        pro_row.addStretch(1)

        self._apni_btn = QPushButton("আপনি")
        self._apni_btn.setObjectName("PronounBtn")
        self._apni_btn.setCheckable(True)
        self._apni_btn.setFixedHeight(24)
        self._apni_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._apni_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apni_btn.clicked.connect(lambda: self._set_pronoun("apni"))
        pro_row.addWidget(self._apni_btn)

        self._tumi_btn = QPushButton("তুমি")
        self._tumi_btn.setObjectName("PronounBtn")
        self._tumi_btn.setCheckable(True)
        self._tumi_btn.setFixedHeight(24)
        self._tumi_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tumi_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tumi_btn.clicked.connect(lambda: self._set_pronoun("tumi"))
        pro_row.addWidget(self._tumi_btn)
        settings_layout.addWidget(self._pronoun_wrap)

        # Trigger control (Manual = full Space/Pause control; Auto = VAD + auto stage guess)
        self._trigger_wrap = QWidget()
        self._trigger_wrap.setObjectName("SidebarInner")
        trig_row = QHBoxLayout(self._trigger_wrap)
        trig_row.setContentsMargins(0, 0, 0, 0)
        trig_row.setSpacing(6)
        trig_lbl = QLabel("Trigger")
        trig_lbl.setObjectName("FieldLabel")
        trig_lbl.setToolTip(
            "Manual: cues generate only when you press Space/Pause (speakers can pause freely). "
            "Auto: triggers after pauses and guesses Babel Audio story stage."
        )
        trig_row.addWidget(trig_lbl)
        trig_row.addStretch(1)

        self._manual_trig_btn = QPushButton("Manual")
        self._manual_trig_btn.setCheckable(True)
        self._manual_trig_btn.setFixedHeight(24)
        self._manual_trig_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._manual_trig_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._manual_trig_btn.setToolTip("Full control: cues generate only when you press Space / Pause")
        self._manual_trig_btn.clicked.connect(lambda: self._set_cue_trigger("manual"))
        trig_row.addWidget(self._manual_trig_btn)

        self._auto_trig_btn = QPushButton("Auto")
        self._auto_trig_btn.setCheckable(True)
        self._auto_trig_btn.setFixedHeight(24)
        self._auto_trig_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._auto_trig_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_trig_btn.setToolTip("Auto-trigger after pauses and guess Babel Audio story stage")
        self._auto_trig_btn.clicked.connect(lambda: self._set_cue_trigger("auto"))
        trig_row.addWidget(self._auto_trig_btn)
        settings_layout.addWidget(self._trigger_wrap)

        # Output
        out_group = QVBoxLayout()
        out_group.setSpacing(4)
        out_lbl = QLabel("Output")
        out_lbl.setObjectName("FieldLabel")
        out_group.addWidget(out_lbl)

        out_row = QHBoxLayout()
        out_row.setSpacing(6)
        self._source_combo = MinimalComboBox()
        self._source_combo.setObjectName("MinimalSelect")
        self._source_combo.currentIndexChanged.connect(self._on_source_changed)
        out_row.addWidget(self._source_combo, 1)

        self._refresh_btn = QPushButton()
        self._refresh_btn.setObjectName("RefreshBtn")
        self._refresh_btn.setFixedSize(32, 32)
        self._refresh_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setToolTip("Refresh output devices")
        self._refresh_btn.clicked.connect(lambda: self._refresh_monitors(select_default=True))
        out_row.addWidget(self._refresh_btn)
        out_group.addLayout(out_row)
        settings_layout.addLayout(out_group)

        # Model
        mod_group = QVBoxLayout()
        mod_group.setSpacing(4)
        mod_lbl = QLabel("Model")
        mod_lbl.setObjectName("FieldLabel")
        mod_group.addWidget(mod_lbl)

        self._model_combo = MinimalComboBox()
        self._model_combo.setObjectName("MinimalSelect")
        for model_name in copilot._candidate_models(copilot.MODEL):
            self._model_combo.addItem(model_name, model_name)
        self._model_combo.currentIndexChanged.connect(self._on_model_selected)
        mod_group.addWidget(self._model_combo)
        settings_layout.addLayout(mod_group)

        # Audio meter + Pre-flight Test button
        aud_group = QVBoxLayout()
        aud_group.setSpacing(5)
        aud_hdr = QHBoxLayout()
        aud_hdr.setContentsMargins(0, 0, 0, 0)
        aud_lbl = QLabel("Audio")
        aud_lbl.setObjectName("FieldLabel")
        aud_hdr.addWidget(aud_lbl, 1)

        self._preflight_btn = QPushButton("Test")
        self._preflight_btn.setObjectName("PreflightBtn")
        self._preflight_btn.setFixedHeight(22)
        self._preflight_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._preflight_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preflight_btn.setToolTip("Check Gemini latency and loopback audio signal")
        self._preflight_btn.clicked.connect(self.run_preflight_check)
        aud_hdr.addWidget(self._preflight_btn)
        aud_group.addLayout(aud_hdr)

        self._level_meter = AudioLevelMeter()
        aud_group.addWidget(self._level_meter)

        self._preflight_status_lbl = QLabel("")
        self._preflight_status_lbl.setObjectName("PreflightStatus")
        self._preflight_status_lbl.setWordWrap(True)
        self._preflight_status_lbl.hide()
        aud_group.addWidget(self._preflight_status_lbl)

        settings_layout.addLayout(aud_group)

        layout.addWidget(settings_frame)
        sb_scroll.setWidget(sb_inner)
        outer_sb.addWidget(sb_scroll)
        return sidebar

    def _build_pinned_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("PinnedHeader")
        header.setFixedHeight(56)
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(6)

        self._pinned_logo = DotMatrixLogo(28)
        row.addWidget(self._pinned_logo)
        row.addSpacing(4)

        self._pinned_dot = StatusDot()
        row.addWidget(self._pinned_dot)
        row.addSpacing(2)

        self._pinned_status_lbl = QLabel("Idle")
        self._pinned_status_lbl.setObjectName("StatusText")
        row.addWidget(self._pinned_status_lbl)

        row.addStretch(1)

        self._pinned_theme_btn = ThemeTogglePill(width=52, height=26)
        self._pinned_theme_btn.clicked.connect(self.toggle_theme)
        row.addWidget(self._pinned_theme_btn)

        self._pin_dec_btn = QPushButton("A−")
        self._pin_dec_btn.setObjectName("GhostIconBtn")
        self._pin_dec_btn.setFixedSize(32, 32)
        self._pin_dec_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pin_dec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_dec_btn.clicked.connect(lambda: self.adjust_font_size(-1))
        row.addWidget(self._pin_dec_btn)

        self._pin_inc_btn = QPushButton("A+")
        self._pin_inc_btn.setObjectName("GhostIconBtn")
        self._pin_inc_btn.setFixedSize(32, 32)
        self._pin_inc_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pin_inc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_inc_btn.clicked.connect(lambda: self.adjust_font_size(+1))
        row.addWidget(self._pin_inc_btn)

        self._pin_to_float_btn = QPushButton()
        self._pin_to_float_btn.setObjectName("RefreshBtn")
        self._pin_to_float_btn.setFixedSize(32, 32)
        self._pin_to_float_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pin_to_float_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_to_float_btn.setToolTip("Switch to top-center Float bar (Ctrl+Shift+F)")
        self._pin_to_float_btn.clicked.connect(lambda: self.set_floating(True))
        row.addWidget(self._pin_to_float_btn)

        self._unpin_btn = QPushButton("Pinned")
        self._unpin_btn.setObjectName("PinnedActiveBtn")
        self._unpin_btn.setFixedHeight(32)
        self._unpin_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._unpin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._unpin_btn.clicked.connect(lambda: self.set_pinned(False))
        row.addWidget(self._unpin_btn)

        return header

    def _build_float_header(self) -> QFrame:
        header = DraggableBarFrame()
        header.setObjectName("FloatHeader")
        header.setFixedHeight(46)
        header.setToolTip("Drag here to reposition")
        row = QHBoxLayout(header)
        row.setContentsMargins(14, 0, 12, 0)
        row.setSpacing(6)

        self._float_logo = DotMatrixLogo(24)
        self._float_logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self._float_logo)
        row.addSpacing(4)

        self._float_dot = StatusDot()
        self._float_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self._float_dot)
        row.addSpacing(2)

        self._float_status_lbl = QLabel("Idle")
        self._float_status_lbl.setObjectName("StatusText")
        self._float_status_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self._float_status_lbl)

        self._float_timer_btn = QPushButton("07:00")
        self._float_timer_btn.setObjectName("TimerBtn")
        self._float_timer_btn.setFixedHeight(22)
        self._float_timer_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_timer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_timer_btn.setToolTip("Call timer (click to cycle duration)")
        self._float_timer_btn.clicked.connect(self._cycle_call_duration)
        row.addWidget(self._float_timer_btn)

        self._float_slot_lbl = QLabel(_short_model_badge(self._active_slot_model, self._active_slot_key))
        self._float_slot_lbl.setObjectName("SlotBadge")
        self._float_slot_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self._float_slot_lbl)

        self._float_retry_lbl = QLabel("")
        self._float_retry_lbl.setObjectName("RetryChip")
        self._float_retry_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._float_retry_lbl.hide()
        row.addWidget(self._float_retry_lbl)

        row.addStretch(1)

        self._float_action_btn = QPushButton("Start")
        self._float_action_btn.setObjectName("FloatActionBtn")
        self._float_action_btn.setFixedHeight(28)
        self._float_action_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_action_btn.setIconSize(QSize(11, 11))
        self._float_action_btn.clicked.connect(self._on_main_action_clicked)
        row.addWidget(self._float_action_btn)

        self._float_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._float_opacity_slider.setObjectName("OpacitySlider")
        self._float_opacity_slider.setRange(40, 100)
        self._float_opacity_slider.setValue(self._float_opacity)
        self._float_opacity_slider.setFixedWidth(64)
        self._float_opacity_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_opacity_slider.setToolTip(f"Float opacity: {self._float_opacity}%")
        self._float_opacity_slider.valueChanged.connect(self.set_float_opacity)
        row.addWidget(self._float_opacity_slider)

        self._float_lock_btn = QPushButton()
        self._float_lock_btn.setObjectName("GhostIconBtn")
        self._float_lock_btn.setFixedSize(26, 26)
        self._float_lock_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_lock_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_lock_btn.setToolTip("Lock click-through (Ctrl+Shift+L or tray menu to unlock)")
        self._float_lock_btn.clicked.connect(lambda: self.set_float_locked(not self._float_locked))
        row.addWidget(self._float_lock_btn)

        self._float_theme_btn = ThemeTogglePill(width=48, height=24)
        self._float_theme_btn.clicked.connect(self.toggle_theme)
        row.addWidget(self._float_theme_btn)

        self._float_dec_btn = QPushButton("A−")
        self._float_dec_btn.setObjectName("GhostIconBtn")
        self._float_dec_btn.setFixedSize(26, 26)
        self._float_dec_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_dec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_dec_btn.clicked.connect(lambda: self.adjust_font_size(-1))
        row.addWidget(self._float_dec_btn)

        self._float_inc_btn = QPushButton("A+")
        self._float_inc_btn.setObjectName("GhostIconBtn")
        self._float_inc_btn.setFixedSize(26, 26)
        self._float_inc_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_inc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._float_inc_btn.clicked.connect(lambda: self.adjust_font_size(+1))
        row.addWidget(self._float_inc_btn)

        self._unfloat_btn = QPushButton("Floating")
        self._unfloat_btn.setObjectName("PinnedActiveBtn")
        self._unfloat_btn.setFixedHeight(28)
        self._unfloat_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._unfloat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._unfloat_btn.setToolTip("Return to full window (Ctrl+Shift+F)")
        self._unfloat_btn.clicked.connect(lambda: self.set_floating(False))
        row.addWidget(self._unfloat_btn)

        return header

    def _build_main_area(self) -> QWidget:
        main_col = QWidget()
        main_col.setObjectName("MainArea")
        layout = QVBoxLayout(main_col)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error banner wrapper (max-width 880 centered, hidden unless error)
        self._error_wrap = QWidget()
        self._error_wrap.setObjectName("ErrorWrap")
        err_outer = QHBoxLayout(self._error_wrap)
        err_outer.setContentsMargins(32, 20, 32, 0)
        err_outer.setSpacing(0)
        self._error_outer_layout = err_outer

        self._error_banner = QFrame()
        self._error_banner.setObjectName("ErrorBanner")
        self._error_banner.setMaximumWidth(880)
        self._error_banner.setMinimumHeight(44)
        self._error_banner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        err_inner = QHBoxLayout(self._error_banner)
        err_inner.setContentsMargins(16, 6, 8, 6)
        err_inner.setSpacing(16)

        self._error_text = QLabel()
        self._error_text.setObjectName("ErrorText")
        self._error_text.setWordWrap(True)
        err_inner.addWidget(self._error_text, 1)

        self._retry_btn = QPushButton("Retry")
        self._retry_btn.setObjectName("RetryBtn")
        self._retry_btn.setFixedHeight(32)
        self._retry_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self.start_listening)
        err_inner.addWidget(self._retry_btn)

        err_outer.addWidget(self._error_banner)
        self._error_wrap.hide()
        layout.addWidget(self._error_wrap)

        # 1b. Calm inline reconnect / failover retry status chip
        self._retry_wrap = QWidget()
        self._retry_wrap.setObjectName("ErrorWrap")
        retry_outer = QHBoxLayout(self._retry_wrap)
        retry_outer.setContentsMargins(32, 10, 32, 0)
        retry_outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._retry_banner_lbl = QLabel("")
        self._retry_banner_lbl.setObjectName("RetryChip")
        retry_outer.addWidget(self._retry_banner_lbl)
        self._retry_wrap.hide()
        layout.addWidget(self._retry_wrap)

        # 2. Stacked view: Idle empty state (index 0) vs Cue feed (index 1)
        self._stage_stack = QStackedWidget()
        self._stage_stack.setObjectName("StageStack")

        # Page 0: Idle centered prompt (Board 4)
        idle_page = QWidget()
        idle_page.setObjectName("MainArea")
        idle_layout = QVBoxLayout(idle_page)
        idle_layout.setContentsMargins(32, 0, 32, 0)
        idle_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.setSpacing(8)

        self._idle_title = QLabel("Press Start, then join your call.")
        self._idle_title.setObjectName("IdleTitle")
        self._idle_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._idle_title.setWordWrap(False)
        idle_layout.addWidget(self._idle_title, 0, Qt.AlignmentFlag.AlignHCenter)

        self._idle_sub = QLabel(
            "Cues appear here while you listen. Space pauses and gets a fresh set."
        )
        self._idle_sub.setObjectName("IdleSub")
        self._idle_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._idle_sub.setWordWrap(True)
        self._idle_sub.setFixedWidth(400)
        idle_layout.addWidget(self._idle_sub, 0, Qt.AlignmentFlag.AlignHCenter)

        self._stage_stack.addWidget(idle_page)

        # Page 1: Scrollable cue feed (newest at bottom + top 96px fade overlay)
        feed_page = QWidget()
        feed_page.setObjectName("MainArea")
        feed_page_layout = QVBoxLayout(feed_page)
        feed_page_layout.setContentsMargins(0, 0, 0, 0)
        feed_page_layout.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("CueScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb = self._scroll.verticalScrollBar()
        sb.rangeChanged.connect(self._on_scroll_range_changed)
        sb.valueChanged.connect(self._on_scroll_value_changed)

        self._feed_host = QWidget()
        self._feed_host.setObjectName("FeedHost")
        host_hbox = QHBoxLayout(self._feed_host)
        host_hbox.setContentsMargins(32, 24, 32, 24)
        host_hbox.setSpacing(0)
        self._feed_host_hbox = host_hbox

        self._cue_column = QWidget()
        self._cue_column.setObjectName("FeedHost")
        self._cue_column.setMaximumWidth(880)
        self._cue_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self._feed_layout = QVBoxLayout(self._cue_column)
        self._feed_layout.setContentsMargins(0, 0, 0, 0)
        self._feed_layout.setSpacing(16)
        # Stretch on top pushes newest cue card to sit cleanly at the bottom (Board 1/2/3/5)
        self._feed_layout.addStretch(1)

        host_hbox.addWidget(self._cue_column, 1)
        self._scroll.setWidget(self._feed_host)
        feed_page_layout.addWidget(self._scroll, 1)

        # Top fade gradient overlay inside scroll viewport
        self._fade_overlay = TopFadeOverlay(self._scroll.viewport())
        self._scroll.viewport().installEventFilter(self)

        self._stage_stack.addWidget(feed_page)
        self._stage_stack.setCurrentIndex(0)
        layout.addWidget(self._stage_stack, 1)

        # 2b. Live assist strip: turn-taking radar chip + F1–F4 bridge phrases (session only)
        self._assist_wrap = QWidget()
        self._assist_wrap.setObjectName("MainArea")
        assist_outer = QHBoxLayout(self._assist_wrap)
        assist_outer.setContentsMargins(32, 8, 32, 0)
        assist_outer.setSpacing(0)
        self._assist_outer_layout = assist_outer
        assist_outer.addStretch(1)

        self._assist_col = QWidget()
        self._assist_col.setObjectName("MainArea")
        self._assist_col.setMaximumWidth(880)
        self._assist_col.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        assist_col = QVBoxLayout(self._assist_col)
        assist_col.setContentsMargins(0, 0, 0, 0)
        assist_col.setSpacing(8)

        self._bridge_card = BridgeCard(self._fonts)
        self._bridge_card.dismissed.connect(self._hide_bridge_card)
        assist_col.addWidget(self._bridge_card)

        # Babel Audio 3-speaker story stage pills (Open · My part · Extend)
        self._babel_stage_wrap = QWidget()
        self._babel_stage_wrap.setObjectName("MainArea")
        stage_row = QHBoxLayout(self._babel_stage_wrap)
        stage_row.setContentsMargins(0, 0, 0, 0)
        stage_row.setSpacing(6)
        self._babel_stage_lbl = QLabel("Stage")
        self._babel_stage_lbl.setObjectName("FieldLabel")
        stage_row.addWidget(self._babel_stage_lbl)
        self._stage_btns: dict[str, QPushButton] = {}
        for st_key, st_label, st_tip in copilot.BABEL_STAGES:
            sb = QPushButton(st_label)
            sb.setCheckable(True)
            sb.setFixedHeight(24)
            sb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            sb.setCursor(Qt.CursorShape.PointingHandCursor)
            sb.setToolTip(st_tip)
            sb.clicked.connect(lambda _=False, k=st_key: self._on_babel_stage_clicked(k))
            stage_row.addWidget(sb)
            self._stage_btns[st_key] = sb
        self._babel_stage_hint_lbl = QLabel("Auto guess")
        self._babel_stage_hint_lbl.setObjectName("PrivacyHint")
        self._babel_stage_hint_lbl.setToolTip(
            "In Auto mode, the model guesses Open / My part / Extend — click a pill to steer it."
        )
        stage_row.addWidget(self._babel_stage_hint_lbl)
        stage_row.addStretch(1)
        assist_col.addWidget(self._babel_stage_wrap)

        self._assist_row_w = QWidget()
        self._assist_row_w.setObjectName("MainArea")
        assist_row = QHBoxLayout(self._assist_row_w)
        assist_row.setContentsMargins(0, 0, 0, 0)
        assist_row.setSpacing(6)
        self._radar_chip = TurnRadarChip(self._fonts["ui"])
        assist_row.addWidget(self._radar_chip)
        assist_row.addStretch(1)

        self._bridge_pills_wrap = QWidget()
        self._bridge_pills_wrap.setObjectName("MainArea")
        pills_row = QHBoxLayout(self._bridge_pills_wrap)
        pills_row.setContentsMargins(0, 0, 0, 0)
        pills_row.setSpacing(6)
        self._bridge_btns: list[QPushButton] = []
        for idx in range(len(copilot.BRIDGE_KINDS)):
            bb = QPushButton()
            bb.setObjectName("BridgeBtn")
            bb.setFixedHeight(26)
            bb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            bb.setCursor(Qt.CursorShape.PointingHandCursor)
            bb.clicked.connect(lambda _=False, i=idx: self.show_bridge_phrase(i))
            pills_row.addWidget(bb)
            self._bridge_btns.append(bb)
        assist_row.addWidget(self._bridge_pills_wrap)
        assist_col.addWidget(self._assist_row_w)

        assist_outer.addWidget(self._assist_col, 100)
        assist_outer.addStretch(1)
        self._assist_wrap.hide()
        layout.addWidget(self._assist_wrap)

        # 3. Bottom centred action dock
        self._action_dock = ActionDock(self._fonts["ui"])
        self._action_dock.clicked.connect(self._on_main_action_clicked)
        layout.addWidget(self._action_dock)

        return main_col

    def _apply_theme(self) -> None:
        t = self._theme
        is_dark = self._theme_name == "dark"
        ui = self._fonts["ui"]
        bn_sb = self._fonts["bn_semibold"]

        self._sidebar_logo.set_dark(is_dark)
        self._pinned_logo.set_dark(is_dark)
        self._float_logo.set_dark(is_dark)

        # Brand name: টেলি- in text, P in rec (never change GUI name!)
        self._brand_name.setText(
            f"<span style=\"font-family: '{bn_sb}', '{self._fonts['bn_regular']}', 'Noto Sans Bengali', sans-serif; "
            f"font-size: 19px; font-weight: 600; color: {t['text']};\">"
            f"টেলি-<span style=\"color: {t['rec']};\">P</span></span>"
        )

        self._source_combo.set_chevron_color(t["text3"])
        self._model_combo.set_chevron_color(t["text3"])
        self._level_meter.set_colors(t["line"], t["ink"])
        self._fade_overlay.set_bg_color(t["bg"])
        self._action_dock.set_theme(t)

        self._float_icon_lbl.setPixmap(_make_icon_pixmap("float", t["text2"], 16))
        self._pin_to_float_btn.setIcon(QIcon(_make_icon_pixmap("float", t["text2"], 15)))
        self._pin_to_float_btn.setIconSize(QSize(15, 15))
        self._pin_icon_lbl.setPixmap(_make_icon_pixmap("pin", t["text2"], 16))
        self._guide_icon_lbl.setPixmap(_make_icon_pixmap("guide", t["text2"], 16))
        lock_kind = "lock" if self._float_locked else "unlock"
        lock_color = t["rec"] if self._float_locked else t["text2"]
        self._float_lock_btn.setIcon(QIcon(_make_icon_pixmap(lock_kind, lock_color, 14)))
        self._float_lock_btn.setIconSize(QSize(14, 14))
        self._float_lock_btn.setToolTip(
            "Float bar locked (click-through). Unlock via tray menu or Ctrl+Shift+L"
            if self._float_locked
            else "Lock click-through (Ctrl+Shift+L or tray menu to unlock)"
        )
        self._refresh_btn.setIcon(QIcon(_make_icon_pixmap("refresh", t["text2"], 14)))
        self._refresh_btn.setIconSize(QSize(14, 14))
        self._lang_combo.set_chevron_color(t["text3"])
        self._tone_combo.set_chevron_color(t["text3"])
        self._mode_combo.set_chevron_color(t["text3"])
        for combo in (
            self._source_combo,
            self._model_combo,
            self._lang_combo,
            self._tone_combo,
            self._mode_combo,
        ):
            combo.apply_popup_theme(t, ui)
        self._pin_pill.set_state(self._is_pinned, t["text3"], t["ink"], t["on_ink"])
        self._float_pill.set_state(self._is_floating, t["text3"], t["ink"], t["on_ink"])
        self._guide_pill.set_state(self._reading_highlight, t["text3"], t["ink"], t["on_ink"])
        self._radar_pill.set_state(self._turn_radar, t["text3"], t["ink"], t["on_ink"])
        self._bridge_pill.set_state(self._bridge_enabled, t["text3"], t["ink"], t["on_ink"])
        self._radar_icon_lbl.setPixmap(_make_icon_pixmap("radar", t["text2"], 16))
        self._bridge_icon_lbl.setPixmap(_make_icon_pixmap("bridge", t["text2"], 16))
        phone_on = self._companion is not None and self._companion.is_running
        self._stealth_pill.set_state(self._hide_from_capture, t["text3"], t["ink"], t["on_ink"])
        self._phone_pill.set_state(phone_on, t["text3"], t["ink"], t["on_ink"])
        self._stealth_icon_lbl.setPixmap(_make_icon_pixmap("eye_off", t["text2"], 16))
        self._phone_icon_lbl.setPixmap(_make_icon_pixmap("phone", t["text2"], 16))
        self._radar_chip.set_theme(t)
        self._bridge_card.set_theme(t)
        self._apply_assist_metrics()
        self._sidebar_theme_btn.set_theme_state(is_dark, t)
        self._pinned_theme_btn.set_theme_state(is_dark, t)
        self._float_theme_btn.set_theme_state(is_dark, t)
        self._update_clear_btn_style()

        self._root_panel.set_appearance(self._is_floating, is_dark, t["bg"], self._float_opacity)
        self._float_header.set_dark(is_dark, self._float_opacity)

        win_bg = "transparent" if self._is_floating else t["bg"]
        area_bg = "transparent" if self._is_floating else t["bg"]
        err_bg = (
            ("rgba(42, 23, 21, 224)" if is_dark else "rgba(253, 237, 236, 224)")
            if self._is_floating
            else t["err_bg"]
        )
        sb_margin = "4px 4px 12px 0px" if self._is_floating else "4px 2px"
        bridge_bg = (
            ("rgba(26, 26, 26, 204)" if is_dark else "rgba(255, 255, 255, 218)")
            if self._is_floating
            else "transparent"
        )
        bridge_border = (
            ("rgba(255, 255, 255, 34)" if is_dark else "rgba(17, 17, 17, 30)")
            if self._is_floating
            else t["line"]
        )
        self._scroll.viewport().setAutoFillBackground(not self._is_floating)
        self._scroll.viewport().setStyleSheet(f"background: {area_bg};")
        self.setStyleSheet(
            f"""
            QMainWindow {{
                background: {win_bg};
                color: {t['text']};
                font-family: '{ui}', '{self._fonts['bn_regular']}', sans-serif;
                font-size: 13px;
            }}
            QWidget#RootContainer {{
                background: transparent;
                border: none;
            }}
            QWidget#MainArea, QWidget#FeedHost,
            QWidget#ErrorWrap, QStackedWidget#StageStack, QScrollArea#CueScroll {{
                background: {area_bg};
                color: {t['text']};
                font-family: '{ui}', '{self._fonts['bn_regular']}', sans-serif;
                font-size: 13px;
            }}
            QFrame#Sidebar {{
                background-color: {t['card']};
                border-right: 1px solid {t['line']};
            }}
            QScrollArea#SidebarScroll {{
                background: transparent;
                border: none;
            }}
            QWidget#SidebarInner {{
                background: transparent;
            }}
            QFrame#PinnedHeader {{
                background-color: {t['card']};
                border-bottom: 1px solid {t['line']};
            }}
            QFrame#FloatHeader {{
                background: transparent;
                border: none;
            }}
            QFrame#SidebarSection {{
                background: transparent;
                border-top: 1px solid {t['line']};
            }}
            QPushButton#TimerBtn {{
                background: transparent;
                color: {t['text2']};
                border: 1px solid {t['line']};
                border-radius: 6px;
                padding: 0px 6px;
                font-family: '{ui}', sans-serif;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#TimerBtn:hover {{
                background-color: {t['field']};
                color: {t['text']};
            }}
            QLabel#SlotBadge {{
                background: transparent;
                color: {t['text3']};
                font-family: '{ui}', sans-serif;
                font-size: 11px;
            }}
            QLabel#RetryChip {{
                background-color: {t['field']};
                color: {t['text2']};
                border: 1px solid {t['line']};
                border-radius: 10px;
                padding: 2px 10px;
                font-family: '{ui}', sans-serif;
                font-size: 11px;
                font-weight: 500;
            }}
            QLineEdit#TopicInput {{
                background-color: {t['field']};
                color: {t['text']};
                border: 1px solid {t['line']};
                border-radius: 8px;
                padding: 0px 8px;
                height: 30px;
                font-family: '{ui}', '{self._fonts['bn_regular']}', sans-serif;
                font-size: 12px;
            }}
            QLineEdit#TopicInput:focus {{
                border-color: {t['text3']};
            }}
            QLineEdit#PhoneUrlInput {{
                background-color: {t['field']};
                color: {t['text']};
                border: 1px solid {t['line']};
                border-radius: 8px;
                padding: 0px 6px;
                font-family: '{ui}', sans-serif;
                font-size: 11px;
            }}
            QPushButton#PronounBtn {{
                background-color: transparent;
                color: {t['text2']};
                border: 1px solid {t['line']};
                border-radius: 6px;
                padding: 0px 9px;
                font-family: '{self._fonts['bn_medium']}', '{self._fonts['bn_regular']}', 'Noto Sans Bengali', sans-serif;
                font-size: 12px;
            }}
            QPushButton#PronounBtn:hover {{
                background-color: {t['field']};
            }}
            QPushButton#PronounBtn:checked {{
                background-color: {t['ink']};
                color: {t['on_ink']};
                border: 1px solid {t['ink']};
            }}
            QPushButton#PreflightBtn {{
                background: transparent;
                color: {t['text2']};
                border: 1px solid {t['line']};
                border-radius: 6px;
                padding: 0px 8px;
                font-family: '{ui}', sans-serif;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#PreflightBtn:hover:!disabled {{
                background-color: {t['field']};
                color: {t['text']};
            }}
            QPushButton#PreflightBtn:disabled {{
                color: {t['text3']};
            }}
            QLabel#PreflightStatus {{
                background: transparent;
                color: {t['text3']};
                font-family: '{ui}', sans-serif;
                font-size: 11px;
            }}
            QLabel#PrivacyHint {{
                background: transparent;
                color: {t['text3']};
                font-family: '{ui}', sans-serif;
                font-size: 10px;
            }}
            QLabel#BetaTag {{
                background: transparent;
                color: #D92D20;
                font-family: '{ui}', sans-serif;
                font-size: 9px;
                font-weight: 600;
                letter-spacing: 0.8px;
            }}
            QSlider#OpacitySlider::groove:horizontal {{
                background: {t['line']};
                height: 4px;
                border-radius: 2px;
            }}
            QSlider#OpacitySlider::sub-page:horizontal {{
                background: {t['text3']};
                height: 4px;
                border-radius: 2px;
            }}
            QSlider#OpacitySlider::handle:horizontal {{
                background: {t['ink']};
                width: 12px;
                height: 12px;
                margin: -4px 0px;
                border-radius: 6px;
            }}
            QLabel#BrandSub, QLabel#FieldLabel, QLabel#FontValLbl {{
                background: transparent;
                color: {t['text3']};
                font-family: '{ui}', sans-serif;
                font-size: 12px;
            }}
            QLabel#FontValLbl {{
                font-size: 13px;
            }}
            QLabel#StatusText, QLabel#NavText {{
                background: transparent;
                color: {t['text2']};
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 400;
            }}
            QPushButton#StopSessionBtn {{
                background: transparent;
                color: {t['text']};
                border: 1px solid {t['line']};
                border-radius: 10px;
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton#StopSessionBtn:hover {{
                background-color: {t['field']};
            }}
            QPushButton#GhostIconBtn {{
                background: transparent;
                color: {t['text']};
                border: none;
                border-radius: 8px;
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton#GhostIconBtn:hover {{
                background-color: {t['field']};
            }}
            QPushButton#NavRowBtn {{
                background: transparent;
                border: none;
                border-radius: 8px;
                text-align: left;
            }}
            QPushButton#NavRowBtn:hover:!disabled {{
                background-color: {t['field']};
            }}
            QPushButton#RefreshBtn {{
                background: transparent;
                border: 1px solid {t['line']};
                border-radius: 8px;
            }}
            QPushButton#RefreshBtn:hover {{
                background-color: {t['field']};
            }}
            QPushButton#PinnedActiveBtn {{
                background-color: {t['field']};
                color: {t['text']};
                border: 1px solid {t['text3']};
                border-radius: 8px;
                padding: 0px 10px;
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton#PinnedActiveBtn:hover {{
                background-color: {t['line']};
            }}
            QComboBox#MinimalSelect {{
                background-color: {t['field']};
                color: {t['text']};
                border: 1px solid {t['line']};
                border-radius: 8px;
                padding: 0px 26px 0px 10px;
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 500;
            }}
            QComboBox#MinimalSelect::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox#MinimalSelect::down-arrow {{
                image: none;
                width: 0px;
                height: 0px;
            }}
            QComboBox#MinimalSelect QAbstractItemView {{
                background-color: {t['card']};
                color: {t['text']};
                border: 1px solid {t['line']};
                selection-background-color: {t['field']};
                selection-color: {t['text']};
                outline: none;
            }}
            QFrame#ErrorBanner {{
                background-color: {err_bg};
                border: none;
                border-radius: 10px;
            }}
            QLabel#ErrorText {{
                background: transparent;
                color: {t['err']};
                font-family: '{ui}', sans-serif;
                font-size: 13px;
            }}
            QPushButton#RetryBtn {{
                background: transparent;
                color: {t['err']};
                border: none;
                border-radius: 6px;
                padding: 0px 12px;
                font-family: '{ui}', sans-serif;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton#RetryBtn:hover {{
                background-color: {t['line']};
            }}
            QLabel#IdleTitle {{
                background: transparent;
                color: {t['text']};
                font-family: '{ui}', sans-serif;
                font-size: 20px;
                font-weight: 500;
            }}
            QPushButton#BridgeBtn {{
                background-color: {bridge_bg};
                color: {t['text2']};
                border: 1px solid {bridge_border};
                border-radius: 8px;
                padding: 0px 9px;
                font-family: '{ui}', sans-serif;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#BridgeBtn:hover {{
                background-color: {t['field']};
                color: {t['text']};
            }}
            QLabel#IdleSub {{
                background: transparent;
                color: {t['text2']};
                font-family: '{ui}', sans-serif;
                font-size: 13px;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: {sb_margin};
            }}
            QScrollBar::handle:vertical {{
                background: {t['line']};
                border-radius: 3px;
                min-height: 28px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )

        for card in self._cards:
            card.set_float_opacity(self._float_opacity)
            card.set_theme(t)
        if self._unlock_pill is not None:
            self._unlock_pill.set_appearance(is_dark, t["rec"])
        self._sync_status_visuals()
        self._sync_timer_display()
        self._sync_slot_display()
        self._sync_retry_display()
        self._sync_pronoun_buttons()
        self._sync_trigger_buttons()
        self._sync_babel_stage_buttons()
        self._sync_assist_visibility()

    def _update_clear_btn_style(self) -> None:
        t = self._theme
        has_cards = len(self._cards) > 0
        self._clear_btn.setEnabled(has_cards)
        self._clear_btn.setCursor(
            Qt.CursorShape.PointingHandCursor if has_cards else Qt.CursorShape.ArrowCursor
        )
        color = t["text2"] if has_cards else t["text3"]
        self._clear_icon_lbl.setPixmap(_make_icon_pixmap("trash", color, 16))
        self._clear_text_lbl.setStyleSheet(
            f"background: transparent; color: {color}; font-family: '{self._fonts['ui']}', sans-serif; "
            f"font-size: 13px; font-weight: 400;"
        )

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl++"), self, activated=lambda: self.adjust_font_size(+1))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self.adjust_font_size(+1))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.adjust_font_size(-1))
        QShortcut(QKeySequence("Ctrl+Shift+D"), self, activated=self.toggle_theme)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, activated=lambda: self.set_floating(not self._is_floating))
        QShortcut(QKeySequence("Ctrl+Shift+L"), self, activated=lambda: self.set_float_locked(not self._float_locked))
        QShortcut(QKeySequence("Ctrl+Shift+H"), self, activated=self.panic_toggle_visibility)

    def set_theme_name(self, theme_name: str, *, persist: bool = True) -> None:
        if theme_name in THEMES and theme_name != self._theme_name:
            self._theme_name = theme_name
            self._theme = THEMES[theme_name]
            if persist:
                self._settings.theme = theme_name
            self._apply_theme()
            self._sync_tray_menu()
            self._push_companion_state()
            if persist:
                self._schedule_save_settings()

    def toggle_theme(self) -> None:
        self.set_theme_name("dark" if self._theme_name == "light" else "light")

    def _on_system_theme_changed(self, scheme: Qt.ColorScheme) -> None:
        if self._settings.theme in ("light", "dark"):
            return
        if scheme == Qt.ColorScheme.Dark:
            self.set_theme_name("dark", persist=False)
        elif scheme == Qt.ColorScheme.Light:
            self.set_theme_name("light", persist=False)

    def _reposition_fade(self) -> None:
        vp = self._scroll.viewport()
        if self._is_floating:
            # Keep Float bar cleanly translucent without an opaque top fade strip.
            fade_h = 0
        elif self._is_pinned:
            fade_h = 72
        else:
            fade_h = 96
        self._fade_overlay.setVisible(fade_h > 0)
        if fade_h > 0:
            self._fade_overlay.setGeometry(0, 0, vp.width(), min(fade_h, vp.height()))
            self._fade_overlay.raise_()

    def _on_splash_finished(self) -> None:
        self._splash = None
        if self._deferred_view_mode in ("pinned", "float"):
            target = self._deferred_view_mode
            self._deferred_view_mode = "normal"
            self.set_view_mode(target)

    def _dismiss_splash_immediately(self) -> None:
        if self._splash is not None:
            splash = self._splash
            self._splash = None
            splash.stop_and_unmount()

    def _any_combo_open(self) -> bool:
        return any(
            c.view().isVisible()
            for c in (
                self._source_combo,
                self._model_combo,
                self._lang_combo,
                self._tone_combo,
                self._mode_combo,
            )
        )

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._sync_capture_exclusion()
        if self._splash is not None:
            self._splash.setGeometry(self._root_panel.rect())
            self._splash.raise_()
            self._splash.start_animation()

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        if self._is_floating and self.isVisible() and not self._in_view_mode_switch:
            self._settings.float_x = int(self.x())
            self._settings.float_y = int(self.y())
            self._schedule_save_settings()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._is_floating:
            self._adapt_float_header_width()
            if self._float_locked:
                self._sync_unlock_pill_position()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self._root_panel and event.type() == QEvent.Type.Resize:
            if self._splash is not None:
                self._splash.setGeometry(self._root_panel.rect())
                self._splash.raise_()
            return False

        if watched is self._scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._reposition_fade()
            return False

        # Click on newest card's point body while paused advances pacing highlight
        if (
            event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._cards
            and self._reading_highlight
            and self._state == "paused"
            and watched is self._cards[-1]._point_label
            and not self._cards[-1]._point_label.hasSelectedText()
        ):
            self._cards[-1].advance_highlight()
            return False

        # Guard keyboard shortcuts while splash screen is open or text field has focus.
        if self._splash is not None:
            return super().eventFilter(watched, event)

        # Single-path handler for Space / Pause & 1/2/3 live cue refinement
        if event.type() == QEvent.Type.KeyPress and self.isActiveWindow():
            if (
                event.key() in (Qt.Key.Key_F1, Qt.Key.Key_F2, Qt.Key.Key_F3, Qt.Key.Key_F4)
                and event.modifiers() == Qt.KeyboardModifier.NoModifier
                and self._bridge_enabled
                and self._state in ("connecting", "listening", "paused")
                and not self._any_combo_open()
            ):
                if not event.isAutoRepeat():
                    f_keys = (Qt.Key.Key_F1, Qt.Key.Key_F2, Qt.Key.Key_F3, Qt.Key.Key_F4)
                    self.show_bridge_phrase(f_keys.index(event.key()))
                return True
            if (
                self._topic_input.hasFocus()
                or self._custom_prompt_input.hasFocus()
                or self._phone_url_input.hasFocus()
            ):
                if event.key() == Qt.Key.Key_Escape:
                    self._topic_input.clearFocus()
                    self._custom_prompt_input.clearFocus()
                    self._phone_url_input.clearFocus()
                    return True
                return False
            key = event.key()
            if key == Qt.Key.Key_Escape and self._bridge_card.isVisible():
                self._hide_bridge_card()
                return True
            if key in (Qt.Key.Key_Pause, Qt.Key.Key_Space):
                if self._any_combo_open():
                    return False
                if not event.isAutoRepeat():
                    self.toggle_pause_and_cue()
                return True
            if (
                not event.isAutoRepeat()
                and event.modifiers() == Qt.KeyboardModifier.NoModifier
                and not self._any_combo_open()
                and key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3)
                and self._state in ("listening", "paused")
                and self._cards
            ):
                mode_map = {
                    Qt.Key.Key_1: "shorter",
                    Qt.Key.Key_2: "warmer",
                    Qt.Key.Key_3: "fresh",
                }
                self._on_refine_requested(mode_map[key])
                return True
        return super().eventFilter(watched, event)

    def _sync_status_visuals(self) -> None:
        t = self._theme
        if self._state == "listening":
            dot_color, label = t["rec"], "Listening"
        elif self._state == "paused":
            dot_color, label = t["text3"], "Paused"
        elif self._state == "connecting":
            dot_color, label = t["text3"], "Connecting…"
        elif self._state == "error":
            dot_color, label = t["err"], "Error"
        else:
            dot_color, label = t["text3"], "Idle"

        self._sidebar_dot.set_color(dot_color)
        self._pinned_dot.set_color(dot_color)
        self._float_dot.set_color(dot_color)
        self._sidebar_status_lbl.setText(label)
        self._pinned_status_lbl.setText(label)
        self._float_status_lbl.setText(label)
        self._sidebar_status_lbl.setToolTip(self._status_tooltip)
        self._pinned_status_lbl.setToolTip(self._status_tooltip)
        self._float_status_lbl.setToolTip(self._status_tooltip)
        self._sync_float_action_btn()
        self._sync_tray_menu()

    def _sync_float_action_btn(self) -> None:
        t = self._theme
        ui = self._fonts["ui"]
        if self._state == "listening":
            bg, hover, fg, text, icon_kind = t["rec"], "#007AD6", "#FFFFFF", "Pause", "pause"
            self._float_action_btn.setEnabled(True)
        elif self._state == "paused":
            bg = t["ink"]
            hover = "#242424" if bg == "#111111" else "#E0E0E0"
            fg, text, icon_kind = t["on_ink"], "Continue", "play"
            self._float_action_btn.setEnabled(True)
        elif self._state == "connecting":
            bg, hover, fg, text, icon_kind = t["field"], t["field"], t["text3"], "Connecting…", ""
            self._float_action_btn.setEnabled(False)
        else:
            bg = t["ink"]
            hover = "#242424" if bg == "#111111" else "#E0E0E0"
            fg, text, icon_kind = t["on_ink"], "Start", "play"
            self._float_action_btn.setEnabled(True)

        border_css = f"1px solid {t['line']}" if self._state == "connecting" else "none"
        self._float_action_btn.setText(text)
        if icon_kind:
            self._float_action_btn.setIcon(QIcon(_make_icon_pixmap(icon_kind, fg, 11)))
        else:
            self._float_action_btn.setIcon(QIcon())
        self._float_action_btn.setStyleSheet(
            f"""
            QPushButton#FloatActionBtn {{
                background-color: {bg};
                color: {fg};
                border: {border_css};
                border-radius: 14px;
                padding: 0px 12px;
                font-family: '{ui}', sans-serif;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#FloatActionBtn:hover:!disabled {{
                background-color: {hover};
            }}
            """
        )

    def _sync_ui_state(self) -> None:
        self._sync_status_visuals()
        active_session = self._state in ("connecting", "listening", "paused")
        can_refine = self._state in ("listening", "paused")
        self._stop_session_wrap.setVisible(active_session)
        self._action_dock.set_mode(self._state)
        self._update_clear_btn_style()
        self._stage_stack.setCurrentIndex(1 if self._cards else 0)
        for card in self._cards:
            card.set_can_refine(can_refine)
        if self._state == "listening":
            if not self._call_timer.isActive() and self._call_remaining_sec > 0:
                self._call_timer.start()
            self._pacing_timer.stop()
        elif self._state == "paused":
            self._call_timer.stop()
            if self._reading_highlight and self._cards:
                if not self._pacing_timer.isActive():
                    self._pacing_timer.start()
            else:
                self._pacing_timer.stop()
        else:
            self._call_timer.stop()
            self._pacing_timer.stop()
        self._sync_timer_display()
        self._sync_slot_display()
        self._sync_retry_display()
        if self._state != "listening":
            self._turn_detector.reset()
            self._radar_chip.set_active(False)
        self._sync_assist_visibility()
        self._push_companion_state()
        if self._cards:
            self._reposition_fade()

    def _apply_settings_to_controls(self) -> None:
        self._font_val_lbl.setText(str(self._base_pt))
        self._topic_input.blockSignals(True)
        self._topic_input.setText(self._topic)
        self._topic_input.blockSignals(False)

        mode_idx = self._mode_combo.findData(self._call_mode)
        if mode_idx >= 0:
            self._mode_combo.blockSignals(True)
            self._mode_combo.setCurrentIndex(mode_idx)
            self._mode_combo.blockSignals(False)
        self._sync_mode_tooltip()
        self._custom_prompt_input.blockSignals(True)
        self._custom_prompt_input.setText(self._custom_prompt)
        self._custom_prompt_input.setToolTip(self._custom_prompt or "Optional tone & section rules for Custom mode")
        self._custom_prompt_input.blockSignals(False)
        self._custom_prompt_wrap.setVisible(self._call_mode == "custom")

        lang_idx = self._lang_combo.findData(self._language)
        if lang_idx >= 0:
            self._lang_combo.blockSignals(True)
            self._lang_combo.setCurrentIndex(lang_idx)
            self._lang_combo.blockSignals(False)

        tone_idx = self._tone_combo.findData(self._tone)
        if tone_idx >= 0:
            self._tone_combo.blockSignals(True)
            self._tone_combo.setCurrentIndex(tone_idx)
            self._tone_combo.blockSignals(False)

        self._sync_pronoun_buttons()
        self._sync_trigger_buttons()
        self._sync_babel_stage_buttons()
        self._pronoun_wrap.setVisible(self._language in ("bangla", "hindi"))
        self._sync_tone_availability()

        if self._settings.model:
            m_idx = self._model_combo.findData(self._settings.model)
            if m_idx >= 0:
                self._model_combo.blockSignals(True)
                self._model_combo.setCurrentIndex(m_idx)
                self._model_combo.blockSignals(False)
                self._active_slot_model = self._settings.model

        self._float_opacity_slider.blockSignals(True)
        self._float_opacity_slider.setValue(self._float_opacity)
        self._float_opacity_slider.blockSignals(False)
        self._float_opacity_slider.setToolTip(f"Float opacity: {self._float_opacity}%")
        self._sync_timer_display()
        self._sync_slot_display()

    def _sync_tone_availability(self) -> None:
        """Banglish preset only makes sense for Bangla; fall back smoothly for English/Hindi."""
        is_bn = self._language == "bangla"
        banglish_idx = self._tone_combo.findData("banglish")
        if banglish_idx >= 0:
            item = self._tone_combo.model().item(banglish_idx)  # type: ignore[union-attr]
            if item is not None:
                item.setEnabled(is_bn)
        if not is_bn and self._tone == "banglish":
            self._tone = "natural"
            self._sync_bridge_tooltips()
            nat_idx = self._tone_combo.findData("natural")
            if nat_idx >= 0:
                self._tone_combo.blockSignals(True)
                self._tone_combo.setCurrentIndex(nat_idx)
                self._tone_combo.blockSignals(False)

    def _collect_settings(self) -> app_settings.AppSettings:
        return app_settings.AppSettings(
            theme=(self._theme_name if self._settings.theme in ("light", "dark") else ""),
            base_pt=self._base_pt,
            view_mode=self._view_mode,
            output_source=str(self._source_combo.currentData() or self._settings.output_source),
            model=str(self._model_combo.currentData() or self._settings.model),
            float_opacity=self._float_opacity,
            float_x=self._settings.float_x,
            float_y=self._settings.float_y,
            language=self._language,
            tone=self._tone,
            pronoun=self._pronoun,
            call_mode=self._call_mode,
            cue_trigger=self._cue_trigger,
            custom_prompt=app_settings.sanitize_custom_prompt(self._custom_prompt),
            topic=app_settings.sanitize_topic(self._topic),
            call_minutes=self._call_minutes,
            reading_highlight=self._reading_highlight,
            turn_radar=self._turn_radar,
            bridge_bar=self._bridge_enabled,
            hide_from_capture=self._hide_from_capture,
        )

    def _schedule_save_settings(self) -> None:
        if not self._persist_enabled:
            return
        self._save_timer.start()

    def _flush_settings(self) -> None:
        if not self._persist_enabled:
            return
        self._save_timer.stop()
        app_settings.save_settings(self._collect_settings())

    def _cycle_call_duration(self) -> None:
        presets = (5, 7, 10, 15, 30)
        try:
            idx = presets.index(self._call_minutes)
            self._call_minutes = presets[(idx + 1) % len(presets)]
        except ValueError:
            self._call_minutes = 7
        self._call_remaining_sec = self._call_minutes * 60
        self._sync_timer_display()
        self._schedule_save_settings()

    def _on_call_timer_tick(self) -> None:
        if self._state != "listening":
            self._call_timer.stop()
            return
        if self._call_remaining_sec > 0:
            self._call_remaining_sec -= 1
        self._sync_timer_display()
        if self._call_remaining_sec == 0:
            self._call_timer.stop()

    def _sync_timer_display(self) -> None:
        secs = max(0, int(self._call_remaining_sec))
        text = f"{secs // 60:02d}:{secs % 60:02d}"
        urgent = self._state in ("listening", "paused") and secs <= 60
        color = self._theme["rec"] if urgent else self._theme["text2"]
        border = self._theme["rec"] if urgent else self._theme["line"]
        css = (
            f"QPushButton#TimerBtn {{ background: transparent; color: {color}; "
            f"border: 1px solid {border}; border-radius: 6px; padding: 0px 6px; "
            f"font-family: '{self._fonts['ui']}', sans-serif; font-size: 11px; font-weight: 500; }} "
            f"QPushButton#TimerBtn:hover {{ background-color: {self._theme['field']}; color: {self._theme['text']}; }}"
        )
        for btn in (self._sidebar_timer_btn, self._float_timer_btn):
            btn.setText(text)
            btn.setStyleSheet(css)
        self._push_companion_state()

    def _sync_slot_display(self) -> None:
        badge = _short_model_badge(self._active_slot_model, self._active_slot_key)
        self._sidebar_slot_lbl.setText(badge)
        self._float_slot_lbl.setText(badge)
        full_tip = f"Active slot: {self._active_slot_key or 'Key 1'} · {self._active_slot_model}"
        self._sidebar_slot_lbl.setToolTip(full_tip)
        self._float_slot_lbl.setToolTip(full_tip)

    def _sync_retry_display(self) -> None:
        has_notice = bool(self._retry_notice_text)
        self._retry_banner_lbl.setText(self._retry_notice_text)
        self._retry_wrap.setVisible(has_notice and not self._is_floating)
        self._float_retry_lbl.setText(self._retry_notice_text)
        self._float_retry_lbl.setVisible(has_notice and self._is_floating)

    def _on_slot_changed(self, active_model: str, key_label: str) -> None:
        self._active_slot_model = active_model or self._active_slot_model
        self._active_slot_key = key_label or self._active_slot_key
        self._sync_slot_display()

    def _on_retry_notice(self, text: str) -> None:
        self._retry_notice_text = (text or "").strip()[:48]
        self._sync_retry_display()

    def _on_refine_requested(self, mode: str) -> None:
        if mode not in ("shorter", "warmer", "fresh"):
            return
        if self._worker is None or not self._worker.isRunning():
            return
        if self._state not in ("listening", "paused"):
            return
        self._worker.request_refinement(mode)

    def _bridge_items(self) -> list[tuple[str, str, str]]:
        return copilot.bridge_phrases(self._language, self._tone, self._pronoun)

    def _sync_bridge_tooltips(self) -> None:
        if not hasattr(self, "_bridge_btns"):
            return
        items = self._bridge_items()
        for btn, (_kind, _label, text) in zip(self._bridge_btns, items):
            btn.setToolTip(text)
        if 0 <= self._bridge_active_idx < len(items) and self._bridge_card.isVisible():
            _kind, label, text = items[self._bridge_active_idx]
            self._bridge_current_label = f"{label} · F{self._bridge_active_idx + 1}"
            self._bridge_current_text = text
            self._bridge_card.set_phrase(label, f"F{self._bridge_active_idx + 1}", text)
            self._push_companion_state()

    def show_bridge_phrase(self, index: int) -> bool:
        """Display an instant offline bridge phrase (F1–F4); never calls the API or writes to disk."""
        items = self._bridge_items()
        if not self._bridge_enabled or not (0 <= index < len(items)):
            return False
        if self._state not in ("connecting", "listening", "paused"):
            return False
        _kind, label, text = items[index]
        self._bridge_active_idx = index
        self._bridge_current_label = f"{label} · F{index + 1}"
        self._bridge_current_text = text
        self._bridge_card.set_phrase(label, f"F{index + 1}", text)
        self._bridge_card.show()
        self._bridge_hide_timer.start()
        self._push_companion_state()
        return True

    def _hide_bridge_card(self) -> None:
        self._bridge_hide_timer.stop()
        was_shown = bool(self._bridge_current_text)
        self._bridge_active_idx = -1
        self._bridge_current_label = ""
        self._bridge_current_text = ""
        self._bridge_card.hide()
        if was_shown:
            self._push_companion_state()

    def _capture_hint_text(self) -> str:
        if sys.platform != "win32":
            return "Wayland limit: share Window/Tab or Ctrl+Shift+H"
        if self._capture_exclude_ok:
            return "Hidden from capture (Win10 2004+/11)"
        return self._capture_exclude_msg or "Requires Windows 10 2004+ (build 19041+)"

    def _sync_widget_capture_exclusion(self, widget: QWidget | None) -> tuple[bool, str]:
        if widget is None:
            return (False, "Window handle not ready yet.")
        if sys.platform != "win32":
            return _apply_window_capture_exclusion(0, self._hide_from_capture)
        if not widget.testAttribute(Qt.WidgetAttribute.WA_WState_Created) and not widget.isVisible():
            return (False, "Window handle not ready yet.")
        try:
            hwnd = int(widget.winId())
        except Exception:
            return (False, "Window handle not ready yet.")
        return _apply_window_capture_exclusion(hwnd, self._hide_from_capture)

    def _sync_capture_exclusion(self) -> None:
        ok, msg = self._sync_widget_capture_exclusion(self)
        self._capture_exclude_ok = ok
        self._capture_exclude_msg = msg
        if self._unlock_pill is not None and self._unlock_pill.isVisible():
            self._sync_widget_capture_exclusion(self._unlock_pill)
        if hasattr(self, "_stealth_hint_lbl"):
            self._stealth_hint_lbl.setText(self._capture_hint_text())
            self._stealth_hint_lbl.setVisible(self._hide_from_capture)
        if hasattr(self, "_stealth_row_btn"):
            self._stealth_row_btn.setToolTip(msg)

    def toggle_hide_from_capture(self, enabled: bool | None = None) -> None:
        target = (not self._hide_from_capture) if enabled is None else bool(enabled)
        self._hide_from_capture = target
        self._stealth_pill.set_state(
            target, self._theme["text3"], self._theme["ink"], self._theme["on_ink"]
        )
        self._sync_capture_exclusion()
        self._schedule_save_settings()

    def _build_companion_snapshot(self) -> dict[str, object]:
        titles = list(copilot.section_titles(self._language, self._call_mode))
        parsed = {"reaction": "", "point": "", "question": "", "raw": ""}
        if self._cards:
            parsed = copilot.parse_cue_sections(self._cards[-1]._raw_text)
        secs = max(0, int(self._call_remaining_sec))
        return {
            "state": self._state,
            "timer": f"{secs // 60:02d}:{secs % 60:02d}",
            "call_mode": self._call_mode,
            "language": self._language,
            "titles": titles,
            "reaction": parsed["reaction"],
            "point": parsed["point"],
            "question": parsed["question"],
            "raw": parsed["raw"],
            "radar_ready": bool(self._turn_radar and self._radar_chip.is_active),
            "bridge_label": self._bridge_current_label,
            "bridge_text": self._bridge_current_text,
            "theme": self._theme_name,
        }

    def _push_companion_state(self) -> None:
        srv = self._companion
        if srv is not None and srv.is_running:
            srv.update_state(self._build_companion_snapshot())

    def toggle_phone_view(self, enabled: bool | None = None) -> None:
        currently_on = self._companion is not None and self._companion.is_running
        target = (not currently_on) if enabled is None else bool(enabled)
        if target and not currently_on:
            srv = companion.CompanionServer()
            try:
                url = srv.start(initial_state=self._build_companion_snapshot())
            except OSError as exc:
                self._show_error(f"Could not start Phone view: {exc}")
                self._phone_pill.set_state(False, self._theme["text3"], self._theme["ink"], self._theme["on_ink"])
                self._phone_info_wrap.hide()
                return
            self._companion = srv
            self._phone_url_input.setText(url)
            self._phone_url_input.setCursorPosition(0)
            self._phone_note_lbl.setText(f"Same Wi-Fi · port {srv.port} · resets on close")
            self._phone_note_lbl.setToolTip(
                f"If your phone hangs loading, allow TCP port {srv.port} on your local Wi-Fi in your firewall."
            )
            self._phone_info_wrap.show()
            self._phone_pill.set_state(True, self._theme["text3"], self._theme["ink"], self._theme["on_ink"])
        elif not target:
            self._stop_phone_view()

    def _stop_phone_view(self) -> None:
        self._phone_copy_timer.stop()
        srv = self._companion
        self._companion = None
        if srv is not None:
            srv.stop()
        if hasattr(self, "_phone_url_input"):
            self._phone_url_input.clear()
        if hasattr(self, "_phone_info_wrap"):
            self._phone_info_wrap.hide()
        if hasattr(self, "_phone_pill"):
            self._phone_pill.set_state(False, self._theme["text3"], self._theme["ink"], self._theme["on_ink"])

    def _copy_phone_url(self) -> None:
        url = self._phone_url_input.text().strip()
        clipboard = QApplication.clipboard()
        if clipboard is not None and url:
            clipboard.setText(url)
            self._phone_copy_btn.setText("Done")
            self._phone_copy_timer.start()

    def _restore_phone_copy_btn(self) -> None:
        self._phone_copy_btn.setText("Copy")

    def _toggle_turn_radar(self) -> None:
        self._turn_radar = not self._turn_radar
        self._radar_pill.set_state(
            self._turn_radar, self._theme["text3"], self._theme["ink"], self._theme["on_ink"]
        )
        if not self._turn_radar:
            self._turn_detector.reset()
            self._radar_chip.set_active(False)
        self._sync_assist_visibility()
        self._push_companion_state()
        self._schedule_save_settings()

    def _toggle_bridge_bar(self) -> None:
        self._bridge_enabled = not self._bridge_enabled
        self._bridge_pill.set_state(
            self._bridge_enabled, self._theme["text3"], self._theme["ink"], self._theme["on_ink"]
        )
        if not self._bridge_enabled:
            self._hide_bridge_card()
        self._sync_assist_visibility()
        self._schedule_save_settings()

    def _sync_assist_visibility(self) -> None:
        active = self._state in ("connecting", "listening", "paused")
        self._bridge_pills_wrap.setVisible(self._bridge_enabled and active)
        show_row = active and (self._bridge_enabled or self._turn_radar)
        self._assist_row_w.setVisible(show_row)
        show_stage = self._call_mode == "babel"
        self._babel_stage_wrap.setVisible(show_stage)
        if not (self._bridge_enabled and active):
            self._hide_bridge_card()
        self._assist_wrap.setVisible(show_row or show_stage)

    def _apply_assist_metrics(self) -> None:
        is_float = self._view_mode == "float"
        compact = self._view_mode == "pinned" or (is_float and self.width() < 760)
        if is_float:
            self._assist_outer_layout.setContentsMargins(14, 2, 14, 8)
            self._assist_col.setMaximumWidth(1040)
        elif self._view_mode == "pinned":
            self._assist_outer_layout.setContentsMargins(16, 6, 16, 0)
            self._assist_col.setMaximumWidth(880)
        else:
            self._assist_outer_layout.setContentsMargins(32, 8, 32, 0)
            self._assist_col.setMaximumWidth(880)
        self._radar_chip.set_compact(compact)
        if hasattr(self, "_stage_btns"):
            st_h = 22 if (compact or is_float) else 24
            for sb in self._stage_btns.values():
                sb.setFixedHeight(st_h)
        for idx, (btn, (_kind, label, text)) in enumerate(zip(self._bridge_btns, self._bridge_items())):
            btn.setText(label if compact else f"F{idx + 1}  {label}")
            btn.setToolTip(text)
            btn.setFixedHeight(22 if (compact or is_float) else 26)
        base_px = round(self._base_pt * (4.0 / 3.0))
        scale = 0.92 if is_float else (1.0 if self._view_mode == "pinned" else 1.1)
        self._bridge_card.set_metrics(max(14, round(base_px * scale)), is_float, self._float_opacity)

    def _toggle_reading_highlight(self) -> None:
        self._reading_highlight = not self._reading_highlight
        self._guide_pill.set_state(
            self._reading_highlight,
            self._theme["text3"],
            self._theme["ink"],
            self._theme["on_ink"],
        )
        if not self._reading_highlight:
            self._pacing_timer.stop()
            for card in self._cards:
                card.set_highlight_index(-1)
        elif self._state == "paused" and self._cards:
            self._cards[-1].set_highlight_index(0)
            self._pacing_timer.start()
        self._schedule_save_settings()

    def _on_pacing_tick(self) -> None:
        if not self._reading_highlight or self._state != "paused" or not self._cards:
            self._pacing_timer.stop()
            return
        self._cards[-1].advance_highlight()

    def _sync_mode_tooltip(self) -> None:
        tip = next((desc for key, _lbl, desc in copilot.CALL_MODES if key == self._call_mode), "")
        self._mode_combo.setToolTip(tip)

    def _on_call_mode_changed(self, _index: int) -> None:
        mode = str(self._mode_combo.currentData() or "babel")
        if mode == self._call_mode:
            return
        self._call_mode = mode
        self._sync_mode_tooltip()
        self._custom_prompt_wrap.setVisible(mode == "custom")

        # Apply smart defaults for built-in bundles; Custom leaves user settings untouched.
        defaults = copilot.CALL_MODE_DEFAULTS.get(mode, {})
        if "tone" in defaults:
            new_tone = str(defaults["tone"])
            if not (self._language != "bangla" and new_tone == "banglish"):
                self._tone = new_tone
                t_idx = self._tone_combo.findData(self._tone)
                if t_idx >= 0:
                    self._tone_combo.blockSignals(True)
                    self._tone_combo.setCurrentIndex(t_idx)
                    self._tone_combo.blockSignals(False)
        if "pronoun" in defaults:
            self._pronoun = str(defaults["pronoun"])
        if "call_minutes" in defaults:
            self._call_minutes = int(defaults["call_minutes"])  # type: ignore[arg-type]
            if self._state in ("idle", "error"):
                self._call_remaining_sec = self._call_minutes * 60
            self._sync_timer_display()

        if mode == "babel" and self._state in ("idle", "error"):
            self._babel_stage = self._default_babel_stage()
        self._sync_pronoun_buttons()
        self._sync_babel_stage_buttons()
        self._sync_assist_visibility()
        self._sync_bridge_tooltips()
        for card in self._cards:
            card.set_call_mode(mode)
        self._push_companion_state()
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _on_custom_prompt_changed(self, text: str) -> None:
        self._custom_prompt = app_settings.sanitize_custom_prompt(text)
        self._custom_prompt_input.setToolTip(
            self._custom_prompt or "Optional tone & section rules for Custom mode"
        )
        self._schedule_save_settings()

    def _on_custom_prompt_submitted(self) -> None:
        self._custom_prompt_input.clearFocus()
        self._flush_settings()
        if self._call_mode == "custom" and self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _on_topic_changed(self, text: str) -> None:
        self._topic = app_settings.sanitize_topic(text)
        if (
            self._call_mode == "babel"
            and self._cue_trigger == "manual"
            and self._state in ("idle", "error")
            and not self._babel_stage_user_picked
        ):
            target = self._default_babel_stage()
            if target != self._babel_stage:
                self._babel_stage = target
                self._sync_babel_stage_buttons()
        self._schedule_save_settings()

    def _on_language_changed(self, _index: int) -> None:
        lang = str(self._lang_combo.currentData() or "bangla")
        if lang == self._language:
            return
        self._language = lang
        self._pronoun_wrap.setVisible(lang in ("bangla", "hindi"))
        self._sync_pronoun_buttons()
        self._sync_tone_availability()
        for card in self._cards:
            card.set_language(lang)
        self._push_companion_state()
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _on_tone_changed(self, _index: int) -> None:
        tone = str(self._tone_combo.currentData() or "natural")
        if tone == self._tone:
            return
        self._tone = tone
        self._sync_bridge_tooltips()
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _set_pronoun(self, pronoun: str) -> None:
        if pronoun not in ("apni", "tumi"):
            return
        changed = pronoun != self._pronoun
        self._pronoun = pronoun
        self._sync_pronoun_buttons()
        if not changed:
            return
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _default_babel_stage(self) -> str:
        if self._cue_trigger == "auto":
            return "auto"
        return "open" if self._topic.strip() else "my_part"

    def _set_cue_trigger(self, trigger: str) -> None:
        if trigger not in ("manual", "auto"):
            return
        changed = trigger != self._cue_trigger
        self._cue_trigger = trigger
        self._babel_stage_user_picked = False
        self._babel_stage = self._default_babel_stage()
        self._sync_trigger_buttons()
        self._sync_babel_stage_buttons()
        if not changed:
            return
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _sync_trigger_buttons(self) -> None:
        if not hasattr(self, "_manual_trig_btn"):
            return
        t = self._theme
        ui = self._fonts["ui"]
        is_dark = self._theme_name == "dark"
        active_bg = "#FACC15"
        active_bd = "#EAB308" if is_dark else "#CA8A04"
        active_hov = "#EAB308"
        for btn, active in (
            (self._manual_trig_btn, self._cue_trigger == "manual"),
            (self._auto_trig_btn, self._cue_trigger == "auto"),
        ):
            btn.setChecked(active)
            bg = active_bg if active else "transparent"
            fg = "#111111" if active else t["text2"]
            bd = active_bd if active else t["line"]
            hov = active_hov if active else t["field"]
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
                f"border-radius: 6px; padding: 0px 9px; "
                f"font-family: '{ui}', sans-serif; font-size: 11px; font-weight: 600; }} "
                f"QPushButton:hover {{ background-color: {hov}; }}"
            )
        tip = (
            "Manual: cues generate only when you press Space / Pause"
            if self._cue_trigger == "manual"
            else "Auto: triggers after pauses and guesses Babel Audio story stage"
        )
        self._action_dock.setToolTip(tip)
        self._float_action_btn.setToolTip(tip)

    def _on_babel_stage_clicked(self, stage: str) -> None:
        if stage not in ("open", "my_part", "extend"):
            return
        if self._cue_trigger == "auto" and self._babel_stage == stage:
            self._babel_stage = "auto"
            self._babel_stage_user_picked = False
        else:
            self._babel_stage = stage
            self._babel_stage_user_picked = True
        self._sync_babel_stage_buttons()
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_babel_stage(self._babel_stage)

    def _sync_babel_stage_buttons(self) -> None:
        if not hasattr(self, "_stage_btns"):
            return
        t = self._theme
        ui = self._fonts["ui"]
        is_dark = self._theme_name == "dark"
        is_float = self._view_mode == "float"
        for st_key, btn in self._stage_btns.items():
            active = self._babel_stage == st_key
            if active:
                bg = t["ink"]
                fg = t["on_ink"]
                bd = t["ink"]
                hov = t["ink"]
            else:
                bg = ("rgba(26, 26, 26, 175)" if is_dark else "rgba(255, 255, 255, 195)") if is_float else "transparent"
                fg = t["text2"]
                bd = ("rgba(255, 255, 255, 34)" if is_dark else "rgba(17, 17, 17, 30)") if is_float else t["line"]
                hov = t["field"]
            btn.setChecked(active)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
                f"border-radius: 6px; padding: 0px 10px; "
                f"font-family: '{ui}', sans-serif; font-size: 11px; font-weight: 500; }} "
                f"QPushButton:hover {{ background-color: {hov}; }}"
            )
        show_guess = self._cue_trigger == "auto" and self._babel_stage == "auto"
        self._babel_stage_hint_lbl.setVisible(show_guess)
        self._babel_stage_lbl.setVisible(not is_float)
        if is_float:
            self._babel_stage_hint_lbl.setStyleSheet(
                f"background: transparent; color: {t['text2']}; font-family: '{ui}', sans-serif; font-size: 10px;"
            )
        else:
            self._babel_stage_hint_lbl.setStyleSheet("")

    def _sync_pronoun_buttons(self) -> None:
        t = self._theme
        bn_med = self._fonts["bn_medium"]
        bn_reg = self._fonts["bn_regular"]
        if self._language == "hindi":
            self._apni_btn.setText("आप")
            self._tumi_btn.setText("तुम")
        else:
            self._apni_btn.setText("আপনি")
            self._tumi_btn.setText("তুমি")
        for btn, active in (
            (self._apni_btn, self._pronoun == "apni"),
            (self._tumi_btn, self._pronoun == "tumi"),
        ):
            btn.setChecked(active)
            bg = t["ink"] if active else "transparent"
            fg = t["on_ink"] if active else t["text2"]
            bd = t["ink"] if active else t["line"]
            hov = t["ink"] if active else t["field"]
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
                f"border-radius: 6px; padding: 0px 9px; "
                f"font-family: '{bn_med}', '{bn_reg}', 'Noto Sans Bengali', sans-serif; font-size: 12px; }} "
                f"QPushButton:hover {{ background-color: {hov}; }}"
            )
        self._sync_bridge_tooltips()

    def set_float_opacity(self, value: int) -> None:
        clamped = max(40, min(100, int(value)))
        self._float_opacity = clamped
        self._float_opacity_slider.blockSignals(True)
        self._float_opacity_slider.setValue(clamped)
        self._float_opacity_slider.blockSignals(False)
        self._float_opacity_slider.setToolTip(f"Float opacity: {clamped}%")
        is_dark = self._theme_name == "dark"
        self._root_panel.set_appearance(self._is_floating, is_dark, self._theme["bg"], clamped)
        self._float_header.set_dark(is_dark, clamped)
        for card in self._cards:
            card.set_float_opacity(clamped)
        self._apply_assist_metrics()
        self._schedule_save_settings()

    def set_float_locked(self, locked: bool) -> None:
        target = bool(locked) and self._is_floating
        if target == self._float_locked:
            return
        self._float_locked = target
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, target)
        if was_visible:
            self.show()

        pill_offset: tuple[int, int, int, int] | None = None
        if target and was_visible:
            pill = self._ensure_unlock_pill()
            pill.set_appearance(self._theme_name == "dark", self._theme["rec"])
            rel = self._float_lock_btn.mapTo(self, QPoint(-1, -1))
            pill_offset = (rel.x(), rel.y(), pill.width(), pill.height())
            if not _kwin_available():
                gpos = self._float_lock_btn.mapToGlobal(QPoint(-1, -1))
                pill.move(gpos)
            pill.show()
            pill.raise_()
            self._sync_widget_capture_exclusion(pill)
        elif self._unlock_pill is not None:
            self._unlock_pill.hide()

        self._sync_capture_exclusion()
        if _kwin_available() and self._is_floating:
            self._kwin_timer.stop()
            self._kwin_retry_timer.stop()
            # Re-anchor Float bar at top-center after Qt recreates the Wayland surface on flag toggle.
            self._pending_kwin_args = (True, True, self.width(), self.height(), pill_offset)
            self._kwin_timer.start(80)
            self._kwin_retry_timer.start(260)
        self._apply_theme()
        self._sync_tray_menu()

    def _ensure_unlock_pill(self) -> FloatUnlockPill:
        if self._unlock_pill is None:
            pill = FloatUnlockPill()
            pill.unlocked.connect(lambda: self.set_float_locked(False))
            self._unlock_pill = pill
        return self._unlock_pill

    def _sync_unlock_pill_position(self) -> None:
        if not self._float_locked or self._unlock_pill is None or not self._unlock_pill.isVisible():
            return
        self._unlock_pill.set_appearance(self._theme_name == "dark", self._theme["rec"])
        if _kwin_available():
            rel = self._float_lock_btn.mapTo(self, QPoint(-1, -1))
            self._pending_kwin_args = (
                True,
                False,
                None,
                None,
                (rel.x(), rel.y(), self._unlock_pill.width(), self._unlock_pill.height()),
            )
            self._kwin_timer.start(40)
        else:
            self._unlock_pill.move(self._float_lock_btn.mapToGlobal(QPoint(-1, -1)))

    def run_preflight_check(self) -> None:
        if self._preflight_worker is not None and self._preflight_worker.isRunning():
            return
        api_keys = copilot.load_api_keys()
        monitor_source = str(self._source_combo.currentData() or "")
        selected_model = str(self._model_combo.currentData() or copilot.MODEL)
        self._preflight_btn.setEnabled(False)
        self._preflight_btn.setText("…")
        self._preflight_status_lbl.setStyleSheet(
            f"background: transparent; color: {self._theme['text3']}; "
            f"font-family: '{self._fonts['ui']}', sans-serif; font-size: 11px;"
        )
        self._preflight_status_lbl.setText("Testing API & audio…")
        self._preflight_status_lbl.show()
        worker = PreflightWorker(api_keys, monitor_source, selected_model, parent=self)
        worker.finished_check.connect(self._on_preflight_done)
        self._preflight_worker = worker
        worker.start()

    def _on_preflight_done(self, result: object) -> None:
        self._preflight_worker = None
        self._preflight_btn.setEnabled(True)
        self._preflight_btn.setText("Test")
        res = result  # copilot.PreflightResult
        ok = bool(getattr(res, "ok", False))
        latency = int(getattr(res, "latency_ms", 0))
        audio_detail = str(getattr(res, "audio_detail", ""))
        api_detail = str(getattr(res, "api_detail", ""))
        if ok:
            color = self._theme["ok"]
            msg = f"API {latency} ms · {audio_detail}"
        else:
            color = self._theme["err"]
            msg = f"API: {api_detail}"
        self._preflight_status_lbl.setStyleSheet(
            f"background: transparent; color: {color}; "
            f"font-family: '{self._fonts['ui']}', sans-serif; font-size: 11px;"
        )
        self._preflight_status_lbl.setText(msg)
        self._preflight_status_lbl.show()

    def _adapt_float_header_width(self) -> None:
        w = self.width()
        self._float_opacity_slider.setVisible(w >= 680)
        self._float_slot_lbl.setVisible(w >= 760)
        self._float_retry_lbl.setMaximumWidth(140 if w < 720 else 240)
        self._apply_assist_metrics()

    def _init_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        if os.path.isfile(ICON_PATH):
            tray.setIcon(QIcon(ICON_PATH))
        tray.setToolTip("Tele-P — Live call teleprompter")
        menu = QMenu(self)
        self._tray_act_show = QAction("Panic Hide (Ctrl+Shift+H)", menu)
        self._tray_act_show.triggered.connect(self.panic_toggle_visibility)
        menu.addAction(self._tray_act_show)

        self._tray_act_pause = QAction("Start", menu)
        self._tray_act_pause.triggered.connect(self._on_main_action_clicked)
        menu.addAction(self._tray_act_pause)

        menu.addSeparator()
        self._tray_act_float = QAction("Float bar", menu)
        self._tray_act_float.triggered.connect(lambda: self.set_floating(not self._is_floating))
        menu.addAction(self._tray_act_float)

        self._tray_act_unlock = QAction("Unlock Float bar", menu)
        self._tray_act_unlock.triggered.connect(lambda: self.set_float_locked(False))
        menu.addAction(self._tray_act_unlock)

        self._tray_act_theme = QAction("Dark theme", menu)
        self._tray_act_theme.triggered.connect(self.toggle_theme)
        menu.addAction(self._tray_act_theme)

        menu.addSeparator()
        act_quit = QAction("Quit", menu)
        act_quit.triggered.connect(lambda: QApplication.instance().quit())  # type: ignore[union-attr]
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self._toggle_window_visibility()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self._tray = tray
        self._sync_tray_menu()
        tray.show()

    def _sync_tray_menu(self) -> None:
        if self._tray is None:
            return
        self._tray_act_show.setText(
            "Panic Hide (Ctrl+Shift+H)" if self.isVisible() else "Show Tele-P"
        )
        if self._state == "listening":
            self._tray_act_pause.setText("Pause")
            self._tray_act_pause.setEnabled(True)
        elif self._state == "paused":
            self._tray_act_pause.setText("Continue")
            self._tray_act_pause.setEnabled(True)
        elif self._state == "connecting":
            self._tray_act_pause.setText("Connecting…")
            self._tray_act_pause.setEnabled(False)
        else:
            self._tray_act_pause.setText("Start")
            self._tray_act_pause.setEnabled(True)
        self._tray_act_float.setText("Exit Float bar" if self._is_floating else "Float bar")
        self._tray_act_unlock.setVisible(self._float_locked)
        self._tray_act_theme.setText("Light theme" if self._theme_name == "dark" else "Dark theme")

    def panic_toggle_visibility(self) -> None:
        """Instantly hide both Tele-P and FloatUnlockPill to the tray, or restore them cleanly."""
        if self.isVisible() and not self.isMinimized():
            self._panic_hidden = True
            if self._unlock_pill is not None:
                self._unlock_pill.hide()
            self.hide()
        else:
            self._panic_hidden = False
            if self._is_floating:
                self.show()
            else:
                self.showNormal()
            self.raise_()
            self.activateWindow()
            self._sync_capture_exclusion()
            if self._float_locked and self._is_floating:
                pill = self._ensure_unlock_pill()
                pill.show()
                pill.raise_()
                self._sync_widget_capture_exclusion(pill)
                self._sync_unlock_pill_position()
        self._sync_tray_menu()

    def _toggle_window_visibility(self) -> None:
        self.panic_toggle_visibility()

    def _refresh_monitors(self, select_default: bool = False) -> None:
        prev_source = self._source_combo.currentData() or (
            None if select_default else self._settings.output_source
        )
        self._source_combo.blockSignals(True)
        self._source_combo.clear()
        try:
            monitors = copilot.list_monitor_sources()
        except RuntimeError as exc:
            self._show_error(str(exc))
            self._source_combo.blockSignals(False)
            return

        selected_idx = 0
        for idx, mon in enumerate(monitors):
            label = f"{mon.description} (Default)" if mon.is_default else mon.description
            self._source_combo.addItem(label, mon.name)
            if not select_default and prev_source and mon.name == prev_source:
                selected_idx = idx
            elif select_default and mon.is_default:
                selected_idx = idx

        if monitors:
            self._source_combo.setCurrentIndex(selected_idx)
        self._source_combo.blockSignals(False)

    def _on_source_changed(self, _index: int) -> None:
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _on_model_selected(self, _index: int) -> None:
        self._active_slot_model = str(self._model_combo.currentData() or copilot.MODEL)
        self._sync_slot_display()
        self._schedule_save_settings()
        if self._worker is not None and self._worker.isRunning():
            self._restart_after_stop = True
            self.stop_listening()

    def _on_model_changed(self, active_model: str) -> None:
        self._active_slot_model = active_model
        idx = self._model_combo.findData(active_model)
        if idx < 0:
            self._model_combo.blockSignals(True)
            self._model_combo.addItem(active_model, active_model)
            idx = self._model_combo.findData(active_model)
            self._model_combo.blockSignals(False)
        if idx >= 0 and idx != self._model_combo.currentIndex():
            self._model_combo.blockSignals(True)
            self._model_combo.setCurrentIndex(idx)
            self._model_combo.blockSignals(False)
        self._sync_slot_display()

    def _float_target_rect(self) -> tuple[int, int, int, int, bool]:
        """Compute balanced top-center rect, reusing saved coords if still visible on a screen."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
        else:
            from PyQt6.QtCore import QRect

            avail = QRect(0, 0, 1920, 1080)
        w = min(1040, max(620, int(avail.width() * 0.54)))
        h = min(400, max(290, int(avail.height() * 0.36)))
        used_saved = False
        sx, sy = self._settings.float_x, self._settings.float_y
        if sx is not None and sy is not None:
            for scr in QApplication.screens():
                ag = scr.availableGeometry()
                if ag.left() - 20 <= sx <= ag.right() - 120 and ag.top() - 20 <= sy <= ag.bottom() - 80:
                    return sx, sy, w, h, True
        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + 12
        return x, y, w, h, used_saved

    def _apply_pending_kwin_state(self) -> None:
        if self._pending_kwin_args is None:
            return
        keep_above, top_center, fw, fh, pill_offset = self._pending_kwin_args
        if self._float_locked and self._unlock_pill is not None and self._unlock_pill.isVisible():
            rel = self._float_lock_btn.mapTo(self, QPoint(-1, -1))
            pill_offset = (rel.x(), rel.y(), self._unlock_pill.width(), self._unlock_pill.height())
        _apply_kwin_window_state(
            keep_above,
            top_center=top_center,
            width=fw,
            height=fh,
            top_margin=12,
            unlock_pill_offset=pill_offset,
        )

    def set_view_mode(self, mode: str) -> None:
        if mode not in ("normal", "pinned", "float") or mode == self._view_mode:
            return
        if self._splash is not None:
            self._dismiss_splash_immediately()
        prev_mode = self._view_mode
        if prev_mode == "normal":
            self._saved_normal_geometry = self.geometry()

        self._in_view_mode_switch = True
        try:
            self._view_mode = mode
            self._is_pinned = mode == "pinned"
            self._is_floating = mode == "float"
            keep_above = mode in ("pinned", "float")
            used_saved_float = False
            fw, fh = 0, 0

            if mode != "float" and self._float_locked:
                self._float_locked = False
                if self._unlock_pill is not None:
                    self._unlock_pill.hide()
                self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, False)

            if mode == "float":
                self._sidebar.hide()
                self._pinned_header.hide()
                self._float_header.show()
                self._action_dock.hide()
                self._feed_host_hbox.setContentsMargins(14, 8, 14, 8)
                self._feed_layout.setSpacing(10)
                self._error_outer_layout.setContentsMargins(14, 10, 14, 0)
                self._idle_title.setText("Float bar ready — click Start to listen.")
                self._idle_sub.setText("Press Space anytime to pause & get fresh cues.")
                self.setMinimumSize(560, 220)
                self._cue_column.setMaximumWidth(1040)
                fx, fy, fw, fh, used_saved_float = self._float_target_rect()
                self.resize(fw, fh)
                self.move(fx, fy)
                self._adapt_float_header_width()
            elif mode == "pinned":
                self._sidebar.hide()
                self._float_header.hide()
                self._pinned_header.show()
                self._action_dock.show()
                self._action_dock.set_pinned(True)
                self._feed_host_hbox.setContentsMargins(16, 16, 16, 16)
                self._feed_layout.setSpacing(12)
                self._error_outer_layout.setContentsMargins(16, 12, 16, 0)
                self._idle_title.setText("Press Start, then join your call.")
                self._idle_sub.setText(
                    "Cues appear here while you listen. Space pauses and gets a fresh set."
                )
                self._cue_column.setMaximumWidth(880)
                self.setMinimumSize(360, 480)
                self.resize(420, 760)
            else:
                self._pinned_header.hide()
                self._float_header.hide()
                self._sidebar.show()
                self._action_dock.show()
                self._action_dock.set_pinned(False)
                self._feed_host_hbox.setContentsMargins(32, 24, 32, 24)
                self._feed_layout.setSpacing(16)
                self._error_outer_layout.setContentsMargins(32, 20, 32, 0)
                self._idle_title.setText("Press Start, then join your call.")
                self._idle_sub.setText(
                    "Cues appear here while you listen. Space pauses and gets a fresh set."
                )
                self._cue_column.setMaximumWidth(880)
                self.setMinimumSize(720, 560)
                if self._saved_normal_geometry is not None:
                    self.setGeometry(self._saved_normal_geometry)
                else:
                    self.resize(1180, 860)

            self._apply_assist_metrics()
            self._pin_pill.set_state(
                self._is_pinned, self._theme["text3"], self._theme["ink"], self._theme["on_ink"]
            )
            self._float_pill.set_state(
                self._is_floating, self._theme["text3"], self._theme["ink"], self._theme["on_ink"]
            )
            for card in self._cards:
                card.set_view_mode(mode)
            self._apply_theme()
            self._sync_retry_display()
            self._sync_tray_menu()

            # Toggle frameless window hint when entering/leaving Float mode.
            # Keep WA_TranslucentBackground enabled so the Wayland ARGB surface persists;
            # RoundedPanelWidget fills solidly in normal/pinned modes.
            want_frameless = mode == "float"
            curr_frameless = bool(self.windowFlags() & Qt.WindowType.FramelessWindowHint)
            was_visible = self.isVisible()
            use_kwin = _kwin_available()

            if want_frameless != curr_frameless:
                self.setWindowFlag(Qt.WindowType.FramelessWindowHint, want_frameless)
                if not use_kwin:
                    self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, keep_above)
                if was_visible:
                    self.show()
            elif not use_kwin:
                self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, keep_above)
                if was_visible:
                    self.show()

            if use_kwin:
                self._kwin_timer.stop()
                self._kwin_retry_timer.stop()
                if mode == "float":
                    self._pending_kwin_args = (True, not used_saved_float, fw, fh, None)
                else:
                    self._pending_kwin_args = (keep_above, False, None, None, None)
                self._kwin_timer.start(80)
                self._kwin_retry_timer.start(260)

            self._sync_capture_exclusion()
            self._schedule_save_settings()
        finally:
            self._in_view_mode_switch = False

        QTimer.singleShot(0, self._refresh_card_geometries)
        QTimer.singleShot(0, self._reposition_fade)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _refresh_card_geometries(self) -> None:
        for card in self._cards:
            card.refresh_geometry()
        if self._feed_layout is not None:
            self._feed_layout.invalidate()
            self._feed_layout.activate()
        self._cue_column.updateGeometry()
        self._feed_host.updateGeometry()

    def set_pinned(self, pinned: bool) -> None:
        self.set_view_mode("pinned" if pinned else "normal")

    def set_floating(self, floating: bool) -> None:
        self.set_view_mode("float" if floating else "normal")

    def adjust_font_size(self, delta: int) -> None:
        new_pt = max(MIN_BASE_PT, min(MAX_BASE_PT, self._base_pt + delta))
        if new_pt == self._base_pt:
            return
        self._base_pt = new_pt
        self._font_val_lbl.setText(str(self._base_pt))
        for card in self._cards:
            card.set_base_pt(self._base_pt)
        self._apply_assist_metrics()
        self._schedule_save_settings()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def clear_cards(self) -> None:
        for card in self._cards:
            card.hide()
            self._feed_layout.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self._active_card = None
        self._hide_bridge_card()
        self._sync_ui_state()

    def _show_error(self, message: str) -> None:
        clean_msg = message if message.startswith("Error:") else f"Error: {message}"
        self._error_text.setText(clean_msg)
        self._error_wrap.show()
        self._state = "error"
        self._status_tooltip = clean_msg
        self._sync_ui_state()

    def _clear_error(self) -> None:
        self._error_wrap.hide()

    def _on_main_action_clicked(self) -> None:
        if self._state in ("listening", "paused"):
            self.toggle_pause_and_cue()
        elif self._state in ("idle", "error"):
            self.start_listening()

    def start_listening(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        self._clear_error()
        api_keys = copilot.load_api_keys()
        if not api_keys:
            self._show_error(
                "GEMINI_API_KEY is not set. Add it to .env in the Tele-P folder or export it before launching."
            )
            return

        monitor_source = self._source_combo.currentData()
        if not monitor_source:
            self._refresh_monitors(select_default=True)
            monitor_source = self._source_combo.currentData()
        if not monitor_source:
            self._show_error("No system audio output loopback/monitor device found.")
            return

        self._state = "connecting"
        self._status_tooltip = "Connecting…"
        self._retry_notice_text = ""
        self._call_remaining_sec = self._call_minutes * 60
        selected_model = str(self._model_combo.currentData() or copilot.MODEL)
        self._active_slot_model = selected_model
        self._active_slot_key = api_keys[0][0]
        if self._call_mode == "babel":
            if self._cue_trigger == "auto" and self._babel_stage not in ("open", "my_part", "extend"):
                self._babel_stage = "auto"
            elif self._cue_trigger == "manual" and self._babel_stage not in ("open", "my_part", "extend"):
                self._babel_stage = self._default_babel_stage()
            self._sync_babel_stage_buttons()
        self._sync_ui_state()

        worker = CopilotWorker(
            api_keys=api_keys,
            monitor_source=monitor_source,
            model=selected_model,
            language=self._language,
            tone=self._tone,
            pronoun=self._pronoun,
            topic=app_settings.sanitize_topic(self._topic),
            call_mode=self._call_mode,
            custom_prompt=app_settings.sanitize_custom_prompt(self._custom_prompt),
            cue_trigger=self._cue_trigger,
            babel_stage=(self._babel_stage if self._call_mode == "babel" else "auto"),
            parent=self,
        )
        worker.status_changed.connect(self._on_status_changed)
        worker.chunk_received.connect(self._on_chunk_received)
        worker.turn_completed.connect(self._on_turn_completed)
        worker.audio_level.connect(self._on_audio_level)
        worker.pause_changed.connect(self._on_pause_changed)
        worker.model_changed.connect(self._on_model_changed)
        worker.slot_changed.connect(self._on_slot_changed)
        worker.retry_notice.connect(self._on_retry_notice)
        worker.error_occurred.connect(self._on_worker_error)
        worker.session_stopped.connect(self._on_worker_stopped)
        self._worker = worker
        worker.start()

    def stop_listening(self) -> None:
        if self._worker is None:
            return
        self._worker.request_stop()

    def toggle_pause_and_cue(self) -> None:
        """Space / Pause key toggles Pause & Get Cues <-> Continue during an active session."""
        if self._worker is None or not self._worker.isRunning():
            return
        if self._state not in ("listening", "paused"):
            return
        self._worker.request_toggle_pause()

    def _on_status_changed(self, state: str, message: str) -> None:
        self._status_tooltip = message
        if state in ("connecting", "listening", "paused", "error"):
            self._state = state
            if state == "listening":
                self._retry_notice_text = ""
        else:
            self._state = "idle"
        self._sync_ui_state()

    def _on_pause_changed(self, paused: bool) -> None:
        self._is_paused = paused
        self._state = "paused" if paused else "listening"
        if paused:
            self._level_meter.set_value(0.0)
            if self._reading_highlight and self._cards:
                self._cards[-1].set_highlight_index(0)
        else:
            for card in self._cards:
                card.set_highlight_index(-1)
        self._sync_ui_state()

    def add_demo_card(self, text: str, timestamp: str | None = None, finished: bool = True) -> CueCard:
        """Helper for deterministic visual/SQA verification."""
        self._on_chunk_received(text, timestamp=timestamp)
        card = self._active_card
        assert card is not None
        if finished:
            self._on_turn_completed(False)
        return card

    def _on_chunk_received(self, chunk: str, timestamp: str | None = None) -> None:
        if not chunk:
            return
        if self._active_card is None:
            for existing in self._cards:
                existing.set_newest(False)

            card = CueCard(
                fonts=self._fonts,
                theme=self._theme,
                base_pt=self._base_pt,
                view_mode=self._view_mode,
                timestamp=timestamp,
                language=self._language,
                call_mode=self._call_mode,
                float_opacity=self._float_opacity,
                parent=self._cue_column,
            )
            card.refine_requested.connect(self._on_refine_requested)
            card._point_label.installEventFilter(self)
            # Spec: newest cue sits at the bottom in full contrast.
            self._feed_layout.addWidget(card)
            self._cards.append(card)
            self._active_card = card

            while len(self._cards) > MAX_HISTORY_CARDS:
                oldest = self._cards.pop(0)
                oldest.hide()
                self._feed_layout.removeWidget(oldest)
                oldest.setParent(None)
                oldest.deleteLater()

            self._sync_ui_state()

        self._active_card.append_chunk(chunk)
        self._follow_bottom = True
        self._push_companion_state()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _on_scroll_range_changed(self, _min: int, max_val: int) -> None:
        if self._follow_bottom:
            self._scroll.verticalScrollBar().setValue(max_val)

    def _on_scroll_value_changed(self, value: int) -> None:
        sb = self._scroll.verticalScrollBar()
        self._follow_bottom = (sb.maximum() - value) <= 24

    def _scroll_to_bottom(self) -> None:
        self._follow_bottom = True
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_turn_completed(self, _interrupted: bool) -> None:
        self._active_card = None
        self._push_companion_state()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _on_audio_level(self, level: float) -> None:
        self._level_meter.set_value(level)
        if self._turn_radar and self._state == "listening":
            was_ready = self._radar_chip.is_active
            state = self._turn_detector.feed(level, time.monotonic())
            is_ready = state == "ready"
            self._radar_chip.set_active(is_ready)
            if is_ready != was_ready:
                self._push_companion_state()

    def _on_worker_error(self, message: str) -> None:
        self._show_error(message)

    def _on_worker_stopped(self) -> None:
        self._level_meter.set_value(0.0)
        self._is_paused = False
        self._retry_notice_text = ""
        self._active_card = None
        self._worker = None
        self._call_timer.stop()
        self._pacing_timer.stop()
        for card in self._cards:
            card.set_highlight_index(-1)
        if not self._error_wrap.isVisible():
            self._state = "idle"
            self._status_tooltip = "Idle"
        self._sync_ui_state()

        if self._restart_after_stop:
            self._restart_after_stop = False
            self.start_listening()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._restart_after_stop = False
        self._call_timer.stop()
        self._pacing_timer.stop()
        self._bridge_hide_timer.stop()
        self._stop_phone_view()
        self._radar_chip.set_active(False)
        self._flush_settings()
        if self._splash is not None:
            self._dismiss_splash_immediately()
        if self._preflight_worker is not None and self._preflight_worker.isRunning():
            self._preflight_worker.wait(1500)
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(3000)
        if self._tray is not None:
            self._tray.hide()
        if self._unlock_pill is not None:
            self._unlock_pill.close()
            self._unlock_pill = None
        super().closeEvent(event)


# Backwards-compatible alias for tests
BabelCopilotWindow = TelePWindow


def main() -> None:
    if sys.platform == "win32":
        with suppress(Exception):
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "TeleP.BanglaTeleprompter"
            )
    app = QApplication(sys.argv)
    app.setApplicationName("Tele-P")
    app.setDesktopFileName("tele-p")
    if os.path.isfile(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))

    fonts = load_bundled_fonts()
    app.setFont(QFont(fonts["ui"], 10))

    pid_path = get_pid_file_path()
    with suppress(OSError):
        with open(pid_path, "w", encoding="utf-8") as fh:
            fh.write(f"{os.getpid()}\n")

    window = TelePWindow(fonts=fonts)
    window.show()

    # Async-signal-safe handlers: Ctrl+C quits cleanly; SIGUSR1 toggles Pause/Continue; SIGUSR2 panic-hides.
    pending_toggle = [False]
    pending_panic = [False]

    def _on_sigusr1(_signum: int, _frame: object) -> None:
        pending_toggle[0] = True

    def _on_sigusr2(_signum: int, _frame: object) -> None:
        pending_panic[0] = True

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _on_sigusr1)
    if hasattr(signal, "SIGUSR2"):
        signal.signal(signal.SIGUSR2, _on_sigusr2)

    sig_timer = QTimer()
    sig_timer.start(80)

    def _poll_signals() -> None:
        if pending_toggle[0]:
            pending_toggle[0] = False
            window.toggle_pause_and_cue()
        if pending_panic[0]:
            pending_panic[0] = False
            window.panic_toggle_visibility()

    sig_timer.timeout.connect(_poll_signals)

    win_hotkey: _WindowsHotkeyListener | None = None
    if sys.platform == "win32":
        win_hotkey = _WindowsHotkeyListener(lambda: pending_toggle.__setitem__(0, True))
        win_hotkey.start()

    try:
        exit_code = app.exec()
    finally:
        if win_hotkey is not None:
            win_hotkey.stop()
        with suppress(OSError):
            if os.path.exists(pid_path):
                with open(pid_path, "r", encoding="utf-8") as fh:
                    if fh.read().strip() == str(os.getpid()):
                        os.remove(pid_path)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
