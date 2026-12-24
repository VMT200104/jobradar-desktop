"""Job data normalization, HCMC filtering, experience extraction, and cross-source dedup."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, Optional

from core.exporter import extract_experience_summary
from core.roles import classify_role

HCMC_MARKERS = (
    "ho chi minh",
    "hồ chí minh",
    "hcm",
    "tphcm",
    "tp.hcm",
    "tp hcm",
    "sai gon",
    "sài gòn",
    "saigon",
    "thu duc",
    "thủ đức",
)

NON_HCMC_TITLE_PREFIX_RE = re.compile(
    r"^\s*[\[\(]\s*(?:ha\s*noi|hà\s*nội|hn|da\s*nang|đà\s*nẵng|dn)\s*[\]\)]",
    re.IGNORECASE,
)

HCMC_TITLE_MENTION_RE = re.compile(
    r"\b(?:hcm|ho\s*chi\s*minh|tphcm|sai\s*gon)\b",
    re.IGNORECASE,
)

HCMC_DISTRICT_PATTERNS = (
    r"\b(?:District|Quận|Q\.?)\s*(?:1[0-2]|[1-9])\b",
    r"\b(?:Thu\s*Duc|Thủ\s*Đức)\b",
    r"\b(?:Binh\s*Thanh|Bình\s*Thạnh)\b",
    r"\b(?:Tan\s*Binh|Tân\s*Bình)\b",
    r"\b(?:Tan\s*Phu|Tân\s*Phú)\b",
    r"\b(?:Phu\s*Nhuan|Phú\s*Nhuận)\b",
    r"\b(?:Go\s*Vap|Gò\s*Vấp)\b",
    r"\b(?:Binh\s*Tan|Bình\s*Tân)\b",
    r"\b(?:Nha\s*Be|Nhà\s*Bè)\b",
    r"\b(?:Binh\s*Chanh|Bình\s*Chánh)\b",
    r"\b(?:Hoc\s*Mon|Hóc\s*Môn)\b",
    r"\b(?:Cu\s*Chi|Củ\s*Chi)\b",
    r"\b(?:Xuan\s*Hoa|Tan\s*Dinh|Sai\s*Gon|Xom\s*Chieu|Tan\s*Son\s*Nhat|Tan\s*Son\s*Hoa|Gia\s*Dinh|Hoa\s*Hung|Binh\s*Trung|Trung\s*My\s*Tay|Thanh\s*My\s*Tay)\b",
)

COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:co\.?,?\s*ltd\.?|company\s+limited|limited|ltd\.?|jsc|joint\s+stock\s+company|"
    r"pte\.?\s*ltd\.?|corp\.?|corporation|inc\.?|llc|vietnam|viet\s+nam|vn|vina)\b",
    re.IGNORECASE,
)

TITLE_LOCATION_PREFIX_RE = re.compile(
    r"^\s*[\[\(][^\]\)]{2,25}[\]\)]\s*",
)


def normalize_location(location_raw: str, title: str = "") -> tuple[bool, str]:
    """Determine if a job is in HCMC and extract its district/ward if available.

    Jobs whose title explicitly starts with '[Hanoi]' / '[Da Nang]' without mentioning
    HCMC are marked is_hcmc=False even if the company has a secondary HCMC office.
    """
    loc = (location_raw or "").strip()
    title_str = (title or "").strip()

    if NON_HCMC_TITLE_PREFIX_RE.search(title_str) and not HCMC_TITLE_MENTION_RE.search(title_str):
        return False, ""

    loc_lower = loc.lower()
    is_hcmc = any(marker in loc_lower for marker in HCMC_MARKERS)

    district = ""
    if is_hcmc:
        # Look specifically in the HCMC segment if multiple offices are joined by '|'
        segments = [seg.strip() for seg in loc.split("|")]
        hcmc_seg = next(
            (seg for seg in segments if any(m in seg.lower() for m in HCMC_MARKERS)),
            loc,
        )
        for pat in HCMC_DISTRICT_PATTERNS:
            m = re.search(pat, hcmc_seg, re.IGNORECASE)
            if m:
                district = re.sub(r"\s+", " ", m.group(0)).strip()
                break

    return is_hcmc, district


def classify_level(title: str = "", experience_summary: str = "", requirements: str = "") -> str:
    """Classify a job into a standardized seniority level."""
    text = f"{title} {experience_summary}".lower()
    if re.search(r"\b(?:principal|staff|lead|leader|manager|head|architect)\b", text):
        return "Lead/Manager"
    if re.search(r"\bsenior\b", text):
        return "Senior"
    if re.search(r"\b(?:middle|mid-level|intermediate)\b", text):
        return "Middle"
    if re.search(r"\bjunior\b", text):
        return "Junior"
    if re.search(r"\b(?:fresher|intern|internship)\b", text):
        return "Intern/Fresher"

    # Infer from numeric years in experience_summary
    m = re.search(r"(\d+)", experience_summary or "")
    if m:
        years = int(m.group(1))
        if years >= 5:
            return "Senior"
        if years >= 3:
            return "Middle"
        if years >= 1:
            return "Junior"

    req_lower = (requirements or "").lower()
    if re.search(r"\b(?:fresher|internship|intern)\b", req_lower):
        return "Intern/Fresher"

    return "Not specified"


def parse_salary(salary_raw: str) -> tuple[Optional[int], Optional[int]]:
    """Parse numeric salary range if visible; returns (None, None) when hidden/negotiable."""
    raw = (salary_raw or "").strip()
    if not raw or any(k in raw.lower() for k in ("sign in", "negotiable", "competitive", "thoả thuận", "thỏa thuận")):
        return None, None

    nums = [int(n.replace(",", "").replace(".", "")) for n in re.findall(r"\d[\d,\.]*", raw)]
    nums = [n for n in nums if n > 0]
    if not nums:
        return None, None
    if len(nums) == 1:
        if any(k in raw.lower() for k in ("up to", "tối đa", "đến")):
            return None, nums[0]
        return nums[0], None
    return min(nums[0], nums[1]), max(nums[0], nums[1])


def make_dedup_key(title: str, company: str) -> str:
    """Create a deterministic cross-source deduplication key from normalized company + title."""
    clean_company = COMPANY_SUFFIX_RE.sub("", company or "")
    clean_company = re.sub(r"[^a-z0-9]+", " ", clean_company.lower()).strip()

    clean_title = TITLE_LOCATION_PREFIX_RE.sub("", title or "")
    clean_title = re.sub(r"[^a-z0-9]+", " ", clean_title.lower()).strip()

    canonical = f"{clean_company}::{clean_title}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:40]


def normalize_work_mode(work_mode_raw: str) -> str:
    raw = (work_mode_raw or "").strip().lower()
    if "hybrid" in raw:
        return "Hybrid"
    if "remote" in raw or "wfh" in raw:
        return "Remote"
    if "office" in raw or "onsite" in raw or "on-site" in raw:
        return "At office"
    return (work_mode_raw or "").strip() or "Not specified"


def normalize_job(raw_job: Any, requested_role: Optional[str] = None) -> dict:
    """Normalize a JobItem or raw dict into a clean DB-ready dictionary."""
    if hasattr(raw_job, "to_dict"):
        data = raw_job.to_dict()
    elif isinstance(raw_job, Mapping):
        data = dict(raw_job)
    else:
        raise TypeError(f"Unsupported job object type: {type(raw_job)}")

    source = str(data.get("source") or "itviec").strip().lower()
    title = str(data.get("title") or "").strip()
    company = str(data.get("company") or "").strip()
    url = str(data.get("url") or "").strip()
    external_id = str(data.get("slug") or data.get("external_id") or "").strip()
    location_raw = str(data.get("location") or data.get("location_raw") or "").strip()
    work_mode = normalize_work_mode(str(data.get("work_mode") or ""))
    salary_raw = str(data.get("salary") or data.get("salary_raw") or "").strip()
    posted_raw = str(data.get("posted") or data.get("posted_raw") or "").strip()
    description = str(data.get("description") or "").strip()
    requirements = str(data.get("requirements") or "").strip()

    raw_skills = data.get("skills") or []
    if isinstance(raw_skills, str):
        skills = [s.strip() for s in raw_skills.split(",") if s.strip()]
    else:
        skills = [str(s).strip() for s in raw_skills if str(s).strip()]

    is_hcmc, district = normalize_location(location_raw, title)
    role = classify_role(title=title, skills=skills, fallback_role=requested_role)
    experience_summary = extract_experience_summary(title=title, description=description, requirements=requirements)
    level = classify_level(title=title, experience_summary=experience_summary, requirements=requirements)
    salary_min, salary_max = parse_salary(salary_raw)
    dedup_key = make_dedup_key(title=title, company=company)

    return {
        "source": source,
        "sources": [source],
        "dedup_key": dedup_key,
        "external_id": external_id,
        "url": url,
        "title": title,
        "company": company,
        "role": role,
        "location_raw": location_raw,
        "is_hcmc": 1 if is_hcmc else 0,
        "district": district,
        "work_mode": work_mode,
        "level": level,
        "experience_summary": experience_summary,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_raw": salary_raw,
        "posted_raw": posted_raw,
        "description": description,
        "requirements": requirements,
        "skills": skills,
    }
