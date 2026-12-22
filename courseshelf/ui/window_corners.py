"""主視窗的大圓角。

Windows 自己的圓角固定是 8 像素。更大的圓角要關掉系統畫的外框與陰影，把四角擦成透明，再補上細邊框。
Windows 內建的視窗玻璃會畫滿整個方形，裁不出圓角（實測 SetWindowRgn 也沒有作用），所以玻璃材質改用 `GlassPlate`。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from courseshelf.models import WindowMaterial
from courseshelf.ui.glass_plate import GlassPlate, make_plate, plate_supported, window_dpi_scale
from courseshelf.ui.theme import ThemeColors, current_colors

RADIUS = 32
GRIP = 10  # 圓角邊緣往內這麼多，仍可以拖曳改變大小
_WM_NCHITTEST = 0x0084
_WM_WINDOWPOSCHANGED = 0x0047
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
        right, bottom = self._corner
        center = QPointF(0 if right else RADIUS, 0 if bottom else RADIUS)
        outside, circle = QPainterPath(), QPainterPath()
        # 縮放 125% 時視窗邊緣會落在半個像素上，擦的範圍要多出去一點，才不會留下一條淡淡的線
        outside.addRect(QRectF(self.rect()).adjusted(-2, -2, 2, 2))
        circle.addEllipse(center, RADIUS, RADIUS)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 所有元件畫在同一張畫面上，最後在這裡把角落擦成透明，底下是什麼元件都有效
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        painter.fillPath(outside.subtracted(circle), QColor(Qt.GlobalColor.black))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setPen(QPen(color, 1.0))
        painter.drawEllipse(center, RADIUS - 0.5, RADIUS - 0.5)
        painter.end()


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
            self._corners.follow()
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
            self._window.reapplySystemBackdrop()
            self.set_look(self._look)

    def has_plate(self) -> bool:
        return self._plate is not None

    def follow(self) -> None:
        if self._plate is not None:
            self._plate.follow()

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

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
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
        nc_rendering, no_transitions, corner_style, border_color, system_backdrop = 2, 3, 33, 34, 38
        values = {nc_rendering: 1, corner_style: 1, border_color: 0xFFFFFFFE} if self._enabled else {
            nc_rendering: 0, corner_style: 0, border_color: 0xFFFFFFFF
        }
        values[no_transitions] = int(self._plate is not None)  # 底板不會跟著播放縮小與還原的動畫
        if self._plate is not None:
            values[system_backdrop] = 1  # 系統的玻璃會填滿方形，要關掉
        for key, value in values.items():
            data = wintypes.DWORD(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(self.hwnd), key, ctypes.byref(data), ctypes.sizeof(data)
            )
