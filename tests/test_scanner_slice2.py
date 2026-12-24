"""Unit tests for Slice 2: multi-source plugin registry, scanner dedup, pagination & cancel."""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

import core.sources.itviec  # noqa: F401
from core.scanner import JobScanner
from core.sources.base import BaseJobSource, JobItem, SOURCE_REGISTRY, list_registered_sources, register_source


def test_itviec_registered_in_source_registry():
    assert "itviec" in SOURCE_REGISTRY
    registered = dict(list_registered_sources())
    assert registered["itviec"] == "ITviec"


def test_scanner_skips_known_urls_and_saves_new_jobs():
    @register_source
    class DummySource(BaseJobSource):
        source_id = "dummy_test"
        display_name = "Dummy"

        def crawl_role(self, role_name, max_pages=None, known_urls=None, cancel_event=None, on_known_url=None, fetch_details=True):
            known = known_urls or set()
            if "https://dummy.test/old-1" in known and on_known_url:
                on_known_url("https://dummy.test/old-1")
            new_job = JobItem(
                source="dummy_test",
                slug="new-1",
                title="Senior QA Engineer",
                company="Acme Corp",
                location="District 1, Ho Chi Minh",
                work_mode="Hybrid",
                salary="2000 USD",
                skills=["Playwright", "Python"],
                posted="Posted 1 day ago",
                description="Build automation tests.",
                requirements="3+ years experience.",
                url="https://dummy.test/new-1",
            )
            return [new_job], 2

    try:
        fake_db = MagicMock()
        fake_db.create_scan_log.return_value = 10
        fake_db.get_known_urls.return_value = {"https://dummy.test/old-1"}
        fake_db.upsert_job.return_value = (101, True)

        saved_events = []
        scanner = JobScanner(fake_db)
        summary = scanner.scan(
            source_ids=["dummy_test"],
            roles=["QA/QC"],
            max_pages=2,
            on_job_saved=lambda job, is_new: saved_events.append((job["id"], is_new)),
        )

        assert summary.pages_scanned == 2
        assert summary.total_new == 1
        assert summary.total_skipped_known == 1
        assert summary.cancelled is False
        fake_db.touch_source_url.assert_called_once_with("https://dummy.test/old-1")
        fake_db.upsert_job.assert_called_once()
        assert saved_events == [(101, True)]
        fake_db.finish_scan_log.assert_called_once()
        assert fake_db.finish_scan_log.call_args.kwargs["status"] == "completed"
    finally:
        SOURCE_REGISTRY.pop("dummy_test", None)


def test_scanner_respects_cancel_event():
    fake_db = MagicMock()
    fake_db.create_scan_log.return_value = 11
    fake_db.get_known_urls.return_value = set()

    cancel = threading.Event()
    cancel.set()

    scanner = JobScanner(fake_db)
    summary = scanner.scan(source_ids=["itviec"], roles=["QA/QC"], cancel_event=cancel)

    assert summary.cancelled is True
    assert summary.pages_scanned == 0
    assert fake_db.finish_scan_log.call_args.kwargs["status"] == "cancelled"
