"""主視窗頂部：程式名稱、置中的搜尋框，以及右上角的圓形按鈕。"""

from __future__ import annotations

from collections.abc import Callable

import fluentqt as fluent
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

from courseshelf.ui.fluent import ButtonStyle, Role, label, setup_button
from courseshelf.ui.icons import draw_icon
from courseshelf.ui.theme import Tone, current_colors

CIRCLE = 32  # 圓形按鈕的直徑
PITCH = 46  # 相鄰兩個圓心的距離；和 FluentQt 的視窗按鈕一樣寬，圓形就在按鈕正中央
SPACE = PITCH - CIRCLE  # 圓形之間的空隙
EDGE = 24  # 圓形離視窗上緣、右緣與下方內容都一樣遠
_State = fluent.Button.InteractionState


def _paint_round(
    painter: QPainter, center: QPointF, icon: str, *, hover: bool, pressed: bool,
    focused: bool = False, active: bool = True, critical: bool = False,
) -> None:
    colors = current_colors()
    fill = colors.control_pressed if pressed else colors.control_hover if hover else colors.control_bg
    fg = colors.text_primary if active else colors.text_muted
    if critical and (hover or pressed):
        fill, fg = colors.solid_tone(Tone.CRITICAL)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(colors.text_primary), 2.0) if focused else QPen(QColor(colors.border), 1.0))
    painter.setBrush(QColor(fill))
    radius = CIRCLE / 2 - (1.0 if focused else 0.5)
    painter.drawEllipse(center, radius, radius)
    draw_icon(painter, icon, QRectF(center.x() - 8, center.y() - 8, 16, 16), QColor(fg))


class RoundButton(fluent.Button):
    """頂部的圓形圖示按鈕；`tip` 同時是朗讀名稱。"""

    _BY_KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)

    def __init__(self, icon: str, tip: str, on_click: Callable[[], object]) -> None:
        super().__init__("")
        self._name = icon
        self._ring = False
        setup_button(self, icon, ButtonStyle.Subtle, tip=tip, on_click=on_click)
        self.setFixedSize(QSize(CIRCLE, CIRCLE))

    def focusInEvent(self, event) -> None:  # noqa: N802
        self._ring = event.reason() in self._BY_KEYBOARD
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._ring = False
        super().focusOutEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        _paint_round(
            painter, QRectF(self.rect()).center(), self._name,
            hover=self.underMouse(), pressed=self.isDown(), focused=self._ring,
        )
        painter.end()


class _CloseCorner(QAbstractButton):
    """最大化時，關閉按鈕右邊到螢幕邊緣的空隙也算關閉按鈕，滑鼠推到角落就能按。沒有自己的畫面。"""

    def __init__(self, bar: QWidget, close: QAbstractButton) -> None:
        super().__init__(bar)
        self._close = close
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clicked.connect(close.click)
        self.pressed.connect(close.update)
        self.released.connect(close.update)
        self.hide()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._close.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._close.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        pass


class RoundCaptionButtons(QObject):
    """把縮小、放大、關閉畫成圓形，並往視窗裡面移。

    按鈕的大小仍由 FluentQt 管理，只換掉畫面，Windows 的貼齊版面選單照常運作；往內移是靠標題列的右邊距。
    """

    _ICONS = {
        "fluentWindowMinimizeButton": "minimize",
        "fluentWindowMaximizeButton": "maximize",
        "fluentWindowCloseButton": "close",
    }
    _MARGIN = EDGE - SPACE // 2

    def __init__(self, window: fluent.Window) -> None:
        super().__init__(window)
        self._window = window
        bar = window.titleBar()
        self.buttons = [bar.findChild(QAbstractButton, name) for name in self._ICONS]
        for btn in self.buttons:
            btn.installEventFilter(self)
        self.corner = _CloseCorner(bar, self.buttons[-1])
        bar.setContentsMargins(0, 0, self._MARGIN, 0)
        bar.installEventFilter(self)
        bar.windowActiveChanged.connect(self.update)

    def sync(self) -> None:
        """最大化、還原或改變大小時呼叫。"""
        bar, close = self._window.titleBar(), self.buttons[-1]
        self.corner.setGeometry(bar.width() - self._MARGIN, 0, self._MARGIN, bar.height())
        self.corner.setToolTip(close.toolTip())
        self.corner.setAccessibleName(close.accessibleName())
        self.corner.setVisible(self._window.isMaximized() or self._window.isFullScreen())
        self.corner.raise_()
        self.update()

    def update(self) -> None:
        for btn in self.buttons:
            btn.update()

    @staticmethod
    def center(btn: QAbstractButton) -> QPointF:
        """圓心在按鈕裡的位置。"""
        return QRectF(btn.rect()).center()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched not in self.buttons:
            if event.type() == QEvent.Type.Resize:
                self.sync()
            return False
        if event.type() != QEvent.Type.Paint:
            return False
        icon = self._ICONS[watched.objectName()]
        if icon == "maximize" and self._window.isMaximized():
            icon = "unmaximize"
        corner = self.corner if icon == "close" and self.corner.isVisible() else None
        # 滑鼠在放大按鈕上時由 Windows 處理，Qt 收不到，要看 FluentQt 記錄的狀態
        state = watched.interactionState()
        painter = QPainter(watched)
        _paint_round(
            painter, self.center(watched), icon,
            hover=state == _State.Hover or watched.underMouse() or bool(corner and corner.underMouse()),
            pressed=state == _State.Pressed or watched.isDown() or bool(corner and corner.isDown()),
            focused=watched.hasFocus(), active=self._window.titleBar().isWindowActive(), critical=icon == "close",
        )
        painter.end()
        return True


class TitleBarUnderlay(QWidget):
    """玻璃材質時，FluentQt 的標題列會把自己擦成全透明；把視窗底色補回去，頂部才會和下面連成一片。"""

    def __init__(self, bar: QWidget) -> None:
        super().__init__(bar)
        self._tint: QColor | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar.installEventFilter(self)
        self.setGeometry(bar.rect())
        self.lower()

    def set_tint(self, tint: QColor | None) -> None:
        self._tint = tint
        self.setVisible(tint is not None)
        self.update()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._tint is not None:
            painter = QPainter(self)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
            painter.fillRect(event.rect(), self._tint)
            painter.end()


class TitleBarContent(QWidget):
    """左邊是程式圖示與名稱，搜尋框對齊整個視窗的正中央，右邊是圓形按鈕與分隔線。

    寬度不夠時由左往右收起按鈕，最後一個（更多）一定留著，收起來的功能都在它的選單裡。
    """

    SEARCH_WIDTH = 400
    SEARCH_MIN = 240  # 搜尋框比這個窄時，先收起按鈕
    GAP = 16

    def __init__(self, icon: QIcon, title: str, search: QWidget, buttons: list[RoundButton]) -> None:
        super().__init__()
        self._icon = QLabel(self)
        self._icon.setPixmap(icon.pixmap(18, 18))
        self._title = label(title, self, Role.Caption)
        self._search = search
        self._buttons = buttons
        for widget in (search, *buttons):
            widget.setParent(self)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._place()

    def _line(self) -> int:
        """分隔線的位置：離左右兩個圓形都是 `SPACE`，其中一半是右邊視窗按鈕自己的留白。"""
        return self.width() - SPACE // 2 - 1

    def _place(self) -> None:
        h = self.height()
        self._icon.setGeometry(20, (h - 18) // 2, 18, 18)
        title = self._title.sizeHint()
        self._title.setGeometry(48, (h - title.height()) // 2, title.width(), title.height())
        left = 48 + title.width() + self.GAP

        edge = self._line() - SPACE
        room = (edge - self.GAP - self.SEARCH_MIN - left - CIRCLE) // PITCH + 1
        shown = self._buttons[-max(1, min(room, len(self._buttons))):]
        x = edge - CIRCLE - PITCH * (len(shown) - 1)
        right = x - self.GAP
        for btn in self._buttons:
            btn.setVisible(btn in shown)
            if btn in shown:
                btn.move(x, (h - CIRCLE) // 2)
                x += PITCH

        width = max(120, min(self.SEARCH_WIDTH, right - left))
        height = self._search.sizeHint().height()
        # 以整個視窗的中線為準；右邊的按鈕會讓標題列內容偏左，放不下時往左讓
        middle = self.window().width() // 2 - self.mapTo(self.window(), QPoint(0, 0)).x()
        self._search.setGeometry(max(left, min(middle - width // 2, right - width)), (h - height) // 2, width, height)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(QRectF(self._line(), self.height() / 2 - 8, 1, 16), QColor(current_colors().border_strong))
        painter.end()
