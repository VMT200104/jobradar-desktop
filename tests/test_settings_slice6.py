"""Unit & UI tests for Slice 6: persistent Settings screen."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.db import DBConfig
from ui.main_window import MainWindow


def test_settings_save_persists_and_applies_to_job_list():
    QApplication.instance() or QApplication([])
    fake_db = MagicMock()
    fake_db.config = DBConfig()
    fake_db.query_jobs.return_value = []
    fake_db.get_all_settings.return_value = {
        "default_role": "Backend",
        "default_max_pages": "3",
        "daily_scan_time": "09:15",
    }

    win = MainWindow(db=fake_db, auto_load=True)
    assert win.job_list_page.cmb_scan_role.currentText() == "Backend"
    assert win.job_list_page.cmb_scan_pages.currentData() == 3

    win.switch_page(2)
    win.settings_page.cmb_default_role.setCurrentText("QA/QC")
    win.settings_page.save_settings()

    fake_db.set_setting.assert_any_call("default_role", "QA/QC")
    assert win.job_list_page.cmb_scan_role.currentText() == "QA/QC"
    win.close()
