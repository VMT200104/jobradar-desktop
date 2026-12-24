"""Unit & UI drill-down tests for Slice 5: Top skills statistics."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.statistics import compute_market_stats
from ui.main_window import MainWindow


def test_compute_market_stats_aggregates_top_skills_and_kpis():
    jobs = [
        {"skills": ["Playwright", "Postman", "SQL"], "work_mode": "Hybrid", "level": "Senior", "is_applied": 1, "app_status": "interview"},
        {"skills": ["playwright", "API", "SQL"], "work_mode": "At office", "level": "Middle", "is_applied": 1, "app_status": "applied"},
        {"skills": ["Selenium", "Postman"], "work_mode": "Hybrid", "level": "Junior", "is_applied": 0, "app_status": "saved"},
    ]
    stats = compute_market_stats(jobs, top_n=5)
    assert stats["total_jobs"] == 3
    assert stats["applied_count"] == 2
    assert stats["interview_count"] == 1
    top_map = {item["skill"].lower(): (item["count"], item["pct"]) for item in stats["top_skills"]}
    assert top_map["playwright"] == (2, 66.7)
    assert top_map["postman"] == (2, 66.7)
    assert top_map["sql"] == (2, 66.7)


def test_stats_drilldown_switches_to_job_list_and_sets_skill_filter():
    app = QApplication.instance() or QApplication([])
    fake_db = MagicMock()
    fake_db.query_jobs.return_value = [
        {"id": 1, "source": "itviec", "sources": ["itviec"], "title": "QA", "company": "Co", "role": "QA/QC",
         "skills": ["Playwright", "SQL"], "work_mode": "Hybrid", "level": "Middle", "experience_summary": "3+ years",
         "is_applied": 0, "app_status": "saved", "posted": "1d", "url": "https://itviec.com/1"}
    ]
    fake_db.get_all_settings.return_value = {}

    win = MainWindow(db=fake_db, auto_load=True)
    win.switch_page(1)
    assert win.stack.currentIndex() == 1
    assert win.stats_page.table_skills.rowCount() == 2

    # Emit drill-down signal -> switches back to Job List with skill filter applied
    win.stats_page.skill_clicked.emit("Playwright", "QA/QC")
    assert win.stack.currentIndex() == 0
    assert win.job_list_page.txt_filter_skill.text() == "Playwright"
    assert win.job_list_page.cmb_filter_role.currentText() == "QA/QC"
    win.close()
