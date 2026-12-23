"""主視窗的大圓角。

Windows 自己的圓角固定是 8 像素。更大的圓角要關掉系統畫的外框與陰影，把四角擦成透明，再補上細邊框。
Windows 內建的視窗玻璃會畫滿整個方形，裁不出圓角（實測 SetWindowRgn 也沒有作用），所以玻璃材質改用 `GlassPlate`。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from functools import lru_cache
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen, QWindow
from PySide6.QtWidgets import QWidget
import shiboken6

from courseshelf.models import WindowMaterial
from courseshelf.ui import motion
from courseshelf.ui.glass_plate import GlassPlate, make_plate, plate_supported, window_dpi_scale
from courseshelf.ui.theme import ThemeColors, current_colors

RADIUS = 32
GRIP = 10  # 圓角邊緣往內這麼多，仍可以拖曳改變大小
_WM_NCHITTEST = 0x0084
_WM_WINDOWPOSCHANGING = 0x0046
_WM_WINDOWPOSCHANGED = 0x0047
_WM_QUERYOPEN = 0x0013  # 正要從工作列還原
_WM_ENTERSIZEMOVE, _WM_EXITSIZEMOVE = 0x0231, 0x0232
_NO_SIZE, _NO_MOVE, _FRAME_CHANGED, _STATE_CHANGED = 0x0001, 0x0002, 0x0020, 0x8000
SYSTEM_BACKDROP = 38  # Windows 記錄系統玻璃種類的欄位，1 是不使用
JUMP = 64  # 位置或大小一次變這麼多像素，就是最大化、貼齊邊緣這類動作
# Windows 的設定（包括「透明效果」）或電源狀態改變
_WM_SETTINGS = (0x001A, 0x0218)
# （在右邊, 在下面）: Windows 的四個角
_HIT_CODES = {(False, False): 13, (True, False): 14, (False, True): 16, (True, True): 17}


def corners_supported() -> bool:
    """只在 Windows 11 實測過；其他環境維持系統的外框。"""
    return (
        sys.platform == "win32"
        and sys.getwindowsversion().build >= 22000
        and QGuiApplication.platformName() == "windows"
    )


def corner_at(x: float, y: float, width: float, height: float, radius: float, grip: float) -> tuple[bool, bool] | None:
    """這個位置屬於哪個圓角的邊緣（在右邊, 在下面）；不在邊緣時是 None。"""
    right, bottom = x >= width - radius, y >= height - radius
    if not ((x < radius or right) and (y < radius or bottom)):
        return None
    dx = x - (width - radius if right else radius)
    dy = y - (height - radius if bottom else radius)
    return (right, bottom) if dx * dx + dy * dy >= (radius - grip) ** 2 else None


def _center(right: bool, bottom: bool) -> QPointF:
    """圓心在那個角的小元件裡的位置。"""
    return QPointF(0 if right else RADIUS, 0 if bottom else RADIUS)


@lru_cache(maxsize=4)
def _outside(right: bool, bottom: bool, width: int, height: int) -> QPainterPath:
    """圓弧外側要擦掉的範圍；每次重畫視窗都要用，算一次就好。"""
    outside, circle = QPainterPath(), QPainterPath()
    # 縮放 125% 時視窗邊緣會落在半個像素上，擦的範圍要多出去一點，才不會留下一條淡淡的線
    outside.addRect(QRectF(0, 0, width, height).adjusted(-2, -2, 2, 2))
    circle.addEllipse(_center(right, bottom), RADIUS, RADIUS)
    return outside.subtracted(circle)


class _Border(QWidget):
    """蓋在視窗邊緣的一小塊：四條細邊，或擦掉圓弧外側的四個角。不接收滑鼠。"""

    def __init__(self, window: QWidget, corner: tuple[bool, bool] | None = None) -> None:
        super().__init__(window)
        self._corner = corner
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _event) -> None:  # noqa: N802
        color = QColor(current_colors().border_strong)
        painter = QPainter(self)
        if self._corner is None:
            painter.fillRect(self.rect(), color)
            painter.end()
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 所有元件畫在同一張畫面上，最後在這裡把角落擦成透明，底下是什麼元件都有效
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        painter.fillPath(_outside(*self._corner, self.width(), self.height()), QColor(Qt.GlobalColor.black))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setPen(QPen(color, 1.0))
        painter.drawEllipse(_center(*self._corner), RADIUS - 0.5, RADIUS - 0.5)
        painter.end()


class WindowPos(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("after", wintypes.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
        ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", wintypes.UINT),
    ]


def windows_animates_moves() -> bool:
    """使用者在 Windows 的「視窗最大化和最小化時顯示動畫」是不是開著。"""
    size_and_value = (ctypes.c_uint * 2)(8, 0)
    ctypes.windll.user32.SystemParametersInfoW(0x0048, 8, size_and_value, 0)  # SPI_GETANIMATION
    return bool(size_and_value[1])


class _WindowMessages(QAbstractNativeEventFilter):
    """滑鼠在圓弧邊緣時告訴 Windows 那是視窗的角，才能照常拖曳改變大小；視窗移動時讓玻璃底板馬上跟上。"""

    def __init__(self, corners: RoundCorners) -> None:
        super().__init__()
        self._corners = corners

    def nativeEventFilter(self, _kind, message):  # noqa: N802
        msg = wintypes.MSG.from_address(int(message))
        if msg.hWnd != self._corners.hwnd:
            return False, 0
        if msg.message == _WM_WINDOWPOSCHANGED:
            if WindowPos.from_address(msg.lParam).flags & _FRAME_CHANGED:
                self._corners.hide_system_glass()
            self._corners.follow()
        elif msg.message == _WM_WINDOWPOSCHANGING:
            self._corners.about_to_move(WindowPos.from_address(msg.lParam))
        elif msg.message == _WM_QUERYOPEN:
            self._corners.about_to_restore()
        elif msg.message in (_WM_ENTERSIZEMOVE, _WM_EXITSIZEMOVE):
            self._corners.drag(msg.message == _WM_ENTERSIZEMOVE)
        elif msg.message in _WM_SETTINGS:
            QTimer.singleShot(0, self._corners, self._corners.recheck)
        if msg.message != _WM_NCHITTEST or not self._corners.is_round():
            return False, 0
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(msg.hWnd), ctypes.byref(rect))
        x = ctypes.c_short(msg.lParam & 0xFFFF).value - rect.left
        y = ctypes.c_short(msg.lParam >> 16 & 0xFFFF).value - rect.top
        ratio = window_dpi_scale(msg.hWnd)
        found = corner_at(x, y, rect.right - rect.left, rect.bottom - rect.top, RADIUS * ratio, GRIP * ratio)
        return (False, 0) if found is None else (True, _HIT_CODES[found])


class RoundCorners(QObject):
    """替主視窗套用大圓角；最大化與全螢幕時不使用。

    視窗要在顯示、改變大小與切換最大化時呼叫 `sync`。
    """

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._enabled = False
        self._look: ThemeColors | None = None
        self._plate: GlassPlate | None = None
        self._plate_failed = False
        self._plate_busy = False  # 玻璃底板正在播放過場，不跟著主視窗跳
        self.dragging = False
        self._still_areas: tuple[QWidget, ...] = ()
        self._held: list[motion.Still] = []
        self.on_drag: Callable[[bool], None] = lambda _going: None  # 使用者開始或結束拖動視窗
        self._painted: QSize | None = None  # 拖動時，最近一次畫好的大小
        self.hwnd = 0
        self._corners = {key: _Border(window, key) for key in _HIT_CODES}
        self._edges = [_Border(window) for _ in range(4)]
        self._filter: _WindowMessages | None = None

    def set_look(self, colors: ThemeColors) -> None:
        """換材質或配色時呼叫。玻璃底板做不出來時，改用系統的玻璃與小圓角。"""
        self._look = colors
        self._enabled = self._can_round()
        self.sync(reframe=True)

    def _can_round(self) -> bool:
        if not corners_supported() or self._look is None:
            return False
        return not self._look.is_glass or (plate_supported() and not self._plate_failed)

    def recheck(self) -> None:
        """使用者在 Windows 開關「透明效果」後，在玻璃底板與系統的玻璃之間切換。"""
        if self._filter is not None and self._enabled != self._can_round():
            self.set_look(self._look)
            if self._plate is None:
                self._window.reapplySystemBackdrop()  # 要等底板拿掉，否則又會被 hide_system_glass 關掉

    def has_plate(self) -> bool:
        return self._plate is not None

    def follow(self) -> None:
        if self._plate is not None and not self._plate_busy:
            self._plate.follow()

    def fade(self, opacity: float) -> None:
        """主視窗淡入淡出時，玻璃底板跟著一起。"""
        if self._plate is not None:
            self._plate.fade(opacity)

    # 用滑鼠拖動 --------------------------------------------------------

    def keep_still(self, *areas: QWidget) -> None:
        """拖動邊緣改變大小時內容不會變的地方（見 motion.Still）；拖動期間貼著原本的畫面，每一格才來得及畫完。"""
        self._still_areas = areas

    def drag(self, going: bool) -> None:
        """使用者開始或結束拖動視窗。"""
        self.dragging = going
        self._painted = None
        for target in (self._window, self._window.windowHandle()):
            if going:
                target.installEventFilter(self)
            else:
                target.removeEventFilter(self)
        for still in self._held:
            if shiboken6.isValid(still):
                still.hide()
                still.deleteLater()
        self._held = [motion.Still(area) for area in self._still_areas] if going else []
        self.on_drag(going)

    def _sent_already(self, event: QEvent) -> bool:
        """改變大小時 Qt 已經畫好整個視窗並送上螢幕，Windows 又會要求再送一兩次；同樣的畫面不必重送。"""
        if event.type() == QEvent.Type.Paint:
            self._painted = self._window.size()
        return event.type() == QEvent.Type.Expose and self._painted == self._window.size()

    # 縮到工作列、還原、最大化與貼齊邊緣的過場 ----------------------------

    def _plays_moves(self) -> bool:
        """玻璃底板不會跟著 Windows 的動畫走，使用者也可能關掉了 Windows 的動畫；這兩種情況由程式自己播放。"""
        return motion.enabled() and (self._plate is not None or not windows_animates_moves())

    def about_to_move(self, pos: WindowPos) -> None:
        """Windows 正要改變視窗的位置或大小，這時螢幕上還是原本的樣子。"""
        user32, hwnd = ctypes.windll.user32, wintypes.HWND(self.hwnd)
        if user32.IsIconic(hwnd):
            if pos.flags & _STATE_CHANGED and self._plays_moves():
                self._shrink()
            return
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        moved = 0 if pos.flags & _NO_MOVE else max(abs(pos.x - rect.left), abs(pos.y - rect.top))
        grown = 0 if pos.flags & _NO_SIZE else max(
            abs(pos.cx - rect.right + rect.left), abs(pos.cy - rect.bottom + rect.top)
        )
        if self.dragging and grown:
            motion.hold_still(self._held)
        if max(moved, grown) < JUMP or not self._plays_moves():
            return
        held = any(user32.GetAsyncKeyState(button) & 0x8000 for button in (1, 2))
        if held and (self.dragging or not pos.flags & _STATE_CHANGED):
            return  # 用滑鼠拖著走，要馬上跟上；按兩下最大化時滑鼠也還按著，但不算拖曳
        self._jump()

    def _shrink(self) -> None:
        leave = motion.leave_behind(self._window)
        if leave is None:
            return
        leave()
        if self._plate is not None:
            self._plate_busy = True
            motion.tween(self, "plate", motion.CLOSE, lambda t: self.fade(1 - t), self._plate_gone)

    def _plate_gone(self) -> None:
        self._plate_busy = False
        self.follow()  # 主視窗已經縮到工作列，底板跟著藏起來

    def about_to_restore(self) -> None:
        motion.finish(self, "plate")
        if self._plays_moves():
            motion.main_window_in(self._window, self.fade)
        else:
            self.fade(1.0)

    def _jump(self) -> None:
        """一次換到別的位置或大小：原本的樣子留在原地淡去，新的樣子淡入，玻璃從舊的範圍漸漸變成新的。"""
        leave = motion.leave_behind(self._window)
        if leave is None:
            return
        old = self._plate.place if self._plate is not None else None

        def step(t: float) -> None:
            self._plate_busy = t < 1
            if self._plate is not None:
                self._plate.follow(old, t)

        # 新的樣子出現得差不多了，舊的才淡去，中間不會透出後面的桌面
        motion.main_window_in(self._window, step, lambda: leave(wait=60, ms=motion.OPEN - 60))

    def is_round(self) -> bool:
        return self._enabled and not (self._window.isMaximized() or self._window.isFullScreen())

    def sync(self, *, reframe: bool = False) -> None:
        shown = self.is_round()
        w, h, r = self._window.width(), self._window.height(), RADIUS
        for (right, bottom), piece in self._corners.items():
            piece.setGeometry(w - r if right else 0, h - r if bottom else 0, r + 2 * right, r + 2 * bottom)
        for piece, box in zip(
            self._edges, ((r, 0, w - 2 * r, 1), (r, h - 1, w - 2 * r, 1), (0, r, 1, h - 2 * r), (w - 1, r, 1, h - 2 * r))
        ):
            piece.setGeometry(*box)
        for piece in (*self._corners.values(), *self._edges):
            piece.setVisible(shown)
            if shown:
                piece.raise_()
        if reframe and self._window.isVisible():
            self._apply_frame()

    def stay_above(self, widget: QWidget) -> None:
        """這個元件會把自己移到最上層；每次移動後，圓角都要再蓋回去。"""
        widget.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._window or isinstance(watched, QWindow):
            return self.dragging and self._sent_already(event)
        if event.type() in (QEvent.Type.ZOrderChange, QEvent.Type.Show) and self.is_round():
            QTimer.singleShot(0, self, self.sync)
        return False

    def release(self) -> None:
        """視窗關閉時呼叫；之後不可再收到 Windows 的訊息。"""
        self._enabled = False
        self._drop_plate()
        self._watch(False)

    def _drop_plate(self) -> None:
        if self._plate is not None:
            self._plate.destroy()
            self._plate = None

    def _sync_plate(self) -> None:
        look = self._look
        if not (self._enabled and look is not None and look.is_glass):
            self._drop_plate()
            return
        if self._plate is None:
            self._plate = make_plate(self.hwnd, RADIUS)
        if self._plate is None:
            self._plate_failed = True
            self._enabled = False
            self.sync()
            return
        self._plate.set_look(look.plate_tint, wallpaper=look.material == WindowMaterial.MICA)
        self._plate.follow()

    def _watch(self, on: bool) -> None:
        app = QGuiApplication.instance()
        if on and self._filter is None:
            self._filter = _WindowMessages(self)
            app.installNativeEventFilter(self._filter)
        elif not on and self._filter is not None:
            app.removeNativeEventFilter(self._filter)
            self._filter = None

    def _apply_frame(self) -> None:
        """關掉或恢復 Windows 畫的外框、陰影與小圓角。"""
        if not corners_supported():
            return
        self.hwnd = int(self._window.winId())
        self._sync_plate()
        self._watch(True)
        nc_rendering, no_transitions, corner_style, border_color = 2, 3, 33, 34
        values = {nc_rendering: 1, corner_style: 1, border_color: 0xFFFFFFFE} if self._enabled else {
            nc_rendering: 0, corner_style: 0, border_color: 0xFFFFFFFF
        }
        values[no_transitions] = int(self._plate is not None)  # 底板不會跟著播放縮小與還原的動畫
        for key, value in values.items():
            self._set_frame(key, value)
        self.hide_system_glass()

    def hide_system_glass(self) -> None:
        """系統的玻璃會填滿方形，有底板時要關掉，否則圓角外側會露出來。

        FluentQt 在視窗剛打開與螢幕縮放改變後會再打開它一次，接著要求 Windows 重算外框，所以那時也要呼叫。
        """
        if self._plate is not None:
            self._set_frame(SYSTEM_BACKDROP, 1)

    def _set_frame(self, key: int, value: int) -> None:
        data = wintypes.DWORD(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(self.hwnd), key, ctypes.byref(data), ctypes.sizeof(data)
        )
