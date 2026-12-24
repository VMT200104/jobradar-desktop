"""Persistent Settings screen for JobRadar (Role defaults, pagination, daily scan time)."""

from __future__ import annotations

from PySide6.QtCore import QTime, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.db import DatabaseConnectionError, JobRadarDB
from core.roles import ROLE_NAMES

PAGE_CHOICES = [
    ("Tất cả trang", "all"),
    ("1 trang (~20 job)", "1"),
    ("3 trang (~60 job)", "3"),
]


class SettingsWidget(QWidget):
    """Configures default scan role, max pages, daily scan schedule, and shows MySQL info."""

    settings_saved = Signal(dict)

    def __init__(self, db: JobRadarDB, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        title = QLabel("Cài đặt JobRadar")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #1F4E78;")
        root.addWidget(title)

        # Form Card
        card = QFrame()
        card.setObjectName("settingsCard")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        form = QFormLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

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

        root.addWidget(card)

        # Save row
        btn_row = QHBoxLayout()
        self.btn_save = QPushButton("Lưu cài đặt")
        self.btn_save.setObjectName("primaryButton")
        self.btn_save.clicked.connect(self.save_settings)
        btn_row.addWidget(self.btn_save)

        self.lbl_saved = QLabel("")
        self.lbl_saved.setStyleSheet("color: #2F855A; font-weight: 600;")
        btn_row.addWidget(self.lbl_saved)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        # Read-only MySQL connection info
        db_card = QFrame()
        db_card.setObjectName("settingsCard")
        db_card.setFrameShape(QFrame.Shape.StyledPanel)
        db_layout = QVBoxLayout(db_card)
        db_layout.setContentsMargins(16, 12, 16, 12)
        db_title = QLabel("Kết nối MySQL 8.0 (đọc từ file .env)")
        db_title.setStyleSheet("font-weight: 700; color: #2D3748;")
        db_layout.addWidget(db_title)

        cfg = self.db.config
        db_info = QLabel(
            f"Host: {cfg.host}:{cfg.port}  |  Database: {cfg.database}  |  User: {cfg.user}\n"
            f"Lưu ý: Mật khẩu được bảo mật trong file .env (không hiển thị trên giao diện và không commit lên Git)."
        )
        db_info.setStyleSheet("color: #4A5568; font-size: 12px;")
        db_info.setWordWrap(True)
        db_layout.addWidget(db_info)
        root.addWidget(db_card)

        root.addStretch(1)

    def load_settings(self) -> None:
        try:
            data = self.db.get_all_settings()
        except DatabaseConnectionError:
            return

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

        self.lbl_saved.setText("Đã lưu cài đặt thành công!")
        self.settings_saved.emit(payload)
