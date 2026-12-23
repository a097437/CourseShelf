"""一格一格播放過場動畫，檢查畫面是不是漸漸改變。時間由測試控制，電腦再慢，結果都一樣。"""

from __future__ import annotations

from collections.abc import Callable

import fluentqt
from PySide6.QtCore import QEvent, QModelIndex, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QEnterEvent, QHoverEvent, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLineEdit,
    QPlainTextEdit, QTextEdit, QWidget,
)
import shiboken6

from courseshelf.ui import motion


class Film:
    """`motion` 看到的時鐘；每呼叫一次 tick 就過了一格（16 毫秒）。"""

    FRAME = 16

    def __init__(self, app: QApplication) -> None:
        self._app = app
        self.now = 1000.0

    def perf_counter(self) -> float:
        return self.now

    def tick(self, frames: int = 1) -> None:
        for _ in range(frames):
            self._app.processEvents()
            self.now += self.FRAME / 1000
            clock = motion._clock
            if clock is not None and shiboken6.isValid(clock):
                clock._tick()
        self._app.processEvents()

    def show(self, window: QWidget) -> None:
        """顯示視窗，等到第一次畫完。"""
        window.show()
        assert QTest.qWaitForWindowExposed(window)
        for _ in range(50):
            QTest.qWait(10)
            if motion._picture_of(window) is not None:
                return self.tick(30)
        raise AssertionError("視窗一直沒有畫出來")

    @staticmethod
    def picture(area: QWidget) -> bytes:
        """area 目前在螢幕上的樣子；範圍大的先縮小，比較快。"""
        window = area.window()
        image = motion._on_screen(window, QRect(area.mapTo(window, QPoint(0, 0)), area.size()) & window.rect())
        if image.width() * image.height() > 40_000:
            image = image.scaled(
                240, 160, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        return bytes(image.convertToFormat(QImage.Format.Format_RGB32).constBits())

    def play(self, area: QWidget, act: Callable[[], object], frames: int = 25) -> list[float]:
        """執行 act 並播放，回傳每一格的變動佔全部的比例；沒有變的格不算。"""
        self._app.processEvents()
        last = self.picture(area)
        steps = []
        act()
        for _ in range(frames):
            self.tick()
            now = self.picture(area)
            if now != last:
                steps.append(sum(abs(a - b) for a, b in zip(last, now, strict=True)))
            last = now
        return [step / sum(steps) for step in steps]


def is_gradual(steps: list[float]) -> bool:
    return len(steps) >= 4 and max(steps) < 0.6


def _center(widget: QWidget) -> QPointF:
    return QPointF(widget.rect().center())


def enter(widget: QWidget, at: QPointF | None = None) -> None:
    pos = at or _center(widget)
    everywhere = QPointF(widget.mapToGlobal(pos.toPoint()))
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    QApplication.sendEvent(widget, QEnterEvent(pos, QPointF(widget.mapTo(widget.window(), pos.toPoint())), everywhere))
    QApplication.sendEvent(widget, QHoverEvent(QEvent.Type.HoverEnter, pos, everywhere, QPointF(-1, -1)))


def leave(widget: QWidget) -> None:
    outside = QPointF(-1, -1)
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
    QApplication.sendEvent(widget, QHoverEvent(QEvent.Type.HoverLeave, outside, outside, _center(widget)))


def mouse(widget: QWidget, kind: QEvent.Type, at: QPointF | None = None) -> None:
    pos = at or _center(widget)
    held = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton
    QApplication.sendEvent(widget, QMouseEvent(
        kind, pos, QPointF(widget.mapToGlobal(pos.toPoint())), Qt.MouseButton.LeftButton, held,
        Qt.KeyboardModifier.NoModifier,
    ))


def press(widget: QWidget, at: QPointF | None = None) -> None:
    mouse(widget, QEvent.Type.MouseButtonPress, at)


def release(widget: QWidget, at: QPointF | None = None) -> None:
    mouse(widget, QEvent.Type.MouseButtonRelease, at)


def hover_item(view: QAbstractItemView, index: QModelIndex) -> None:
    pos, port = QPointF(view.visualRect(index).center()), view.viewport()
    everywhere = QPointF(port.mapToGlobal(pos.toPoint()))
    QApplication.sendEvent(port, QHoverEvent(QEvent.Type.HoverMove, pos, everywhere, QPointF(-1, -1)))


# 可以操作的元件；新加的視窗或元件少了過場，測試就會列出來
_OPERABLE = (
    QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit,
)


def _has_motion(widget: QWidget) -> bool:
    return isinstance(widget, (motion.Hovers, motion.SoftRows)) or bool(widget.property("softened"))


def without_motion(root: QWidget) -> list[str]:
    """root 裡可以操作、滑鼠移過或按下時卻沒有過場的元件。"""
    found = []
    for widget in root.findChildren(QWidget):
        if not isinstance(widget, _OPERABLE) or isinstance(widget, fluentqt.Slider):  # 拉桿由 FluentQt 自己播放
            continue
        outer = widget  # 有過場的元件會連同自己裡面的零件一起處理
        while outer is not None and outer is not root and not _has_motion(outer):
            outer = outer.parentWidget()
        if outer is None or outer is root:
            found.append(f"{type(widget).__name__}「{widget.accessibleName() or widget.objectName()}」")
    return found
