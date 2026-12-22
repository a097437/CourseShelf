"""主視窗的指令列、篩選列與底部訊息列。"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QWidget

from courseshelf.ui.fluent import Role, label
from courseshelf.ui.flow_layout import FlowLayout


class FilterCombo(fluent.ComboBox):
    """未展開時依目前的項目配置寬度，不為最長的選項預留整段空間。"""

    MAX_WIDTH = 220

    def __init__(self, parent: QWidget, accessible_name: str) -> None:
        super().__init__(parent)
        self.setAccessibleName(accessible_name)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMaximumWidth(self.MAX_WIDTH)
        self.currentTextChanged.connect(self.refresh_width)

    def refresh_width(self, *_args) -> None:
        self.setToolTip(self.currentText())
        self.updateGeometry()

    def text_margins(self) -> int:
        """文字以外的寬度：左右內距、箭頭與箭頭前的空隙。"""
        return 2 * self.contentPaddingH() + self.chevronOffset().x() + self.chevronSize() + 8

    def sizeHint(self) -> QSize:
        text_width = self.fontMetrics().horizontalAdvance(self.currentText())
        return QSize(min(self.MAX_WIDTH, text_width + self.text_margins()), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class FlowBar(QFrame):
    """放不下時自動換到下一行的工具列。"""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.flow = FlowLayout(self, h_spacing=8, v_spacing=8)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)


class CommandRow(QWidget):
    """左邊是指令按鈕，右邊是檢視選項；寬度不夠時由右往左收起指令，全部指令都在「更多」選單裡。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._commands: list[QWidget] = []
        self._fixed: list[QWidget] = []
        self._unavailable: set[QWidget] = set()
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self._lay.addStretch(1)

    def add_command(self, widget: QWidget) -> None:
        self._lay.insertWidget(len(self._commands), widget)
        self._commands.append(widget)

    def add_fixed(self, widget: QWidget, *, leading: bool = False) -> None:
        if leading:
            self._lay.insertWidget(len(self._commands), widget)
        else:
            self._lay.addWidget(widget)
        self._fixed.append(widget)

    def set_available(self, widget: QWidget, available: bool) -> None:
        """目前用不到的指令直接不顯示，也不佔位置。"""
        (self._unavailable.discard if available else self._unavailable.add)(widget)
        self._fit()

    def event(self, event: QEvent) -> bool:
        # 勾選數量會改變按鈕文字，所以視窗大小不變時也可能要重新計算
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._fit()
        return super().event(event)

    def _fit(self) -> None:
        gap = self._lay.spacing()
        # SelectorBar 的 sizeHint 固定很寬，要以實際設定的寬度上限為準
        room = self.width() - sum(min(w.sizeHint().width(), w.maximumWidth()) + gap for w in self._fixed)
        for widget in self._commands:
            if widget in self._unavailable:
                widget.hide()
                continue
            room -= widget.sizeHint().width() + gap
            if widget.isHidden() != (room < 0):
                widget.setVisible(room >= 0)
            if room < 0:
                room = -1_000_000  # 收起一個之後，右邊的也一起收，順序才固定


class StatusStrip(QWidget):
    """內容區底部的訊息列：操作結果、掃描與上傳進度；沒有內容時整列隱藏。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(12)
        self._message = label("", self, Role.Body, secondary=True)
        self._message.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._lay.addWidget(self._message, 1)
        self._widgets: list[QWidget] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clearMessage)
        self.setMinimumHeight(32)
        self.hide()

    # 方法名稱沿用 QStatusBar
    def showMessage(self, text: str, timeout: int = 0) -> None:  # noqa: N802
        self._message.setText(text)
        self._message.setToolTip(text)
        self._timer.stop()
        if text and timeout > 0:
            self._timer.start(timeout)
        self._sync()

    def clearMessage(self) -> None:  # noqa: N802
        self.showMessage("")

    def currentMessage(self) -> str:  # noqa: N802
        return self._message.text()

    def addPermanentWidget(self, widget: QWidget) -> None:  # noqa: N802
        self._lay.addWidget(widget)
        self._widgets.append(widget)
        widget.installEventFilter(self)
        self._sync()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self._sync()
        return super().eventFilter(watched, event)

    def _sync(self) -> None:
        self.setVisible(bool(self._message.text()) or any(not w.isHidden() for w in self._widgets))
