"""Tests for Fluent 2 theme system: Light, Dark, High-Contrast, Status Bar & live token updates."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.db import DBConfig
from tests.test_responsive_ui import _sample_jobs
from ui.fluent.theme import ThemeMode
from ui.fluent_setup import create_theme_manager
from ui.main_window import MainWindow


def test_fluent_light_dark_high_contrast_and_live_updates():
    app = QApplication.instance() or QApplication([])
    mgr = create_theme_manager(app, mode=ThemeMode.LIGHT, force_new=True)

    fake_db = MagicMock()
    fake_db.config = DBConfig()
    fake_db.query_jobs.return_value = _sample_jobs()
    fake_db.get_job_links.return_value = [{"source": "itviec", "url": "https://itviec.com/it-jobs/qa-1"}]
    fake_db.get_all_settings.return_value = {}

    win = MainWindow(db=fake_db, theme_manager=mgr, auto_load=True)
    assert not win.windowIcon().isNull()
    assert not win.lbl_logo.pixmap().isNull()
    assert win.btn_theme_toggle.text() == "Chế độ tối"

    win.job_list_page.table.selectRow(0)
    app.processEvents()

    light_brand = mgr.current_theme.aliases["brand_foreground"]
    assert light_brand in win.job_list_page.detail_panel.browser.toHtml().lower()

    # Click Light/Dark toggle button -> switches directly to Dark mode & updates icon/text/HTML
    win.btn_theme_toggle.click()
    assert mgr.mode == ThemeMode.DARK
    assert win.btn_theme_toggle.text() == "Chế độ sáng"
    dark_brand = mgr.current_theme.aliases["brand_foreground"]
    assert dark_brand != light_brand
    assert dark_brand in win.job_list_page.detail_panel.browser.toHtml().lower()

    # Click again -> switches right back to Light mode
    win.btn_theme_toggle.click()
    assert mgr.mode == ThemeMode.LIGHT
    assert win.btn_theme_toggle.text() == "Chế độ tối"

    # Switch to Dark mode via Status Bar toggle -> Matplotlib updates dynamically
    win._cycle_theme_mode()
    assert mgr.mode == ThemeMode.DARK

    # Verify Stats Matplotlib chart updates its facecolor to Dark card_background
    win.switch_page(1)
    app.processEvents()
    dark_bg = mgr.current_theme.aliases["card_background"]
    assert win.stats_page.figure.patch.get_facecolor()[:3] != (1.0, 1.0, 1.0)
    assert dark_bg.startswith("#")

    # Verify High-Contrast mode applies cleanly
    mgr.set_mode(ThemeMode.HIGH_CONTRAST)
    assert mgr.mode == ThemeMode.HIGH_CONTRAST
    assert len(app.styleSheet()) > 10000

    # Restore Light mode
    mgr.set_mode(ThemeMode.LIGHT)
    win.close()
