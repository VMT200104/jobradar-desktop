"""Fluent 2 Settings screen with Theme Mode selector (System/Light/Dark/High-Contrast)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTime, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.db import DatabaseConnectionError, JobRadarDB
from core.roles import ROLE_NAMES
from ui.fluent.metrics import SPACE_L, SPACE_M, SPACE_NONE, SPACE_XL
from ui.fluent.style import set_fluent_property
from ui.fluent.theme import FluentThemeManager, ThemeMode
from ui.fluent.widgets import FluentCard, FluentMessageBar

PAGE_CHOICES = [
    ("Tất cả trang", "all"),
    ("1 trang (~20 job)", "1"),
    ("3 trang (~60 job)", "3"),
]

THEME_CHOICES = [
    ("Theo hệ thống Windows (System)", ThemeMode.SYSTEM.value),
    ("Sáng (Fluent Light)", ThemeMode.LIGHT.value),
    ("Tối (Fluent Dark)", ThemeMode.DARK.value),
    ("Tương phản cao (High Contrast)", ThemeMode.HIGH_CONTRAST.value),
]


class SettingsWidget(QWidget):
    """Scrollable Fluent 2 settings form with live Light/Dark theme switching."""

    settings_saved = Signal(dict)
    theme_mode_changed = Signal(str)

    def __init__(
        self,
        db: JobRadarDB,
        theme_manager: Optional[FluentThemeManager] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._theme_manager = theme_manager
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(SPACE_XL, SPACE_L, SPACE_XL, SPACE_L)
        content_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        inner = QWidget()
        inner.setMaximumWidth(720)
        root = QVBoxLayout(inner)
        root.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        root.setSpacing(SPACE_L)

        title = QLabel("Cài đặt JobRadar")
        set_fluent_property(title, "fluentTextRole", "title")
        root.addWidget(title)

        card = FluentCard(padding=SPACE_L, spacing=SPACE_M)
        form = QFormLayout()
        form.setContentsMargins(SPACE_NONE, SPACE_NONE, SPACE_NONE, SPACE_NONE)
        form.setSpacing(SPACE_M)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.cmb_theme_mode = QComboBox()
        for lbl, val in THEME_CHOICES:
            self.cmb_theme_mode.addItem(lbl, val)
        self.cmb_theme_mode.currentIndexChanged.connect(self._on_theme_combo_changed)
        form.addRow("Chủ đề giao diện (Fluent 2):", self.cmb_theme_mode)

        self.cmb_default_role = QComboBox()
        self.cmb_default_role.addItem("Tất cả 8 Role")
        self.cmb_default_role.addItems(ROLE_NAMES)
        self.cmb_default_role.setCurrentText("QA/QC")
        form.addRow("Role quét mặc định:", self.cmb_default_role)

        self.cmb_default_pages = QComboBox()
        for lbl, val in PAGE_CHOICES:
            self.cmb_default_pages.addItem(lbl, val)
        form.addRow("Số trang quét mặc định:", self.cmb_default_pages)

        self.time_daily_scan = QTimeEdit()
        self.time_daily_scan.setDisplayFormat("HH:mm")
        self.time_daily_scan.setTime(QTime(8, 30))
        form.addRow("Giờ tự quét hằng ngày (scan.py):", self.time_daily_scan)

        self.txt_districts = QLineEdit()
        self.txt_districts.setPlaceholderText("VD: Quận 1, Quận 3, Tân Bình, Bình Thạnh")
        form.addRow("Quận TP.HCM ưu tiên (ghi chú):", self.txt_districts)

        card.content_layout.addLayout(form)
        root.addWidget(card)

        btn_row = QHBoxLayout()
        self.btn_save = QPushButton("Lưu cài đặt")
        set_fluent_property(self.btn_save, "fluentAppearance", "primary")
        self.btn_save.clicked.connect(self.save_settings)
        btn_row.addWidget(self.btn_save)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        self.msg_saved = FluentMessageBar(
            "Đã lưu cài đặt thành công vào MySQL.",
            severity="success",
            title="Hoàn tất",
            dismissible=True,
        )
        self.msg_saved.hide()
        root.addWidget(self.msg_saved)

        cfg = self.db.config
        if cfg.backend == "sqlite":
            db_title = "Database cục bộ (SQLite — không cần cài MySQL)"
            db_msg = (
                f"Đang lưu trực tiếp tại: {cfg.sqlite_path}. "
                "Muốn chuyển sang MySQL 8.0, hãy tạo file .env từ .env.example cạnh JobRadar.exe."
            )
        else:
            db_title = "Kết nối MySQL 8.0 (.env)"
            db_msg = (
                f"Host: {cfg.host}:{cfg.port} • Database: {cfg.database} • User: {cfg.user}. "
                "Mật khẩu được bảo mật trong file .env (không hiển thị trên UI và không commit lên Git)."
            )
        db_banner = FluentMessageBar(
            db_msg,
            severity="info",
            title=db_title,
            dismissible=False,
        )
        root.addWidget(db_banner)

        content_layout.addWidget(inner)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _on_theme_combo_changed(self) -> None:
        mode_val = str(self.cmb_theme_mode.currentData() or ThemeMode.SYSTEM.value)
        if self._theme_manager is not None:
            self._theme_manager.set_mode(ThemeMode(mode_val))
        self.theme_mode_changed.emit(mode_val)

    def sync_theme_mode(self, mode_val: str) -> None:
        self.cmb_theme_mode.blockSignals(True)
        try:
            for i in range(self.cmb_theme_mode.count()):
                if self.cmb_theme_mode.itemData(i) == mode_val:
                    self.cmb_theme_mode.setCurrentIndex(i)
                    break
        finally:
            self.cmb_theme_mode.blockSignals(False)

    def load_settings(self) -> None:
        try:
            data = self.db.get_all_settings()
        except DatabaseConnectionError:
            return

        theme_mode = data.get("theme_mode")
        if theme_mode:
            self.sync_theme_mode(theme_mode)

        role = data.get("default_role")
        if role and self.cmb_default_role.findText(role) >= 0:
            self.cmb_default_role.setCurrentText(role)

        pages = data.get("default_max_pages", "all")
        for i in range(self.cmb_default_pages.count()):
            if self.cmb_default_pages.itemData(i) == pages:
                self.cmb_default_pages.setCurrentIndex(i)
                break

        time_str = data.get("daily_scan_time", "08:30")
        qt_time = QTime.fromString(time_str, "HH:mm")
        if qt_time.isValid():
            self.time_daily_scan.setTime(qt_time)

        self.txt_districts.setText(data.get("preferred_districts", ""))

    def save_settings(self) -> None:
        payload = {
            "theme_mode": str(self.cmb_theme_mode.currentData() or ThemeMode.SYSTEM.value),
            "default_role": self.cmb_default_role.currentText(),
            "default_max_pages": str(self.cmb_default_pages.currentData()),
            "daily_scan_time": self.time_daily_scan.time().toString("HH:mm"),
            "preferred_districts": self.txt_districts.text().strip(),
        }
        try:
            for k, v in payload.items():
                self.db.set_setting(k, v)
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi lưu cài đặt", str(exc))
            return

        self.msg_saved.show()
        self.settings_saved.emit(payload)
