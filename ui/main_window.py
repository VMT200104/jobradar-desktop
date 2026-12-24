"""Responsive Main Desktop Window for JobRadar (Left Sidebar <-> Compact Top Nav Bar)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.applications import ApplicationManager
from core.db import DatabaseConnectionError, JobRadarDB
from ui.job_list import JobListWidget
from ui.settings import SettingsWidget
from ui.stats import StatsWidget

NAV_BREAKPOINT_PX = 960


class MainWindow(QMainWindow):
    """Adaptive window: Left sidebar (>=960px) automatically switches to Top Nav Bar (<960px)."""

    def __init__(self, db: Optional[JobRadarDB] = None, auto_load: bool = True) -> None:
        super().__init__()
        self.db = db or JobRadarDB()
        self.app_manager = ApplicationManager(self.db)
        self.setWindowTitle("JobRadar — Quét & Thống kê Job IT TP.HCM")
        self.setMinimumSize(680, 540)
        self.resize(1360, 820)

        self._nav_buttons: list[QPushButton] = []
        self._is_compact_nav: Optional[bool] = None
        self._build_ui()
        self._setup_shortcuts()
        self._load_theme_if_present()
        self._apply_responsive_nav(self.width())

        if auto_load:
            self._init_database_and_load()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        self.root_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, central)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(0)

        # Adaptive Navigation Container (switches between Left Sidebar and Top Bar)
        self.nav_frame = QFrame()
        self.nav_frame.setObjectName("sidebar")
        self.nav_layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self.nav_frame)
        self.nav_layout.setContentsMargins(12, 14, 12, 14)
        self.nav_layout.setSpacing(8)

        brand_box = QWidget()
        brand_box.setObjectName("transparentWrap")
        brand_layout = QVBoxLayout(brand_box)
        brand_layout.setContentsMargins(4, 0, 4, 0)
        brand_layout.setSpacing(2)

        self.lbl_brand = QLabel("JobRadar")
        self.lbl_brand.setObjectName("brandTitle")
        brand_layout.addWidget(self.lbl_brand)

        self.lbl_subtitle = QLabel("IT Jobs • TP.HCM")
        self.lbl_subtitle.setObjectName("brandSubtitle")
        brand_layout.addWidget(self.lbl_subtitle)
        self.nav_layout.addWidget(brand_box)

        self.btn_nav_jobs = QPushButton("Danh sách Job")
        self.btn_nav_stats = QPushButton("Thống kê")
        self.btn_nav_settings = QPushButton("Cài đặt")

        for idx, (btn, tip) in enumerate(
            (
                (self.btn_nav_jobs, "Danh sách Job (Ctrl+1)"),
                (self.btn_nav_stats, "Thống kê thị trường (Ctrl+2)"),
                (self.btn_nav_settings, "Cài đặt ứng dụng (Ctrl+3)"),
            )
        ):
            btn.setCheckable(True)
            btn.setObjectName("navButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            self.nav_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        self.nav_layout.addStretch(1)
        self.root_layout.addWidget(self.nav_frame)

        # Stacked content pages
        self.stack = QStackedWidget()
        self.job_list_page = JobListWidget(self.db)
        self.job_list_page.application_toggled.connect(self._on_application_toggled)
        self.job_list_page.application_saved.connect(self._on_application_saved)

        self.stats_page = StatsWidget(self.db)
        self.stats_page.skill_clicked.connect(self._on_stats_skill_drilldown)
        self.job_list_page.data_changed.connect(self.stats_page.refresh_stats)

        self.settings_page = SettingsWidget(self.db)
        self.settings_page.settings_saved.connect(self.job_list_page.apply_default_settings)

        self.stack.addWidget(self.job_list_page)
        self.stack.addWidget(self.stats_page)
        self.stack.addWidget(self.settings_page)
        self.root_layout.addWidget(self.stack, stretch=1)

        self.switch_page(0)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.switch_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.switch_page(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self.switch_page(2))
        QShortcut(QKeySequence("F5"), self, activated=self._refresh_active_page)

    def _refresh_active_page(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            self.job_list_page.refresh_jobs()
        elif idx == 1:
            self.stats_page.refresh_stats()
        elif idx == 2:
            self.settings_page.load_settings()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_nav(self.width())

    def _apply_responsive_nav(self, width: int) -> None:
        compact = width < NAV_BREAKPOINT_PX
        if compact == self._is_compact_nav:
            return
        self._is_compact_nav = compact

        if compact:
            # Top Navigation Bar mode for narrow/half-screen windows
            self.root_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.nav_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.nav_layout.setContentsMargins(12, 8, 12, 8)
            self.nav_frame.setMinimumWidth(0)
            self.nav_frame.setMaximumWidth(16777215)
            self.nav_frame.setFixedHeight(56)
            self.nav_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.lbl_subtitle.setVisible(False)
            self.nav_frame.setProperty("compact", True)
        else:
            # Full Left Sidebar mode for wide desktop windows
            self.root_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.nav_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.nav_layout.setContentsMargins(12, 16, 12, 16)
            self.nav_frame.setMinimumHeight(0)
            self.nav_frame.setMaximumHeight(16777215)
            self.nav_frame.setFixedWidth(204)
            self.nav_frame.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.lbl_subtitle.setVisible(True)
            self.nav_frame.setProperty("compact", False)

        # Re-polish nav_frame so QSS border-bottom/border-right updates cleanly
        self.nav_frame.style().unpolish(self.nav_frame)
        self.nav_frame.style().polish(self.nav_frame)

    def _load_theme_if_present(self) -> None:
        qss_path = Path(__file__).parent / "theme.qss"
        if qss_path.exists():
            self.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
        if index == 1:
            self.stats_page.refresh_stats()
        elif index == 2:
            self.settings_page.load_settings()

    def _on_stats_skill_drilldown(self, skill: str, role: str) -> None:
        self.switch_page(0)
        self.job_list_page.apply_skill_drilldown(skill, role or None)

    def _init_database_and_load(self) -> None:
        try:
            self.db.init_schema()
            settings = self.db.get_all_settings()
            self.job_list_page.apply_default_settings(settings)
            self.job_list_page.refresh_jobs()
        except DatabaseConnectionError as exc:
            QMessageBox.warning(self, "Chưa kết nối được MySQL", str(exc))

    def _on_application_toggled(self, job_id: int, is_applied: bool) -> None:
        try:
            self.app_manager.toggle_applied(job_id, is_applied)
            self.job_list_page.refresh_jobs()
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi cập nhật trạng thái", str(exc))

    def _on_application_saved(self, job_id: int, is_applied: bool, status: str, notes: str) -> None:
        try:
            self.app_manager.save_application(job_id, is_applied, status, notes)
            self.job_list_page.refresh_jobs()
            self.job_list_page.lbl_status.setText("Đã lưu thông tin ứng tuyển.")
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi lưu ứng tuyển", str(exc))
