"""能裁成大圓角的玻璃底板。

Windows 內建的視窗玻璃一律畫滿方形，裁不出大圓角。這裡改用 Windows 公開的繪圖功能（Windows.UI.Composition），
在主視窗正後方放一片只顯示模糊玻璃的視窗，主視窗的半透明底色疊在它上面。
底板不能直接做在主視窗裡：Windows 會把它畫在程式內容的上面。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from functools import lru_cache
import threading
from typing import NamedTuple
import winreg

from courseshelf.logging_setup import get_logger
from courseshelf.ui.com import P as _P, Com

_FLOAT = ctypes.c_float

_ICOMPOSITOR = "b403ca50-7f8c-4e83-985f-cc45060036d8"
_ICOMPOSITOR3 = "c9dd8ef0-6eb1-4e3c-a658-675d9c64d4ab"
_ICOMPOSITOR5 = "48ea31ad-7fcd-4076-a79c-90cc4b852c9b"
_ICOMPOSITOR6 = "7a38b2bd-cec8-4eeb-830f-d8d07aedebc3"
_IWALLPAPER = "0d8fb190-f122-5b8d-9fdd-543b0d8eb7f3"
_IDESKTOP_INTEROP = "29e691fa-4567-4dca-b319-d0f207eb6807"
_ITARGET = "a1bea8ba-d726-4663-8129-6b5e7927ffa6"
_IVISUAL = "117e202d-a859-4c89-873b-c2aa566788e3"
_IVISUAL2 = "3052b611-56c3-4c3e-8bf3-f6e1ad473f06"
_ICONTAINER = "02f6bc74-ed20-4773-afe6-d49b4a93db32"
_IROUNDED = "8770c822-1d50-4b8b-b013-7c9a0e46935f"
_IGEOMETRY = "e985217c-6a17-4207-abd8-5fd3dd612a9d"
_ICLIP = "1ccd2a52-cfc7-4ace-9983-146bb8eb6a3c"
_IBRUSH = "ab0d7608-30c0-40e9-b568-b60a6bd1fb46"

# Windows「設定 → 個人化 → 色彩」的「透明效果」記在這裡，1 是打開
PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_TRANSPARENCY = "EnableTransparency"


class _Vector2(ctypes.Structure):
    _fields_ = [("x", _FLOAT), ("y", _FLOAT)]


class _Color(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ubyte), ("r", ctypes.c_ubyte), ("g", ctypes.c_ubyte), ("b", ctypes.c_ubyte)]


class _QueueOptions(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("thread", ctypes.c_int), ("apartment", ctypes.c_int)]


class _PowerStatus(ctypes.Structure):
    _fields_ = [("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("life", wintypes.DWORD), ("full", wintypes.DWORD)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("area", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


@lru_cache(maxsize=1)
def _compositor() -> Com:
    """整個程式共用一個；背後的訊息佇列要一直留著，所以不釋放。"""
    queue = _P()
    options = _QueueOptions(ctypes.sizeof(_QueueOptions), 2, 0)  # 在目前的執行緒；Qt 已經初始化 COM
    # 這個執行緒已經有佇列時會失敗，那就直接用現有的
    ctypes.WinDLL("CoreMessaging").CreateDispatcherQueueController(options, ctypes.byref(queue))
    base = ctypes.WinDLL("combase")
    name, text = _P(), "Windows.UI.Composition.Compositor"
    base.WindowsCreateString(ctypes.c_wchar_p(text), len(text), ctypes.byref(name))
    made = _P()
    result = base.RoActivateInstance(name, ctypes.byref(made))
    base.WindowsDeleteString(name)
    if result < 0:
        raise OSError(f"Compositor unavailable: {result & 0xFFFFFFFF:#x}")
    return Com(made)


@lru_cache(maxsize=1)
def _user32():
    """自己的一份 user32，設定參數型別時才不會影響其他模組。"""
    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.CreateWindowExW.restype = wintypes.HWND
    dll.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, _P,
    ]
    dll.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    dll.GetWindowRect.argtypes = [wintypes.HWND, _P]
    dll.MonitorFromWindow.restype = wintypes.HMONITOR
    dll.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    dll.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, _P]
    dll.SetWinEventHook.restype = wintypes.HANDLE
    dll.SetWinEventHook.argtypes = [
        wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _P, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD
    ]
    dll.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    for name in ("IsWindowVisible", "IsIconic", "IsZoomed", "DestroyWindow", "GetDpiForWindow"):
        getattr(dll, name).argtypes = [wintypes.HWND]
    return dll


def window_dpi_scale(hwnd: int) -> float:
    return _user32().GetDpiForWindow(hwnd) / 96


def transparency_enabled() -> bool:
    """關掉「透明效果」、省電模式與遠端桌面時，Windows 不提供模糊畫面，底板會沒有東西可顯示。"""
    return transparency_switched_on() and not transparency_paused()


def transparency_paused() -> bool:
    """省電模式與遠端桌面時，就算「透明效果」是打開的，Windows 也不會提供。"""
    power = _PowerStatus()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)) and power.saver == 1:
        return True
    return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))  # SM_REMOTESESSION


def transparency_switched_on() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY) as key:
            return bool(winreg.QueryValueEx(key, _TRANSPARENCY)[0])
    except OSError:
        return True


def switch_transparency(on: bool) -> None:
    """替使用者開關 Windows 的「透明效果」，其他視窗與工作列也會跟著變；Windows 不允許時拋出 OSError。"""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, _TRANSPARENCY, 0, winreg.REG_DWORD, int(on))
    # 要等每個視窗回應，有程式沒有反應時會等比較久，所以放在背景
    threading.Thread(target=_announce_colors, daemon=True).start()


def _announce_colors() -> None:
    """告訴正在執行的程式「個人化」的設定改了，和在 Windows 設定裡改的時候一樣。"""
    send = ctypes.WinDLL("user32").SendMessageTimeoutW
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR, wintypes.UINT, wintypes.UINT, _P]
    everyone, setting_changed, skip_hung = 0xFFFF, 0x001A, 0x0002
    send(everyone, setting_changed, 0, "ImmersiveColorSet", skip_hung, 200, None)


class Place(NamedTuple):
    """玻璃在螢幕上的範圍與圓角（實體像素）。"""

    left: float
    top: float
    right: float
    bottom: float
    corner: float


class GlassPlate:
    """跟在主視窗正後方的玻璃底板。主視窗每次移動、縮放或改變前後順序時呼叫 `follow`。"""

    def __init__(self, owner: int, radius: float) -> None:
        self._owner = owner
        self._radius = radius  # 一般大小時的圓角（邏輯像素）
        self._hook = None
        self._shape: tuple[float, ...] | None = None
        self.place: Place | None = None
        self._look: tuple | None = None
        self._shown = False
        self.hwnd = 0
        user32 = _user32()
        ex_noredirect, ex_tool, ex_noactivate, ex_transparent = 0x00200000, 0x80, 0x08000000, 0x20
        ws_popup, ws_disabled = 0x80000000, 0x08000000
        self.hwnd = user32.CreateWindowExW(
            ex_noredirect | ex_tool | ex_noactivate | ex_transparent, "Static", "", ws_popup | ws_disabled,
            0, 0, 10, 10, None, None, None, None,
        )
        if not self.hwnd:
            raise OSError("cannot create the glass window")
        try:
            self._build()
        except OSError:
            self.destroy()
            raise
        # 切換虛擬桌面時主視窗不會收到訊息，要另外聽 Windows 的通知，底板才會一起消失與出現
        self._on_cloak = ctypes.WINFUNCTYPE(
            None, _P, wintypes.DWORD, _P, wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD
        )(self._owner_cloaked)
        cloaked, uncloaked = 0x8017, 0x8018
        kernel32 = ctypes.windll.kernel32
        self._hook = user32.SetWinEventHook(
            cloaked, uncloaked, None, ctypes.cast(self._on_cloak, _P),
            kernel32.GetCurrentProcessId(), kernel32.GetCurrentThreadId(), 0,
        )

    def _owner_cloaked(self, _hook, _event, hwnd, *_args) -> None:
        if hwnd == self._owner:
            self.follow()

    def _build(self) -> None:
        dwm = ctypes.WinDLL("dwmapi")
        on = wintypes.DWORD(1)
        for attribute in (17, 3):  # 允許取得後面的畫面；不要播放系統的出現動畫
            dwm.DwmSetWindowAttribute(wintypes.HWND(self.hwnd), attribute, ctypes.byref(on), ctypes.sizeof(on))
        comp = _compositor()
        interop = comp.cast(_IDESKTOP_INTEROP)
        self._target = interop.get(3, wintypes.HWND(self.hwnd), 0, types=(wintypes.HWND, wintypes.BOOL))
        self._sprite = comp.cast(_ICOMPOSITOR).get(22)
        self._visual = self._sprite.cast(_IVISUAL)
        # 顏色層疊在模糊畫面上，決定玻璃的深淺
        self._tint = comp.cast(_ICOMPOSITOR).get(22)
        tint_visual = self._tint.cast(_IVISUAL)
        tint_visual.cast(_IVISUAL2).call(11, _Vector2(1, 1), types=(_Vector2,))
        self._sprite.cast(_ICONTAINER).get(6).put(9, tint_visual)
        self._geometry = comp.cast(_ICOMPOSITOR5).get(20).cast(_IROUNDED)
        clip = comp.cast(_ICOMPOSITOR6).get(7, self._geometry.cast(_IGEOMETRY)._p, types=(_P,))
        self._visual.put(15, clip.cast(_ICLIP))
        self._target.cast(_ITARGET).put(7, self._visual)

    def set_look(self, tint: tuple[int, int, int, float], *, wallpaper: bool) -> None:
        """tint：紅、綠、藍與不透明度。wallpaper：只透出桌布，不透出後面的視窗。"""
        if (tint, wallpaper) == self._look:
            return  # 重建模糊畫面會閃一下，例如拖動「透明程度」的時候
        comp = _compositor()
        brush = comp.cast(_IWALLPAPER).get(6) if wallpaper else comp.cast(_ICOMPOSITOR3).get(6)
        self._sprite.put(7, brush.cast(_IBRUSH))
        red, green, blue, opacity = tint
        color = comp.cast(_ICOMPOSITOR).get(8, _Color(round(opacity * 255), red, green, blue), types=(_Color,))
        self._tint.put(7, color.cast(_IBRUSH))
        self._look = (tint, wallpaper)

    def fade(self, opacity: float) -> None:
        self._visual.call(23, ctypes.c_float(opacity), types=(ctypes.c_float,))

    def follow(self, old: Place | None = None, t: float = 1.0) -> None:
        """對齊主視窗的位置、大小與前後順序。給了 old，就停在從 old 換到現在位置的途中（t 是 0 到 1 的進度）。"""
        if not self.hwnd:
            return
        new = self._owner_place()
        if new is None:
            self.hide()
            return
        glass, box = new, new
        if old is not None and t < 1:
            glass = Place(*(a + (b - a) * t for a, b in zip(old, new)))
            box = Place(min(old.left, new.left), min(old.top, new.top), max(old.right, new.right), max(old.bottom, new.bottom), 0)
        self.place = glass
        width, height = box.right - box.left, box.bottom - box.top
        # 底板視窗的大小，以及其中有玻璃的範圍與圓角
        shape = (
            width, height, glass.left - box.left, glass.top - box.top, glass.right - glass.left, glass.bottom - glass.top,
            glass.corner,
        )
        if shape != self._shape:
            self._visual.call(36, _Vector2(width, height), types=(_Vector2,))
            self._geometry.call(9, _Vector2(shape[2], shape[3]), types=(_Vector2,))
            self._geometry.call(11, _Vector2(shape[4], shape[5]), types=(_Vector2,))
            self._geometry.call(7, _Vector2(glass.corner, glass.corner), types=(_Vector2,))
            self._shape = shape
        no_activate, show = 0x0010, 0x0040
        _user32().SetWindowPos(
            self.hwnd, self._owner, int(box.left), int(box.top), int(width), int(height), no_activate | show
        )
        self._shown = True

    def _owner_place(self) -> Place | None:
        """主視窗在螢幕上的範圍；看不見時是 None。"""
        user32, owner = _user32(), self._owner
        if not user32.IsWindowVisible(owner) or user32.IsIconic(owner) or self._is_cloaked():
            return None
        rect = wintypes.RECT()
        user32.GetWindowRect(owner, ctypes.byref(rect))
        corner = self._radius * window_dpi_scale(owner)
        if user32.IsZoomed(owner):
            # 最大化的視窗會超出螢幕一點點，不裁掉會露到隔壁的螢幕
            corner = 0.0
            info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
            if user32.GetMonitorInfoW(user32.MonitorFromWindow(owner, 2), ctypes.byref(info)):
                area = info.area
                rect = wintypes.RECT(
                    max(rect.left, area.left), max(rect.top, area.top),
                    min(rect.right, area.right), min(rect.bottom, area.bottom),
                )
        if rect.right <= rect.left or rect.bottom <= rect.top:
            return None  # 從工作列還原成最大化的途中，Windows 會先給一個螢幕外的位置
        return Place(rect.left, rect.top, rect.right, rect.bottom, corner)

    def hide(self) -> None:
        if self._shown:
            nosize_nomove_noz_noactivate_hide = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0080
            _user32().SetWindowPos(self.hwnd, None, 0, 0, 0, 0, nosize_nomove_noz_noactivate_hide)
            self._shown = False

    def _is_cloaked(self) -> bool:
        """主視窗在別的虛擬桌面上時，Windows 會把它藏起來，但仍說它是看得見的。"""
        value = wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(self._owner), 14, ctypes.byref(value), ctypes.sizeof(value)
        )
        return bool(value.value)

    def destroy(self) -> None:
        if self._hook:
            _user32().UnhookWinEvent(self._hook)
            self._hook = None
        if self.hwnd:
            _user32().DestroyWindow(self.hwnd)
            self.hwnd = 0
        self._target = self._sprite = self._visual = self._tint = self._geometry = None


def make_plate(owner: int, radius: float) -> GlassPlate | None:
    """做不出來時回傳 None，主視窗改用系統的玻璃與小圓角。"""
    try:
        return GlassPlate(owner, radius)
    except OSError:
        get_logger().warning("Rounded glass is unavailable; using the system backdrop", exc_info=True)
        return None
