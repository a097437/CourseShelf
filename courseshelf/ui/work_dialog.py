"""各個工作視窗共用的外框。

標題列用 Windows 原生的（可以拖曳、縮放、貼齊），內容與底部按鈕列是 FluentQt 元件。
"""

from __future__ import annotations

import ctypes
import sys

import fluentqt as fluent
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from courseshelf.ui.fluent import tint_icons
from courseshelf.ui.theme import current_colors

_DWMWA_CAPTION_COLOR = 35  # Windows 11 才支援；舊版會回傳錯誤，標題列維持系統顏色

MARGIN = 24


def _set_caption_color(widget: QWidget, color: str) -> None:
    """讓原生標題列和視窗底色一致，看起來是同一塊畫面。"""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    c = QColor(color)
    value = ctypes.c_uint32(c.red() | c.green() << 8 | c.blue() << 16)
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(widget.winId())), _DWMWA_CAPTION_COLOR, ctypes.byref(value), ctypes.sizeof(value)
        )
    except OSError:
        pass


class WorkDialog(QDialog):
    """`body` 放內容，`add_action`／`add_side_action` 把按鈕放到底部右側與左側。"""

    def __init__(self, title: str, parent: QWidget | None = None, *, size: QSize | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._tinted = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(MARGIN, 16, MARGIN, 20)
        self.body.setSpacing(12)
        root.addLayout(self.body, 1)

        self.footer = QWidget(self)
        footer = QVBoxLayout(self.footer)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(0)
        footer.addWidget(fluent.Divider(Qt.Orientation.Horizontal, self.footer))
        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(MARGIN, 14, MARGIN, 16)
        self._actions.setSpacing(8)
        self._actions.addStretch(1)
        footer.addLayout(self._actions)
        root.addWidget(self.footer)

        if size is not None:
            self.fit_to_screen(size)

    def add_action(self, btn: QWidget, *, default: bool = False) -> None:
        self._actions.addWidget(btn)
        self._setup_action(btn, default)

    def add_side_action(self, btn: QWidget, stretch: int = 0) -> None:
        """放在底部左側，給刪除、停止這類和主要動作分開的按鈕，或說明文字。"""
        stretch_at = next(i for i in range(self._actions.count()) if self._actions.itemAt(i).spacerItem())
        self._actions.insertWidget(stretch_at, btn, stretch)
        self._setup_action(btn, False)

    @staticmethod
    def _setup_action(btn: QWidget, default: bool) -> None:
        if isinstance(btn, fluent.Button):
            btn.setAutoDefault(default)
            btn.setDefault(default)

    def fit_to_screen(self, size: QSize) -> None:
        """不超過螢幕可用範圍；放大顯示比例或螢幕較矮時，底部按鈕才不會跑到畫面外。"""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            size = size.boundedTo(QSize(avail.width() - 40, avail.height() - 64))
        self.resize(size)

    def showEvent(self, event) -> None:  # noqa: N802
        self._sync_theme()
        super().showEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and self.isVisible():
            self._sync_theme()

    def _sync_theme(self) -> None:
        colors = current_colors()
        if colors is self._tinted:
            return
        self._tinted = colors
        tint_icons(self, colors)
        _set_caption_color(self, colors.bg_window)
