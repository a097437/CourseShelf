"""會自動換行的版面配置（膠囊標籤、篩選列與批次操作列使用）。"""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, *, h_spacing: int = 5, v_spacing: int = 5) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._heights: dict[int, int] = {}  # 寬度: 高度；拖動視窗時同樣的寬度會問很多次
        self._h = self.spacing_x = h_spacing
        self._v = v_spacing
        self._right_from: int | None = None
        self.setContentsMargins(QMargins(0, 0, 0, 0))

    def align_rest_right(self) -> None:
        """之後加入的項目靠右對齊。"""
        self._right_from = len(self._items)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 (Qt API)
        self._items.append(item)
        self._heights.clear()

    def invalidate(self) -> None:
        """裡面的元件改變大小、顯示或隱藏時，Qt 會呼叫這裡。"""
        self._heights.clear()
        super().invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        self._heights.clear()
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        if width not in self._heights:
            self._heights[width] = self._do_layout(QRect(0, 0, width, 0), test_only=True)
        return self._heights[width]

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        # 先分行（隱藏的項目不佔位置），再依每行高度置中擺放
        lines: list[list[tuple[int, QLayoutItem, QSize]]] = []
        used = 0
        for i, item in enumerate(self._items):
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            hint.setWidth(min(hint.width(), max(1, area.width())))
            if not lines or used + self._h + hint.width() > area.width():
                lines.append([])
                used = -self._h
            lines[-1].append((i, item, hint))
            used += self._h + hint.width()
        y = area.y()
        for n, line in enumerate(lines):
            if n:
                y += self._v
            line_h = max(hint.height() for _, _, hint in line)
            if not test_only:
                free = area.width() - sum(hint.width() + self._h for _, _, hint in line) + self._h
                x = area.x()
                shifted = False
                for i, item, hint in line:
                    if not shifted and self._right_from is not None and i >= self._right_from:
                        x += max(0, free)
                        shifted = True
                    item.setGeometry(QRect(QPoint(x, y + (line_h - hint.height()) // 2), hint))
                    x += hint.width() + self._h
            y += line_h
        return y - rect.y() + m.bottom()

    def clear(self) -> None:
        while self._items:
            item = self._items.pop()
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.invalidate()
