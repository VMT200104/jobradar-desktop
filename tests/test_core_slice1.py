"""Unit tests for Slice 1: roles, normalizer, and MySQL DB repository logic."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from core.db import DBConfig, JobRadarDB, SCHEMA_STATEMENTS
from core.normalizer import (
    classify_level,
    make_dedup_key,
    normalize_job,
    normalize_location,
    parse_salary,
)
from core.roles import ROLE_NAMES, classify_role, get_itviec_slug


def test_eight_it_roles_defined():
    assert len(ROLE_NAMES) == 8
    assert ROLE_NAMES == [
        "QA/QC",
        "BA/PM",
        "Fullstack",
        "Mobile",
        "Data",
        "DevOps",
        "Frontend",
        "Backend",
    ]
    assert get_itviec_slug("QA/QC") == "qa-qc"
    assert get_itviec_slug("BA/PM") == "business-analyst"


def test_role_classification_prioritizes_title_over_secondary_tags():
    # Real-world ITviec case: BA/PM tagged with QA QC should classify as BA/PM
    assert classify_role("Associate Product Manager", ["QA QC", "Product Management"], fallback_role="QA/QC") == "BA/PM"
    assert classify_role("Business Analyst (Travel Tech)", ["Tester", "QA QC", "Agile"], fallback_role="QA/QC") == "BA/PM"
    assert classify_role("Automation QA QC Test Principal/Lead (SDET, AI)", ["Playwright"], fallback_role="QA/QC") == "QA/QC"
    assert classify_role("Senior Backend Engineer (Python)", ["Python", "SQL"]) == "Backend"


def test_normalize_location_hcmc_and_hanoi_prefix():
    is_hcmc, dist = normalize_location(
        "Tòa nhà E.Town Central, Số 11 Đoàn Văn Bơ, Xom Chieu, Ho Chi Minh",
        "Automation QA QC Test Principal/Lead",
    )
    assert is_hcmc is True
    assert dist == "Xom Chieu"

    # Multi-office company with explicit [Hanoi] title prefix -> NOT HCMC
    is_hcmc_hn, dist_hn = normalize_location(
        "54A Nguyễn Chí Thanh, Ha Noi | 11 Đoàn Văn Bơ, Ho Chi Minh",
        "[Hanoi] Lead/ Principal QA Engineer(Manual, AI)",
    )
    assert is_hcmc_hn is False
    assert dist_hn == ""


def test_dedup_key_normalizes_company_suffixes_and_title_prefix():
    k1 = make_dedup_key("Senior QA Engineer", "MONEY FORWARD VIETNAM CO.,LTD")
    k2 = make_dedup_key("[HCM] Senior QA Engineer!", "Money Forward")
    assert k1 == k2


def test_parse_salary_and_level():
    assert parse_salary("Sign in to view salary") == (None, None)
    assert parse_salary("1,500 - 2,500 USD") == (1500, 2500)
    assert parse_salary("Up to 2000 USD") == (None, 2000)

    assert classify_level("Senior QA Manager", "7+ years") == "Lead/Manager"
    assert classify_level("Middle Software Tester", "3+ years") == "Middle"
    assert classify_level("Fresher/Junior Manual Tester", "Fresher / Junior") == "Junior"


def test_normalize_job_complete_payload():
    raw = {
        "source": "ITviec",
        "slug": "qa-engineer-123",
        "title": "Middle Software Tester (Manual Tester, QA QC)",
        "company": "Motorist Pte Ltd",
        "location": "258 Nam Kỳ Khởi Nghĩa, Xuan Hoa, Ho Chi Minh",
        "work_mode": "At office",
        "salary": "Sign in to view salary",
        "skills": ["Tester", "Postman", "Playwright"],
        "posted": "Posted 2 days ago",
        "description": "Test web and mobile apps.",
        "requirements": "3+ years of hands-on software testing.",
        "url": "https://itviec.com/it-jobs/qa-engineer-123",
    }
    norm = normalize_job(raw, requested_role="QA/QC")
    assert norm["source"] == "itviec"
    assert norm["role"] == "QA/QC"
    assert norm["is_hcmc"] == 1
    assert norm["district"] == "Xuan Hoa"
    assert norm["work_mode"] == "At office"
    assert norm["experience_summary"] == "3+ years"
    assert norm["level"] == "Middle"
    assert len(norm["dedup_key"]) == 40


def test_schema_has_six_tables():
    assert len(SCHEMA_STATEMENTS) == 6
    joined = "\n".join(SCHEMA_STATEMENTS)
    for table in ("jobs", "job_source_links", "applications", "application_history", "settings", "scan_logs"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in joined


def test_upsert_job_merges_cross_source_duplicate():
    db = JobRadarDB(DBConfig())
    fake_cursor = MagicMock()
    # 1st fetchone: URL not in job_source_links -> None
    # 2nd fetchone: dedup_key matches existing ITviec job
    fake_cursor.fetchone.side_effect = [
        None,
        {
            "id": 42,
            "sources_json": '["itviec"]',
            "description": "Short JD",
            "requirements": "Short Req",
            "salary_min": None,
            "salary_max": None,
            "salary_raw": "Sign in to view salary",
        },
    ]

    fake_conn = MagicMock()
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    @contextmanager
    def fake_connection(include_db=True):
        yield fake_conn

    db.connection = fake_connection  # type: ignore[method-assign]

    topdev_job = normalize_job(
        {
            "source": "topdev",
            "title": "Middle Software Tester",
            "company": "Motorist Pte Ltd",
            "url": "https://topdev.vn/detail-jobs/middle-tester-999",
            "description": "Much longer and detailed job description from TopDev",
            "requirements": "3+ years of experience with Playwright and Postman",
            "salary": "1500 - 2200 USD",
            "location": "Ho Chi Minh",
            "skills": ["Playwright", "Postman"],
        }
    )

    job_id, is_new = db.upsert_job(topdev_job)
    assert job_id == 42
    assert is_new is False
    # Verify UPDATE jobs merged sources_json & richer salary/JD, and INSERT IGNORE into job_source_links
    executed_sql = [call.args[0] for call in fake_cursor.execute.call_args_list]
    assert any("UPDATE jobs" in s for s in executed_sql)
    assert any("INSERT IGNORE INTO job_source_links" in s for s in executed_sql)
