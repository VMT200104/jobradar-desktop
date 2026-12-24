"""Bootstrap helper for JobRadar's Fluent 2 ThemeManager (Light / Dark / System / High-Contrast)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import QApplication

from ui.fluent.theme import FluentThemeManager, ThemeMode
from ui.fluent.tokens import TokenRepository


def _resolve_resource_paths() -> tuple[Path, Path]:
    """Resolve Fluent 2 token root and QSS template for both dev and PyInstaller frozen builds."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        return meipass / "fluent_skill", meipass / "ui" / "fluent" / "fluent.qss.in"
    skill_root = Path(__file__).resolve().parent.parent / ".agents" / "skills" / "pyside6-fluent-ui"
    qss_template = Path(__file__).resolve().parent / "fluent" / "fluent.qss.in"
    return skill_root, qss_template


SKILL_ROOT, QSS_TEMPLATE = _resolve_resource_paths()
RESOURCES_DIR = SKILL_ROOT / "resources"

_ACTIVE_MANAGER: Optional[FluentThemeManager] = None


def create_theme_manager(
    app: QApplication,
    mode: ThemeMode | str = ThemeMode.SYSTEM,
    *,
    force_new: bool = False,
) -> FluentThemeManager:
    """Create (or reuse) the application-wide FluentThemeManager backed by official Fluent 2 tokens."""
    global _ACTIVE_MANAGER
    if _ACTIVE_MANAGER is not None and not force_new:
        return _ACTIVE_MANAGER

    repo = TokenRepository.from_skill_root(SKILL_ROOT)
    resolved_mode = mode if isinstance(mode, ThemeMode) else ThemeMode(mode)
    manager = FluentThemeManager(
        app,
        repo,
        mode=resolved_mode,
        qss_template=QSS_TEMPLATE,
    )
    manager.apply()
    _ACTIVE_MANAGER = manager
    return manager


def get_theme_manager(app: Optional[QApplication] = None) -> FluentThemeManager:
    """Return the active FluentThemeManager, bootstrapping it if needed."""
    global _ACTIVE_MANAGER
    if _ACTIVE_MANAGER is not None:
        return _ACTIVE_MANAGER
    qt_app = app or QApplication.instance()
    if not isinstance(qt_app, QApplication):
        raise RuntimeError("QApplication must exist before creating FluentThemeManager.")
    return create_theme_manager(qt_app)
