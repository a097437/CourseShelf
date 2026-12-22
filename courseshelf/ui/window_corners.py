"""主視窗的大圓角。

Windows 自己的圓角固定是 8 像素。更大的圓角要關掉系統畫的外框與陰影，把四角擦成透明，再補上細邊框。
玻璃材質由 Windows 直接畫滿整個方形，裁不出圓角（實測 SetWindowRgn 也沒有作用），所以玻璃維持系統的小圓角。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from courseshelf.ui.theme import current_colors

RADIUS = 32
GRIP = 10  # 圓角邊緣往內這麼多，仍可以拖曳改變大小
_WM_NCHITTEST = 0x0084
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


class _ResizeFilter(QAbstractNativeEventFilter):
    """滑鼠在圓弧邊緣時告訴 Windows 那是視窗的角，才能照常拖曳改變大小。"""

    def __init__(self, corners: RoundCorners) -> None:
        super().__init__()
        self._corners = corners

    def nativeEventFilter(self, _kind, message):  # noqa: N802
        msg = wintypes.MSG.from_address(int(message))
        if msg.message != _WM_NCHITTEST or msg.hWnd != self._corners.hwnd or not self._corners.is_round():
            return False, 0
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(msg.hWnd), ctypes.byref(rect))
        x = ctypes.c_short(msg.lParam & 0xFFFF).value - rect.left
        y = ctypes.c_short(msg.lParam >> 16 & 0xFFFF).value - rect.top
        ratio = self._corners.ratio
        found = corner_at(x, y, rect.right - rect.left, rect.bottom - rect.top, RADIUS * ratio, GRIP * ratio)
        return (False, 0) if found is None else (True, _HIT_CODES[found])


class RoundCorners(QObject):
    """替主視窗套用大圓角；最大化、全螢幕或玻璃材質時不使用。

    視窗要在顯示、改變大小與切換最大化時呼叫 `sync`。
    """

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._enabled = False
        self.hwnd = 0
        self.ratio = 1.0
        self._corners = {key: _Border(window, key) for key in _HIT_CODES}
        self._edges = [_Border(window) for _ in range(4)]
        self._filter: _ResizeFilter | None = None

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled and corners_supported()
        self.sync(reframe=True)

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
        self._watch(False)

    def _watch(self, on: bool) -> None:
        app = QGuiApplication.instance()
        if on and self._filter is None:
            self._filter = _ResizeFilter(self)
            app.installNativeEventFilter(self._filter)
        elif not on and self._filter is not None:
            app.removeNativeEventFilter(self._filter)
            self._filter = None

    def _apply_frame(self) -> None:
        """關掉或恢復 Windows 畫的外框、陰影與小圓角。"""
        if not corners_supported():
            return
        self.hwnd = int(self._window.winId())
        self.ratio = self._window.devicePixelRatioF()
        self._watch(self._enabled)
        nc_rendering, corner_style, border_color = 2, 33, 34
        values = {nc_rendering: 1, corner_style: 1, border_color: 0xFFFFFFFE} if self._enabled else {
            nc_rendering: 0, corner_style: 0, border_color: 0xFFFFFFFF
        }
        for key, value in values.items():
            data = wintypes.DWORD(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(self.hwnd), key, ctypes.byref(data), ctypes.sizeof(data)
            )
