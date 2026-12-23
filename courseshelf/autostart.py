"""開機時自動啟動：登入 Windows 後，由 Windows 打開這個程式。

只讀寫目前使用者的啟動清單，不需要系統管理員權限，也不存進 settings.json。工作管理員與
Windows 的「設定 → 應用程式 → 啟動」也能開關同一個項目，所以每次都直接看 Windows 的記錄。
"""

from __future__ import annotations

import sys

try:
    import winreg
except ImportError:  # 只有 Windows 有
    winreg = None

NAME = "CourseShelf"  # 解除安裝時也用這個名稱清除，見 installer/CourseShelf.iss
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# 使用者在工作管理員停用後，Windows 記在這裡：第一個位元組是偶數代表啟用，奇數代表停用
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def available() -> bool:
    """從原始碼執行時不能設定：登入後 Windows 不知道要怎麼啟動。"""
    return winreg is not None and bool(getattr(sys, "frozen", False))


def command() -> str:
    """路徑可能有空白，一定要加引號。"""
    return f'"{sys.executable}"'


def is_enabled() -> bool:
    """登入後會不會啟動「這一個」程式；記錄的是別的位置，或在 Windows 裡被停用，都算沒有。"""
    recorded, mark = _read(RUN_KEY), _read(APPROVED_KEY)
    stopped = isinstance(mark, bytes) and bool(mark) and mark[0] % 2 == 1
    return isinstance(recorded, str) and recorded.casefold() == command().casefold() and not stopped


def set_enabled(on: bool) -> None:
    """打開或關閉；Windows 不允許時拋出 OSError。"""
    if on:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
    else:
        _delete(RUN_KEY)
    _delete(APPROVED_KEY)  # 使用者在這裡重新打開，之前在工作管理員的停用就不算數了


def _read(path: str) -> object:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, NAME)[0]
    except OSError:
        return None


def _delete(path: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        pass
