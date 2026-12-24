"""Unit tests for Slice 4: application tracking & status history logging."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

from core.applications import ApplicationManager
from core.db import DBConfig, JobRadarDB


def _make_mock_db(fetchone_values):
    db = JobRadarDB(DBConfig())
    cur = MagicMock()
    cur.fetchone.side_effect = fetchone_values
    cur.lastrowid = 7
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    @contextmanager
    def fake_conn(include_db=True):
        yield conn

    db.connection = fake_conn  # type: ignore[method-assign]
    return db, cur


def test_toggle_applied_inserts_application_and_history():
    db, cur = _make_mock_db([None])
    mgr = ApplicationManager(db)
    res = mgr.toggle_applied(job_id=15, is_applied=True)

    assert res["status"] == "applied"
    assert res["is_applied"] is True
    sqls = [c.args[0] for c in cur.execute.call_args_list]
    assert any("INSERT INTO applications" in s for s in sqls)
    assert any("INSERT INTO application_history" in s for s in sqls)


def test_save_application_logs_status_transition():
    db, cur = _make_mock_db([{"id": 7, "status": "applied", "applied_at": None}])
    mgr = ApplicationManager(db)
    res = mgr.save_application(job_id=15, is_applied=True, status="interview", notes="PV vòng 1 thứ 5")

    assert res["status"] == "interview"
    sqls = [c.args[0] for c in cur.execute.call_args_list]
    assert any("UPDATE applications" in s for s in sqls)
    assert any("INSERT INTO application_history" in s for s in sqls)
