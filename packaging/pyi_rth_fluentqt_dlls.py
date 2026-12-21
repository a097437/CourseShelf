"""PyInstaller 執行期掛鉤：讓 FluentQt 原生模組找得到 Qt 的 DLL。

FluentQt 的 ``_fluentqt.pyd`` 直接連結 Qt6Qml、Qt6Quick 等 DLL（選用的 QML 橋接功能編在同一個檔案裡，
課程收藏簿不使用）。原始碼執行時，FluentQt 發現磁碟上有 ``qmlbridge.py`` 才會把 PySide6 資料夾
加入 DLL 搜尋路徑；打包後 ``.py`` 都壓進封存檔，這個判斷會失效，載入時就會出現「找不到指定的模組」。
這裡在程式啟動時補上同一個搜尋路徑。
"""

import os
import sys

_base = getattr(sys, "_MEIPASS", None)
if _base and hasattr(os, "add_dll_directory"):
    _pyside_dir = os.path.join(_base, "PySide6")
    if os.path.isdir(_pyside_dir):
        # 保留回傳值：物件被回收時，搜尋路徑會被移除。
        _fluentqt_dll_directory = os.add_dll_directory(_pyside_dir)
