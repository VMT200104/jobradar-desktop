"""Headless daily job scanner CLI for JobRadar (Windows Task Scheduler compatible).

Usage:
    .\\.venv\\Scripts\\python.exe scan.py
    .\\.venv\\Scripts\\python.exe scan.py --role "QA/QC" --pages 1
    .\\.venv\\Scripts\\python.exe scan.py --print-schedule-cmd
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from core.db import DatabaseConnectionError, JobRadarDB
from core.roles import ROLE_NAMES
from core.scanner import JobScanner
from core.sources.base import list_registered_sources


def build_task_scheduler_command(time_hhmm: str = "08:30", task_name: str = "JobRadarDailyScan") -> str:
    """Return a ready-to-run Windows schtasks command using the project's .venv interpreter."""
    root = Path(__file__).resolve().parent
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    script_path = root / "scan.py"
    return (
        f'schtasks /Create /TN "{task_name}" /SC DAILY /ST {time_hhmm} /F '
        f'/TR "\\"{venv_python}\\" \\"{script_path}\\""'
    )


def run_daily_scan(
    db: Optional[JobRadarDB] = None,
    roles: Optional[list[str]] = None,
    sources: Optional[list[str]] = None,
    max_pages: Optional[int] = None,
) -> int:
    database = db or JobRadarDB()
    try:
        database.init_schema()
    except DatabaseConnectionError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    settings = database.get_all_settings()

    if not roles:
        default_role = settings.get("default_role", "QA/QC")
        roles = list(ROLE_NAMES) if default_role.startswith("Tất cả") else [default_role]

    if not sources:
        sources = [sid for sid, _ in list_registered_sources()]

    if max_pages is None:
        raw_pages = settings.get("default_max_pages", "all")
        max_pages = None if raw_pages in ("", "all", "None") else int(raw_pages)

    scanner = JobScanner(database)
    summary = scanner.scan(
        source_ids=sources,
        roles=roles,
        max_pages=max_pages,
        on_progress=lambda msg: print(msg),
    )

    print(
        f"[JobRadar Daily Scan] Xong: {summary.pages_scanned} trang | "
        f"{summary.total_new} job mới | bỏ qua {summary.total_skipped_known} URL trùng."
    )
    return 0


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="JobRadar headless daily scanner (TP.HCM)")
    parser.add_argument("--role", action="append", help="Role cụ thể cần quét (có thể truyền nhiều lần)")
    parser.add_argument("--source", action="append", help="Nguồn cụ thể cần quét (VD: itviec)")
    parser.add_argument("--pages", type=int, default=None, help="Số trang tối đa mỗi role (mặc định đọc từ settings)")
    parser.add_argument(
        "--print-schedule-cmd",
        action="store_true",
        help="In lệnh schtasks để đăng ký tự chạy hằng ngày trên Windows Task Scheduler",
    )
    parser.add_argument("--time", default="08:30", help="Giờ chạy (HH:mm) cho --print-schedule-cmd")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    if args.print_schedule_cmd:
        print(build_task_scheduler_command(time_hhmm=args.time))
        return 0
    return run_daily_scan(roles=args.role, sources=args.source, max_pages=args.pages)


if __name__ == "__main__":
    raise SystemExit(main())
