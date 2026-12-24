"""Tests for Slice 7: daily CLI scanner (scan.py) and QSS theme loading."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import scan
from core.db import DBConfig
from core.scanner import ScanSummary
from ui.main_window import MainWindow


def test_task_scheduler_command_uses_venv_python():
    cmd = scan.build_task_scheduler_command("09:00")
    assert "schtasks /Create" in cmd
    assert ".venv" in cmd
    assert "scan.py" in cmd
    assert "/ST 09:00" in cmd


def test_run_daily_scan_reads_settings_and_invokes_scanner():
    fake_db = MagicMock()
    fake_db.get_all_settings.return_value = {"default_role": "QA/QC", "default_max_pages": "1"}

    with patch("scan.JobScanner") as mock_scanner_cls:
        mock_scanner_cls.return_value.scan.return_value = ScanSummary(
            sources=["itviec"], roles=["QA/QC"], pages_scanned=1, total_found=20, total_new=5
        )
        rc = scan.run_daily_scan(db=fake_db)

    assert rc == 0
    mock_scanner_cls.return_value.scan.assert_called_once()
    kwargs = mock_scanner_cls.return_value.scan.call_args.kwargs
    assert kwargs["roles"] == ["QA/QC"]
    assert kwargs["max_pages"] == 1


def test_fluent_theme_qss_loads_on_qapplication():
    app = QApplication.instance() or QApplication([])
    assert Path("ui/fluent/fluent.qss.in").exists()

    fake_db = MagicMock()
    fake_db.config = DBConfig()
    fake_db.query_jobs.return_value = []
    fake_db.get_all_settings.return_value = {}

    win = MainWindow(db=fake_db, auto_load=False)
    assert len(app.styleSheet()) > 10000
    assert win.styleSheet() == ""  # Single generated application QSS, no local window override
    win.close()
