"""Feasibility test script: Crawl ITviec QA/QC jobs in HCMC (page 1) and export to Excel."""

from __future__ import annotations

from pathlib import Path

from core.exporter import export_jobs_to_excel
from core.sources.itviec import ITviecCrawler


def main() -> None:
    output_file = Path("output") / "itviec_qa_qc_hcm.xlsx"

    print("=== JobRadar Spike: Crawl ITviec QA/QC (TP.HCM) ===")
    with ITviecCrawler(delay_range=(1.0, 1.8), use_playwright_fallback=True) as crawler:
        jobs = crawler.crawl_jobs(
            role_slug="qa-qc",
            location_slug="ho-chi-minh-hcm",
            max_pages=1,
            fetch_details=True,
        )

    if not jobs:
        print("Không lấy được job nào từ ITviec.")
        return

    saved_path = export_jobs_to_excel(jobs, output_file, sheet_name="ITviec QA-QC HCM")

    # Summary report
    with_jd = sum(1 for j in jobs if j.description)
    with_req = sum(1 for j in jobs if j.requirements)
    with_loc = sum(1 for j in jobs if j.location)
    with_skills = sum(1 for j in jobs if j.skills)

    print("\n=== KẾT QUẢ KIỂM CHỨNG ===")
    print(f"- Tổng số job crawl được : {len(jobs)}")
    print(f"- Có địa chỉ chi tiết    : {with_loc}/{len(jobs)}")
    print(f"- Có danh sách kỹ năng   : {with_skills}/{len(jobs)}")
    print(f"- Có Job Description     : {with_jd}/{len(jobs)}")
    print(f"- Có Requirements        : {with_req}/{len(jobs)}")
    print(f"- File Excel đã xuất     : {saved_path.resolve()}")


if __name__ == "__main__":
    main()
