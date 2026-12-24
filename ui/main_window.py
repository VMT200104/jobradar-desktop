"""Fluent 2 Main Desktop Window: Adaptive Sidebar/TopBar + Structured FluentStatusBar."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
from ui.fluent.metrics import (
    ICON_SIZE_MEDIUM,
    SIDEBAR_MINIMUM_WIDTH,
    SPACE_L,
    SPACE_M,
    SPACE_NONE,
    SPACE_S,
    SPACE_XS,
    SPACE_XXS,
)
from ui.fluent.status_bar import FluentStatusBar, StatusAlignment
from ui.fluent.style import apply_accessible_identity, repolish, set_fluent_property
from ui.fluent.theme import FluentThemeManager, ThemeMode
from ui.fluent_setup import get_theme_manager
from ui.icons import MOON_ICON_PATH, SUN_ICON_PATH, load_app_logo_icon, load_app_logo_pixmap, load_tinted_svg_icon
from ui.job_list import JobListWidget
from ui.settings import SettingsWidget
from ui.stats import StatsWidget

NAV_BREAKPOINT_PX = 960
COMPACT_NAV_HEIGHT = 56
SIDEBAR_NAV_WIDTH = SIDEBAR_MINIMUM_WIDTH + 24

_THEME_CYCLE = [ThemeMode.LIGHT, ThemeMode.DARK, ThemeMode.SYSTEM]
_THEME_LABELS = {
    ThemeMode.LIGHT: "Chủ đề: Sáng",
    ThemeMode.DARK: "Chủ đề: Tối",
    ThemeMode.SYSTEM: "Chủ đề: Hệ thống",
    ThemeMode.HIGH_CONTRAST: "Chủ đề: Tương phản cao",
}


class MainWindow(QMainWindow):
    """Fluent 2 adaptive desktop shell with native OS title bar and structured Status Bar."""

    def __init__(
        self,
        db: Optional[JobRadarDB] = None,
        theme_manager: Optional[FluentThemeManager] = None,
        auto_load: bool = True,
    ) -> None:
        super().__init__()
        self.db = db or JobRadarDB()
        self.theme_manager = theme_manager or get_theme_manager(QApplication.instance())
        self.app_manager = ApplicationManager(self.db)

        self.setWindowTitle("JobRadar — Quét & Thống kê Job IT TP.HCM")
        self.setWindowIcon(load_app_logo_icon())
        self.setMinimumSize(680, 540)
        self.resize(1360, 820)

        self._nav_buttons: list[QPushButton] = []
        self._is_compact_nav: Optional[bool] = None
        self._build_ui()
        self._setup_shortcuts()
        self._apply_responsive_nav(self.width())
        self.theme_manager.themeChanged.connect(self._on_theme_changed)

        if auto_load:
            self._init_database_and_load()

    def _build_ui(self) -> None:
        outer_shell = QFrame()
        set_fluent_property(outer_shell, "fluentRole", "workbench")
        outer_layout = QVBoxLayout(outer_shell)
        outer_layout.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        outer_layout.setSpacing(SPACE_NONE)
        self.setCentralWidget(outer_shell)

        # Body container (Left Sidebar <-> Top Nav Bar + Stacked Pages)
        body = QWidget()
        self.root_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, body)
        self.root_layout.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        self.root_layout.setSpacing(SPACE_NONE)
        outer_layout.addWidget(body, stretch=1)

        # Adaptive Navigation Container
        self.nav_frame = QFrame()
        set_fluent_property(self.nav_frame, "fluentRole", "sidebar")
        self.nav_layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self.nav_frame)
        self.nav_layout.setContentsMargins(SPACE_M, SPACE_L, SPACE_M, SPACE_L)
        self.nav_layout.setSpacing(SPACE_S)

        brand_box = QWidget()
        brand_row = QHBoxLayout(brand_box)
        brand_row.setContentsMargins(SPACE_XS, SPACE_NONE, SPACE_XS, SPACE_NONE)
        brand_row.setSpacing(SPACE_S)

        self.lbl_logo = QLabel()
        self.lbl_logo.setPixmap(load_app_logo_pixmap(32))
        self.lbl_logo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        apply_accessible_identity(self.lbl_logo, name="JobRadar Logo")
        brand_row.addWidget(self.lbl_logo)

        brand_text = QWidget()
        brand_layout = QVBoxLayout(brand_text)
        brand_layout.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        brand_layout.setSpacing(SPACE_XXS)

        self.lbl_brand = QLabel("JobRadar")
        set_fluent_property(self.lbl_brand, "fluentTextRole", "title")
        brand_layout.addWidget(self.lbl_brand)

        self.lbl_subtitle = QLabel("IT Jobs • TP.HCM")
        set_fluent_property(self.lbl_subtitle, "fluentTextRole", "caption")
        brand_layout.addWidget(self.lbl_subtitle)
        brand_row.addWidget(brand_text)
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
            set_fluent_property(btn, "fluentAppearance", "subtle")
            btn.setToolTip(tip)
            apply_accessible_identity(btn, name=tip)
            btn.setMinimumHeight(36)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            self.nav_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        self.nav_layout.addStretch(1)

        # Prominent Light/Dark theme toggle button (Sidebar bottom / Top Bar right)
        self.btn_theme_toggle = QPushButton()
        set_fluent_property(self.btn_theme_toggle, "fluentAppearance", "secondary")
        self.btn_theme_toggle.setIconSize(QSize(ICON_SIZE_MEDIUM, ICON_SIZE_MEDIUM))
        self.btn_theme_toggle.setMinimumHeight(36)
        self.btn_theme_toggle.setToolTip("Chuyển nhanh chế độ Sáng / Tối (Ctrl+T)")
        apply_accessible_identity(self.btn_theme_toggle, name="Chuyển chế độ Sáng hoặc Tối")
        self.btn_theme_toggle.clicked.connect(self.toggle_light_dark)
        self.nav_layout.addWidget(self.btn_theme_toggle)
        self._refresh_theme_toggle_button()

        self.root_layout.addWidget(self.nav_frame)

        # Stacked content pages
        self.stack = QStackedWidget()
        set_fluent_property(self.stack, "fluentRole", "content")

        self.job_list_page = JobListWidget(self.db, theme_manager=self.theme_manager)
        self.job_list_page.application_toggled.connect(self._on_application_toggled)
        self.job_list_page.application_saved.connect(self._on_application_saved)
        self.job_list_page.status_changed.connect(self._on_job_status_changed)

        self.stats_page = StatsWidget(self.db, theme_manager=self.theme_manager)
        self.stats_page.skill_clicked.connect(self._on_stats_skill_drilldown)
        self.job_list_page.data_changed.connect(self.stats_page.refresh_stats)

        self.settings_page = SettingsWidget(self.db, theme_manager=self.theme_manager)
        self.settings_page.settings_saved.connect(self.job_list_page.apply_default_settings)

        self.stack.addWidget(self.job_list_page)
        self.stack.addWidget(self.stats_page)
        self.stack.addWidget(self.settings_page)
        self.root_layout.addWidget(self.stack, stretch=1)

        # Structured Fluent Status Bar (Left: global workspace/DB state | Right: job count & theme toggle)
        self.fluent_status_bar = FluentStatusBar(outer_shell)
        self.fluent_status_bar.add_entry(
            "workspace",
            "TP.HCM • Sẵn sàng",
            alignment=StatusAlignment.LEFT,
            priority=10,
            tooltip="Trạng thái quét và dữ liệu hiện tại",
        )
        self.fluent_status_bar.add_entry(
            "mysql",
            str(self.db.config.display_label),
            alignment=StatusAlignment.LEFT,
            priority=5,
            tooltip=f"Database đang dùng ({str(self.db.config.backend).upper()})",
        )
        self.fluent_status_bar.add_entry(
            "job_count",
            "0 jobs",
            alignment=StatusAlignment.RIGHT,
            priority=10,
            tooltip="Số job đang hiển thị theo bộ lọc",
        )
        self.fluent_status_bar.add_entry(
            "theme_toggle",
            _THEME_LABELS.get(self.theme_manager.mode, "Chủ đề"),
            alignment=StatusAlignment.RIGHT,
            priority=20,
            tooltip="Nhấn để chuyển nhanh Sáng / Tối / Hệ thống",
            action=self._cycle_theme_mode,
        )
        outer_layout.addWidget(self.fluent_status_bar)

        self.switch_page(0)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.switch_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.switch_page(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self.switch_page(2))
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self.toggle_light_dark)
        QShortcut(QKeySequence("F5"), self, activated=self._refresh_active_page)

    def _is_effective_dark(self) -> bool:
        return self.theme_manager.current_theme.name == "dark"

    def toggle_light_dark(self) -> None:
        """One-click toggle between Fluent Light and Fluent Dark modes."""
        next_mode = ThemeMode.LIGHT if self._is_effective_dark() else ThemeMode.DARK
        self.theme_manager.set_mode(next_mode)
        self.settings_page.sync_theme_mode(next_mode.value)

    def _refresh_theme_toggle_button(self) -> None:
        is_dark = self._is_effective_dark()
        fg = self.theme_manager.current_theme.aliases["text_primary"]
        icon_path = SUN_ICON_PATH if is_dark else MOON_ICON_PATH
        self.btn_theme_toggle.setIcon(load_tinted_svg_icon(icon_path, fg, size=ICON_SIZE_MEDIUM))
        if self._is_compact_nav:
            self.btn_theme_toggle.setText("Sáng" if is_dark else "Tối")
        else:
            self.btn_theme_toggle.setText("Chế độ sáng" if is_dark else "Chế độ tối")

    def _cycle_theme_mode(self) -> None:
        current = self.theme_manager.mode
        next_idx = (_THEME_CYCLE.index(current) + 1) % len(_THEME_CYCLE) if current in _THEME_CYCLE else 0
        next_mode = _THEME_CYCLE[next_idx]
        self.theme_manager.set_mode(next_mode)
        self.settings_page.sync_theme_mode(next_mode.value)

    def _on_theme_changed(self, _resolved) -> None:
        self._refresh_theme_toggle_button()
        self.fluent_status_bar.update_entry(
            "theme_toggle",
            text=_THEME_LABELS.get(self.theme_manager.mode, "Chủ đề"),
        )

    def _on_job_status_changed(self, message: str, count: int) -> None:
        self.fluent_status_bar.update_entry("workspace", text=message)
        self.fluent_status_bar.update_entry("job_count", text=f"{count} jobs")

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
            self.root_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.nav_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.nav_layout.setContentsMargins(SPACE_M, SPACE_S, SPACE_M, SPACE_S)
            self.nav_frame.setMinimumWidth(0)
            self.nav_frame.setMaximumWidth(16777215)
            self.nav_frame.setMinimumHeight(COMPACT_NAV_HEIGHT)
            self.nav_frame.setMaximumHeight(COMPACT_NAV_HEIGHT)
            self.nav_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.lbl_subtitle.setVisible(False)
        else:
            self.root_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.nav_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.nav_layout.setContentsMargins(SPACE_M, SPACE_L, SPACE_M, SPACE_L)
            self.nav_frame.setMinimumHeight(0)
            self.nav_frame.setMaximumHeight(16777215)
            self.nav_frame.setMinimumWidth(SIDEBAR_NAV_WIDTH)
            self.nav_frame.setMaximumWidth(SIDEBAR_NAV_WIDTH)
            self.nav_frame.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.lbl_subtitle.setVisible(True)

        repolish(self.nav_frame)
        self._refresh_theme_toggle_button()

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
            set_fluent_property(btn, "fluentAppearance", "primary" if i == index else "subtle")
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
            saved_theme = settings.get("theme_mode")
            if saved_theme:
                try:
                    self.theme_manager.set_mode(ThemeMode(saved_theme))
                    self.settings_page.sync_theme_mode(saved_theme)
                except ValueError:
                    pass
            self.job_list_page.apply_default_settings(settings)
            self.job_list_page.refresh_jobs()
            self.fluent_status_bar.update_entry("mysql", text=str(self.db.config.display_label), severity="normal")
        except DatabaseConnectionError as exc:
            self.fluent_status_bar.update_entry("mysql", text="DB: Chưa kết nối", severity="danger")
            QMessageBox.warning(self, "Chưa kết nối được Database", str(exc))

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
            self.fluent_status_bar.update_entry("workspace", text="Đã lưu thông tin ứng tuyển.")
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi lưu ứng tuyển", str(exc))
