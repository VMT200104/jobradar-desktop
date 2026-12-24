"""Market & application statistics aggregation for JobRadar (Top skills by role)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Optional

from core.db import JobRadarDB


def compute_market_stats(jobs: list[dict[str, Any]], top_n: int = 15) -> dict[str, Any]:
    """Aggregate KPI counts and Top Skills with percentages from a list of job dicts."""
    total = len(jobs)
    applied_count = sum(1 for j in jobs if j.get("is_applied"))
    interview_count = sum(1 for j in jobs if j.get("app_status") == "interview")
    offer_count = sum(1 for j in jobs if j.get("app_status") == "offer")

    # Case-insensitive skill counter preserving most common original casing
    skill_lower_counts: Counter[str] = Counter()
    skill_casing: dict[str, Counter[str]] = {}
    work_mode_counts: Counter[str] = Counter()
    level_counts: Counter[str] = Counter()

    for job in jobs:
        wm = str(job.get("work_mode") or "Not specified").strip() or "Not specified"
        work_mode_counts[wm] += 1

        lv = str(job.get("level") or "Not specified").strip() or "Not specified"
        level_counts[lv] += 1

        seen_in_job: set[str] = set()
        for raw_skill in job.get("skills") or []:
            s = str(raw_skill).strip()
            if not s:
                continue
            low = s.lower()
            if low in seen_in_job:
                continue
            seen_in_job.add(low)
            skill_lower_counts[low] += 1
            skill_casing.setdefault(low, Counter())[s] += 1

    top_skills: list[dict[str, Any]] = []
    for low, count in skill_lower_counts.most_common(top_n):
        display_name = skill_casing[low].most_common(1)[0][0]
        pct = round((count / total) * 100.0, 1) if total > 0 else 0.0
        top_skills.append({"skill": display_name, "count": count, "pct": pct})

    return {
        "total_jobs": total,
        "applied_count": applied_count,
        "interview_count": interview_count,
        "offer_count": offer_count,
        "top_skills": top_skills,
        "work_mode_counts": dict(work_mode_counts),
        "level_counts": dict(level_counts),
    }


class StatisticsService:
    """Queries MySQL jobs and computes market analytics for the Stats dashboard."""

    def __init__(self, db: JobRadarDB) -> None:
        self.db = db

    def get_dashboard_data(
        self,
        source: Optional[str] = None,
        role: Optional[str] = None,
        days: Optional[int] = None,
        top_n: int = 15,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        jobs = self.db.query_jobs(
            source=source,
            role=role,
            days=days,
            hcmc_only=True,
        )
        stats = compute_market_stats(jobs, top_n=top_n)
        return stats, jobs
