# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for JobRadar Desktop App (Windows --onedir, lean PySide6 + Fluent 2)."""

from pathlib import Path

ROOT = Path(SPECPATH)
FLUENT_RESOURCES = ROOT / ".agents" / "skills" / "pyside6-fluent-ui" / "resources"

datas = [
    (str(FLUENT_RESOURCES / "fluent2-official-web-theme-tokens.json"), "fluent_skill/resources"),
    (str(FLUENT_RESOURCES / "qt-token-map.json"), "fluent_skill/resources"),
    (str(FLUENT_RESOURCES / "shell-token-map.json"), "fluent_skill/resources"),
    (str(ROOT / "ui" / "fluent" / "fluent.qss.in"), "ui/fluent"),
    (str(ROOT / "ui" / "fluent" / "icons"), "ui/fluent/icons"),
    (str(ROOT / "ui" / "assets"), "ui/assets"),
]

hiddenimports = [
    "pymysql",
    "cryptography",
    "lxml.etree",
    "lxml._elementpath",
    "matplotlib.backends.backend_qtagg",
    "core.sources.itviec",
]

excludes = [
    "tkinter",
    "pytest",
    "playwright",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuick3D",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JobRadar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "ui" / "assets" / "jobradar_logo.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="JobRadar",
)
