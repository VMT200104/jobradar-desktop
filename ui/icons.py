"""SVG app logo and theme-tinted Fluent icon helpers for JobRadar."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

from ui.fluent.theme import qcolor


def _resolve_assets_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "ui" / "assets"
    return Path(__file__).resolve().parent / "assets"


ASSETS_DIR = _resolve_assets_dir()
LOGO_PATH = ASSETS_DIR / "jobradar_logo.svg"
SUN_ICON_PATH = ASSETS_DIR / "sun.svg"
MOON_ICON_PATH = ASSETS_DIR / "moon.svg"


def load_app_logo_icon() -> QIcon:
    """Return the multi-resolution QIcon for the JobRadar desktop logo."""
    return QIcon(str(LOGO_PATH))


def load_app_logo_pixmap(size: int = 32) -> QPixmap:
    """Return a crisp vector-rendered QPixmap of the JobRadar logo."""
    return load_app_logo_icon().pixmap(QSize(size, size))


def load_tinted_svg_icon(svg_path: Path, color_value: str, size: int = 18) -> QIcon:
    """Render a monochrome SVG icon tinted with a semantic Fluent theme color."""
    base = QIcon(str(svg_path)).pixmap(QSize(size, size))
    if base.isNull():
        return QIcon()
    tinted = QPixmap(base.size())
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    painter.drawPixmap(0, 0, base)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), qcolor(color_value))
    painter.end()
    return QIcon(tinted)
