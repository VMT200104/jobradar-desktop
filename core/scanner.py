"""Multi-source job scanner orchestrator for JobRadar."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional

from core.db import JobRadarDB
from core.normalizer import normalize_job

# Ensure built-in plugins are imported & registered in SOURCE_REGISTRY
import core.sources.itviec  # noqa: F401
from core.sources.base import get_source_class


@dataclass
class ScanSummary:
    sources: list[str]
    roles: list[str]
    pages_scanned: int = 0
    total_found: int = 0
    total_new: int = 0
    total_skipped_known: int = 0
    cancelled: bool = False
    error: str = ""


class JobScanner:
    """Orchestrates multi-source crawling, deduplication, normalization, and MySQL persistence."""

    def __init__(self, db: JobRadarDB) -> None:
        self.db = db

    def scan(
        self,
        source_ids: list[str],
        roles: list[str],
        max_pages: Optional[int] = None,
        cancel_event: Optional[threading.Event] = None,
        on_progress: Optional[Callable[[str], None]] = None,
        on_job_saved: Optional[Callable[[dict, bool], None]] = None,
        delay_range: tuple[float, float] = (1.0, 1.8),
        use_playwright_fallback: bool = False,
    ) -> ScanSummary:
        log = on_progress or (lambda msg: None)
        summary = ScanSummary(sources=list(source_ids), roles=list(roles))

        log_id = self.db.create_scan_log(source_ids, roles)
        known_urls = self.db.get_known_urls()
        log(f"[Scanner] Bắt đầu quét {len(source_ids)} nguồn x {len(roles)} role (đã có {len(known_urls)} URL trong DB).")

        def handle_known_url(url: str) -> None:
            summary.total_skipped_known += 1
            summary.total_found += 1
            self.db.touch_source_url(url)

        try:
            for source_id in source_ids:
                if cancel_event and cancel_event.is_set():
                    summary.cancelled = True
                    break

                source_cls = get_source_class(source_id)
                with source_cls(
                    delay_range=delay_range,
                    use_playwright_fallback=use_playwright_fallback,
                    on_progress=log,
                ) as crawler:
                    for role_name in roles:
                        if cancel_event and cancel_event.is_set():
                            summary.cancelled = True
                            break

                        log(f"[Scanner] Nguồn={source_cls.display_name} | Role={role_name} | Trang={'Tất cả' if max_pages is None else max_pages}")
                        new_items, pages = crawler.crawl_role(
                            role_name=role_name,
                            max_pages=max_pages,
                            known_urls=known_urls,
                            cancel_event=cancel_event,
                            on_known_url=handle_known_url,
                            fetch_details=True,
                        )
                        summary.pages_scanned += pages
                        summary.total_found += len(new_items)

                        for item in new_items:
                            if cancel_event and cancel_event.is_set():
                                summary.cancelled = True
                                break
                            norm = normalize_job(item, requested_role=role_name)
                            job_id, is_new = self.db.upsert_job(norm)
                            norm["id"] = job_id
                            known_urls.add(norm["url"])
                            if is_new:
                                summary.total_new += 1
                            if on_job_saved:
                                on_job_saved(norm, is_new)

            status = "cancelled" if summary.cancelled else "completed"
            self.db.finish_scan_log(
                log_id=log_id,
                pages_scanned=summary.pages_scanned,
                total_found=summary.total_found,
                total_new=summary.total_new,
                status=status,
            )
            log(
                f"[Scanner] Hoàn tất ({status}): {summary.pages_scanned} trang, "
                f"{summary.total_new} job mới, bỏ qua {summary.total_skipped_known} URL trùng."
            )
            return summary

        except Exception as exc:
            summary.error = str(exc)
            self.db.finish_scan_log(
                log_id=log_id,
                pages_scanned=summary.pages_scanned,
                total_found=summary.total_found,
                total_new=summary.total_new,
                status="failed",
                error_message=str(exc),
            )
            raise
