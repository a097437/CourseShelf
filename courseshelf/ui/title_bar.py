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
PITCH = 44  # 相鄰兩個圓心的距離
EDGE = 16  # 圓形按鈕離視窗上緣、右緣與下方面板都一樣遠；圓心剛好是視窗大圓角的圓心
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


class RoundCaptionButtons(QObject):
    """把縮小、放大、關閉畫成圓形，並往視窗裡面移。

    按鈕的大小仍由 FluentQt 管理，只換掉畫面，Windows 的貼齊版面選單照常運作。
    往內移的距離是標題列的右邊距；最大化時不留邊距，滑鼠推到螢幕角落就能關閉，改成只把圓形畫在裡面一點。
    """

    WIDTH = 46  # FluentQt 固定的按鈕寬度
    # 按鈕名稱: （圖示, 往中間靠多少，圓心距離才會和左邊的按鈕一樣）
    _LOOK = {
        "fluentWindowMinimizeButton": ("minimize", WIDTH - PITCH),
        "fluentWindowMaximizeButton": ("maximize", 0),
        "fluentWindowCloseButton": ("close", PITCH - WIDTH),
    }
    _MARGIN = EDGE + CIRCLE // 2 - WIDTH // 2 - (WIDTH - PITCH)
    _PUSH = WIDTH // 2 - CIRCLE // 2 - (WIDTH - PITCH)  # 圓形在按鈕裡最多能往左移這麼多，再多就會被切掉

    def __init__(self, window: fluent.Window) -> None:
        super().__init__(window)
        self._window = window
        self.buttons = [window.titleBar().findChild(QAbstractButton, name) for name in self._LOOK]
        for btn in self.buttons:
            btn.installEventFilter(self)
        self._push = 0
        window.titleBar().windowActiveChanged.connect(self.update)
        self.sync()

    def sync(self) -> None:
        """最大化或還原時呼叫。"""
        full = self._window.isMaximized() or self._window.isFullScreen()
        self._push = self._PUSH if full else 0
        bar = self._window.titleBar()
        bar.setContentsMargins(0, 0, 0 if full else self._MARGIN, 0)
        bar.contentWidget().set_trailing(self._push)
        self.update()

    def update(self) -> None:
        for btn in self.buttons:
            btn.update()

    def center(self, btn: QAbstractButton) -> QPointF:
        """圓心在按鈕裡的位置。"""
        return QRectF(btn.rect()).center() + QPointF(self._LOOK[btn.objectName()][1] - self._push, 0)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() != QEvent.Type.Paint:
            return False
        icon = self._LOOK[watched.objectName()][0]
        if icon == "maximize" and self._window.isMaximized():
            icon = "unmaximize"
        # 滑鼠在放大按鈕上時由 Windows 處理，Qt 收不到，要看 FluentQt 記錄的狀態
        state = watched.interactionState()
        painter = QPainter(watched)
        _paint_round(
            painter, self.center(watched), icon,
            hover=state == _State.Hover or watched.underMouse(),
            pressed=state == _State.Pressed or watched.isDown(),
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
        self._trailing = 0
        for widget in (search, *buttons):
            widget.setParent(self)

    def set_trailing(self, space: int) -> None:
        """視窗按鈕往左畫時，這裡的按鈕與分隔線也讓出一樣的距離。"""
        if space != self._trailing:
            self._trailing = space
            self._place()
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._place()

    def _place(self) -> None:
        h = self.height()
        self._icon.setGeometry(20, (h - 18) // 2, 18, 18)
        title = self._title.sizeHint()
        self._title.setGeometry(48, (h - title.height()) // 2, title.width(), title.height())
        left = 48 + title.width() + self.GAP

        # 分隔線畫在最右邊，按鈕從它的左邊往左排
        edge = self.width() - self._trailing - self.GAP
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
        x = self.width() - self._trailing - 4
        painter.fillRect(QRectF(x, self.height() / 2 - 8, 1, 16), QColor(current_colors().border_strong))
        painter.end()
