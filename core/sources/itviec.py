"""ITviec job crawler module for JobRadar.

Strategy:
1. Try lightweight HTTP requests (requests + BeautifulSoup) first with polite delays.
2. If blocked (403/429/Cloudflare challenge or empty job cards), fall back to
   Playwright in visible mode (headless=False) so the user can manually complete
   any verification in the browser window if needed.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

BASE_URL = "https://itviec.com"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}

BLOCK_MARKERS = (
    "just a moment...",
    "cf-browser-verification",
    "attention required! | cloudflare",
    "verify you are human",
)


@dataclass
class JobItem:
    source: str = "itviec"
    slug: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    work_mode: str = ""
    salary: str = ""
    skills: list[str] = field(default_factory=list)
    posted: str = ""
    description: str = ""
    requirements: str = ""
    url: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["skills_str"] = ", ".join(self.skills)
        return data


def _clean_text(text: str) -> str:
    """Collapse excessive whitespace while preserving meaningful line breaks."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned.strip()


def _clean_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _is_blocked_html(status_code: int, html: str) -> bool:
    if status_code in (403, 429, 503):
        return True
    lowered = html[:4000].lower()
    return any(marker in lowered for marker in BLOCK_MARKERS)


class ITviecCrawler:
    """Crawler for ITviec job listings and detail pages."""

    def __init__(
        self,
        delay_range: tuple[float, float] = (1.2, 2.2),
        timeout: int = 20,
        use_playwright_fallback: bool = True,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.delay_range = delay_range
        self.timeout = timeout
        self.use_playwright_fallback = use_playwright_fallback
        self.on_progress = on_progress or (lambda msg: print(msg))
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self._pw = None
        self._browser = None
        self._page = None
        self._using_playwright = False

    def _log(self, msg: str) -> None:
        self.on_progress(msg)

    def _sleep(self) -> None:
        time.sleep(random.uniform(*self.delay_range))

    def _ensure_playwright(self) -> None:
        if self._page is not None:
            return
        from playwright.sync_api import sync_playwright

        self._log("[ITviec] Khởi động trình duyệt Playwright (chế độ hiển thị)...")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=False)
        context = self._browser.new_context(
            user_agent=DEFAULT_HEADERS["User-Agent"],
            locale="en-US",
        )
        self._page = context.new_page()
        self._using_playwright = True

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._pw is not None:
            self._pw.stop()
            self._pw = None
        self._page = None
        self.session.close()

    def __enter__(self) -> "ITviecCrawler":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _fetch_via_playwright(self, url: str) -> str:
        self._ensure_playwright()
        assert self._page is not None
        self._page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
        html = self._page.content()

        if _is_blocked_html(200, html):
            self._log(
                "[ITviec] Trang yêu cầu xác minh người dùng trên trình duyệt.\n"
                "         Vui lòng hoàn tất xác minh trong cửa sổ Chrome vừa mở, "
                "sau đó nhấn Enter ở terminal để tiếp tục..."
            )
            input()
            self._page.wait_for_load_state("domcontentloaded")
            html = self._page.content()
        return html

    def _fetch_html(self, url: str) -> str:
        if not self._using_playwright:
            try:
                resp = self.session.get(url, timeout=self.timeout)
                if not _is_blocked_html(resp.status_code, resp.text):
                    return resp.text
                self._log(
                    f"[ITviec] HTTP bị chặn (status={resp.status_code}) tại {url}."
                )
            except requests.RequestException as exc:
                self._log(f"[ITviec] Lỗi HTTP tại {url}: {exc}")

            if not self.use_playwright_fallback:
                raise RuntimeError(f"Không thể tải {url} bằng HTTP và không bật fallback.")

        return self._fetch_via_playwright(url)

    def build_search_url(
        self,
        role_slug: str = "qa-qc",
        location_slug: str = "ho-chi-minh-hcm",
        page: int = 1,
    ) -> str:
        base = f"{BASE_URL}/it-jobs/{role_slug}/{location_slug}"
        if page > 1:
            return f"{base}?page={page}"
        return base

    def parse_listing_cards(self, html: str) -> list[JobItem]:
        soup = BeautifulSoup(html, "lxml")
        cards = soup.select("div.job-card")
        jobs: list[JobItem] = []

        for card in cards:
            slug = card.get("data-search--job-selection-job-slug-value", "").strip()
            title_el = card.select_one("h3 a, h3")
            title = _clean_inline(title_el.get_text()) if title_el else ""

            job_url = ""
            if slug:
                job_url = f"{BASE_URL}/it-jobs/{slug}"
            else:
                link_el = card.select_one("a[href*='/it-jobs/']")
                if link_el and link_el.get("href"):
                    raw_href = link_el["href"].split("?")[0]
                    job_url = urljoin(BASE_URL, raw_href)

            # Company name
            company_el = card.select_one("a[href*='/companies/']:not(:has(img))")
            if not company_el:
                # Fallback: pick second company link with text
                for a in card.select("a[href*='/companies/']"):
                    if _clean_inline(a.get_text()):
                        company_el = a
                        break
            company = _clean_inline(company_el.get_text()) if company_el else ""

            # Salary
            salary_el = card.select_one(".salary, a.sign-in-view-salary, a[href*='/sign_in']")
            salary = _clean_inline(salary_el.get_text()) if salary_el else ""

            # Skills
            skills = [
                _clean_inline(a.get_text())
                for a in card.select("a[href*='click_source=Skill']")
                if _clean_inline(a.get_text())
            ]

            # Posted time
            posted = ""
            for span in card.select("span"):
                txt = _clean_inline(span.get_text())
                if txt.lower().startswith("posted"):
                    posted = txt
                    break

            jobs.append(
                JobItem(
                    slug=slug,
                    title=title,
                    company=company,
                    salary=salary,
                    skills=skills,
                    posted=posted,
                    url=job_url,
                )
            )

        return jobs

    def _extract_section_text(self, job_content: Optional[Tag], heading_keywords: tuple[str, ...]) -> str:
        if not job_content:
            return ""
        for para in job_content.select("div.paragraph"):
            h2 = para.find("h2")
            if not h2:
                continue
            h2_text = _clean_inline(h2.get_text()).lower()
            if any(kw in h2_text for kw in heading_keywords):
                # Clone-free extraction: collect text excluding the main section title
                parts: list[str] = []
                for child in para.children:
                    if child is h2:
                        continue
                    if isinstance(child, Tag):
                        text = child.get_text("\n", strip=True)
                    else:
                        text = str(child).strip()
                    if text:
                        parts.append(text)
                return _clean_text("\n".join(parts))
        return ""

    def parse_job_detail(self, html: str, base_job: JobItem) -> JobItem:
        soup = BeautifulSoup(html, "lxml")

        # Header info: title, company, salary
        hdr = soup.select_one(".job-header-info")
        if hdr:
            h1 = hdr.select_one("h1")
            if h1 and _clean_inline(h1.get_text()):
                base_job.title = _clean_inline(h1.get_text())

            employer = hdr.select_one(".employer-name, a[href*='/companies/']")
            if employer and _clean_inline(employer.get_text()):
                base_job.company = _clean_inline(employer.get_text())

            sal = hdr.select_one(".salary, a[href*='/sign_in']")
            if sal and _clean_inline(sal.get_text()):
                base_job.salary = _clean_inline(sal.get_text())

        # Metadata block (location, work mode, posted, skills)
        info = soup.select_one("div.job-show-info")
        if info:
            # Locations (rows containing #map-pin icon)
            locations: list[str] = []
            for use_el in info.select("use[href*='#map-pin']"):
                row = use_el.find_parent("div")
                if row:
                    span = row.select_one("span.normal-text")
                    if span:
                        loc_txt = _clean_inline(span.get_text())
                        if loc_txt and loc_txt not in locations:
                            locations.append(loc_txt)
            if locations:
                base_job.location = " | ".join(locations)

            # Work mode & Posted time
            for item in info.select("div.preview-header-item"):
                if item.select_one("use[href*='#map-pin']") is not None:
                    continue
                has_clock = item.select_one("use[href*='#clock']") is not None
                span = item.select_one("span.normal-text")
                if not span:
                    continue
                val = _clean_inline(span.get_text())
                if not val:
                    continue
                if has_clock or val.lower().startswith("posted"):
                    base_job.posted = val
                elif not base_job.work_mode and val not in locations:
                    base_job.work_mode = val

            # Skills tags
            detail_skills = [
                _clean_inline(a.get_text())
                for a in info.select("a.itag, a[href*='click_source=Skill']")
                if _clean_inline(a.get_text())
            ]
            if detail_skills:
                # Preserve order, deduplicate
                seen: set[str] = set()
                deduped: list[str] = []
                for s in detail_skills:
                    if s.lower() not in seen:
                        seen.add(s.lower())
                        deduped.append(s)
                base_job.skills = deduped

        # Job description & Requirements
        job_content = soup.select_one("section.job-content")
        base_job.description = self._extract_section_text(
            job_content, ("job description", "mô tả công việc")
        )
        base_job.requirements = self._extract_section_text(
            job_content, ("your skills and experience", "yêu cầu công việc", "skills and experience")
        )

        return base_job

    def crawl_jobs(
        self,
        role_slug: str = "qa-qc",
        location_slug: str = "ho-chi-minh-hcm",
        max_pages: int = 1,
        fetch_details: bool = True,
    ) -> list[JobItem]:
        all_jobs: list[JobItem] = []
        seen_urls: set[str] = set()

        for page in range(1, max_pages + 1):
            search_url = self.build_search_url(role_slug, location_slug, page)
            self._log(f"[ITviec] Đang tải trang danh sách {page}: {search_url}")
            html = self._fetch_html(search_url)
            page_jobs = self.parse_listing_cards(html)

            # If HTTP returned 200 but 0 cards (JS-rendered), try Playwright once
            if not page_jobs and not self._using_playwright and self.use_playwright_fallback:
                self._log("[ITviec] Không tìm thấy job card qua HTTP, thử chuyển sang Playwright...")
                html = self._fetch_via_playwright(search_url)
                page_jobs = self.parse_listing_cards(html)

            self._log(f"[ITviec] Trang {page}: tìm thấy {len(page_jobs)} job.")
            if not page_jobs:
                break

            for job in page_jobs:
                if job.url and job.url in seen_urls:
                    continue
                if job.url:
                    seen_urls.add(job.url)
                all_jobs.append(job)

        if fetch_details and all_jobs:
            total = len(all_jobs)
            for idx, job in enumerate(all_jobs, start=1):
                if not job.url:
                    continue
                self._log(f"[ITviec] ({idx}/{total}) Đang lấy chi tiết: {job.title}")
                self._sleep()
                try:
                    detail_html = self._fetch_html(job.url)
                    self.parse_job_detail(detail_html, job)
                except Exception as exc:
                    self._log(f"[ITviec] Cảnh báo lỗi khi lấy chi tiết {job.url}: {exc}")

        return all_jobs
