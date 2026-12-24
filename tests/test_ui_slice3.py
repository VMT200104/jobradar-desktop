"""UI smoke & behavior tests for Slice 3 (runs headless via QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def _get_app():
    app = QApplication.instance()
    return app or QApplication([])


def test_main_window_loads_jobs_and_updates_detail_panel():
    _get_app()
    fake_db = MagicMock()
    fake_db.query_jobs.return_value = [
        {
            "id": 1,
            "source": "itviec",
            "sources": ["itviec"],
            "title": "Senior QA Engineer",
            "company": "Money Forward",
            "role": "QA/QC",
            "location": "11 Doan Van Bo, Ho Chi Minh",
            "work_mode": "Hybrid",
            "experience_summary": "3+ years",
            "level": "Senior",
            "salary": "Sign in to view salary",
            "skills": ["Playwright", "Python", "API"],
            "posted": "Posted 1 day ago",
            "description": "Build Playwright automation suite.",
            "requirements": "3+ years experience in QA.",
            "url": "https://itviec.com/it-jobs/senior-qa-1",
            "is_applied": 0,
            "app_status": "saved",
            "app_notes": "",
        }
    ]
    fake_db.get_job_links.return_value = [
        {"source": "itviec", "url": "https://itviec.com/it-jobs/senior-qa-1"}
    ]
    fake_db.get_all_settings.return_value = {}

    win = MainWindow(db=fake_db, auto_load=True)
    assert win.stack.currentIndex() == 0
    assert win.job_list_page.table.rowCount() == 1
    assert "itviec" in win.job_list_page._source_checkboxes

    # Select row 0 -> detail panel populates
    win.job_list_page.table.selectRow(0)
    assert win.job_list_page.detail_panel.lbl_title.text() == "Senior QA Engineer"
    assert win.job_list_page.detail_panel.chk_applied.isChecked() is False
    assert "Playwright" in win.job_list_page.detail_panel.browser.toHtml()
    win.close()
