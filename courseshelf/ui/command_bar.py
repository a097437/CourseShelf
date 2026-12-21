"""依控制項實際寬度在一列、兩列之間切換，保留焦點及 Tab 順序。"""

from PySide6.QtCore import QEvent, QSize
from PySide6.QtWidgets import (
    QBoxLayout, QComboBox, QFrame, QHBoxLayout, QSizePolicy, QStyle, QStyleOptionComboBox, QWidget,
)


class FilterCombo(QComboBox):
    """未展開時依目前的項目配置寬度，不為最長的選項預留整段空間。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.currentTextChanged.connect(self.updateGeometry)
        self.currentTextChanged.connect(self.setToolTip)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        # Qt 樣式會分別保留內距及箭頭，從實際文字區反推所需寬度。
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.rect.setSize(hint)
        field = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        text_width = self.fontMetrics().horizontalAdvance(self.currentText())
        hint.setWidth(text_width + hint.width() - field.width() + 8)
        return hint

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class CommandBar(QFrame):
    def __init__(self, parent: QWidget | None, *, padding: int = 6) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._rows = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._rows.setContentsMargins(16, padding, 16, padding)
        self._rows.setSpacing(8)
        self.leading = QHBoxLayout()
        self.trailing = QHBoxLayout()
        for group in (self.leading, self.trailing):
            group.setSpacing(6)
            self._rows.addLayout(group)

    def event(self, event: QEvent) -> bool:
        # 勾選數、篩選條件和字型都可能改變 sizeHint，即使視窗大小不變。
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            margins = self._rows.contentsMargins()
            needed = self.leading.sizeHint().width() + self.trailing.sizeHint().width()
            needed += self._rows.spacing() + margins.left() + margins.right()
            wrap = needed > self.contentsRect().width()
            direction = QBoxLayout.Direction.TopToBottom if wrap else QBoxLayout.Direction.LeftToRight
            if self._rows.direction() != direction:
                self._rows.setDirection(direction)
                self.updateGeometry()
        return super().event(event)
