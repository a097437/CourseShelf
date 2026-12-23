"""Windows 內建的瀏覽器（WebView2，也就是 Edge 的核心）：嵌進自己的視窗，把網頁的動靜轉成 Qt 訊號。

直接載入 Windows 已經裝好的那一份，不另外附任何檔案，也會跟著 Windows 自動更新。
只有「找課程」使用；程式的其他部分一律是原生元件。
"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sysconfig

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QImage

from courseshelf.logging_setup import get_logger
from courseshelf.ui.com import P, Callback, Com

_CLIENT = r"Software\Microsoft\EdgeUpdate\ClientState\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_FOLDERS = {"win-amd64": "x64", "win-arm64": "arm64", "win32": "x86"}

# 物件與回呼的識別碼；方法編號照 Microsoft 公開的 WebView2.idl
_CONTROLLER_READY = "6c4819f3-c9b7-4260-8127-c9f5bde7f68c"
_ENVIRONMENT_READY = "4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d"
_ON_NAVIGATION_STARTING = "9adbe429-f36d-432b-9ddc-f8881fbd76e3"
_ON_CONTENT_LOADING = "364471e7-f2be-4910-bdba-d72077d51c4b"
_ON_SOURCE_CHANGED = "3c067f9f-5388-4772-8b48-79f7ef1ab37c"
_ON_HISTORY_CHANGED = "c79a420c-efd9-4058-9295-3e8b4bcab645"
_ON_NAVIGATION_COMPLETED = "d33a35bf-1c49-4f98-93ab-006e0533fe1c"
_ON_PROCESS_FAILED = "79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1"
_ON_NEW_WINDOW = "d4c185fe-c81c-4989-97af-2d3fa7ab5651"
_ON_TITLE_CHANGED = "f5f2b923-953e-4042-9f95-f3a118e1afd4"
_ON_MOVE_FOCUS = "69035451-6dc7-4cb8-9bce-b2bd70ad289f"
_ON_FOCUS = "05ea24bd-6452-4926-9014-4b82b498135d"
_ON_KEY = "b29c7e28-fa79-41a8-8e44-65811c76dcb2"
_DATA_CLEARED = "e9710a06-1d1d-49b2-8234-226f35846ae5"
_SCRIPT_DONE = "49511172-cc67-4bca-9923-137112f4c4cc"
_WEB_8 = "e9632730-6e1e-43ab-b7b8-7b2c9e62e094"
_WEB_13 = "f75f09a8-667e-4983-88d6-c8773f315e84"
_WEB_19 = "6921f954-79b0-437f-a997-c85811897c68"
_PROFILE_2 = "fa740d4b-5eae-4344-a8ad-74be31925397"
_SETTINGS_4 = "cb56846c-4168-4d53-b04f-03b6d6796ff2"

FOCUS_HERE, FOCUS_FIRST, FOCUS_LAST = range(3)  # 焦點進到網頁時停在哪裡
_KEY_DOWN, _SYSTEM_KEY_DOWN = 0, 2
_BROWSER_EXITED, _RENDERER_EXITED = 0, 1
_PAGE_SOURCE = "document.documentElement.outerHTML.slice(0, 6000000)"
_PAINTS = "performance.getEntriesByType('paint').length"


class _BitmapHead(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", ctypes.c_long), ("height", ctypes.c_long),
        ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
        ("bytes", wintypes.DWORD), ("across", ctypes.c_long), ("down", ctypes.c_long),
        ("used", wintypes.DWORD), ("important", wintypes.DWORD),
    ]


def runtime_path() -> Path | None:
    """瀏覽器核心的位置；這台電腦沒有裝時是 None。"""
    folder = _FOLDERS.get(sysconfig.get_platform())
    if folder is None:
        return None
    import winreg  # 只有 Windows 有；其他系統也要能載入這個檔案，測試才跑得起來

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, _CLIENT, 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
                base = str(winreg.QueryValueEx(key, "EBWebView")[0])
        except OSError:
            continue
        path = Path(base) / "EBWebView" / folder / "EmbeddedBrowserWebView.dll"
        if path.is_file():
            return path
    return None


def _failed(result: int) -> bool:
    return bool(result & 0x80000000)


class WebView(QObject):
    """一個嵌在指定視窗裡的瀏覽器。建立要等一下，完成時發出 ready，不成功時發出 failed。"""

    ready = Signal()
    failed = Signal()
    address_changed = Signal(str)
    title_changed = Signal(str)
    history_changed = Signal(bool, bool)  # 能不能回上一頁、到下一頁
    loading_changed = Signal(bool)
    page_shown = Signal()  # 新的網頁開始有內容
    crashed = Signal()
    focused = Signal()  # 使用者點進網頁
    focus_left = Signal(bool)  # 用 Tab 鍵離開網頁：True 是往後

    def __init__(self, hwnd: int, folder: Path, dark: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hwnd = hwnd
        self._dark = dark
        self._closed = False
        self._visible = True
        self._environment: Com | None = None
        self._controller: Com | None = None
        self._web: Com | None = None
        # 按下帶有 Ctrl 等按鍵的組合時先問這裡，回傳 True 就不再交給網頁
        self.on_shortcut: Callable[[str], bool] = lambda _keys: False
        path = runtime_path()
        if path is None:
            raise OSError("WebView2 runtime not found")
        create = ctypes.WinDLL(str(path)).CreateWebViewEnvironmentWithOptionsInternal
        create.restype = ctypes.c_long
        create.argtypes = [ctypes.c_bool, ctypes.c_int, ctypes.c_wchar_p, P, P]
        callback = Callback(_ENVIRONMENT_READY, self._on_environment)
        result = create(True, 0, str(folder), None, callback.address)
        callback.drop_if_unused()
        if result < 0:
            raise OSError(f"WebView2 failed to start: {result & 0xFFFFFFFF:#x}")

    # ---- 建立 ----
    def _on_environment(self, result: int, pointer: int) -> None:
        if self._closed:
            return
        if _failed(result) or not pointer:
            self._give_up(result)
            return
        self._environment = Com.borrowed(pointer)
        self._environment.ask(3, _CONTROLLER_READY, self._on_controller, self._hwnd, types=(wintypes.HWND,))

    def _on_controller(self, result: int, pointer: int) -> None:
        if _failed(result) or not pointer:
            if not self._closed:
                self._give_up(result)
            return
        controller = Com.borrowed(pointer)
        if self._closed:  # 還沒準備好，視窗就先關了
            controller.call(24)
            return
        self._controller = controller
        self._web = controller.get(25)
        self._set_up()
        self.set_visible(self._visible)
        self.ready.emit()

    def _give_up(self, result: int) -> None:
        get_logger().warning("WebView2 could not be created: %#x", result & 0xFFFFFFFF)
        self.failed.emit()

    def _set_up(self) -> None:
        web, controller = self._web, self._controller
        settings = web.get(3)
        settings.put_flag(6, False)  # 網頁不能和程式傳訊息
        settings.put_flag(16, False)  # 網頁碰不到程式的物件
        settings.put_flag(12, False)  # 不開放開發人員工具
        self._optional("autofill", lambda: self._no_autofill(settings))
        self.set_dark(self._dark)
        web.listen(7, _ON_NAVIGATION_STARTING, lambda *_: self.loading_changed.emit(True))
        web.listen(9, _ON_CONTENT_LOADING, lambda *_: self.page_shown.emit())
        web.listen(11, _ON_SOURCE_CHANGED, lambda *_: self.address_changed.emit(web.text(4)))
        web.listen(13, _ON_HISTORY_CHANGED, lambda *_: self.history_changed.emit(*self._history()))
        web.listen(15, _ON_NAVIGATION_COMPLETED, lambda *_: self.loading_changed.emit(False))
        web.listen(25, _ON_PROCESS_FAILED, self._on_process_failed)
        web.listen(44, _ON_NEW_WINDOW, self._on_new_window)
        web.listen(46, _ON_TITLE_CHANGED, lambda *_: self.title_changed.emit(web.text(48)))
        controller.listen(13, _ON_MOVE_FOCUS, self._on_move_focus)
        controller.listen(15, _ON_FOCUS, lambda *_: self.focused.emit())
        controller.listen(19, _ON_KEY, self._on_key)

    @staticmethod
    def _optional(what: str, run: Callable[[], None]) -> None:
        """較新的功能：這台電腦的版本沒有時略過，不影響瀏覽。"""
        try:
            run()
        except OSError as exc:
            get_logger().info("WebView2 has no %s: %s", what, exc)

    @staticmethod
    def _no_autofill(settings: Com) -> None:
        newer = settings.cast(_SETTINGS_4)
        newer.put_flag(26, False)  # 不記密碼
        newer.put_flag(28, False)  # 不記姓名、地址等表單內容

    # ---- 網頁發生的事 ----
    def _history(self) -> tuple[bool, bool]:
        return bool(self._web.number(38)), bool(self._web.number(39))

    def _on_process_failed(self, _sender: int, args: int) -> None:
        kind = Com.borrowed(args).number(3)
        get_logger().warning("WebView2 process failed: kind %d", kind)
        if kind in (_BROWSER_EXITED, _RENDERER_EXITED):
            self.crashed.emit()

    def _on_new_window(self, _sender: int, args: int) -> None:
        """想開新分頁的連結就在原本的地方打開；登入用的小視窗要維持獨立，否則登入不會完成。"""
        event = Com.borrowed(args)
        address = event.text(3)
        if event.get(10).number(4) or not address.lower().startswith(("https://", "http://")):
            return
        event.put_flag(6, True)
        self.navigate(address)

    def _on_move_focus(self, _sender: int, args: int) -> None:
        event = Com.borrowed(args)
        event.put_flag(5, True)
        self.focus_left.emit(event.number(3) != FOCUS_LAST)

    def _on_key(self, _sender: int, args: int) -> None:
        event = Com.borrowed(args)
        if event.number(3) not in (_KEY_DOWN, _SYSTEM_KEY_DOWN):
            return
        code = event.number(4)
        held = ctypes.WinDLL("user32").GetKeyState
        names = [name for key, name in ((0x11, "Ctrl"), (0x12, "Alt"), (0x10, "Shift")) if held(key) & 0x8000]
        if names and (0x30 <= code <= 0x39 or 0x41 <= code <= 0x5A) and self.on_shortcut("+".join((*names, chr(code)))):
            event.put_flag(8, True)

    # ---- 操作 ----
    @property
    def is_ready(self) -> bool:
        return self._web is not None

    def _do(self, target: Com | None, index: int, *args, types=()) -> bool:
        if target is None:
            return False
        try:
            target.call(index, *args, types=types)
        except OSError as exc:
            get_logger().info("WebView2 call failed: %s", exc)
            return False
        return True

    def navigate(self, address: str) -> bool:
        return self._do(self._web, 5, address, types=(ctypes.c_wchar_p,))

    def reload(self) -> None:
        self._do(self._web, 31)

    def go_back(self) -> None:
        self._do(self._web, 40)

    def go_forward(self) -> None:
        self._do(self._web, 41)

    def stop(self) -> None:
        self._do(self._web, 43)

    def fit(self, radius: int, *, on_screen: bool = True) -> None:
        """填滿所在的視窗，四個角裁成小圓角；單位都是螢幕像素。

        on_screen 是 False 時從螢幕上拿掉，網頁仍在背後照新的大小更新，回來時馬上就是最後的樣子。
        """
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        size = self.size()
        gdi32.CreateRoundRectRgn.restype = gdi32.CreateRectRgn.restype = wintypes.HRGN
        if on_screen:
            shape = gdi32.CreateRoundRectRgn(0, 0, size.width() + 1, size.height() + 1, 2 * radius, 2 * radius)
        else:
            shape = gdi32.CreateRectRgn(0, 0, 0, 0)
        user32.SetWindowRgn(wintypes.HWND(self._hwnd), wintypes.HRGN(shape), False)  # 之後由 Windows 保管，不用歸還
        box = wintypes.RECT(0, 0, size.width(), size.height())
        self._do(self._controller, 6, box, types=(wintypes.RECT,))

    def size(self) -> QSize:
        """網頁現在的大小，單位是螢幕像素。"""
        box = wintypes.RECT()
        ctypes.WinDLL("user32").GetClientRect(wintypes.HWND(self._hwnd), ctypes.byref(box))
        return QSize(box.right, box.bottom)

    def is_shown(self) -> bool:
        """所在的視窗是不是顯示著；Qt 的狀態在藏起來的途中會早一步改變，所以直接問 Windows。"""
        return bool(ctypes.WinDLL("user32").IsWindowVisible(wintypes.HWND(self._hwnd)))

    def leave_behind(self, picture: QImage, radius: int) -> None:
        """把 picture 畫在主視窗上、網頁的正後方：網頁拿掉的那一刻露出來的就是它，看起來沒有任何變化。

        不能等 Qt 來畫：網頁還在的時候，Qt 畫不到它後面；拿掉以後才畫，中間會閃一下。
        """
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        for make in (
            user32.GetAncestor, user32.GetDCEx, gdi32.CreateCompatibleDC, gdi32.CreateDIBSection, gdi32.SelectObject,
            gdi32.CreateRoundRectRgn,
        ):
            make.restype = P
        hwnd = wintypes.HWND(self._hwnd)
        top = P(user32.GetAncestor(hwnd, 2))  # 最外層的視窗
        picture = picture.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        width, height, at = picture.width(), picture.height(), wintypes.POINT(0, 0)
        user32.MapWindowPoints(hwnd, top, ctypes.byref(at), 1)
        screen = P(user32.GetDCEx(top, None, 0x2 | 0x10))  # 不排除子視窗佔住的地方
        canvas = P(gdi32.CreateCompatibleDC(screen))
        head, bits = _BitmapHead(ctypes.sizeof(_BitmapHead), width, -height, 1, 32), P()
        bitmap = P(gdi32.CreateDIBSection(canvas, ctypes.byref(head), 0, ctypes.byref(bits), None, 0))
        if bitmap:
            ctypes.memmove(bits, bytes(picture.constBits()), width * height * 4)
            before = P(gdi32.SelectObject(canvas, bitmap))
            shape = P(gdi32.CreateRoundRectRgn(at.x, at.y, at.x + width + 1, at.y + height + 1, 2 * radius, 2 * radius))
            gdi32.SelectClipRgn(screen, shape)
            gdi32.BitBlt(screen, at.x, at.y, width, height, canvas, 0, 0, 0x00CC0020)
            gdi32.DeleteObject(shape)
            gdi32.SelectObject(canvas, before)
            gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(canvas)
        user32.ReleaseDC(top, screen)

    def moved(self) -> None:
        """整個視窗移動了：網頁自己的下拉清單才會出現在對的位置。"""
        self._do(self._controller, 23)

    def set_visible(self, visible: bool) -> None:
        """看不到時停止更新畫面、關掉聲音，並把記憶體還給系統。"""
        self._visible = visible
        if self._web is None:
            return
        self._do(self._controller, 4, int(visible), types=(wintypes.BOOL,))
        self._optional("mute", lambda: self._web.cast(_WEB_8).put_flag(84, not visible))
        self._optional("memory level", lambda: self._web.cast(_WEB_19).put_flag(120, not visible))

    def set_dark(self, dark: bool) -> None:
        """有深色版的網站會跟著程式的深淺色。"""
        self._dark = dark
        if self._web is not None:
            self._optional("color scheme", lambda: self._profile().call(9, 2 if dark else 1, types=(ctypes.c_int,)))

    def take_focus(self, where: int = FOCUS_HERE) -> None:
        self._do(self._controller, 12, where, types=(ctypes.c_int,))

    def _profile(self) -> Com:
        return self._web.cast(_WEB_13).get(105)

    def clear_data(self, done: Callable[[bool], None]) -> None:
        """清除登入狀態、瀏覽紀錄與暫存檔；做完時告知成功與否。"""
        try:
            profile = self._profile().cast(_PROFILE_2)
            profile.ask(12, _DATA_CLEARED, lambda result, _none: done(not _failed(result)))
        except (OSError, AttributeError) as exc:
            get_logger().warning("WebView2 data was not cleared: %s", exc)
            done(False)

    def _ask_page(self, script: str, done: Callable[[object], None]) -> None:
        """在網頁裡計算 script，把結果交給 done；問不到時是 None。"""
        def finish(result: int, pointer: int) -> None:
            answer = None
            if pointer and not _failed(result):
                try:
                    answer = json.loads(ctypes.wstring_at(pointer))
                except ValueError:
                    pass
            done(answer)

        try:
            self._web.ask(29, _SCRIPT_DONE, finish, script, types=(ctypes.c_wchar_p,))
        except (OSError, AttributeError) as exc:
            get_logger().info("WebView2 could not read the page: %s", exc)
            done(None)

    def read_page(self, done: Callable[[str], None]) -> None:
        """讀取目前網頁的原始碼（包含之後才載入的內容）；讀不到時是空字串。"""
        def finish(source: object) -> None:
            # 不成對的表情符號無法存進資料庫
            done(source.encode("utf-16", "surrogatepass").decode("utf-16", "replace") if isinstance(source, str) else "")

        self._ask_page(_PAGE_SOURCE, finish)

    def has_painted(self, done: Callable[[bool], None]) -> None:
        """目前的網頁是不是已經畫出內容；剛開始載入時還是一片空白。"""
        self._ask_page(_PAINTS, lambda count: done(bool(count)))

    def picture(self) -> QImage | None:
        """目前顯示的畫面，大約 10 毫秒；就算被別的視窗蓋住，也只會拍到網頁。"""
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        for make in (
            user32.GetWindow, user32.GetDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap, gdi32.SelectObject,
        ):
            make.restype = P
        hwnd = wintypes.HWND(self._hwnd)
        # 拍的時候 Windows 會要求 Qt 馬上把主視窗畫好，所以一定要在畫面改變之前拍，否則會看到換到一半的樣子
        hwnd = P(user32.GetWindow(hwnd, 5)) or hwnd
        width, height = self.size().toTuple()
        if width <= 0 or height <= 0:
            return None
        screen = P(user32.GetDC(hwnd))
        canvas = P(gdi32.CreateCompatibleDC(screen))
        bitmap = P(gdi32.CreateCompatibleBitmap(screen, width, height))
        before = P(gdi32.SelectObject(canvas, bitmap))
        drawn = user32.PrintWindow(hwnd, canvas, 3)  # 只要內容，並包含由顯示卡畫的部分
        gdi32.SelectObject(canvas, before)
        head = _BitmapHead(ctypes.sizeof(_BitmapHead), width, -height, 1, 32)
        pixels = ctypes.create_string_buffer(width * height * 4)
        copied = drawn and gdi32.GetDIBits(canvas, bitmap, 0, height, pixels, ctypes.byref(head), 0)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(canvas)
        user32.ReleaseDC(hwnd, screen)
        return QImage(pixels, width, height, width * 4, QImage.Format.Format_RGB32).copy() if copied else None

    def close(self) -> None:
        self._closed = True
        self._do(self._controller, 24)
        self._web = self._controller = self._environment = None
