"""QThread background scan worker so UI stays responsive during multi-page crawling."""

from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QThread, Signal

from core.db import JobRadarDB
from core.scanner import JobScanner, ScanSummary


class ScanWorker(QThread):
    progress_message = Signal(str)
    job_saved = Signal(dict, bool)
    scan_finished = Signal(object)  # ScanSummary
    scan_error = Signal(str)

    def __init__(
        self,
        db: JobRadarDB,
        source_ids: list[str],
        roles: list[str],
        max_pages: Optional[int] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.source_ids = list(source_ids)
        self.roles = list(roles)
        self.max_pages = max_pages
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()
        self.progress_message.emit("Đang hủy quét...")

    def run(self) -> None:
        try:
            scanner = JobScanner(self.db)
            summary: ScanSummary = scanner.scan(
                source_ids=self.source_ids,
                roles=self.roles,
                max_pages=self.max_pages,
                cancel_event=self._cancel_event,
                on_progress=lambda msg: self.progress_message.emit(msg),
                on_job_saved=lambda job, is_new: self.job_saved.emit(job, is_new),
            )
            self.scan_finished.emit(summary)
        except Exception as exc:
            self.scan_error.emit(str(exc))
