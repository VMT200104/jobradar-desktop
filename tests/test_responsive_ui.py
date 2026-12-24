"""Responsive layout & breakpoint tests across compact (760px) and wide (1400px) viewports."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QBoxLayout, QPushButton, QWidget

from core.db import DBConfig
from ui.main_window import MainWindow
from ui.widgets import FlowLayout


def _get_app():
    return QApplication.instance() or QApplication([])


def _sample_jobs():
    return [
        {
            "id": 1,
            "source": "itviec",
            "sources": ["itviec"],
            "title": "Automation QA QC Test Principal/Lead (SDET, AI)",
            "company": "MONEY FORWARD VIETNAM CO.,LTD",
            "role": "QA/QC",
            "location": "Tòa nhà E.Town Central, Số 11 Đoàn Văn Bơ, Ho Chi Minh",
            "work_mode": "Hybrid",
            "experience_summary": "7+ years",
            "level": "Lead/Manager",
            "salary": "Sign in to view salary",
            "skills": ["Playwright", "CI/CD", "AI", "Python"],
            "posted": "Posted 1 day ago",
            "description": "RESPONSIBILITIES\nLead QA strategy with Playwright and CI/CD.",
            "requirements": "REQUIREMENTS\n7+ years in QA, hands-on Playwright, Python.",
            "url": "https://itviec.com/it-jobs/qa-1",
            "is_applied": 0,
            "app_status": "saved",
            "app_notes": "",
        },
        {
            "id": 2,
            "source": "itviec",
            "sources": ["itviec"],
            "title": "Middle Software Tester (Manual & API)",
            "company": "Motorist Pte Ltd",
            "role": "QA/QC",
            "location": "258 Nam Kỳ Khởi Nghĩa, Ho Chi Minh",
            "work_mode": "At office",
            "experience_summary": "3+ years",
            "level": "Middle",
            "salary": "Sign in to view salary",
            "skills": ["Postman", "Playwright", "SQL"],
            "posted": "Posted 3 days ago",
            "description": "Test web, mobile and REST APIs.",
            "requirements": "3+ years of software testing with Postman and SQL.",
            "url": "https://itviec.com/it-jobs/qa-2",
            "is_applied": 1,
            "app_status": "interview",
            "app_notes": "PV vòng 1",
        },
    ]


def test_flow_layout_wraps_into_more_rows_when_narrow():
    _get_app()
    container = QWidget()
    flow = FlowLayout(container, margin=4, h_spacing=6, v_spacing=6)
    for i in range(8):
        btn = QPushButton(f"Filter Control {i}")
        btn.setMinimumWidth(120)
        flow.addWidget(btn)

    h_wide = flow.heightForWidth(1200)
    h_narrow = flow.heightForWidth(320)
    assert h_narrow > h_wide


def test_main_window_adapts_between_wide_and_compact_breakpoints():
    app = _get_app()
    fake_db = MagicMock()
    fake_db.config = DBConfig()
    fake_db.query_jobs.return_value = _sample_jobs()
    fake_db.get_job_links.return_value = [{"source": "itviec", "url": "https://itviec.com/it-jobs/qa-1"}]
    fake_db.get_all_settings.return_value = {}

    win = MainWindow(db=fake_db, auto_load=True)
    win.show()

    # 1. Wide desktop viewport (1400x840)
    win.resize(1400, 840)
    app.processEvents()
    assert win.root_layout.direction() == QBoxLayout.Direction.LeftToRight
    assert win.nav_layout.direction() == QBoxLayout.Direction.TopToBottom
    assert win.job_list_page.splitter.orientation() == Qt.Orientation.Horizontal

    win.switch_page(1)
    app.processEvents()
    assert win.stats_page._kpi_cols == 4
    assert win.stats_page.splitter.orientation() == Qt.Orientation.Horizontal

    # 2. Compact / half-screen viewport (760x640)
    win.switch_page(0)
    win.resize(760, 640)
    app.processEvents()
    assert win.root_layout.direction() == QBoxLayout.Direction.TopToBottom
    assert win.nav_layout.direction() == QBoxLayout.Direction.LeftToRight
    assert win.job_list_page.splitter.orientation() == Qt.Orientation.Vertical

    win.switch_page(1)
    app.processEvents()
    assert win.stats_page._kpi_cols == 2
    assert win.stats_page.splitter.orientation() == Qt.Orientation.Vertical

    win.close()
