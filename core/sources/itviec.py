"""ITviec job crawler plugin for JobRadar.

Strategy:
1. Try lightweight HTTP requests (requests + BeautifulSoup) first with polite delays.
2. If blocked (403/429/Cloudflare challenge or empty job cards), fall back to
   Playwright in visible mode (headless=False) so the user can manually complete
   any verification in the browser window if needed.
"""

from __future__ import annotations

import random
import re
import threading
import time
from typing import Callable, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from core.roles import get_itviec_slug
from core.sources.base import BaseJobSource, JobItem, register_source

BASE_URL = "https://itviec.com"
MAX_ALL_PAGES_CAP = 20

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


def _clean_text(text: str) -> str:
    """Collapse excessive whitespace while preserving meaningful line breaks."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _clean_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _is_blocked_html(status_code: int, html: str) -> bool:
    if status_code in (403, 429, 503):
        return True
    lowered = html[:4000].lower()
    return any(marker in lowered for marker in BLOCK_MARKERS)


@register_source
class ITviecCrawler(BaseJobSource):
    """Crawler plugin for ITviec job listings and detail pages."""

    source_id = "itviec"
    display_name = "ITviec"

    def __init__(
        self,
        delay_range: tuple[float, float] = (1.2, 2.2),
        timeout: int = 20,
        use_playwright_fallback: bool = True,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(
            delay_range=delay_range,
            timeout=timeout,
            use_playwright_fallback=use_playwright_fallback,
            on_progress=on_progress or (lambda msg: print(msg)),
        )
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self._pw = None
        self._browser = None
        self._page = None
        self._using_playwright = False

    def _sleep(self, cancel_event: Optional[threading.Event] = None) -> None:
        delay = random.uniform(*self.delay_range)
        if cancel_event is not None:
            cancel_event.wait(delay)
        else:
            time.sleep(delay)

    def _ensure_playwright(self) -> None:
        if self._page is not None:
            return
        from playwright.sync_api import sync_playwright

        self._log("[ITviec] Khởi động trình duyệt (ưu tiên Microsoft Edge/Chrome sẵn có trên Windows)...")
        self._pw = sync_playwright().start()
        self._browser = None
        for channel in ("msedge", "chrome", None):
            try:
                kwargs = {"headless": False}
                if channel:
                    kwargs["channel"] = channel
                self._browser = self._pw.chromium.launch(**kwargs)
                break
            except Exception:
                continue
        if self._browser is None:
            raise RuntimeError("Không tìm thấy Microsoft Edge/Chrome hoặc Chromium để chạy fallback.")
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
                self._log(f"[ITviec] HTTP bị chặn (status={resp.status_code}) tại {url}.")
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

            company_el = card.select_one("a[href*='/companies/']:not(:has(img))")
            if not company_el:
                for a in card.select("a[href*='/companies/']"):
                    if _clean_inline(a.get_text()):
                        company_el = a
                        break
            company = _clean_inline(company_el.get_text()) if company_el else ""

            salary_el = card.select_one(".salary, a.sign-in-view-salary, a[href*='/sign_in']")
            salary = _clean_inline(salary_el.get_text()) if salary_el else ""

            skills = [
                _clean_inline(a.get_text())
                for a in card.select("a[href*='click_source=Skill']")
                if _clean_inline(a.get_text())
            ]

            posted = ""
            for span in card.select("span"):
                txt = _clean_inline(span.get_text())
                if txt.lower().startswith("posted"):
                    posted = txt
                    break

            jobs.append(
                JobItem(
                    source=self.source_id,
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

        info = soup.select_one("div.job-show-info")
        if info:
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

            detail_skills = [
                _clean_inline(a.get_text())
                for a in info.select("a.itag, a[href*='click_source=Skill']")
                if _clean_inline(a.get_text())
            ]
            if detail_skills:
                seen: set[str] = set()
                deduped: list[str] = []
                for s in detail_skills:
                    if s.lower() not in seen:
                        seen.add(s.lower())
                        deduped.append(s)
                base_job.skills = deduped

        job_content = soup.select_one("section.job-content")
        base_job.description = self._extract_section_text(
            job_content, ("job description", "mô tả công việc")
        )
        base_job.requirements = self._extract_section_text(
            job_content, ("your skills and experience", "yêu cầu công việc", "skills and experience")
        )

        return base_job

    def _has_next_page(self, html: str, current_page: int) -> bool:
        soup = BeautifulSoup(html, "lxml")
        next_link = soup.select_one("a[rel='next'], nav.pagination .next a, a.next_page")
        if next_link:
            return True
        return soup.select_one(f"a[href*='page={current_page + 1}']") is not None

    def crawl_role(
        self,
        role_name: str,
        max_pages: Optional[int] = None,
        known_urls: Optional[set[str]] = None,
        cancel_event: Optional[threading.Event] = None,
        on_known_url: Optional[Callable[[str], None]] = None,
        fetch_details: bool = True,
    ) -> tuple[list[JobItem], int]:
        role_slug = get_itviec_slug(role_name)
        return self._crawl_slug(
            role_slug=role_slug,
            location_slug="ho-chi-minh-hcm",
            max_pages=max_pages,
            known_urls=known_urls or set(),
            cancel_event=cancel_event,
            on_known_url=on_known_url,
            fetch_details=fetch_details,
        )

    def crawl_jobs(
        self,
        role_slug: str = "qa-qc",
        location_slug: str = "ho-chi-minh-hcm",
        max_pages: int = 1,
        fetch_details: bool = True,
    ) -> list[JobItem]:
        """Backward-compatible helper used by test_crawl_itviec.py."""
        jobs, _ = self._crawl_slug(
            role_slug=role_slug,
            location_slug=location_slug,
            max_pages=max_pages,
            known_urls=set(),
            cancel_event=None,
            on_known_url=None,
            fetch_details=fetch_details,
        )
        return jobs

    def _crawl_slug(
        self,
        role_slug: str,
        location_slug: str,
        max_pages: Optional[int],
        known_urls: set[str],
        cancel_event: Optional[threading.Event],
        on_known_url: Optional[Callable[[str], None]],
        fetch_details: bool,
    ) -> tuple[list[JobItem], int]:
        page_limit = max_pages if (max_pages is not None and max_pages > 0) else MAX_ALL_PAGES_CAP
        new_jobs: list[JobItem] = []
        seen_urls: set[str] = set()
        pages_scanned = 0

        for page in range(1, page_limit + 1):
            if cancel_event and cancel_event.is_set():
                self._log("[ITviec] Đã nhận lệnh hủy quét.")
                break

            search_url = self.build_search_url(role_slug, location_slug, page)
            self._log(f"[ITviec] Đang tải trang {page}: {search_url}")
            html = self._fetch_html(search_url)
            pages_scanned += 1
            page_jobs = self.parse_listing_cards(html)

            if not page_jobs and not self._using_playwright and self.use_playwright_fallback:
                self._log("[ITviec] Không thấy job card qua HTTP, thử chuyển sang Playwright...")
                html = self._fetch_via_playwright(search_url)
                page_jobs = self.parse_listing_cards(html)

            self._log(f"[ITviec] Trang {page}: tìm thấy {len(page_jobs)} job.")
            if not page_jobs:
                break

            page_new_count = 0
            for job in page_jobs:
                if not job.url or job.url in seen_urls:
                    continue
                seen_urls.add(job.url)
                if job.url in known_urls:
                    if on_known_url:
                        on_known_url(job.url)
                    continue
                new_jobs.append(job)
                page_new_count += 1

            # Stop if this is the last page
            if max_pages is None and not self._has_next_page(html, page):
                break
            if page < page_limit:
                self._sleep(cancel_event)

        if fetch_details and new_jobs:
            total = len(new_jobs)
            for idx, job in enumerate(new_jobs, start=1):
                if cancel_event and cancel_event.is_set():
                    self._log("[ITviec] Đã dừng lấy chi tiết theo lệnh hủy.")
                    return new_jobs[: idx - 1], pages_scanned
                self._log(f"[ITviec] ({idx}/{total}) Đang lấy chi tiết: {job.title}")
                self._sleep(cancel_event)
                if cancel_event and cancel_event.is_set():
                    return new_jobs[: idx - 1], pages_scanned
                try:
                    detail_html = self._fetch_html(job.url)
                    self.parse_job_detail(detail_html, job)
                except Exception as exc:
                    self._log(f"[ITviec] Cảnh báo lỗi khi lấy chi tiết {job.url}: {exc}")

        return new_jobs, pages_scanned
