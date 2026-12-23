"""各個工作視窗共用的外框。

標題列用 Windows 原生的（可以拖曳、縮放、貼齊），內容與底部按鈕列是 FluentQt 元件。
"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from courseshelf.ui import motion
from courseshelf.ui.fluent import tint_icons
from courseshelf.ui.theme import current_colors, set_caption_color

MARGIN = 24


class WorkDialog(QDialog):
    """`body` 放內容，`add_action`／`add_side_action` 把按鈕放到底部右側與左側。"""

    def __init__(self, title: str, parent: QWidget | None = None, *, size: QSize | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._tinted = None
        motion.animate_flyouts(self)
        motion.stage(self)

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
        if not event.spontaneous():  # 從工作列還原時也會收到
            motion.soften_bars(self)
            motion.window_in(self)

    def done(self, result: int) -> None:
        motion.window_out(self, lambda: QDialog.done(self, result))

    def closeEvent(self, event) -> None:  # noqa: N802
        if motion.is_leaving(self):  # 正在淡出，等它播完就會關閉
            event.ignore()
            return
        super().closeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and self.isVisible():
            self._sync_theme()

    def _sync_theme(self) -> None:
        old, colors = self._tinted, current_colors()
        if colors is old:
            return
        self._tinted = colors
        tint_icons(self, colors)
        if old is None or not motion.can_show(self):
            set_caption_color(self, colors.bg_window)
            return

        def step(t: float) -> None:
            set_caption_color(self, _between(old.bg_window, colors.bg_window, motion.ease(t)))

        # 標題列由 Windows 畫，不在內容的過場裡；等內容準備好，再和它一起漸漸換色
        QTimer.singleShot(0, self, lambda: motion.tween(self, "caption", motion.OPEN, step))


def _between(old: str, new: str, t: float) -> str:
    pairs = zip(QColor(old).getRgbF(), QColor(new).getRgbF())
    return QColor.fromRgbF(*(a + (b - a) * t for a, b in pairs)).name()
