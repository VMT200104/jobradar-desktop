"""IT Role definitions and title-first classification for JobRadar (8 core IT roles)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class RoleDefinition:
    name: str
    itviec_slug: str
    title_patterns: tuple[str, ...]
    skill_hints: tuple[str, ...]


ROLES: tuple[RoleDefinition, ...] = (
    RoleDefinition(
        name="QA/QC",
        itviec_slug="qa-qc",
        title_patterns=(
            r"\bqa\b", r"\bqc\b", r"\bqa/qc\b", r"\bqc/qa\b", r"\bqa\s*qc\b",
            r"\btester\b", r"\bplaytester\b", r"\bsdet\b", r"\bquality\s+assurance\b",
            r"\bquality\s+control\b", r"\bquality\s+engineer\b", r"\btest\s+engineer\b",
            r"\bautomation\s+test", r"\bmanual\s+test", r"\btest\s+lead\b",
        ),
        skill_hints=("QA QC", "Tester", "Manual Tester", "Automation Test", "Playwright", "Selenium"),
    ),
    RoleDefinition(
        name="BA/PM",
        itviec_slug="business-analyst",
        title_patterns=(
            r"\bbusiness\s+analyst\b", r"\bproduct\s+manager\b", r"\bproduct\s+owner\b",
            r"\bproject\s+manager\b", r"\bscrum\s+master\b", r"\bprogram\s+manager\b",
            r"\bassociate\s+product\b", r"\bit\s+ba\b", r"\bsystem\s+analyst\b",
        ),
        skill_hints=("Business Analysis", "Product Management", "Project Management"),
    ),
    RoleDefinition(
        name="Fullstack",
        itviec_slug="fullstack",
        title_patterns=(
            r"\bfull[\s-]*stack\b",
        ),
        skill_hints=("Fullstack",),
    ),
    RoleDefinition(
        name="Mobile",
        itviec_slug="mobile",
        title_patterns=(
            r"\bmobile\b", r"\bios\b", r"\bandroid\b", r"\bflutter\b",
            r"\breact\s+native\b", r"\bswift\b", r"\bkotlin\b",
        ),
        skill_hints=("iOS", "Android", "Flutter", "React Native", "Swift", "Kotlin"),
    ),
    RoleDefinition(
        name="Data",
        itviec_slug="data",
        title_patterns=(
            r"\bdata\s+engineer\b", r"\bdata\s+analyst\b", r"\bdata\s+scientist\b",
            r"\bbi\s+developer\b", r"\bbusiness\s+intelligence\b", r"\bmachine\s+learning\b",
            r"\bai\s+engineer\b", r"\bml\s+engineer\b", r"\banalytics\s+engineer\b",
        ),
        skill_hints=("Data Engineer", "Data Analyst", "Machine Learning", "Spark", "Airflow", "Power BI"),
    ),
    RoleDefinition(
        name="DevOps",
        itviec_slug="devops",
        title_patterns=(
            r"\bdevops\b", r"\bsre\b", r"\bsite\s+reliability\b",
            r"\bcloud\s+engineer\b", r"\binfrastructure\b", r"\bsystem\s+engineer\b",
            r"\bplatform\s+engineer\b", r"\bdevsecops\b",
        ),
        skill_hints=("DevOps", "Kubernetes", "Terraform", "AWS", "Docker", "CI/CD"),
    ),
    RoleDefinition(
        name="Frontend",
        itviec_slug="frontend",
        title_patterns=(
            r"\bfront[\s-]*end\b", r"\bfrontend\b", r"\breact(?:js)?\b",
            r"\bvue(?:js)?\b", r"\bangular\b", r"\bnext\.?js\b", r"\bui\s+developer\b",
        ),
        skill_hints=("ReactJS", "VueJS", "Angular", "NextJS", "HTML5", "CSS"),
    ),
    RoleDefinition(
        name="Backend",
        itviec_slug="backend",
        title_patterns=(
            r"\bback[\s-]*end\b", r"\bbackend\b", r"\bjava\s+dev", r"\bpython\s+dev",
            r"\bgolang\b", r"\b\.net\b", r"\bnode\.?js\b", r"\bphp\b", r"\bruby\b",
            r"\bc#\s+dev", r"\bspring\s+boot\b", r"\bsoftware\s+engineer\b",
        ),
        skill_hints=("Java", "Python", "Golang", "NodeJS", ".NET", "Spring", "PHP"),
    ),
)

ROLE_NAMES: list[str] = [r.name for r in ROLES]
ROLE_BY_NAME: dict[str, RoleDefinition] = {r.name: r for r in ROLES}


def get_itviec_slug(role_name: str) -> str:
    """Return ITviec URL slug for a standard role name (defaults to lowercase slug)."""
    role = ROLE_BY_NAME.get(role_name)
    if role:
        return role.itviec_slug
    return re.sub(r"[^a-z0-9]+", "-", role_name.lower()).strip("-")


def classify_role(
    title: str,
    skills: Iterable[str] = (),
    fallback_role: Optional[str] = None,
) -> str:
    """Classify a job into one of the 8 standard IT roles.

    Title matches always take precedence over secondary skill tags so that
    e.g. 'Business Analyst' or 'Associate Product Manager' tagged with 'QA QC'
    is accurately classified as 'BA/PM' instead of 'QA/QC'.
    """
    title_text = (title or "").strip()
    if title_text:
        for role in ROLES:
            for pattern in role.title_patterns:
                if re.search(pattern, title_text, re.IGNORECASE):
                    return role.name

    # Secondary check on skill tags if title was generic
    skills_lower = {str(s).strip().lower() for s in skills if str(s).strip()}
    if skills_lower:
        best_role = None
        best_hits = 0
        for role in ROLES:
            hits = sum(1 for hint in role.skill_hints if hint.lower() in skills_lower)
            if hits > best_hits:
                best_hits = hits
                best_role = role.name
        if best_role:
            return best_role

    if fallback_role and fallback_role in ROLE_BY_NAME:
        return fallback_role
    return fallback_role or "Other"
