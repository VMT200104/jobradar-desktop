"""Right/Bottom Split-View Job Detail panel with responsive FlowLayout & WCAG-friendly HTML."""

from __future__ import annotations

import html
import re
from typing import Any, Optional

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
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
from ui.widgets import FlowLayout, make_labeled_field

APP_STATUSES = ["saved", "applied", "interview", "offer", "rejected"]


def _highlight_text_to_html(text: str, extra_skills: list[str]) -> str:
    """Render JD/Requirements with bold red experience/seniority and bold blue skills."""
    if not text:
        return "<p style='color:#4A5568;font-style:italic;'>Không có nội dung.</p>"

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
            out_lines.append(
                f"<p style='margin:10px 0 4px 0;font-weight:700;color:#111827;font-size:14px;'>"
                f"{html.escape(stripped)}</p>"
            )
            continue

        spans: list[tuple[int, int, int, str]] = []
        for m in EXPERIENCE_NUM_RE.finditer(stripped):
            spans.append((m.start(), m.end(), 1, "#B91C1C"))
        for m in SENIORITY_RE.finditer(stripped):
            spans.append((m.start(), m.end(), 2, "#B91C1C"))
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

        out_lines.append(f"<p style='margin:3px 0;line-height:1.55;font-size:14px;color:#1A202C;'>{''.join(buf)}</p>")

    return "".join(out_lines)


class JobDetailPanel(QWidget):
    """Responsive detail panel: wraps actions & metadata cleanly at any width."""

    application_saved = Signal(int, bool, str, str)  # job_id, is_applied, status, notes

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._current_job: Optional[dict[str, Any]] = None
        self._extra_link_buttons: list[QPushButton] = []
        self._build_ui()

    def _build_ui(self) -> None:
        self.setMinimumWidth(260)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        # Header card
        header_card = QFrame()
        header_card.setObjectName("detailHeaderCard")
        header_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        hdr_layout = QVBoxLayout(header_card)
        hdr_layout.setContentsMargins(12, 10, 12, 10)
        hdr_layout.setSpacing(6)

        self.lbl_title = QLabel("Chọn một job để xem chi tiết")
        self.lbl_title.setObjectName("detailTitle")
        self.lbl_title.setWordWrap(True)
        hdr_layout.addWidget(self.lbl_title)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("detailMeta")
        self.lbl_meta.setWordWrap(True)
        hdr_layout.addWidget(self.lbl_meta)

        self.lbl_skills = QLabel("")
        self.lbl_skills.setObjectName("detailSkills")
        self.lbl_skills.setWordWrap(True)
        hdr_layout.addWidget(self.lbl_skills)

        # Wrapping action buttons (Apply + multi-source links)
        actions_widget = QWidget()
        actions_widget.setObjectName("transparentWrap")
        self.actions_flow = FlowLayout(actions_widget, margin=0, h_spacing=8, v_spacing=6)
        self.btn_apply = QPushButton("Mở link Apply")
        self.btn_apply.setObjectName("primaryButton")
        self.btn_apply.setAccessibleName("Mở link ứng tuyển trên trình duyệt")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._open_primary_url)
        self.actions_flow.addWidget(self.btn_apply)
        hdr_layout.addWidget(actions_widget)

        root.addWidget(header_card)

        # Application tracking card
        app_frame = QFrame()
        app_frame.setObjectName("applicationBox")
        app_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        app_layout = QVBoxLayout(app_frame)
        app_layout.setContentsMargins(12, 8, 12, 8)
        app_layout.setSpacing(6)

        controls_widget = QWidget()
        controls_widget.setObjectName("transparentWrap")
        controls_flow = FlowLayout(controls_widget, margin=0, h_spacing=10, v_spacing=6)

        self.chk_applied = QCheckBox("Đã nộp")
        self.chk_applied.setAccessibleName("Đánh dấu đã nộp đơn")
        self.chk_applied.setEnabled(False)
        controls_flow.addWidget(self.chk_applied)

        self.cmb_status = QComboBox()
        self.cmb_status.addItems(APP_STATUSES)
        self.cmb_status.setAccessibleName("Trạng thái ứng tuyển")
        self.cmb_status.setEnabled(False)
        controls_flow.addWidget(make_labeled_field("Trạng thái:", self.cmb_status))

        self.btn_save_app = QPushButton("Lưu ứng tuyển")
        self.btn_save_app.setAccessibleName("Lưu trạng thái và ghi chú ứng tuyển")
        self.btn_save_app.setEnabled(False)
        self.btn_save_app.clicked.connect(self._emit_save_application)
        controls_flow.addWidget(self.btn_save_app)
        app_layout.addWidget(controls_widget)

        self.txt_notes = QTextEdit()
        self.txt_notes.setPlaceholderText("Ghi chú ứng tuyển (lịch phỏng vấn, HR, mức lương trao đổi...)")
        self.txt_notes.setMaximumHeight(64)
        self.txt_notes.setEnabled(False)
        app_layout.addWidget(self.txt_notes)
        root.addWidget(app_frame)

        # Scrollable JD & Requirements browser
        self.browser = QTextBrowser()
        self.browser.setObjectName("detailBrowser")
        self.browser.setOpenExternalLinks(True)
        self.browser.setMinimumHeight(200)
        root.addWidget(self.browser, stretch=1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _clear_extra_links(self) -> None:
        for btn in self._extra_link_buttons:
            self.actions_flow.removeWidget(btn)
            btn.deleteLater()
        self._extra_link_buttons.clear()

    def set_job(self, job: Optional[dict[str, Any]], source_links: Optional[list[dict[str, Any]]] = None) -> None:
        self._current_job = job
        self._clear_extra_links()

        if not job:
            self.lbl_title.setText("Chọn một job để xem chi tiết")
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
            f"<b>Kinh nghiệm:</b> <span style='color:#B91C1C;font-weight:700;'>{html.escape(str(job.get('experience_summary', '')))}</span> ({html.escape(str(job.get('level', '')))})",
            f"<b>Hình thức:</b> {html.escape(str(job.get('work_mode', '')))}",
            f"<b>Lương:</b> {html.escape(str(job.get('salary', job.get('salary_raw', ''))))}",
            f"<b>Nguồn:</b> {html.escape(', '.join(sources))}",
            f"<b>Địa chỉ:</b> {html.escape(str(job.get('location', job.get('location_raw', ''))))}",
        ]
        self.lbl_meta.setText(" &nbsp;•&nbsp; ".join(meta_parts))

        skills = job.get("skills") or []
        self.lbl_skills.setText("Kỹ năng: " + (", ".join(skills) if skills else "Chưa gắn tag"))

        self.btn_apply.setEnabled(bool(job.get("url")))

        if source_links and len(source_links) > 1:
            for link in source_links:
                src_name = str(link.get("source", "")).upper()
                url = str(link.get("url", ""))
                if not url:
                    continue
                btn = QPushButton(f"Mở {src_name}")
                btn.clicked.connect(lambda _checked=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                self.actions_flow.addWidget(btn)
                self._extra_link_buttons.append(btn)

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
            "<div style='max-width:74ch;'>"
            "<h3 style='color:#1F4E78;margin:0 0 6px 0;font-size:15px;'>Mô tả công việc (Job Description)</h3>"
            f"{jd_html}"
            "<hr style='border:0;border-top:1px solid #E2E8F0;margin:14px 0;'/>"
            "<h3 style='color:#1F4E78;margin:0 0 6px 0;font-size:15px;'>Yêu cầu (Requirements)</h3>"
            f"{req_html}"
            "</div>"
        )
        self.browser.setHtml(full_html)

    def _open_primary_url(self) -> None:
        if not self._current_job:
            return
        url = str(self._current_job.get("url") or "")
        if url:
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
