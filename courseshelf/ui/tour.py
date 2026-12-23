"""新手導覽與「帶我去」：在主視窗上圈出一個位置，旁邊用小卡說明。

不擋住後面的畫面，介紹到的按鈕可以直接按；視窗大小或版面改變時，圈和小卡會跟著移動。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import fluentqt as fluent
from PySide6.QtCore import QObject, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget
import shiboken6

from courseshelf.i18n import S
from courseshelf.ui import motion
from courseshelf.ui.fluent import ButtonStyle, Role, button, label
from courseshelf.ui.theme import current_colors

Side = fluent.CoachMark.Placement


@dataclass(frozen=True)
class Spot:
    """畫面上的一個位置：元件，或元件裡的一部分。"""

    widget: QWidget
    part: QRect | None = None

    def rect_in(self, window: QWidget) -> QRect:
        """在視窗裡看得到的範圍；捲到畫面外的部分不算。"""
        seen, widget = QRect(self.part if self.part is not None else self.widget.rect()), self.widget
        while widget is not window:
            seen = seen.intersected(widget.rect()).translated(widget.pos())
            widget = widget.parentWidget()
        return seen.intersected(window.rect())

    def scroll_into_view(self) -> None:
        part = self.part if self.part is not None else self.widget.rect()
        area = self.widget.parentWidget()
        while area is not None:
            if isinstance(area, QScrollArea) and area.widget() is not None:
                centre = self.widget.mapTo(area.widget(), part.center())
                area.ensureVisible(centre.x(), centre.y(), 0, min(part.height(), area.viewport().height()) // 2 + 8)
            area = area.parentWidget()


@dataclass(frozen=True)
class Stop:
    title: str
    text: str
    find: Callable[[], Spot | None]  # 現在看不到時回傳 None，就略過這一站
    side: Side = Side.Auto


class Ring(QWidget):
    """圈出介紹到的位置；滑鼠會直接穿過去。不用時大小是零。"""

    PAD = 5

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._strength = 0.0
        self.resize(0, 0)
        self.show()

    def is_on(self) -> bool:
        return self._strength > 0

    def surround(self, rect: QRect) -> None:
        pad = self.PAD
        self.setGeometry(rect.adjusted(-pad, -pad, pad, pad).intersected(self.parentWidget().rect()))

    def fade(self, goal: float, ms: int, done: Callable[[], None] | None = None) -> None:
        start = self._strength

        def step(t: float) -> None:
            self._strength = start + (goal - start) * t
            self.update()

        motion.tween(self, "ring", ms, step, done)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self._strength)
        glow = QColor(current_colors().accent)
        glow.setAlpha(60)
        area = QRectF(self.rect())
        painter.setPen(QPen(glow, 4))
        painter.drawRoundedRect(area.adjusted(2, 2, -2, -2), 9, 9)
        painter.setPen(QPen(QColor(current_colors().accent), 2))
        painter.drawRoundedRect(area.adjusted(3, 3, -3, -3), 8, 8)


class Card(QObject):
    """圈出位置的框，和指著它的小卡。

    小卡一直指著同一個框，不換目標：換目標時 FluentQt 會讓小卡滑過去，途中視窗裡只要有元件出現或消失就會跳到終點。
    """

    WIDTH = 340

    def __init__(self, tour: Tour, window: QWidget) -> None:
        super().__init__(tour)
        self._tour = tour
        self._fading = False
        self.ring = Ring(window)
        marks = fluent.CoachMark
        self.mark = marks(window, marks.SurfaceMode.SameWindowSurface)
        self.mark.setTarget(self.ring)
        self.mark.closed.connect(self._closed)
        host = self.mark.contentHost()
        leave = QShortcut(QKeySequence(Qt.Key.Key_Escape), host)
        leave.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        leave.activated.connect(tour.close)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(20, 16, 16, 16)
        lay.setSpacing(6)
        self.lbl_title = label("", host, Role.BodyStrong, wrap=True)
        self.lbl_text = label("", host, wrap=True)
        lay.addWidget(self.lbl_title)
        lay.addWidget(self.lbl_text)
        lay.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.lbl_progress = label("", host, Role.Caption, secondary=True)
        row.addWidget(self.lbl_progress)
        row.addStretch(1)
        self.btn_skip = button(S.tour_skip, host, style=ButtonStyle.Subtle, on_click=tour.close)
        self.btn_extra = button("", host, on_click=tour.run_extra)
        self.btn_back = button(S.tour_back, host, on_click=tour.back)
        self.btn_next = button(S.tour_next, host, style=ButtonStyle.Accent, on_click=tour.next)
        for btn in (self.btn_skip, self.btn_extra, self.btn_back, self.btn_next):
            btn.setAutoDefault(True)
            row.addWidget(btn)
        lay.addLayout(row)

    def show(self, stop: Stop, rect: QRect, *, progress: str, back: bool, skip: bool, go_on: str) -> None:
        """`progress` 是第幾站，`go_on` 是主要按鈕的文字。"""
        self._fading = False
        with motion.paused():  # 小卡整張會淡入，裡面的字與按鈕不用再各自過場
            self.lbl_title.setText(stop.title)
            self.lbl_text.setText(stop.text)
            self.lbl_progress.setText(progress)
            self.btn_back.setVisible(back)
            self.btn_skip.setVisible(skip)
            self.btn_next.setText(go_on)
            self.btn_next.setAccessibleDescription(f"{stop.title}\n{stop.text}")
            inside = self.mark.contentHost().layout()
            inside.activate()
            self.mark.setCardSize(QSize(self.WIDTH, max(120, inside.heightForWidth(self.WIDTH))))
            self.mark.setPlacement(stop.side)
            self.ring.surround(rect)
            self.ring.raise_()
            self.mark.open()
            self.mark.raise_()
            self.btn_next.setFocus(Qt.FocusReason.OtherFocusReason)
        self.ring.fade(1.0, motion.SWAP)

    def leave(self) -> None:
        if self.mark.isOpen():
            self._fading = True
            self.ring.fade(0.0, motion.CLOSE, self._tidy)
            self.mark.close()

    def _closed(self) -> None:
        if self.mark.isOpen():
            return  # 淡出途中又重新打開時，會晚一點才收到上一次的通知
        self._fading = False
        self._tidy()
        self._tour.card_closed(self)

    def _tidy(self) -> None:
        """兩個都淡出了才收起來；先縮小框的話，淡出到一半的小卡會跟著跑掉。"""
        if not (self._fading or self.mark.isOpen() or self.ring.is_on()):
            self.ring.resize(0, 0)


class Tour(QObject):
    """一站一站介紹；只有一站時就是「帶我去」。

    `keep_order` 會收到自己移到最上層的元件，讓視窗的圓角可以再蓋回上面。
    """

    closed = Signal()
    FOLLOW_MS = 120

    def __init__(self, window: QWidget, keep_order: Callable[[QWidget], None] = lambda _widget: None) -> None:
        super().__init__(window)
        self._window = window
        self._keep_order = keep_order
        self._stops: Sequence[Stop] = ()
        self._at = -1
        self._extra: Callable[[], None] | None = None
        self._blocked: Callable[[], bool] = lambda: False
        self._rect = QRect()
        self._focus_before: QWidget | None = None
        self._cards: list[Card] = []  # 兩張輪流使用：上一張淡出時，下一張已經在新的位置淡入
        self._follow_timer = QTimer(self)
        self._follow_timer.setInterval(self.FOLLOW_MS)
        self._follow_timer.timeout.connect(self._follow)

    @property
    def card(self) -> Card:
        """目前這一站的小卡。"""
        return self._cards[0]

    def is_running(self) -> bool:
        return self._at >= 0

    def current(self) -> Stop | None:
        return self._stops[self._at] if self.is_running() else None

    def start(
        self,
        stops: Sequence[Stop],
        *,
        extra: tuple[str, Callable[[], None]] | None = None,
        blocked: Callable[[], bool] = lambda: False,
    ) -> bool:
        """`extra` 是另一個按鈕的文字與動作；`blocked` 是小卡會被蓋住的時候，例如正在看網頁。"""
        self.close()
        if not self._cards:
            self._cards = [Card(self, self._window), Card(self, self._window)]
            for card in self._cards:
                self._keep_order(card.ring)
                self._keep_order(card.mark)
        self._focus_before = self._window.focusWidget()
        self._stops, self._blocked = tuple(stops), blocked
        self._extra = extra[1] if extra else None
        with motion.paused():
            for card in self._cards:
                card.btn_extra.setText(extra[0] if extra else "")
                card.btn_extra.setVisible(extra is not None)
        return self._go(0, 1)

    def next(self) -> None:
        if self._is_last(self._at):
            self.close()
        else:
            self._go(self._at + 1, 1)

    def back(self) -> None:
        self._go(self._at - 1, -1)

    def run_extra(self) -> None:
        run = self._extra
        self.close()
        if run is not None:
            run()

    def close(self) -> None:
        if not self.is_running():
            return
        self._at = -1
        self._follow_timer.stop()
        self._give_focus_back()
        self.card.leave()
        self.closed.emit()

    def card_closed(self, card: Card) -> None:
        """小卡自己關閉時，導覽也跟著結束。"""
        if card is self.card:
            self.close()

    def _give_focus_back(self) -> None:
        """不處理的話，焦點會跑到搜尋框，接著按 Ctrl+V 就會貼到那裡。"""
        now = self._window.focusWidget()
        if now is not None and not any(card.mark.isAncestorOf(now) for card in self._cards):
            return  # 使用者已經點了別的地方
        before = self._focus_before
        usable = before is not None and shiboken6.isValid(before) and before.isVisible() and before.isEnabled()
        (before if usable else self._window).setFocus(Qt.FocusReason.OtherFocusReason)

    def _is_last(self, at: int) -> bool:
        return all(stop.find() is None for stop in self._stops[at + 1:])

    def _go(self, at: int, step: int) -> bool:
        while 0 <= at < len(self._stops):
            spot = self._stops[at].find()
            if spot is not None:
                spot.scroll_into_view()
                if not spot.rect_in(self._window).isEmpty():
                    self._show(at, spot)
                    return True
            at += step
        if step > 0:
            self.close()
        return False

    def _show(self, at: int, spot: Spot) -> None:
        self._at = at
        self._rect = spot.rect_in(self._window)
        self._cards.reverse()
        card, last_card = self._cards
        single, last = len(self._stops) == 1, self._is_last(at)
        card.show(
            self._stops[at], self._rect,
            progress="" if single else S.tour_progress.format(now=at + 1, total=len(self._stops)),
            back=any(stop.find() is not None for stop in self._stops[:at]),
            skip=not single and not last,
            go_on=S.tour_got_it if single else S.tour_done if last else S.tour_next,
        )
        last_card.leave()
        self._follow_timer.start()

    def _follow(self) -> None:
        """版面改變時跟上；位置不見了就到下一站。"""
        if self._window.isMinimized() or not self._window.isVisible():
            return
        if self._blocked():
            self.close()
            return
        spot = self._stops[self._at].find()
        rect = spot.rect_in(self._window) if spot is not None else QRect()
        if rect.isEmpty():
            self.next()
        elif rect != self._rect:
            self._rect = rect
            self.card.ring.surround(rect)
