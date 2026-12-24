"""Base plugin interface and registry for multi-source job crawlers."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional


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


class BaseJobSource(ABC):
    """Abstract base class for every job website plugin in core/sources/."""

    source_id: str = ""
    display_name: str = ""

    def __init__(
        self,
        delay_range: tuple[float, float] = (1.0, 1.8),
        timeout: int = 20,
        use_playwright_fallback: bool = True,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.delay_range = delay_range
        self.timeout = timeout
        self.use_playwright_fallback = use_playwright_fallback
        self.on_progress = on_progress or (lambda msg: None)

    def _log(self, msg: str) -> None:
        self.on_progress(msg)

    @abstractmethod
    def crawl_role(
        self,
        role_name: str,
        max_pages: Optional[int] = None,
        known_urls: Optional[set[str]] = None,
        cancel_event: Optional[threading.Event] = None,
        on_known_url: Optional[Callable[[str], None]] = None,
        fetch_details: bool = True,
    ) -> tuple[list[JobItem], int]:
        """Crawl jobs for a standard role name in HCMC.

        Returns (new_jobs, pages_scanned).
        Must skip fetching detail pages for any URL in known_urls and stop promptly
        when cancel_event is set.
        """

    def close(self) -> None:
        """Release any open HTTP/browser resources."""

    def __enter__(self) -> "BaseJobSource":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


SOURCE_REGISTRY: dict[str, type[BaseJobSource]] = {}


def register_source(cls: type[BaseJobSource]) -> type[BaseJobSource]:
    """Class decorator to register a BaseJobSource plugin."""
    if not cls.source_id:
        raise ValueError(f"{cls.__name__} must define a non-empty source_id")
    SOURCE_REGISTRY[cls.source_id] = cls
    return cls


def get_source_class(source_id: str) -> type[BaseJobSource]:
    if source_id not in SOURCE_REGISTRY:
        raise KeyError(f"Unknown job source: {source_id!r}. Registered: {list(SOURCE_REGISTRY)}")
    return SOURCE_REGISTRY[source_id]


def list_registered_sources() -> list[tuple[str, str]]:
    """Return list of (source_id, display_name) for UI checkboxes."""
    return [(sid, cls.display_name or sid) for sid, cls in SOURCE_REGISTRY.items()]
