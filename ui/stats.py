"""Responsive Statistics Dashboard: FlowLayout filters, 1x4 <-> 2x2 KPI Grid, Adaptive Splitter."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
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
from core.statistics import StatisticsService
from ui.widgets import FlowLayout, make_labeled_field

TIME_OPTIONS = [
    ("Tất cả thời gian", None),
    ("7 ngày gần nhất", 7),
    ("30 ngày gần nhất", 30),
]

KPI_GRID_BREAKPOINT_PX = 900
STATS_SPLIT_BREAKPOINT_PX = 940


class StatsWidget(QWidget):
    """Analytics dashboard with responsive KPI grid and clickable Top Skills horizontal bar chart."""

    skill_clicked = Signal(str, str)  # (skill_name, role_name_or_empty)

    def __init__(self, db: JobRadarDB, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.service = StatisticsService(db)
        self._current_jobs: list[dict[str, Any]] = []
        self._bar_skill_map: dict[Any, str] = {}
        self._kpi_cols: Optional[int] = None
        self._build_ui()

    def _make_kpi_card(self, title: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("kpiCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)
        lbl_t = QLabel(title)
        lbl_t.setObjectName("kpiLabel")
        lbl_v = QLabel("0")
        lbl_v.setObjectName("kpiValue")
        lbl_v.setWordWrap(True)
        layout.addWidget(lbl_t)
        layout.addWidget(lbl_v)
        return card, lbl_v

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Wrapping Filter Bar
        filter_frame = QFrame()
        filter_frame.setObjectName("filterBar")
        filter_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        bar = FlowLayout(filter_frame, margin=8, h_spacing=12, v_spacing=8)

        self.cmb_source = QComboBox()
        self.cmb_source.addItem("Tất cả")
        for sid, _ in list_registered_sources():
            self.cmb_source.addItem(sid)
        self.cmb_source.currentIndexChanged.connect(self.refresh_stats)
        bar.addWidget(make_labeled_field("Nguồn:", self.cmb_source))

        self.cmb_role = QComboBox()
        self.cmb_role.addItem("Tất cả")
        self.cmb_role.addItems(ROLE_NAMES)
        self.cmb_role.currentIndexChanged.connect(self.refresh_stats)
        bar.addWidget(make_labeled_field("Role:", self.cmb_role))

        self.cmb_days = QComboBox()
        for lbl, val in TIME_OPTIONS:
            self.cmb_days.addItem(lbl, val)
        self.cmb_days.currentIndexChanged.connect(self.refresh_stats)
        bar.addWidget(make_labeled_field("Thời gian:", self.cmb_days))

        self.btn_refresh = QPushButton("Làm mới")
        self.btn_refresh.clicked.connect(self.refresh_stats)
        bar.addWidget(self.btn_refresh)

        self.btn_export = QPushButton("Xuất Excel")
        self.btn_export.setObjectName("primaryButton")
        self.btn_export.clicked.connect(self.export_current_jobs)
        bar.addWidget(self.btn_export)

        root.addWidget(filter_frame)

        # Responsive KPI Cards Grid (1x4 wide, 2x2 compact)
        self.kpi_container = QWidget()
        self.kpi_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.kpi_grid = QGridLayout(self.kpi_container)
        self.kpi_grid.setContentsMargins(0, 0, 0, 0)
        self.kpi_grid.setSpacing(10)

        c1, self.lbl_kpi_total = self._make_kpi_card("Tổng job TP.HCM")
        c2, self.lbl_kpi_top_skill = self._make_kpi_card("Kỹ năng hot #1")
        c3, self.lbl_kpi_applied = self._make_kpi_card("Đã nộp")
        c4, self.lbl_kpi_interview = self._make_kpi_card("Đang phỏng vấn")
        self._kpi_cards = [c1, c2, c3, c4]
        self._layout_kpi_grid(4)
        root.addWidget(self.kpi_container)

        hint = QLabel("Mẹo: Click vào cột kỹ năng trên biểu đồ (hoặc double-click bảng) để lọc danh sách job theo kỹ năng đó.")
        hint.setObjectName("statusText")
        hint.setWordWrap(True)
        root.addWidget(hint)

        # Adaptive Chart + Table Splitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        self.figure = Figure(figsize=(7, 5), dpi=100)
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumHeight(240)
        self.canvas.mpl_connect("pick_event", self._on_bar_picked)
        self.splitter.addWidget(self.canvas)

        self.table_skills = QTableWidget(0, 3)
        self.table_skills.setHorizontalHeaderLabels(["Kỹ năng", "Số job", "Tỷ lệ (%)"])
        self.table_skills.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_skills.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_skills.setAlternatingRowColors(True)
        self.table_skills.verticalHeader().setVisible(False)
        hdr = self.table_skills.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_skills.cellDoubleClicked.connect(self._on_table_skill_activated)
        self.splitter.addWidget(self.table_skills)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 1)

        root.addWidget(self.splitter, stretch=1)

    def _layout_kpi_grid(self, cols: int) -> None:
        if self._kpi_cols == cols:
            return
        self._kpi_cols = cols
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for idx, card in enumerate(self._kpi_cards):
            row = idx // cols
            col = idx % cols
            self.kpi_grid.addWidget(card, row, col)
        for c in range(4):
            self.kpi_grid.setColumnStretch(c, 1 if c < cols else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w = self.width()
        self._layout_kpi_grid(4 if w >= KPI_GRID_BREAKPOINT_PX else 2)
        desired = Qt.Orientation.Horizontal if w >= STATS_SPLIT_BREAKPOINT_PX else Qt.Orientation.Vertical
        if self.splitter.orientation() != desired:
            self.splitter.setOrientation(desired)

    def refresh_stats(self) -> None:
        try:
            stats, jobs = self.service.get_dashboard_data(
                source=self.cmb_source.currentText(),
                role=self.cmb_role.currentText(),
                days=self.cmb_days.currentData(),
                top_n=15,
            )
        except DatabaseConnectionError as exc:
            QMessageBox.warning(self, "Lỗi kết nối MySQL", str(exc))
            return

        self._current_jobs = jobs
        self.lbl_kpi_total.setText(str(stats["total_jobs"]))
        self.lbl_kpi_applied.setText(str(stats["applied_count"]))
        self.lbl_kpi_interview.setText(str(stats["interview_count"]))

        top_skills = stats["top_skills"]
        if top_skills:
            self.lbl_kpi_top_skill.setText(f"{top_skills[0]['skill']} ({top_skills[0]['pct']}%)")
        else:
            self.lbl_kpi_top_skill.setText("—")

        self._render_table(top_skills)
        self._render_chart(top_skills)

    def _render_table(self, top_skills: list[dict[str, Any]]) -> None:
        self.table_skills.setRowCount(len(top_skills))
        for r, item in enumerate(top_skills):
            self.table_skills.setItem(r, 0, QTableWidgetItem(item["skill"]))
            self.table_skills.setItem(r, 1, QTableWidgetItem(str(item["count"])))
            self.table_skills.setItem(r, 2, QTableWidgetItem(f"{item['pct']}%"))

    def _render_chart(self, top_skills: list[dict[str, Any]]) -> None:
        self.figure.clear()
        self._bar_skill_map.clear()
        ax = self.figure.add_subplot(111)

        if not top_skills:
            ax.text(0.5, 0.5, "Chưa có dữ liệu kỹ năng cho bộ lọc này.", ha="center", va="center", color="#4A5568")
            ax.axis("off")
            self.canvas.draw()
            return

        ordered = list(reversed(top_skills))
        labels = [item["skill"] for item in ordered]
        counts = [item["count"] for item in ordered]
        pcts = [item["pct"] for item in ordered]

        bars = ax.barh(labels, counts, color="#1F4E78", picker=True)
        for bar, item, pct in zip(bars, ordered, pcts):
            self._bar_skill_map[bar] = item["skill"]
            ax.text(
                bar.get_width() + 0.15,
                bar.get_y() + bar.get_height() / 2,
                f"{item['count']} ({pct}%)",
                va="center",
                fontsize=9,
                color="#1A202C",
            )

        role_title = self.cmb_role.currentText()
        ax.set_title(f"Top kỹ năng được yêu cầu nhiều nhất — {role_title}", fontsize=11, fontweight="bold", color="#1A202C")
        ax.set_xlabel("Số lượng job")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_xlim(0, max(counts) * 1.28 if counts else 1)
        self.figure.tight_layout()
        self.canvas.draw()

    def _emit_drilldown(self, skill: str) -> None:
        role = self.cmb_role.currentText()
        self.skill_clicked.emit(skill, "" if role == "Tất cả" else role)

    def _on_bar_picked(self, event) -> None:
        skill = self._bar_skill_map.get(event.artist)
        if skill:
            self._emit_drilldown(skill)

    def _on_table_skill_activated(self, row: int, _col: int) -> None:
        item = self.table_skills.item(row, 0)
        if item and item.text():
            self._emit_drilldown(item.text())

    def export_current_jobs(self) -> None:
        if not self._current_jobs:
            QMessageBox.information(self, "Xuất Excel", "Không có job nào để xuất.")
            return
        default_name = f"jobradar_stats_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Xuất danh sách job theo bộ lọc thống kê",
            str(Path("output") / default_name),
            "Excel Files (*.xlsx)",
        )
        if not file_path:
            return
        saved = export_jobs_to_excel(self._current_jobs, file_path, sheet_name="JobRadar Stats")
        QMessageBox.information(self, "Xuất Excel thành công", f"Đã xuất {len(self._current_jobs)} job tới:\n{saved}")
