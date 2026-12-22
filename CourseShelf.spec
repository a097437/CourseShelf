# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller Windows 打包設定檔（產出純原生 Qt Widgets 執行檔，完全排除 WebView/WebEngine）。"""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files

project_root = Path(SPECPATH)
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

assets_src = project_root / "courseshelf" / "assets"
win_icon = project_root / "assets" / "icon.ico"
png_icon = project_root / "assets" / "icon.png"
# FluentQt 打包後需要的執行期掛鉤（補上 Qt DLL 搜尋路徑），說明見檔案開頭
fluentqt_dll_hook = project_root / "packaging" / "pyi_rth_fluentqt_dlls.py"

block_cipher = None

# 明確排除任何網頁引擎與非必要大型模組，縮小安裝檔體積並確保純原生 Qt Widgets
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
        # FluentQt 從模組所在資料夾讀取 _icon_aliases.json，缺少會無法啟動；型別提示檔不需要
        *collect_data_files("fluentqt", excludes=["**/*.pyi", "**/py.typed"]),
    ],
    hiddenimports=[
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(fluentqt_dll_hook)],
    excludes=EXCLUDED_MODULES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if win_icon.exists():
    icon_file = str(win_icon)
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
