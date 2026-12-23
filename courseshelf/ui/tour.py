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
    """圈出介紹到的位置；滑鼠會直接穿過去。"""

    PAD = 5

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def surround(self, rect: QRect) -> None:
        pad = self.PAD
        self.setGeometry(rect.adjusted(-pad, -pad, pad, pad).intersected(self.parentWidget().rect()))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        glow = QColor(current_colors().accent)
        glow.setAlpha(60)
        area = QRectF(self.rect())
        painter.setPen(QPen(glow, 4))
        painter.drawRoundedRect(area.adjusted(2, 2, -2, -2), 9, 9)
        painter.setPen(QPen(QColor(current_colors().accent), 2))
        painter.drawRoundedRect(area.adjusted(3, 3, -3, -3), 8, 8)


class Tour(QObject):
    """一站一站介紹；只有一站時就是「帶我去」。"""

    closed = Signal()
    WIDTH = 340
    FOLLOW_MS = 120

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._stops: Sequence[Stop] = ()
        self._at = -1
        self._extra: Callable[[], None] | None = None
        self._blocked: Callable[[], bool] = lambda: False
        self._rect = QRect()
        self._rings: list[Ring] = []
        self.mark: fluent.CoachMark | None = None
        self._follow_timer = QTimer(self)
        self._follow_timer.setInterval(self.FOLLOW_MS)
        self._follow_timer.timeout.connect(self._follow)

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
        self._build()
        self._stops, self._blocked = tuple(stops), blocked
        self._extra = extra[1] if extra else None
        self.btn_extra.setText(extra[0] if extra else "")
        self.btn_extra.setVisible(extra is not None)
        return self._go(0, 1)

    def next(self) -> None:
        if self._last_after(self._at):
            self.close()
        else:
            self._go(self._at + 1, 1)

    def back(self) -> None:
        self._go(self._at - 1, -1)

    def close(self) -> None:
        if not self.is_running():
            return
        self._at = -1
        self._follow_timer.stop()
        for ring in self._rings:
            ring.hide()
        if self.mark.isOpen():
            self.mark.close()
        self.closed.emit()

    # ---- 小卡的內容 ----

    def _build(self) -> None:
        if self.mark is not None:
            return
        marks = fluent.CoachMark
        self._rings = [Ring(self._window), Ring(self._window)]  # 輪流使用，小卡才會從上一站滑到下一站
        self.mark = marks(self._window, marks.SurfaceMode.SameWindowSurface)
        self.mark.closed.connect(self.close)
        host = self.mark.contentHost()
        leave = QShortcut(QKeySequence(Qt.Key.Key_Escape), host)
        leave.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        leave.activated.connect(self.close)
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
        self.btn_skip = button(S.tour_skip, host, style=ButtonStyle.Subtle, on_click=self.close)
        self.btn_extra = button("", host, on_click=self._run_extra)
        self.btn_back = button(S.tour_back, host, on_click=self.back)
        self.btn_next = button(S.tour_next, host, style=ButtonStyle.Accent, on_click=self.next)
        for btn in (self.btn_skip, self.btn_extra, self.btn_back, self.btn_next):
            btn.setAutoDefault(True)
            row.addWidget(btn)
        lay.addLayout(row)

    def _run_extra(self) -> None:
        run = self._extra
        self.close()
        if run is not None:
            run()

    def _last_after(self, at: int) -> bool:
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
        stop, single, last = self._stops[at], len(self._stops) == 1, self._last_after(at)
        with motion.paused():  # 小卡整張會滑過去，裡面的字不用再各自過場
            self.lbl_title.setText(stop.title)
            self.lbl_text.setText(stop.text)
            self.lbl_progress.setText("" if single else S.tour_progress.format(now=at + 1, total=len(self._stops)))
            self.btn_skip.setVisible(not single and not last)
            self.btn_back.setVisible(any(s.find() is not None for s in self._stops[:at]))
            self.btn_next.setText(S.tour_got_it if single else S.tour_done if last else S.tour_next)
        self.btn_next.setAccessibleDescription(f"{stop.title}\n{stop.text}")
        host = self.mark.contentHost()
        host.layout().activate()
        self.mark.setCardSize(QSize(self.WIDTH, max(120, host.layout().heightForWidth(self.WIDTH))))
        self.mark.setPlacement(stop.side)
        self._rings.reverse()
        ring, old = self._rings
        self._rect = spot.rect_in(self._window)
        ring.surround(self._rect)
        ring.show()
        ring.raise_()
        old.hide()
        self.mark.setTarget(ring)
        self.mark.open()
        self.mark.raise_()
        self.btn_next.setFocus(Qt.FocusReason.OtherFocusReason)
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
            self._rings[0].surround(rect)
