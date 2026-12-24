"""Excel exporter module for JobRadar (rich-text 13-column standard).

Exports jobs to .xlsx with:
- 13 columns including Source and Experience summary
- Rich-text highlighting inside Job Description & Requirements:
  * Bold Red  (#C00000): Years/months of experience & seniority levels
  * Bold Blue (#1F4E78): Skill & tool keywords (job's skills + curated IT/QA set)
  * Bold Black (#000000): Section headings (Must-have, Nice to have, RESPONSIBILITIES...)
- Clean table styling: dark-blue header, freeze top row, AutoFilter, thin borders,
  zebra striping, reasonable capped row height, and clickable URL hyperlinks.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Mapping, Optional, Union

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.sources.itviec import JobItem

COLUMNS = [
    ("STT", "stt", 6),
    ("Source", "source", 12),
    ("Title", "title", 38),
    ("Company", "company", 28),
    ("Location", "location", 36),
    ("Work Mode", "work_mode", 13),
    ("Experience", "experience_summary", 16),
    ("Salary", "salary", 22),
    ("Skills", "skills_str", 32),
    ("Posted", "posted", 18),
    ("Job Description", "description", 58),
    ("Requirements", "requirements", 58),
    ("URL", "url", 42),
]

# Curated IT/QA/English keywords (longest-first matching handled dynamically)
DEFAULT_KEYWORDS = [
    # Testing & QA
    "Automation Testing", "Manual Testing", "Performance Testing", "Security Testing",
    "Regression Testing", "Integration Testing", "Functional Testing", "Exploratory Testing",
    "API Testing", "Mobile Testing", "Automation Test", "Manual Tester", "Automation Tester",
    "Software Engineer in Test", "SDET", "QA/QC", "QA QC", "Quality Assurance", "Quality Control",
    "Robot Framework", "Playwright", "Selenium", "Cypress", "Appium", "Postman", "SoapUI",
    "JMeter", "Locust", "BrowserStack", "TestRail", "Zephyr", "ISTQB", "UAT", "k6", "Lighthouse",
    "Test Case", "Test Cases", "Test Plan", "Bug Report", "Defect Tracking", "Shift-Left",
    # AI & LLM
    "Generative AI", "LLM-as-a-judge", "Prompt Engineering", "AI Agents", "LangChain",
    "LangGraph", "Langfuse", "DeepEval", "Promptfoo", "Ragas", "GitHub Copilot", "Claude",
    "Cursor", "ChatGPT", "GenAI", "LLM", "AI",
    # DevOps, Tools & Methodologies
    "GitHub Actions", "GitLab CI", "CircleCI", "CodePipeline", "Jenkins", "CI/CD",
    "Docker", "Kubernetes", "AWS", "GCP", "Azure", "Linux", "Wireshark",
    "Jira", "Confluence", "Notion", "Swagger", "Figma", "Git", "Agile", "Scrum", "SDLC",
    # Languages, Frameworks & Data
    "TypeScript", "JavaScript", "Python", "Java", "C#", "C++", "Ruby on Rails", "Node.js",
    "ReactJS", "VueJS", "NextJS", "NuxtJS", "Flutter", "Kotlin", "Swift", "Android", "iOS",
    "PostgreSQL", "MySQL", "MongoDB", "Elasticsearch", "DynamoDB", "Redis", "SQL",
    "REST API", "RESTful", "GraphQL", "API", "JSON", "HTML", "CSS",
    # Languages & Certifications
    "English", "IELTS", "TOEIC", "Japanese", "Chinese", "JLPT",
]

# Short acronyms that should match case-sensitively to avoid false positives (e.g. "ai" in "detail")
CASE_SENSITIVE_SHORT = {"AI", "QA", "QC", "Go", "C#", "C++", "k6", "UI", "API", "SQL", "UAT", "LLM", "SDET"}

SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"responsibilities|requirements|qualifications|must[- ]have:?|nice[- ]to[- ]have:?|"
    r"preferred:?|what you'?ll do\??|what will you do\??|job scope|purpose of the role|"
    r"the opportunity|your skills and experience|professional requirement|"
    r"development environment|special requirement|basic requirements.*|most challenging.*|"
    r"mô tả công việc|yêu cầu công việc|quyền lợi"
    r")$",
    re.IGNORECASE,
)

EXPERIENCE_NUM_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:"
    r"(?:at\s+least\s+|minimum\s+(?:of\s+)?|more\s+than\s+|over\s+|around\s+)?"
    r"\d+\s*(?:\+|-\s*\d+|\s*to\s*\d+)?\s*(?:years?|yrs?|months?|năm|tháng)"
    r"(?:\s+of\s+(?:hands-on\s+)?(?:relevant\s+)?(?:work\s+)?experience)?"
    r"|several\s+years?(?:\s+of\s+experience)?"
    r"|(?:từ|trên|ít\s+nhất)\s+\d+\s*(?:-\s*\d+\s*)?(?:năm|tháng)"
    r")(?![A-Za-z0-9])"
)

SENIORITY_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:"
    r"internship|intern|fresher|junior|middle(?:-level)?|mid-level|intermediate|"
    r"senior|principal|staff|tech\s+lead|qa\s+lead|qc\s+lead|lead(?:er)?|manager"
    r")(?![A-Za-z0-9])"
)


def extract_experience_summary(title: str = "", description: str = "", requirements: str = "") -> str:
    """Extract a concise experience/level summary (e.g. '7+ years', '3+ years', 'Fresher')."""
    combined = f"{requirements}\n{description}"
    year_matches = re.findall(
        r"(?i)(?:at\s+least\s+|minimum\s+(?:of\s+)?|over\s+)?(\d+)\s*(\+|-\s*\d+|\s*to\s*\d+)?\s*(?:years?|yrs?|năm)",
        combined,
    )
    if year_matches:
        # Pick the primary (usually highest or first stated) requirement cleanly
        nums = []
        for num_str, suffix in year_matches:
            n = int(num_str)
            if 1 <= n <= 20:
                clean_suffix = re.sub(r"\s+", "", suffix) if suffix else ""
                if clean_suffix.startswith("to"):
                    clean_suffix = "-" + clean_suffix[2:]
                nums.append((n, clean_suffix))
        if nums:
            n, suf = nums[0]
            if suf:
                return f"{n}{suf} years"
            return f"{n}+ year" if n == 1 else f"{n}+ years"

    if re.search(r"(?i)\bseveral\s+years?\b", combined):
        return "Several years"

    # Fall back to seniority level in title or requirements
    title_and_req = f"{title}\n{requirements}"
    level_order = [
        ("Principal / Lead", r"(?i)\b(?:principal|lead|manager)\b"),
        ("Senior", r"(?i)\bsenior\b"),
        ("Middle", r"(?i)\b(?:middle|mid-level|intermediate)\b"),
        ("Fresher / Junior", r"(?i)\b(?:fresher|junior)\b"),
        ("Intern", r"(?i)\bintern(?:ship)?\b"),
    ]
    for label, pattern in level_order:
        if re.search(pattern, title_and_req):
            return label

    return "Not specified"


def _build_keyword_patterns(extra_skills: Iterable[str]) -> tuple[Optional[re.Pattern], Optional[re.Pattern]]:
    ci_terms: set[str] = set()
    cs_terms: set[str] = set()

    for raw in list(DEFAULT_KEYWORDS) + list(extra_skills):
        term = str(raw).strip()
        if len(term) < 2:
            continue
        if term in CASE_SENSITIVE_SHORT or (len(term) <= 2 and term.isupper()):
            cs_terms.add(term)
        else:
            ci_terms.add(term)

    ci_pat = None
    if ci_terms:
        ordered = sorted(ci_terms, key=len, reverse=True)
        ci_pat = re.compile(
            r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in ordered) + r")(?![A-Za-z0-9_])",
            re.IGNORECASE,
        )

    cs_pat = None
    if cs_terms:
        ordered = sorted(cs_terms, key=len, reverse=True)
        cs_pat = re.compile(
            r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in ordered) + r")(?![A-Za-z0-9_])"
        )

    return ci_pat, cs_pat


def build_rich_text(text: str, extra_skills: Iterable[str] = ()) -> Union[CellRichText, str]:
    """Convert plain text into CellRichText with color-coded bold highlights."""
    if not text:
        return ""

    # Styles
    font_normal = InlineFont(rFont="Calibri", sz=10, color="222222")
    font_exp = InlineFont(rFont="Calibri", sz=10, b=True, color="C00000")
    font_kw = InlineFont(rFont="Calibri", sz=10, b=True, color="1F4E78")
    font_head = InlineFont(rFont="Calibri", sz=10, b=True, color="000000")

    ci_pat, cs_pat = _build_keyword_patterns(extra_skills)
    blocks: list[TextBlock] = []
    lines = text.splitlines()

    for line_idx, line in enumerate(lines):
        suffix = "\n" if line_idx < len(lines) - 1 else ""
        stripped = line.strip()

        if stripped and SECTION_HEADING_RE.match(stripped):
            blocks.append(TextBlock(font_head, line + suffix))
            continue

        # Collect candidate spans: (start, end, priority, font)
        # Lower priority number wins on overlap: 1=experience, 2=seniority, 3=keyword
        spans: list[tuple[int, int, int, InlineFont]] = []

        for m in EXPERIENCE_NUM_RE.finditer(line):
            spans.append((m.start(), m.end(), 1, font_exp))
        for m in SENIORITY_RE.finditer(line):
            spans.append((m.start(), m.end(), 2, font_exp))
        if cs_pat:
            for m in cs_pat.finditer(line):
                spans.append((m.start(), m.end(), 3, font_kw))
        if ci_pat:
            for m in ci_pat.finditer(line):
                spans.append((m.start(), m.end(), 3, font_kw))

        if not spans:
            blocks.append(TextBlock(font_normal, line + suffix))
            continue

        # Resolve overlaps: sort by priority, then longest span first, then left-to-right
        spans.sort(key=lambda s: (s[2], -(s[1] - s[0]), s[0]))
        chosen: list[tuple[int, int, InlineFont]] = []
        for start, end, _, fnt in spans:
            if any(not (end <= c_start or start >= c_end) for c_start, c_end, _ in chosen):
                continue
            chosen.append((start, end, fnt))
        chosen.sort(key=lambda c: c[0])

        cursor = 0
        for start, end, fnt in chosen:
            if start > cursor:
                blocks.append(TextBlock(font_normal, line[cursor:start]))
            blocks.append(TextBlock(fnt, line[start:end]))
            cursor = end
        if cursor < len(line):
            blocks.append(TextBlock(font_normal, line[cursor:] + suffix))
        elif suffix:
            blocks.append(TextBlock(font_normal, suffix))

    return CellRichText(*blocks)


def _normalize_row(item: Union[JobItem, Mapping]) -> dict:
    if isinstance(item, JobItem):
        row = item.to_dict()
    else:
        row = dict(item)

    if not row.get("source"):
        row["source"] = "itviec"

    skills = row.get("skills", [])
    if isinstance(skills, str):
        skills_list = [s.strip() for s in skills.split(",") if s.strip()]
    elif isinstance(skills, (list, tuple)):
        skills_list = [str(s).strip() for s in skills if str(s).strip()]
    else:
        skills_list = []

    row["skills"] = skills_list
    row["skills_str"] = ", ".join(skills_list)

    if not row.get("experience_summary"):
        row["experience_summary"] = extract_experience_summary(
            title=str(row.get("title", "")),
            description=str(row.get("description", "")),
            requirements=str(row.get("requirements", "")),
        )

    return row


def _estimate_row_height(description: str, requirements: str) -> int:
    """Compute a readable row height capped between 60 and 180 points."""
    max_lines = 1
    for txt in (description, requirements):
        if not txt:
            continue
        est = sum(max(1, (len(line) // 55) + 1) for line in txt.splitlines())
        max_lines = max(max_lines, est)
    return max(60, min(180, max_lines * 14))


def export_jobs_to_excel(
    jobs: Iterable[Union[JobItem, Mapping]],
    output_path: Union[str, Path],
    sheet_name: str = "ITviec Jobs",
) -> Path:
    """Export a list of JobItem or dicts to a rich-text formatted 13-column .xlsx file."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    # Styles
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    zebra_fill = PatternFill(start_color="F7FAFC", end_color="F7FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

    thin_side = Side(style="thin", color="D9D9D9")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    cell_font = Font(name="Calibri", size=10, color="222222")
    bold_title_font = Font(name="Calibri", size=10, bold=True, color="111111")
    exp_col_font = Font(name="Calibri", size=10, bold=True, color="C00000")
    link_font = Font(name="Calibri", size=10, color="0563C1", underline="single")

    wrap_top = Alignment(horizontal="left", vertical="top", wrap_text=True)
    center_top = Alignment(horizontal="center", vertical="top", wrap_text=True)

    # Header row
    for col_idx, (header_title, _, width) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header_title)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = cell_border
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.row_dimensions[1].height = 28

    # Data rows
    row_count = 0
    for idx, raw_item in enumerate(jobs, start=1):
        row_data = _normalize_row(raw_item)
        row_num = idx + 1
        row_count += 1
        row_fill = zebra_fill if idx % 2 == 0 else white_fill
        extra_skills = row_data["skills"]

        for col_idx, (_, key, _) in enumerate(COLUMNS, start=1):
            raw_val = idx if key == "stt" else row_data.get(key, "")

            if key in ("description", "requirements") and raw_val:
                cell = ws.cell(row=row_num, column=col_idx, value=build_rich_text(str(raw_val), extra_skills))
                cell.alignment = wrap_top
            elif key == "url" and raw_val:
                cell = ws.cell(row=row_num, column=col_idx, value=str(raw_val))
                cell.hyperlink = str(raw_val)
                cell.font = link_font
                cell.alignment = wrap_top
            else:
                cell = ws.cell(row=row_num, column=col_idx, value=raw_val)
                if key == "title":
                    cell.font = bold_title_font
                    cell.alignment = wrap_top
                elif key == "experience_summary":
                    cell.font = exp_col_font
                    cell.alignment = center_top
                elif key in ("stt", "source", "work_mode", "posted"):
                    cell.font = cell_font
                    cell.alignment = center_top
                else:
                    cell.font = cell_font
                    cell.alignment = wrap_top

            cell.fill = row_fill
            cell.border = cell_border

        ws.row_dimensions[row_num].height = _estimate_row_height(
            str(row_data.get("description", "")),
            str(row_data.get("requirements", "")),
        )

    ws.freeze_panes = "A2"
    if row_count > 0:
        last_col = get_column_letter(len(COLUMNS))
        ws.auto_filter.ref = f"A1:{last_col}{row_count + 1}"

    wb.save(out)
    return out


def reformat_excel_file(
    input_path: Union[str, Path],
    output_path: Optional[Union[str, Path]] = None,
    default_source: str = "itviec",
) -> Path:
    """Read an existing JobRadar Excel file and re-export it using the 13-column rich-text standard."""
    src = Path(input_path)
    dst = Path(output_path) if output_path else src

    wb = load_workbook(src, data_only=True)
    ws = wb.active
    sheet_name = ws.title

    headers = [str(ws.cell(row=1, column=c).value or "").strip() for c in range(1, ws.max_column + 1)]
    header_map = {
        "Source": "source",
        "Title": "title",
        "Company": "company",
        "Location": "location",
        "Work Mode": "work_mode",
        "Experience": "experience_summary",
        "Salary": "salary",
        "Skills": "skills",
        "Posted": "posted",
        "Job Description": "description",
        "Requirements": "requirements",
        "URL": "url",
    }

    records: list[dict] = []
    for r in range(2, ws.max_row + 1):
        rec: dict = {"source": default_source}
        has_data = False
        for c, h in enumerate(headers, start=1):
            key = header_map.get(h)
            if not key:
                continue
            val = ws.cell(row=r, column=c).value
            if val is not None and str(val).strip():
                has_data = True
                rec[key] = str(val).strip()
        if has_data:
            records.append(rec)

    wb.close()
    return export_jobs_to_excel(records, dst, sheet_name=sheet_name)
