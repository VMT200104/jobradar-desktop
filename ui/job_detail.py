"""Right-hand Split-View Job Detail panel with HTML-highlighted JD & Requirements."""

from __future__ import annotations

import html
import re
from typing import Any, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.exporter import (
    CASE_SENSITIVE_SHORT,
    DEFAULT_KEYWORDS,
    EXPERIENCE_NUM_RE,
    SECTION_HEADING_RE,
    SENIORITY_RE,
)

APP_STATUSES = ["saved", "applied", "interview", "offer", "rejected"]


def _highlight_text_to_html(text: str, extra_skills: list[str]) -> str:
    """Render JD/Requirements with bold red experience/seniority and bold blue skills."""
    if not text:
        return "<i style='color:#666;'>Không có nội dung.</i>"

    ci_terms = sorted(
        {t for t in list(DEFAULT_KEYWORDS) + list(extra_skills) if len(t) >= 2 and t not in CASE_SENSITIVE_SHORT},
        key=len,
        reverse=True,
    )
    cs_terms = sorted(
        {t for t in list(DEFAULT_KEYWORDS) + list(extra_skills) if t in CASE_SENSITIVE_SHORT},
        key=len,
        reverse=True,
    )
    ci_pat = (
        re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in ci_terms) + r")(?![A-Za-z0-9_])", re.I)
        if ci_terms
        else None
    )
    cs_pat = (
        re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in cs_terms) + r")(?![A-Za-z0-9_])")
        if cs_terms
        else None
    )

    out_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if SECTION_HEADING_RE.match(stripped):
            out_lines.append(f"<p style='margin:8px 0 3px 0;font-weight:700;color:#111;'>{html.escape(stripped)}</p>")
            continue

        spans: list[tuple[int, int, int, str]] = []
        for m in EXPERIENCE_NUM_RE.finditer(stripped):
            spans.append((m.start(), m.end(), 1, "#C00000"))
        for m in SENIORITY_RE.finditer(stripped):
            spans.append((m.start(), m.end(), 2, "#C00000"))
        if cs_pat:
            for m in cs_pat.finditer(stripped):
                spans.append((m.start(), m.end(), 3, "#1F4E78"))
        if ci_pat:
            for m in ci_pat.finditer(stripped):
                spans.append((m.start(), m.end(), 3, "#1F4E78"))

        spans.sort(key=lambda s: (s[2], -(s[1] - s[0]), s[0]))
        chosen: list[tuple[int, int, str]] = []
        for start, end, _, color in spans:
            if any(not (end <= cs or start >= ce) for cs, ce, _ in chosen):
                continue
            chosen.append((start, end, color))
        chosen.sort(key=lambda c: c[0])

        buf: list[str] = []
        cursor = 0
        for start, end, color in chosen:
            if start > cursor:
                buf.append(html.escape(stripped[cursor:start]))
            buf.append(f"<b style='color:{color};'>{html.escape(stripped[start:end])}</b>")
            cursor = end
        if cursor < len(stripped):
            buf.append(html.escape(stripped[cursor:]))

        out_lines.append(f"<p style='margin:2px 0;line-height:1.45;'>{''.join(buf)}</p>")

    return "".join(out_lines)


class JobDetailPanel(QWidget):
    """Displays selected job details, multi-source links, Apply button, and application tracker."""

    application_saved = Signal(int, bool, str, str)  # job_id, is_applied, status, notes

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._current_job: Optional[dict[str, Any]] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(8)

        # Header
        self.lbl_title = QLabel("Chọn một job bên trái để xem chi tiết")
        self.lbl_title.setObjectName("detailTitle")
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #1F4E78;")
        root.addWidget(self.lbl_title)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setWordWrap(True)
        self.lbl_meta.setStyleSheet("color: #4A5568; font-size: 12px;")
        root.addWidget(self.lbl_meta)

        self.lbl_skills = QLabel("")
        self.lbl_skills.setWordWrap(True)
        self.lbl_skills.setStyleSheet("color: #1F4E78; font-weight: 600; font-size: 12px;")
        root.addWidget(self.lbl_skills)

        # Action row: Apply + Source links
        action_row = QHBoxLayout()
        self.btn_apply = QPushButton("Mở link Apply")
        self.btn_apply.setObjectName("primaryButton")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._open_primary_url)
        action_row.addWidget(self.btn_apply)

        self.links_container = QHBoxLayout()
        self.links_container.setSpacing(6)
        action_row.addLayout(self.links_container)
        action_row.addStretch(1)
        root.addLayout(action_row)

        # Application tracking bar (wired in Slice 4)
        app_frame = QFrame()
        app_frame.setObjectName("applicationBox")
        app_frame.setFrameShape(QFrame.Shape.StyledPanel)
        app_layout = QVBoxLayout(app_frame)
        app_layout.setContentsMargins(8, 6, 8, 6)
        app_layout.setSpacing(6)

        top_app = QHBoxLayout()
        self.chk_applied = QCheckBox("Đã nộp")
        self.chk_applied.setEnabled(False)
        top_app.addWidget(self.chk_applied)

        top_app.addWidget(QLabel("Trạng thái:"))
        self.cmb_status = QComboBox()
        self.cmb_status.addItems(APP_STATUSES)
        self.cmb_status.setEnabled(False)
        top_app.addWidget(self.cmb_status)

        self.btn_save_app = QPushButton("Lưu ứng tuyển")
        self.btn_save_app.setEnabled(False)
        self.btn_save_app.clicked.connect(self._emit_save_application)
        top_app.addWidget(self.btn_save_app)
        top_app.addStretch(1)
        app_layout.addLayout(top_app)

        self.txt_notes = QTextEdit()
        self.txt_notes.setPlaceholderText("Ghi chú ứng tuyển (lịch phỏng vấn, HR, mức lương trao đổi...)")
        self.txt_notes.setMaximumHeight(58)
        self.txt_notes.setEnabled(False)
        app_layout.addWidget(self.txt_notes)
        root.addWidget(app_frame)

        # Scrollable JD & Requirements browser
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet("QTextBrowser { background: #FFFFFF; border: 1px solid #D9D9D9; padding: 8px; }")
        root.addWidget(self.browser, stretch=1)

    def _clear_extra_links(self) -> None:
        while self.links_container.count():
            item = self.links_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def set_job(self, job: Optional[dict[str, Any]], source_links: Optional[list[dict[str, Any]]] = None) -> None:
        self._current_job = job
        self._clear_extra_links()

        if not job:
            self.lbl_title.setText("Chọn một job bên trái để xem chi tiết")
            self.lbl_meta.setText("")
            self.lbl_skills.setText("")
            self.browser.setHtml("")
            for w in (self.btn_apply, self.chk_applied, self.cmb_status, self.btn_save_app, self.txt_notes):
                w.setEnabled(False)
            return

        self.lbl_title.setText(job.get("title", ""))
        sources = job.get("sources") or [job.get("source", "itviec")]
        meta_parts = [
            f"<b>Công ty:</b> {html.escape(str(job.get('company', '')))}",
            f"<b>Role:</b> {html.escape(str(job.get('role', '')))}",
            f"<b>Kinh nghiệm:</b> <span style='color:#C00000;font-weight:700;'>{html.escape(str(job.get('experience_summary', '')))}</span> ({html.escape(str(job.get('level', '')))})",
            f"<b>Hình thức:</b> {html.escape(str(job.get('work_mode', '')))}",
            f"<b>Lương:</b> {html.escape(str(job.get('salary', job.get('salary_raw', ''))))}",
            f"<b>Nguồn:</b> {html.escape(', '.join(sources))}",
            f"<b>Địa chỉ:</b> {html.escape(str(job.get('location', job.get('location_raw', ''))))}",
        ]
        self.lbl_meta.setText(" &nbsp;|&nbsp; ".join(meta_parts))

        skills = job.get("skills") or []
        self.lbl_skills.setText("Kỹ năng: " + (", ".join(skills) if skills else "Chưa gắn tag"))

        self.btn_apply.setEnabled(bool(job.get("url")))

        # Extra source buttons if job was merged across multiple websites
        if source_links and len(source_links) > 1:
            for link in source_links:
                src_name = str(link.get("source", "")).upper()
                url = str(link.get("url", ""))
                if not url:
                    continue
                btn = QPushButton(f"Mở {src_name}")
                btn.clicked.connect(lambda _checked=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                self.links_container.addWidget(btn)

        # Populate application fields
        for w in (self.chk_applied, self.cmb_status, self.btn_save_app, self.txt_notes):
            w.setEnabled(True)
        self.chk_applied.setChecked(bool(job.get("is_applied", 0)))
        status = str(job.get("app_status") or "saved")
        idx = self.cmb_status.findText(status)
        self.cmb_status.setCurrentIndex(idx if idx >= 0 else 0)
        self.txt_notes.setPlainText(str(job.get("app_notes") or ""))

        jd_html = _highlight_text_to_html(str(job.get("description") or ""), skills)
        req_html = _highlight_text_to_html(str(job.get("requirements") or ""), skills)
        full_html = (
            "<h3 style='color:#1F4E78;margin-top:0;'>Mô tả công việc (Job Description)</h3>"
            f"{jd_html}"
            "<hr style='border:0;border-top:1px solid #E2E8F0;margin:12px 0;'/>"
            "<h3 style='color:#1F4E78;'>Yêu cầu (Requirements)</h3>"
            f"{req_html}"
        )
        self.browser.setHtml(full_html)

    def _open_primary_url(self) -> None:
        if not self._current_job:
            return
        url = str(self._current_job.get("url") or "")
        if url:
            # Per SPEC: opening Apply link does NOT auto-tick Applied
            QDesktopServices.openUrl(QUrl(url))

    def _emit_save_application(self) -> None:
        if not self._current_job or not self._current_job.get("id"):
            return
        self.application_saved.emit(
            int(self._current_job["id"]),
            self.chk_applied.isChecked(),
            self.cmb_status.currentText(),
            self.txt_notes.toPlainText().strip(),
        )
