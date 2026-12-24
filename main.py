"""Desktop entry point for JobRadar (Fluent 2 Light/Dark theme + MySQL 8.0)."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from ui.fluent_setup import create_theme_manager
from ui.icons import load_app_logo_icon
from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("JobRadar")
    app.setWindowIcon(load_app_logo_icon())
    theme_manager = create_theme_manager(app)
    window = MainWindow(theme_manager=theme_manager)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
