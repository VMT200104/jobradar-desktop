"""Main Desktop Window for JobRadar with sidebar navigation and QStackedWidget."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.applications import ApplicationManager
from core.db import DatabaseConnectionError, JobRadarDB
from ui.job_list import JobListWidget
from ui.settings import SettingsWidget
from ui.stats import StatsWidget


class MainWindow(QMainWindow):
    """Primary JobRadar desktop window: Sidebar + Stacked Pages (Job List, Stats, Settings)."""

    def __init__(self, db: Optional[JobRadarDB] = None, auto_load: bool = True) -> None:
        super().__init__()
        self.db = db or JobRadarDB()
        self.app_manager = ApplicationManager(self.db)
        self.setWindowTitle("JobRadar — Quét & Thống kê Job IT TP.HCM")
        self.resize(1360, 820)

        self._nav_buttons: list[QPushButton] = []
        self._build_ui()
        self._load_theme_if_present()

        if auto_load:
            self._init_database_and_load()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(200)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 16, 12, 16)
        side_layout.setSpacing(8)

        brand = QLabel("JobRadar")
        brand.setObjectName("brandTitle")
        brand.setStyleSheet("font-size: 20px; font-weight: 700; color: #1F4E78;")
        side_layout.addWidget(brand)

        subtitle = QLabel("IT Jobs • TP.HCM")
        subtitle.setStyleSheet("font-size: 11px; color: #718096; margin-bottom: 12px;")
        side_layout.addWidget(subtitle)

        self.btn_nav_jobs = QPushButton("Danh sách Job")
        self.btn_nav_stats = QPushButton("Thống kê")
        self.btn_nav_settings = QPushButton("Cài đặt")

        for idx, btn in enumerate((self.btn_nav_jobs, self.btn_nav_stats, self.btn_nav_settings)):
            btn.setCheckable(True)
            btn.setObjectName("navButton")
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            side_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        side_layout.addStretch(1)
        main_layout.addWidget(sidebar)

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
        main_layout.addWidget(self.stack, stretch=1)

        self.switch_page(0)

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
