"""Bootstrap helper for JobRadar's Fluent 2 ThemeManager (Light / Dark / System / High-Contrast)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import QApplication

from ui.fluent.theme import FluentThemeManager, ThemeMode
from ui.fluent.tokens import TokenRepository

SKILL_ROOT = Path(__file__).resolve().parent.parent / ".agents" / "skills" / "pyside6-fluent-ui"
RESOURCES_DIR = SKILL_ROOT / "resources"
QSS_TEMPLATE = Path(__file__).resolve().parent / "fluent" / "fluent.qss.in"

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
