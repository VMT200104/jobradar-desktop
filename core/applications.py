"""Application tracking & status history persistence (pure PyMySQL)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from core.db import JobRadarDB

VALID_STATUSES = ("saved", "applied", "interview", "offer", "rejected")


class ApplicationManager:
    """Manages job application checkboxes, statuses, notes, and history logs."""

    def __init__(self, db: JobRadarDB) -> None:
        self.db = db

    def toggle_applied(self, job_id: int, is_applied: bool) -> dict[str, Any]:
        """Toggle the 'Đã nộp' checkbox from the job list table."""
        now = datetime.now()
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, is_applied, status, applied_at, notes FROM applications WHERE job_id = %s LIMIT 1",
                    (job_id,),
                )
                row = cur.fetchone()

                if row is None:
                    new_status = "applied" if is_applied else "saved"
                    applied_at = now if is_applied else None
                    cur.execute(
                        """
                        INSERT INTO applications (job_id, is_applied, applied_at, status, notes)
                        VALUES (%s, %s, %s, %s, '')
                        """,
                        (job_id, int(is_applied), applied_at, new_status),
                    )
                    app_id = int(cur.lastrowid)
                    cur.execute(
                        """
                        INSERT INTO application_history (application_id, old_status, new_status, note, changed_at)
                        VALUES (%s, '', %s, %s, %s)
                        """,
                        (app_id, new_status, "Đánh dấu từ danh sách job", now),
                    )
                    return {"id": app_id, "job_id": job_id, "is_applied": is_applied, "status": new_status}

                app_id = int(row["id"])
                old_status = str(row["status"] or "saved")
                new_status = old_status
                if is_applied and old_status == "saved":
                    new_status = "applied"
                elif not is_applied and old_status == "applied":
                    new_status = "saved"

                applied_at = row["applied_at"] or (now if is_applied else None)
                if not is_applied:
                    applied_at = None

                cur.execute(
                    """
                    UPDATE applications
                    SET is_applied = %s, applied_at = %s, status = %s
                    WHERE id = %s
                    """,
                    (int(is_applied), applied_at, new_status, app_id),
                )
                if new_status != old_status:
                    cur.execute(
                        """
                        INSERT INTO application_history (application_id, old_status, new_status, note, changed_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (app_id, old_status, new_status, "Cập nhật tick Đã nộp", now),
                    )
                return {"id": app_id, "job_id": job_id, "is_applied": is_applied, "status": new_status}

    def save_application(
        self,
        job_id: int,
        is_applied: bool,
        status: str,
        notes: str = "",
        follow_up_date: Optional[str] = None,
    ) -> dict[str, Any]:
        """Save full application state from the detail panel and record status history."""
        clean_status = status if status in VALID_STATUSES else "saved"
        if clean_status in ("applied", "interview", "offer", "rejected"):
            is_applied = True

        now = datetime.now()
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, status, applied_at FROM applications WHERE job_id = %s LIMIT 1",
                    (job_id,),
                )
                row = cur.fetchone()

                if row is None:
                    applied_at = now if is_applied else None
                    cur.execute(
                        """
                        INSERT INTO applications (job_id, is_applied, applied_at, status, notes, follow_up_date)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (job_id, int(is_applied), applied_at, clean_status, notes, follow_up_date),
                    )
                    app_id = int(cur.lastrowid)
                    cur.execute(
                        """
                        INSERT INTO application_history (application_id, old_status, new_status, note, changed_at)
                        VALUES (%s, '', %s, %s, %s)
                        """,
                        (app_id, clean_status, notes[:200], now),
                    )
                    return {"id": app_id, "job_id": job_id, "is_applied": is_applied, "status": clean_status}

                app_id = int(row["id"])
                old_status = str(row["status"] or "saved")
                applied_at = row["applied_at"] or (now if is_applied else None)
                if not is_applied:
                    applied_at = None

                cur.execute(
                    """
                    UPDATE applications
                    SET is_applied = %s,
                        applied_at = %s,
                        status = %s,
                        notes = %s,
                        follow_up_date = %s
                    WHERE id = %s
                    """,
                    (int(is_applied), applied_at, clean_status, notes, follow_up_date, app_id),
                )
                if clean_status != old_status:
                    cur.execute(
                        """
                        INSERT INTO application_history (application_id, old_status, new_status, note, changed_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (app_id, old_status, clean_status, notes[:200], now),
                    )
                return {"id": app_id, "job_id": job_id, "is_applied": is_applied, "status": clean_status}

    def get_history(self, job_id: int) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT h.old_status, h.new_status, h.note, h.changed_at
                    FROM application_history h
                    INNER JOIN applications a ON a.id = h.application_id
                    WHERE a.job_id = %s
                    ORDER BY h.changed_at DESC, h.id DESC
                    """,
                    (job_id,),
                )
                return [dict(r) for r in cur.fetchall()]
