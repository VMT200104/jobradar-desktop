"""End-to-end integration tests for Dual-DB SQLite zero-setup mode (all 6 tables)."""

from __future__ import annotations

from pathlib import Path

from core.applications import ApplicationManager
from core.db import DBConfig, JobRadarDB
from core.normalizer import normalize_job
from core.statistics import StatisticsService


def test_sqlite_end_to_end_full_workflow(tmp_path: Path):
    db_file = tmp_path / "jobradar_test.db"
    db = JobRadarDB(DBConfig(backend="sqlite", sqlite_path=str(db_file)))
    db.init_schema()
    assert db_file.exists()

    # 1. Insert ITviec job
    job1 = normalize_job(
        {
            "source": "itviec",
            "title": "Senior QA Engineer",
            "company": "Money Forward Vietnam Co., Ltd",
            "location": "11 Doan Van Bo, Xom Chieu, Ho Chi Minh",
            "work_mode": "Hybrid",
            "salary": "Sign in to view salary",
            "skills": ["Playwright", "Python", "SQL"],
            "posted": "Posted 1 day ago",
            "description": "Short JD",
            "requirements": "5+ years in QA automation.",
            "url": "https://itviec.com/it-jobs/senior-qa-mf",
        },
        requested_role="QA/QC",
    )
    job_id, is_new = db.upsert_job(job1)
    assert is_new is True
    assert job_id > 0

    # 2. Cross-source merge from TopDev (same dedup_key, richer salary & JD)
    job1_topdev = normalize_job(
        {
            "source": "topdev",
            "title": "[HCM] Senior QA Engineer",
            "company": "Money Forward",
            "location": "Ho Chi Minh",
            "work_mode": "Hybrid",
            "salary": "2,000 - 3,000 USD",
            "skills": ["Playwright", "Python"],
            "description": "Much more detailed job description from TopDev.",
            "requirements": "5+ years in QA automation with Playwright.",
            "url": "https://topdev.vn/detail-jobs/senior-qa-mf-999",
        },
        requested_role="QA/QC",
    )
    merged_id, merged_new = db.upsert_job(job1_topdev)
    assert merged_id == job_id
    assert merged_new is False

    links = db.get_job_links(job_id)
    assert len(links) == 2
    assert {l["source"] for l in links} == {"itviec", "topdev"}

    # 3. Query with filters (source, role, level, work_mode, skill_keyword, days)
    results = db.query_jobs(
        source="topdev",
        role="QA/QC",
        level="Senior",
        work_mode="Hybrid",
        skill_keyword="Playwright",
        applied_filter="not_applied",
        days=7,
    )
    assert len(results) == 1
    assert results[0]["salary_min"] == 2000
    assert results[0]["salary_max"] == 3000

    # 4. Application tracking & history
    app_mgr = ApplicationManager(db)
    app_mgr.toggle_applied(job_id, True)
    app_mgr.save_application(job_id, True, "interview", "PV vòng 1")
    history = app_mgr.get_history(job_id)
    assert len(history) == 2
    assert history[0]["new_status"] == "interview"

    # 5. Statistics
    stats, jobs_out = StatisticsService(db).get_dashboard_data(role="QA/QC")
    assert stats["total_jobs"] == 1
    assert stats["applied_count"] == 1
    assert stats["interview_count"] == 1
    assert len(jobs_out) == 1

    # 6. Settings & scan_logs
    db.set_setting("default_role", "QA/QC")
    db.set_setting("default_role", "Backend")
    assert db.get_setting("default_role") == "Backend"

    log_id = db.create_scan_log(["itviec"], ["QA/QC"])
    db.finish_scan_log(log_id, pages_scanned=1, total_found=1, total_new=1, status="completed")
