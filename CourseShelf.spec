# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包設定檔（支援 Windows .exe 與 macOS .app，完全排除 WebView/WebEngine）。"""

from pathlib import Path
import sys

project_root = Path(SPECPATH)
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))
from courseshelf import __version__ as app_version

assets_src = project_root / "courseshelf" / "assets"
win_icon = project_root / "assets" / "icon.ico"
png_icon = project_root / "assets" / "icon.png"
icns_icon = project_root / "assets" / "icon.icns"

block_cipher = None

# 明確排除任何網頁引擎與非必要大型模組，縮小體積並確保純原生 Qt Widgets
EXCLUDED_MODULES = [
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebView",
    "PySide6.QtWebChannel",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "tkinter",
    "pytest",
]

a = Analysis(
    [str(project_root / "courseshelf" / "__main__.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[
        (str(assets_src), "courseshelf/assets"),
    ],
    hiddenimports=[
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if sys.platform == "win32" and win_icon.exists():
    icon_file = str(win_icon)
elif sys.platform == "darwin" and icns_icon.exists():
    icon_file = str(icns_icon)
elif png_icon.exists():
    icon_file = str(png_icon)
else:
    icon_file = None

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CourseShelf",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CourseShelf",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="CourseShelf.app",
        icon=icon_file,
        bundle_identifier="org.courseshelf.desktop",
        info_plist={
            "CFBundleDisplayName": "課程收藏簿",
            "CFBundleName": "CourseShelf",
            "CFBundleShortVersionString": app_version,
            "NSHighResolutionCapable": True,
        },
    )
