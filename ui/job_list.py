"""Split-View Job List screen: Scan controls, 6 filters + time range, table, detail panel, Excel export."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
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
from ui.job_detail import JobDetailPanel
from ui.scan_worker import ScanWorker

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


class JobListWidget(QWidget):
    """Main Split-View workspace for scanning, filtering, inspecting, and exporting IT jobs."""

    data_changed = Signal()
    application_toggled = Signal(int, bool)  # job_id, is_applied
    application_saved = Signal(int, bool, str, str)  # job_id, is_applied, status, notes

    def __init__(self, db: JobRadarDB, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._jobs: list[dict[str, Any]] = []
        self._worker: Optional[ScanWorker] = None
        self._source_checkboxes: dict[str, QCheckBox] = {}
        self._updating_table = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # --- Row 1: Scan Control Bar ---
        scan_frame = QFrame()
        scan_frame.setObjectName("scanBar")
        scan_frame.setFrameShape(QFrame.Shape.StyledPanel)
        scan_layout = QHBoxLayout(scan_frame)
        scan_layout.setContentsMargins(10, 6, 10, 6)
        scan_layout.setSpacing(10)

        scan_layout.addWidget(QLabel("Nguồn:"))
        for source_id, display_name in list_registered_sources():
            cb = QCheckBox(display_name)
            cb.setChecked(source_id == "itviec")
            self._source_checkboxes[source_id] = cb
            scan_layout.addWidget(cb)

        scan_layout.addWidget(QLabel("Role quét:"))
        self.cmb_scan_role = QComboBox()
        self.cmb_scan_role.addItem("Tất cả 8 Role")
        self.cmb_scan_role.addItems(ROLE_NAMES)
        self.cmb_scan_role.setCurrentText("QA/QC")
        scan_layout.addWidget(self.cmb_scan_role)

        scan_layout.addWidget(QLabel("Số trang:"))
        self.cmb_scan_pages = QComboBox()
        for label, val in PAGE_OPTIONS:
            self.cmb_scan_pages.addItem(label, val)
        scan_layout.addWidget(self.cmb_scan_pages)

        self.btn_scan = QPushButton("Quét ngay")
        self.btn_scan.setObjectName("primaryButton")
        self.btn_scan.clicked.connect(self.start_scan)
        scan_layout.addWidget(self.btn_scan)

        self.btn_cancel = QPushButton("Hủy")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_scan)
        scan_layout.addWidget(self.btn_cancel)

        self.btn_export = QPushButton("Xuất Excel")
        self.btn_export.clicked.connect(self.export_filtered_jobs)
        scan_layout.addWidget(self.btn_export)

        scan_layout.addStretch(1)
        root.addWidget(scan_frame)

        # Progress bar & status
        status_row = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setMaximumHeight(12)
        self.progress_bar.setVisible(False)
        status_row.addWidget(self.progress_bar, stretch=1)

        self.lbl_status = QLabel("Sẵn sàng.")
        self.lbl_status.setStyleSheet("color: #4A5568; font-size: 12px;")
        status_row.addWidget(self.lbl_status, stretch=2)
        root.addLayout(status_row)

        # --- Row 2: 6 Filters + Time Window ---
        filter_frame = QFrame()
        filter_frame.setObjectName("filterBar")
        filter_layout = QHBoxLayout(filter_frame)
        filter_layout.setContentsMargins(6, 4, 6, 4)
        filter_layout.setSpacing(8)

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
        self.txt_filter_skill.setPlaceholderText("Tìm kỹ năng / tiêu đề / công ty (VD: Playwright, SQL)...")
        self.txt_filter_skill.returnPressed.connect(self.refresh_jobs)
        self.txt_filter_skill.textChanged.connect(self.refresh_jobs)

        self.btn_clear_filters = QPushButton("Xóa lọc")
        self.btn_clear_filters.clicked.connect(self.clear_filters)

        for lbl, widget in (
            ("Nguồn:", self.cmb_filter_source),
            ("Role:", self.cmb_filter_role),
            ("Cấp bậc:", self.cmb_filter_level),
            ("Hình thức:", self.cmb_filter_mode),
            ("Ứng tuyển:", self.cmb_filter_applied),
            ("Thời gian:", self.cmb_filter_days),
        ):
            filter_layout.addWidget(QLabel(lbl))
            filter_layout.addWidget(widget)

        filter_layout.addWidget(self.txt_filter_skill, stretch=1)
        filter_layout.addWidget(self.btn_clear_filters)
        root.addWidget(filter_frame)

        # --- Row 3: Split-View (Left Table + Right Detail Panel) ---
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Đã nộp", "Nguồn", "Tiêu đề", "Công ty", "Role", "Kinh nghiệm", "Hình thức", "Đăng"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self.table.setColumnWidth(0, 62)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(2, 260)
        self.table.setColumnWidth(3, 170)
        self.table.setColumnWidth(4, 75)
        self.table.setColumnWidth(5, 105)
        self.table.setColumnWidth(6, 80)

        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.itemChanged.connect(self._on_table_item_changed)

        self.detail_panel = JobDetailPanel()
        self.detail_panel.application_saved.connect(self.application_saved.emit)

        splitter.addWidget(self.table)
        splitter.addWidget(self.detail_panel)
        splitter.setSizes([720, 520])
        root.addWidget(splitter, stretch=1)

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
        """Called when user clicks a skill bar in Stats tab."""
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
            self.lbl_status.setText("Lỗi kết nối MySQL — kiểm tra MySQL80 và file .env.")
            self._jobs = []
            self._populate_table()
            QMessageBox.warning(self, "Lỗi kết nối MySQL", str(exc))
            return

        self._populate_table()
        if not self._jobs:
            self.lbl_status.setText("Chưa có job phù hợp bộ lọc. Hãy chọn Role và bấm 'Quét ngay'.")
            self.detail_panel.set_job(None)
        else:
            self.lbl_status.setText(f"Đang hiển thị {len(self._jobs)} job IT tại TP.HCM.")

    def _populate_table(self) -> None:
        self._updating_table = True
        try:
            self.table.setRowCount(len(self._jobs))
            for r, job in enumerate(self._jobs):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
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
        self._worker.progress_message.connect(self.lbl_status.setText)
        self._worker.scan_finished.connect(self._on_scan_finished)
        self._worker.scan_error.connect(self._on_scan_error)
        self._worker.start()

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
        self.lbl_status.setText(
            f"{status_txt}: {summary.pages_scanned} trang | "
            f"{summary.total_new} job mới | bỏ qua {summary.total_skipped_known} URL trùng."
        )

    def _on_scan_error(self, error_msg: str) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.lbl_status.setText("Quét gặp lỗi.")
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
