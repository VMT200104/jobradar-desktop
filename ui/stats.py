"""Fluent 2 responsive Statistics Dashboard (Light/Dark aware Matplotlib + KPI Grid)."""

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
from ui.fluent.metrics import SPACE_M, SPACE_M_NUDGE, SPACE_NONE, SPACE_S, SPACE_XS
from ui.fluent.style import set_fluent_property
from ui.fluent.theme import FluentThemeManager
from ui.fluent.widgets import FluentCard
from ui.widgets import FlowLayout, make_labeled_field

TIME_OPTIONS = [
    ("Tất cả thời gian", None),
    ("7 ngày gần nhất", 7),
    ("30 ngày gần nhất", 30),
]

KPI_GRID_BREAKPOINT_PX = 900
STATS_SPLIT_BREAKPOINT_PX = 940


class StatsWidget(QWidget):
    """Fluent 2 Analytics dashboard: responsive KPI grid + theme-aware clickable Top Skills chart."""

    skill_clicked = Signal(str, str)  # (skill_name, role_name_or_empty)

    def __init__(
        self,
        db: JobRadarDB,
        theme_manager: Optional[FluentThemeManager] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._theme_manager = theme_manager
        self.service = StatisticsService(db)
        self._current_jobs: list[dict[str, Any]] = []
        self._last_top_skills: list[dict[str, Any]] = []
        self._bar_skill_map: dict[Any, str] = {}
        self._kpi_cols: Optional[int] = None
        self._build_ui()

        if self._theme_manager is not None:
            self._theme_manager.themeChanged.connect(self._on_theme_changed)

    def _aliases(self) -> dict[str, str]:
        if self._theme_manager is not None:
            return self._theme_manager.current_theme.aliases
        from ui.fluent_setup import get_theme_manager
        return get_theme_manager().current_theme.aliases

    def _on_theme_changed(self, _resolved) -> None:
        self._render_chart(self._last_top_skills)

    def _make_kpi_card(self, title: str) -> tuple[FluentCard, QLabel]:
        card = FluentCard(padding=SPACE_M, spacing=SPACE_XS)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lbl_t = QLabel(title)
        set_fluent_property(lbl_t, "fluentTextRole", "caption")
        lbl_v = QLabel("0")
        set_fluent_property(lbl_v, "fluentTextRole", "title")
        lbl_v.setWordWrap(True)
        card.content_layout.addWidget(lbl_t)
        card.content_layout.addWidget(lbl_v)
        return card, lbl_v

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_M, SPACE_M_NUDGE, SPACE_M, SPACE_M_NUDGE)
        root.setSpacing(SPACE_M_NUDGE)

        # Wrapping Filter Bar
        filter_frame = QFrame()
        set_fluent_property(filter_frame, "fluentRole", "panel")
        filter_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        bar = FlowLayout(filter_frame, margin=SPACE_S, h_spacing=SPACE_M, v_spacing=SPACE_S)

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
        set_fluent_property(self.btn_refresh, "fluentAppearance", "secondary")
        self.btn_refresh.clicked.connect(self.refresh_stats)
        bar.addWidget(self.btn_refresh)

        self.btn_export = QPushButton("Xuất Excel")
        set_fluent_property(self.btn_export, "fluentAppearance", "primary")
        self.btn_export.clicked.connect(self.export_current_jobs)
        bar.addWidget(self.btn_export)

        root.addWidget(filter_frame)

        # Responsive KPI Cards Grid (1x4 wide, 2x2 compact)
        self.kpi_container = QWidget()
        self.kpi_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.kpi_grid = QGridLayout(self.kpi_container)
        self.kpi_grid.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        self.kpi_grid.setSpacing(SPACE_M_NUDGE)

        c1, self.lbl_kpi_total = self._make_kpi_card("Tổng job TP.HCM")
        c2, self.lbl_kpi_top_skill = self._make_kpi_card("Kỹ năng hot #1")
        c3, self.lbl_kpi_applied = self._make_kpi_card("Đã nộp")
        c4, self.lbl_kpi_interview = self._make_kpi_card("Đang phỏng vấn")
        self._kpi_cards = [c1, c2, c3, c4]
        self._layout_kpi_grid(4)
        root.addWidget(self.kpi_container)

        hint = QLabel("Mẹo: Click vào cột kỹ năng trên biểu đồ (hoặc double-click bảng) để lọc danh sách job theo kỹ năng đó.")
        set_fluent_property(hint, "fluentTextRole", "caption")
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
        self._last_top_skills = top_skills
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
        aliases = self._aliases()
        bg = aliases["card_background"]
        fg = aliases["text_primary"]
        fg_muted = aliases["text_secondary"]
        bar_color = aliases["brand_background"]
        border_color = aliases["border_subtle"]

        self.figure.clear()
        self.figure.patch.set_facecolor(bg)
        self._bar_skill_map.clear()
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(bg)

        if not top_skills:
            ax.text(0.5, 0.5, "Chưa có dữ liệu kỹ năng cho bộ lọc này.", ha="center", va="center", color=fg_muted)
            ax.axis("off")
            self.canvas.draw()
            return

        ordered = list(reversed(top_skills))
        labels = [item["skill"] for item in ordered]
        counts = [item["count"] for item in ordered]
        pcts = [item["pct"] for item in ordered]

        bars = ax.barh(labels, counts, color=bar_color, picker=True)
        for bar, item, pct in zip(bars, ordered, pcts):
            self._bar_skill_map[bar] = item["skill"]
            ax.text(
                bar.get_width() + 0.15,
                bar.get_y() + bar.get_height() / 2,
                f"{item['count']} ({pct}%)",
                va="center",
                fontsize=9,
                color=fg,
            )

        role_title = self.cmb_role.currentText()
        ax.set_title(f"Top kỹ năng được yêu cầu nhiều nhất — {role_title}", fontsize=11, fontweight="bold", color=fg)
        ax.set_xlabel("Số lượng job", color=fg_muted)
        ax.tick_params(colors=fg)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["bottom"].set_color(border_color)
        ax.spines["left"].set_color(border_color)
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
