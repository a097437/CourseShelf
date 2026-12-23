"""視窗或選單消失時，留在原地漸漸淡去的一張圖。

直接請 Windows 顯示，不用 Qt 的視窗：Qt 要等下一輪事件才會畫出來，那時原本的視窗已經不見了，中間會閃一下。
"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
from functools import lru_cache
import threading
import time

from PySide6.QtCore import QCoreApplication, QPoint, QTimer
from PySide6.QtGui import QImage

_FRAME = 16
_LONGEST = 1000  # 毫秒。不管發生什麼事，都不可一直留在畫面上
_P = ctypes.c_void_p


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD),
        ("bits", wintypes.WORD), *[(name, wintypes.DWORD) for name in ("compression", "bytes", "x", "y", "used", "key")],
    ]


@lru_cache(maxsize=1)
def _windows():
    """自己的一份 user32 與 gdi32，設定參數型別時才不會影響其他模組。"""
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.CreateWindowExW.restype = wintypes.HWND
    user.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, _P,
    ]
    user.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, _P, _P, wintypes.HDC, _P, wintypes.DWORD, _P, wintypes.DWORD
    ]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.ClientToScreen.argtypes = [wintypes.HWND, _P]
    user.DestroyWindow.argtypes = [wintypes.HWND]
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi.CreateDIBSection.restype = wintypes.HBITMAP
    gdi.CreateDIBSection.argtypes = [wintypes.HDC, _P, wintypes.UINT, _P, wintypes.HANDLE, wintypes.DWORD]
    gdi.SelectObject.restype = wintypes.HGDIOBJ
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    return user, gdi


class Ghost:
    """建立後馬上出現在螢幕上；呼叫 `leave` 才開始淡去，淡完自己消失。"""

    alive: set[Ghost] = set()

    def __init__(
        self, hwnd: int, picture: QImage, *, opacity: float = 1.0, topmost: bool = False, at: QPoint | None = None
    ) -> None:
        """hwnd 是原本的視窗，picture 是它的整張畫面；只蓋其中一塊時，at 是左上角在視窗裡的位置（螢幕像素）。

        選單用 topmost。其他視窗排在自己的正上方就好，才不會蓋到原本擋在前面的別的程式。
        """
        user, _gdi = _windows()
        self._opacity = opacity
        self._leaving = False
        layered, transparent, tool, no_activate = 0x00080000, 0x20, 0x80, 0x08000000
        popup, disabled = 0x80000000, 0x08000000
        self._hwnd = user.CreateWindowExW(
            layered | transparent | tool | no_activate, "Static", "", popup | disabled, 0, 0, 1, 1, None, None, None, None
        )
        if not self._hwnd:
            return
        corner = wintypes.POINT(*(at.toTuple() if at is not None else (0, 0)))
        user.ClientToScreen(hwnd, ctypes.byref(corner))
        self._fill(picture, corner)
        above = -1 if topmost else user.GetWindow(hwnd, 3) or 0
        nosize_nomove_noactivate_show = 0x0001 | 0x0002 | 0x0010 | 0x0040
        user.SetWindowPos(self._hwnd, above, 0, 0, 0, 0, nosize_nomove_noactivate_show)
        ctypes.windll.dwmapi.DwmFlush()  # 等它真的出現在螢幕上，原本的視窗才可以消失
        Ghost.alive.add(self)
        self._later(_LONGEST, self.leave)

    def _fill(self, picture: QImage, corner: wintypes.POINT) -> None:
        user, gdi = _windows()
        if picture.format() != QImage.Format.Format_ARGB32_Premultiplied:
            picture = picture.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        width, height = picture.width(), picture.height()
        info = _BitmapInfo(ctypes.sizeof(_BitmapInfo), width, -height, 1, 32)
        bits = _P()
        memory = gdi.CreateCompatibleDC(None)
        bitmap = gdi.CreateDIBSection(memory, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if bitmap:
            ctypes.memmove(bits, bytes(picture.constBits()), width * height * 4)
            before = gdi.SelectObject(memory, bitmap)
            size, origin = wintypes.SIZE(width, height), wintypes.POINT(0, 0)
            user.UpdateLayeredWindow(
                self._hwnd, None, ctypes.byref(corner), ctypes.byref(size), memory, ctypes.byref(origin), 0,
                ctypes.byref(self._strength(1.0)), 2,
            )
            gdi.SelectObject(memory, before)
            gdi.DeleteObject(bitmap)
        gdi.DeleteDC(memory)

    def _later(self, ms: int, run: Callable[[], None]) -> None:
        # 包一層 lambda：PySide 不會替一般物件的方法保留物件本身，時間到的時候可能已經不在了
        QTimer.singleShot(ms, QCoreApplication.instance(), lambda: run())

    def _strength(self, left: float) -> _Blend:
        return _Blend(0, 0, round(255 * left * self._opacity), 1)

    def leave(self, *, wait: int = 0, ms: int = 120) -> None:
        """等 wait 毫秒，再用 ms 毫秒淡去。"""
        if self._leaving or not self._hwnd:
            return
        self._leaving = True
        # 用另一個執行緒調整透明度：主程式正忙著打開視窗時，淡出才不會停在一半
        threading.Thread(target=self._fade, args=(wait, ms), daemon=True).start()
        self._later(wait + ms + 2 * _FRAME, self._end)

    def _fade(self, wait: int, ms: int) -> None:
        user, _gdi = _windows()
        time.sleep(wait / 1000)
        began, left = time.perf_counter(), 1.0
        while left > 0:
            left = max(0.0, 1 - (time.perf_counter() - began) * 1000 / ms)
            blend = self._strength(left)
            user.UpdateLayeredWindow(self._hwnd, None, None, None, None, None, 0, ctypes.byref(blend), 2)
            time.sleep(_FRAME / 1000)

    def _end(self) -> None:
        _windows()[0].DestroyWindow(self._hwnd)  # 只有建立它的執行緒可以刪除
        self._hwnd = 0
        Ghost.alive.discard(self)
