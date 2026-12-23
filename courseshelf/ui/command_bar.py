"""主視窗的指令列、篩選列與底部訊息列。"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QEvent, QMargins, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QWidget

from courseshelf.ui import motion
from courseshelf.ui.fluent import ButtonStyle, MenuButton, Role, label, menu, setup_button
from courseshelf.ui.flow_layout import FlowLayout


class FilterCombo(MenuButton):
    """篩選與排序用的下拉按鈕，方法名稱沿用 QComboBox。

    第一個選項是「全部」：選它時整個按鈕不顯示，要從「篩選」選單（`options_menu`）挑條件；
    選了其他條件才出現，所以工具列上看到的就是目前生效的篩選。
    `always=True` 一律顯示目前的值，給排序這種沒有「全部」的欄位。
    """

    currentIndexChanged = Signal(int)
    MAX_WIDTH = 220
    PADDING = 56  # 文字以外的寬度：左右內距與箭頭

    def __init__(self, parent: QWidget, name: str, *, icon: str = "", always: bool = False) -> None:
        super().__init__(name, parent)
        self._always = always
        self._compact = False
        self._limit = self.MAX_WIDTH
        self._items: list[tuple[str, object]] = []
        self._index = -1
        setup_button(self, icon=icon, style=ButtonStyle.Subtle if always else ButtonStyle.Standard)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMaximumWidth(self.MAX_WIDTH)
        self.options_menu = menu(self, name)
        self._group = QActionGroup(self.options_menu)
        self._group.triggered.connect(lambda act: self.setCurrentIndex(act.data()))
        self.setMenu(self.options_menu)
        self.setVisible(always)

    # ---- 內容 ----
    def addItem(self, text: str, data: object = None) -> None:  # noqa: N802
        act = self.options_menu.addAction(text)
        act.setCheckable(True)
        act.setData(len(self._items))
        self._group.addAction(act)
        self._items.append((text, data))
        if self._index < 0:
            self._index = 0
        self.refresh_width()

    def clear(self) -> None:
        for act in self._group.actions():
            self._group.removeAction(act)
        self.options_menu.clear()
        self._items.clear()
        self._index = -1

    def count(self) -> int:
        return len(self._items)

    def itemData(self, index: int) -> object:  # noqa: N802
        return self._items[index][1]

    def findData(self, data: object) -> int:  # noqa: N802
        return next((i for i, (_text, value) in enumerate(self._items) if value == data), -1)

    # ---- 選取 ----
    def currentIndex(self) -> int:  # noqa: N802
        return self._index

    def currentData(self) -> object:  # noqa: N802
        return self._items[self._index][1] if self._items else None

    def currentText(self) -> str:  # noqa: N802
        return self._items[self._index][0] if self._items else ""

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index == self._index or not 0 <= index < len(self._items):
            return
        self._index = index
        self.refresh_width()
        self.currentIndexChanged.emit(index)

    def is_filtering(self) -> bool:
        return not self._always and self._index > 0

    def full_width(self) -> int:
        """完整顯示時的寬度，不受目前是否只剩圖示影響。"""
        if not self._compact:
            self._full_width = self.sizeHint().width()
        return self._full_width

    def set_compact(self, compact: bool) -> None:
        """空間不夠時只留圖示；目前的值仍在提示文字裡。"""
        if compact != self._compact:
            self._compact = compact
            self.refresh_width()

    def set_limit(self, width: int) -> None:
        """目前最多能用的寬度；放不下的文字以刪節號結尾，完整內容在提示文字裡。"""
        width = max(self.PADDING + 24, min(self.MAX_WIDTH, width))
        if width != self._limit:
            self._limit = width
            self.refresh_width()

    def refresh_width(self) -> None:
        text = self.currentText()
        for act in self._group.actions():
            act.setChecked(act.data() == self._index)
        self.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self._limit - self.PADDING))
        self._full_width = self.sizeHint().width()
        if self._compact:
            self.setText("")
        self.setVisible(self._always or self.is_filtering())
        self.setToolTip(text)
        self.setAccessibleDescription(text)
        self.updateGeometry()


class FlowBar(motion.Appears, QFrame):
    """放不下時自動換到下一行的工具列。"""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.flow = FlowLayout(self, h_spacing=8, v_spacing=8)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)


class ViewRow(QWidget):
    """左邊是篩選、右邊是檢視選項；選好的條件放不下時整排移到下面，太窄時排序與「篩選」先後只留圖示。"""

    INDENT = 11  # 「篩選」沒有外框，文字比左緣往內這麼多；有外框的按鈕單獨一排時要對齊內容左緣
    GAP = 4

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self._lay = QGridLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setHorizontalSpacing(self.GAP)
        self._lay.setVerticalSpacing(8)
        self._lay.setColumnStretch(1, 1)
        self._fixed: list[QWidget] = []
        self._optional: list[QWidget] = []
        self._below = False

    def set_filters(self, first: QWidget, bar: FlowBar) -> None:
        """first 是固定顯示的「篩選」按鈕，bar 是目前選好的條件。"""
        self._first = first
        self._first_text = first.text()
        self._first_width = 0
        first.setAccessibleName(self._first_text)
        self._filters = bar
        self._lay.addWidget(first, 0, 0, Qt.AlignmentFlag.AlignTop)
        self._lay.addWidget(bar, 0, 1)

    def add_fixed(self, widget: QWidget) -> None:
        self._lay.addWidget(widget, 0, 2 + len(self._fixed), Qt.AlignmentFlag.AlignTop)
        self._fixed.append(widget)

    def add_optional(self, widget: QWidget) -> None:
        """空間不夠時最先收起來的元件。"""
        self.add_fixed(widget)
        self._optional.append(widget)

    def _place_filters(self, below: bool) -> None:
        if below == self._below:
            return
        self._below = below
        self._lay.removeWidget(self._filters)
        self._filters.flow.setContentsMargins(QMargins(self.INDENT if below else 0, 0, 0, 0))
        if below:
            self._lay.addWidget(self._filters, 1, 0, 1, 2 + len(self._fixed))
        else:
            self._lay.addWidget(self._filters, 0, 1)

    def event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._fit()
        return super().event(event)

    def _first_full_width(self) -> int:
        """「篩選」顯示文字時的寬度，不受目前是否只剩圖示影響。"""
        if self._first.text():
            self._first_width = self._first.sizeHint().width()
        return self._first_width

    def _set_first_compact(self, compact: bool) -> None:
        text = "" if compact else self._first_text
        if self._first.text() != text:
            layouts = fluent.Button.ButtonLayout
            self._first.setText(text)
            self._first.setFluentLayout(layouts.IconOnly if compact else layouts.IconBefore)
            self._first.setToolTip(self._first_text if compact else "")
            self._lay.setHorizontalSpacing(1 if compact else self.GAP)

    @staticmethod
    def _width_of(widget: QWidget) -> int:
        """有固定寬度的元件（檢視切換、滑桿）以設定的寬度為準，它的 sizeHint 不可靠。"""
        return max(widget.minimumWidth(), min(widget.sizeHint().width(), widget.maximumWidth()))

    @motion.paused()
    def _fit(self) -> None:
        # 排版時會呼叫這裡，所以每一項都要「有變才設定」：設定間距或文字會要求再排一次，每次都設就永遠停不下來
        combos = [w for w in self._fixed if isinstance(w, FilterCombo)]
        others = [
            self._width_of(w) for w in self._fixed
            if w not in combos and w not in self._optional and not w.isHidden()
        ]
        first = self._first_full_width()
        gap = self.GAP
        spacing = gap * len(self._fixed)
        needed = first + sum(others) + sum(c.full_width() for c in combos) + spacing
        tight = needed > self.width()
        for combo in combos:
            combo.set_compact(tight)
        least = first + sum(others) + sum(c.sizeHint().width() for c in combos) + spacing
        self._set_first_compact(tight and least > self.width())
        extra = sum(self._width_of(w) for w in self._optional)
        roomy = needed + extra <= self.width()
        for w in self._optional:
            if w.isHidden() == roomy:
                w.setVisible(roomy)
        if roomy:
            others.append(extra)
        for chip in self._filters.findChildren(FilterCombo):
            chip.set_limit(self.width() - self.INDENT)
        flow = self._filters.flow
        shown = [w for i in range(flow.count()) if not (w := flow.itemAt(i).widget()).isHidden()]
        used = self._first.sizeHint().width() + sum(others) + sum(c.sizeHint().width() for c in combos)
        used += gap * (len(self._fixed) + 1) + sum(w.sizeHint().width() + flow.spacing_x for w in shown)
        self._place_filters(bool(shown) and used > self.width())


class CommandRow(QWidget):
    """標題在左、指令與主要按鈕靠右；寬度不夠時由右往左收起指令，全部指令都在「更多」選單裡。"""

    LEAD_WIDTH = 240  # 標題最多保留的寬度

    def __init__(self, parent: QWidget, lead: QLabel) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._lead = lead
        self._commands: list[QWidget] = []
        self._fixed: list[QWidget] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self._lay.addWidget(lead, 1)

    def add_command(self, widget: QWidget) -> None:
        self._lay.addWidget(widget)
        self._commands.append(widget)

    def add_fixed(self, widget: QWidget) -> None:
        self._lay.addWidget(widget)
        self._fixed.append(widget)

    def event(self, event: QEvent) -> bool:
        # 勾選數量會改變按鈕文字，所以視窗大小不變時也可能要重新計算
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._fit()
        return super().event(event)

    @motion.paused()
    def _fit(self) -> None:
        gap = self._lay.spacing()
        # 文字被截短時 sizeHint 會跟著變小，要直接量整段文字
        lead = min(self.LEAD_WIDTH, self._lead.fontMetrics().horizontalAdvance(self._lead.text()) + 12)
        room = self.width() - lead - sum(w.sizeHint().width() + gap for w in self._fixed)
        for widget in self._commands:
            room -= widget.sizeHint().width() + gap
            if widget.isHidden() != (room < 0):
                widget.setVisible(room >= 0)
            if room < 0:
                room = -1_000_000  # 收起一個之後，右邊的也一起收，順序才固定


class StatusStrip(motion.Appears, QWidget):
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
