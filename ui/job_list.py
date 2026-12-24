"""Fluent 2 responsive Split-View Job List screen (FlowLayout bars + adaptive Splitter)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.db import DatabaseConnectionError, JobRadarDB
from core.exporter import export_jobs_to_excel
from core.roles import ROLE_NAMES
from core.sources.base import list_registered_sources
from ui.fluent.metrics import SPACE_M, SPACE_M_NUDGE, SPACE_NONE, SPACE_S
from ui.fluent.style import apply_accessible_identity, set_fluent_property
from ui.fluent.theme import FluentThemeManager
from ui.job_detail import JobDetailPanel
from ui.scan_worker import ScanWorker
from ui.widgets import FlowLayout, make_labeled_field

LEVEL_OPTIONS = ["Tất cả", "Intern/Fresher", "Junior", "Middle", "Senior", "Lead/Manager", "Not specified"]
WORK_MODE_OPTIONS = ["Tất cả", "Hybrid", "At office", "Remote"]
APPLIED_OPTIONS = [
    ("Tất cả", "all"),
    ("Chưa nộp", "not_applied"),
    ("Đã nộp", "applied"),
]
TIME_OPTIONS = [
    ("Tất cả thời gian", None),
    ("7 ngày gần nhất", 7),
    ("30 ngày gần nhất", 30),
]
PAGE_OPTIONS = [
    ("Tất cả trang", None),
    ("1 trang (~20 job)", 1),
    ("3 trang (~60 job)", 3),
]

SPLIT_BREAKPOINT_PX = 960
COMPACT_TABLE_BREAKPOINT_PX = 560


class JobListWidget(QWidget):
    """Fluent 2 responsive workspace: FlowLayout scan/filter bars + adaptive Split-View."""

    data_changed = Signal()
    status_changed = Signal(str, int)  # (status_message, visible_job_count)
    application_toggled = Signal(int, bool)  # job_id, is_applied
    application_saved = Signal(int, bool, str, str)  # job_id, is_applied, status, notes

    def __init__(
        self,
        db: JobRadarDB,
        theme_manager: Optional[FluentThemeManager] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._theme_manager = theme_manager
        self._jobs: list[dict[str, Any]] = []
        self._worker: Optional[ScanWorker] = None
        self._source_checkboxes: dict[str, QCheckBox] = {}
        self._updating_table = False
        self._build_ui()
        self._setup_shortcuts()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_M, SPACE_M_NUDGE, SPACE_M, SPACE_M_NUDGE)
        root.setSpacing(SPACE_S)

        # --- Row 1: Fluent Card Scan Bar ---
        scan_frame = QFrame()
        set_fluent_property(scan_frame, "fluentRole", "card")
        scan_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        scan_flow = FlowLayout(scan_frame, margin=SPACE_M_NUDGE, h_spacing=SPACE_M, v_spacing=SPACE_S)

        sources_group = QWidget()
        src_row = QHBoxLayout(sources_group)
        src_row.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        src_row.setSpacing(SPACE_S)
        src_lbl = QLabel("Nguồn:")
        set_fluent_property(src_lbl, "fluentTextRole", "caption")
        src_row.addWidget(src_lbl)
        for source_id, display_name in list_registered_sources():
            cb = QCheckBox(display_name)
            cb.setChecked(source_id == "itviec")
            self._source_checkboxes[source_id] = cb
            src_row.addWidget(cb)
        scan_flow.addWidget(sources_group)

        self.cmb_scan_role = QComboBox()
        self.cmb_scan_role.addItem("Tất cả 8 Role")
        self.cmb_scan_role.addItems(ROLE_NAMES)
        self.cmb_scan_role.setCurrentText("QA/QC")
        scan_flow.addWidget(make_labeled_field("Role quét:", self.cmb_scan_role))

        self.cmb_scan_pages = QComboBox()
        for label, val in PAGE_OPTIONS:
            self.cmb_scan_pages.addItem(label, val)
        scan_flow.addWidget(make_labeled_field("Số trang:", self.cmb_scan_pages))

        self.btn_scan = QPushButton("Quét ngay")
        set_fluent_property(self.btn_scan, "fluentAppearance", "primary")
        apply_accessible_identity(self.btn_scan, name="Bắt đầu quét job IT tại TP.HCM")
        self.btn_scan.clicked.connect(self.start_scan)
        scan_flow.addWidget(self.btn_scan)

        self.btn_cancel = QPushButton("Hủy")
        set_fluent_property(self.btn_cancel, "fluentAppearance", "danger")
        apply_accessible_identity(self.btn_cancel, name="Hủy tiến trình quét đang chạy")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_scan)
        scan_flow.addWidget(self.btn_cancel)

        self.btn_export = QPushButton("Xuất Excel")
        set_fluent_property(self.btn_export, "fluentAppearance", "secondary")
        apply_accessible_identity(self.btn_export, name="Xuất danh sách job đang lọc ra file Excel")
        self.btn_export.clicked.connect(self.export_filtered_jobs)
        scan_flow.addWidget(self.btn_export)

        self.btn_toggle_filters = QPushButton("Bộ lọc")
        self.btn_toggle_filters.setCheckable(True)
        self.btn_toggle_filters.setChecked(True)
        set_fluent_property(self.btn_toggle_filters, "fluentAppearance", "subtle")
        apply_accessible_identity(self.btn_toggle_filters, name="Ẩn hoặc hiện thanh bộ lọc")
        self.btn_toggle_filters.toggled.connect(self._toggle_filter_bar)
        scan_flow.addWidget(self.btn_toggle_filters)

        root.addWidget(scan_frame)

        # Progress bar & status row
        status_row = QHBoxLayout()
        status_row.setSpacing(SPACE_M_NUDGE)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setMaximumHeight(10)
        self.progress_bar.setMaximumWidth(220)
        self.progress_bar.setVisible(False)
        status_row.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Sẵn sàng.")
        set_fluent_property(self.lbl_status, "fluentTextRole", "caption")
        self.lbl_status.setWordWrap(True)
        status_row.addWidget(self.lbl_status, stretch=1)
        root.addLayout(status_row)

        # --- Row 2: Collapsible Wrapping Filter Strip (no extra card inflation) ---
        self.filter_frame = QFrame()
        set_fluent_property(self.filter_frame, "fluentRole", "panel")
        self.filter_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        filter_flow = FlowLayout(self.filter_frame, margin=SPACE_S, h_spacing=SPACE_M_NUDGE, v_spacing=SPACE_S)

        self.cmb_filter_source = QComboBox()
        self.cmb_filter_source.addItem("Tất cả")
        for sid, _ in list_registered_sources():
            self.cmb_filter_source.addItem(sid)
        self.cmb_filter_source.currentIndexChanged.connect(self.refresh_jobs)

        self.cmb_filter_role = QComboBox()
        self.cmb_filter_role.addItem("Tất cả")
        self.cmb_filter_role.addItems(ROLE_NAMES)
        self.cmb_filter_role.currentIndexChanged.connect(self.refresh_jobs)

        self.cmb_filter_level = QComboBox()
        self.cmb_filter_level.addItems(LEVEL_OPTIONS)
        self.cmb_filter_level.currentIndexChanged.connect(self.refresh_jobs)

        self.cmb_filter_mode = QComboBox()
        self.cmb_filter_mode.addItems(WORK_MODE_OPTIONS)
        self.cmb_filter_mode.currentIndexChanged.connect(self.refresh_jobs)

        self.cmb_filter_applied = QComboBox()
        for label, val in APPLIED_OPTIONS:
            self.cmb_filter_applied.addItem(label, val)
        self.cmb_filter_applied.currentIndexChanged.connect(self.refresh_jobs)

        self.cmb_filter_days = QComboBox()
        for label, val in TIME_OPTIONS:
            self.cmb_filter_days.addItem(label, val)
        self.cmb_filter_days.currentIndexChanged.connect(self.refresh_jobs)

        self.txt_filter_skill = QLineEdit()
        self.txt_filter_skill.setMinimumWidth(220)
        self.txt_filter_skill.setPlaceholderText("Tìm kỹ năng / tiêu đề / công ty (Ctrl+F)...")
        self.txt_filter_skill.setClearButtonEnabled(True)
        self.txt_filter_skill.returnPressed.connect(self.refresh_jobs)
        self.txt_filter_skill.textChanged.connect(self.refresh_jobs)

        self.btn_clear_filters = QPushButton("Xóa lọc")
        set_fluent_property(self.btn_clear_filters, "fluentAppearance", "subtle")
        self.btn_clear_filters.clicked.connect(self.clear_filters)

        for lbl, widget in (
            ("Nguồn:", self.cmb_filter_source),
            ("Role:", self.cmb_filter_role),
            ("Cấp bậc:", self.cmb_filter_level),
            ("Hình thức:", self.cmb_filter_mode),
            ("Ứng tuyển:", self.cmb_filter_applied),
            ("Thời gian:", self.cmb_filter_days),
        ):
            filter_flow.addWidget(make_labeled_field(lbl, widget))

        filter_flow.addWidget(self.txt_filter_skill)
        filter_flow.addWidget(self.btn_clear_filters)
        root.addWidget(self.filter_frame)

        # --- Row 3: Adaptive Split-View (Horizontal wide / Vertical compact) ---
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Nộp", "Nguồn", "Tiêu đề", "Công ty", "Role", "Kinh nghiệm", "Hình thức", "Đăng"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumWidth(300)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(3, 155)

        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.itemChanged.connect(self._on_table_item_changed)

        self.detail_panel = JobDetailPanel(theme_manager=self._theme_manager)
        self.detail_panel.application_saved.connect(self.application_saved.emit)

        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self.detail_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        root.addWidget(self.splitter, stretch=1)

    def _toggle_filter_bar(self, checked: bool) -> None:
        self.filter_frame.setVisible(checked)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.txt_filter_skill.setFocus)
        QShortcut(QKeySequence("Escape"), self, activated=self.cancel_scan)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout(self.width())

    def _apply_responsive_layout(self, width: int) -> None:
        desired = Qt.Orientation.Horizontal if width >= SPLIT_BREAKPOINT_PX else Qt.Orientation.Vertical
        if self.splitter.orientation() != desired:
            self.splitter.setOrientation(desired)
            if desired == Qt.Orientation.Horizontal:
                self.splitter.setSizes([int(width * 0.58), int(width * 0.42)])
            else:
                h = max(400, self.height())
                self.splitter.setSizes([int(h * 0.48), int(h * 0.52)])

        table_w = self.table.width() if self.table.width() > 0 else width
        compact_table = table_w < COMPACT_TABLE_BREAKPOINT_PX
        self.table.setColumnHidden(1, compact_table)
        self.table.setColumnHidden(7, compact_table)

    def apply_default_settings(self, settings: dict[str, str]) -> None:
        default_role = settings.get("default_role")
        if default_role:
            idx = self.cmb_scan_role.findText(default_role)
            if idx >= 0:
                self.cmb_scan_role.setCurrentIndex(idx)

        default_pages = settings.get("default_max_pages")
        if default_pages is not None:
            target = None if default_pages in ("", "all", "None") else int(default_pages)
            for i in range(self.cmb_scan_pages.count()):
                if self.cmb_scan_pages.itemData(i) == target:
                    self.cmb_scan_pages.setCurrentIndex(i)
                    break

    def apply_skill_drilldown(self, skill: str, role: Optional[str] = None) -> None:
        self.cmb_filter_source.blockSignals(True)
        self.cmb_filter_role.blockSignals(True)
        self.txt_filter_skill.blockSignals(True)
        try:
            self.cmb_filter_source.setCurrentIndex(0)
            if role and self.cmb_filter_role.findText(role) >= 0:
                self.cmb_filter_role.setCurrentText(role)
            else:
                self.cmb_filter_role.setCurrentIndex(0)
            self.txt_filter_skill.setText(skill)
        finally:
            self.cmb_filter_source.blockSignals(False)
            self.cmb_filter_role.blockSignals(False)
            self.txt_filter_skill.blockSignals(False)
        self.refresh_jobs()

    def clear_filters(self) -> None:
        for cmb in (
            self.cmb_filter_source,
            self.cmb_filter_role,
            self.cmb_filter_level,
            self.cmb_filter_mode,
            self.cmb_filter_applied,
            self.cmb_filter_days,
        ):
            cmb.blockSignals(True)
            cmb.setCurrentIndex(0)
            cmb.blockSignals(False)
        self.txt_filter_skill.blockSignals(True)
        self.txt_filter_skill.clear()
        self.txt_filter_skill.blockSignals(False)
        self.refresh_jobs()

    def refresh_jobs(self) -> None:
        try:
            self._jobs = self.db.query_jobs(
                source=self.cmb_filter_source.currentText(),
                role=self.cmb_filter_role.currentText(),
                level=self.cmb_filter_level.currentText(),
                work_mode=self.cmb_filter_mode.currentText(),
                skill_keyword=self.txt_filter_skill.text(),
                applied_filter=self.cmb_filter_applied.currentData(),
                days=self.cmb_filter_days.currentData(),
                hcmc_only=True,
            )
        except DatabaseConnectionError as exc:
            msg = "Lỗi kết nối MySQL — kiểm tra MySQL80 và file .env."
            self.lbl_status.setText(msg)
            self._jobs = []
            self._populate_table()
            self.status_changed.emit(msg, 0)
            QMessageBox.warning(self, "Lỗi kết nối MySQL", str(exc))
            return

        self._populate_table()
        if not self._jobs:
            msg = "Chưa có job phù hợp bộ lọc. Chọn Role và bấm 'Quét ngay'."
            self.lbl_status.setText(msg)
            self.detail_panel.set_job(None)
            self.status_changed.emit(msg, 0)
        else:
            msg = f"Đang hiển thị {len(self._jobs)} job IT tại TP.HCM."
            self.lbl_status.setText(msg)
            self.status_changed.emit(msg, len(self._jobs))

    def _populate_table(self) -> None:
        self._updating_table = True
        try:
            self.table.setRowCount(len(self._jobs))
            for r, job in enumerate(self._jobs):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                chk_item.setCheckState(Qt.CheckState.Checked if job.get("is_applied") else Qt.CheckState.Unchecked)
                chk_item.setData(Qt.ItemDataRole.UserRole, job.get("id"))
                self.table.setItem(r, 0, chk_item)

                sources = job.get("sources") or [job.get("source", "itviec")]
                vals = [
                    ", ".join(sources),
                    job.get("title", ""),
                    job.get("company", ""),
                    job.get("role", ""),
                    job.get("experience_summary", ""),
                    job.get("work_mode", ""),
                    job.get("posted", ""),
                ]
                for c, val in enumerate(vals, start=1):
                    item = QTableWidgetItem(str(val))
                    item.setToolTip(str(val))
                    self.table.setItem(r, c, item)
        finally:
            self._updating_table = False

    def _on_row_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row_idx = rows[0].row()
        if 0 <= row_idx < len(self._jobs):
            job = self._jobs[row_idx]
            links = []
            if job.get("id"):
                try:
                    links = self.db.get_job_links(int(job["id"]))
                except Exception:
                    links = []
            self.detail_panel.set_job(job, links)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() != 0:
            return
        job_id = item.data(Qt.ItemDataRole.UserRole)
        if job_id is None:
            return
        is_applied = item.checkState() == Qt.CheckState.Checked
        self.application_toggled.emit(int(job_id), is_applied)

    def start_scan(self) -> None:
        if self._worker and self._worker.isRunning():
            return

        selected_sources = [sid for sid, cb in self._source_checkboxes.items() if cb.isChecked()]
        if not selected_sources:
            QMessageBox.information(self, "Chọn nguồn", "Vui lòng chọn ít nhất 1 website nguồn để quét.")
            return

        role_text = self.cmb_scan_role.currentText()
        roles = list(ROLE_NAMES) if role_text.startswith("Tất cả") else [role_text]
        max_pages = self.cmb_scan_pages.currentData()

        self.btn_scan.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.lbl_status.setText("Đang khởi động luồng quét ngầm...")

        self._worker = ScanWorker(self.db, selected_sources, roles, max_pages=max_pages, parent=self)
        self._worker.progress_message.connect(self._on_scan_progress)
        self._worker.scan_finished.connect(self._on_scan_finished)
        self._worker.scan_error.connect(self._on_scan_error)
        self._worker.start()

    def _on_scan_progress(self, msg: str) -> None:
        self.lbl_status.setText(msg)
        self.status_changed.emit(msg, len(self._jobs))

    def cancel_scan(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self.btn_cancel.setEnabled(False)

    def _on_scan_finished(self, summary) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.refresh_jobs()
        self.data_changed.emit()
        status_txt = "Đã hủy quét" if summary.cancelled else "Quét hoàn tất"
        msg = (
            f"{status_txt}: {summary.pages_scanned} trang | "
            f"{summary.total_new} job mới | bỏ qua {summary.total_skipped_known} URL trùng."
        )
        self.lbl_status.setText(msg)
        self.status_changed.emit(msg, len(self._jobs))

    def _on_scan_error(self, error_msg: str) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.lbl_status.setText("Quét gặp lỗi.")
        self.status_changed.emit("Quét gặp lỗi.", len(self._jobs))
        QMessageBox.critical(self, "Lỗi khi quét job", error_msg)

    def export_filtered_jobs(self) -> None:
        if not self._jobs:
            QMessageBox.information(self, "Xuất Excel", "Không có job nào trong danh sách hiện tại để xuất.")
            return

        default_name = f"jobradar_hcm_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        default_path = str(Path("output") / default_name)
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Xuất danh sách job đang lọc ra Excel",
            default_path,
            "Excel Files (*.xlsx)",
        )
        if not file_path:
            return

        try:
            saved = export_jobs_to_excel(self._jobs, file_path, sheet_name="JobRadar HCM")
            QMessageBox.information(
                self,
                "Xuất Excel thành công",
                f"Đã xuất {len(self._jobs)} job theo chuẩn rich-text tới:\n{saved}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi xuất Excel", str(exc))
