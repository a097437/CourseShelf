"""可以複選的篩選條件：評分與封面顏色。外觀與用法都沿用 `FilterCombo`。"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QVBoxLayout, QWidget, QWidgetAction

from courseshelf.cover_colors import NAMED_COLORS, is_custom_color
from courseshelf.i18n import S
from courseshelf.models import MAX_RATING
from courseshelf.ui.command_bar import FilterCombo
from courseshelf.ui import motion
from courseshelf.ui.fluent import ButtonStyle, Role, ToggleButton, button, label
from courseshelf.ui.theme import current_colors
from courseshelf.ui.work_dialog import WorkDialog

COLOR_CUSTOM = "custom"


def rating_text(rating: int) -> str:
    return S.rating_star.format(count=rating) if rating else S.rating_none


def color_text(value: str) -> str:
    return value.upper() if is_custom_color(value) else getattr(S, f"color_{value}")


class MultiFilter(FilterCombo):
    """選單裡放一整塊可以複選的按鈕；第一個索引（0）代表沒有篩選。"""

    def __init__(self, parent: QWidget, name: str) -> None:
        self._name = name
        self._values: list = []
        super().__init__(parent, name)
        self._buttons: dict[object, QAbstractButton] = {}
        self._panel = QWidget()
        lay = QVBoxLayout(self._panel)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(8)
        lay.addWidget(label(name, self._panel, Role.BodyStrong))
        self._grid = QGridLayout()
        self._grid.setSpacing(6)
        lay.addLayout(self._grid)
        self.btn_clear = button(
            S.filter_clear, self._panel, style=ButtonStyle.Subtle, small=True, on_click=lambda: self.set_values([])
        )
        lay.addWidget(self.btn_clear, alignment=Qt.AlignmentFlag.AlignLeft)
        action = QWidgetAction(self.options_menu)
        action.setDefaultWidget(self._panel)
        self.options_menu.addAction(action)
        self._build()
        self.refresh_width()

    def _build(self) -> None:
        raise NotImplementedError

    def _text_of(self, value) -> str:
        raise NotImplementedError

    def _add(self, btn: QAbstractButton, value, columns: int) -> None:
        btn.setCheckable(True)
        btn.clicked.connect(lambda _c=False, v=value: self.toggle(v))
        spot = len(self._buttons)
        self._grid.addWidget(btn, spot // columns, spot % columns)
        self._buttons[value] = btn

    # ---- 選取 ----
    def values(self) -> list:
        return list(self._values)

    def set_values(self, values: list) -> None:
        if values != self._values:
            self._values = list(values)
            self.refresh_width()
            self.currentIndexChanged.emit(self.currentIndex())
        else:
            self.refresh_width()

    def toggle(self, value) -> None:
        self.set_values([v for v in self._values if v != value] if value in self._values else [*self._values, value])

    def currentIndex(self) -> int:  # noqa: N802
        return 1 if self._values else 0

    def currentData(self) -> object:  # noqa: N802
        return self.values()

    def currentText(self) -> str:  # noqa: N802
        if not self._values:
            return self._name
        return S.fmt_list_separator.join(self._text_of(v) for v in self.values())

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index == 0:
            self.set_values([])

    def is_filtering(self) -> bool:
        return bool(self._values)

    def refresh_width(self) -> None:
        for value, btn in getattr(self, "_buttons", {}).items():
            btn.setChecked(value in self._values)
        if hasattr(self, "btn_clear"):
            self.btn_clear.setEnabled(bool(self._values))
        super().refresh_width()
        if self._values:
            # 按鈕上只放得下選了什麼，完整說明放在提示與朗讀文字
            self.setToolTip(S.fmt_label_value.format(label=self._name, value=self.currentText()))


class RatingFilter(MultiFilter):
    def _build(self) -> None:
        for rating in range(MAX_RATING + 1):
            btn = ToggleButton(rating_text(rating), self._panel)
            btn.setFluentSize(fluent.Button.ButtonSize.Small)
            self._add(btn, rating, MAX_RATING + 1)

    def _text_of(self, value) -> str:
        return rating_text(value)

    def values(self) -> list:
        return sorted(self._values)


class Swatch(motion.Soft, QAbstractButton):
    """一格顏色；選取時外圈加粗並打勾，不只靠顏色分辨。"""

    SIZE = 28

    def __init__(self, parent: QWidget, value: str, color: str, name: str) -> None:
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_color(value, color, name)

    def set_color(self, value: str, color: str, name: str) -> None:
        self.value = value
        self.color = color
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.SIZE, self.SIZE)

    def paintEvent(self, _event) -> None:  # noqa: N802
        colors = current_colors()
        box = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.color:
            brush = QColor(self.color)
        else:
            brush = QConicalGradient(box.center(), 0)
            stops = ("#ffffff", "#141414", "#ffffff")
            if self.value == COLOR_CUSTOM:
                stops = ("#ff4040", "#ffd93b", "#46c68e", "#4fc4c4", "#2f78ea", "#c04be0", "#ff4040")
            for n, stop in enumerate(stops):
                brush.setColorAt(n / (len(stops) - 1), QColor(stop))
        ring = self.isChecked() or self.hasFocus()
        if ring:
            painter.setPen(QPen(QColor(colors.accent if self.isChecked() else colors.text_primary), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
            box = box.adjusted(1, 1, -1, -1)
        painter.setPen(QPen(QColor(colors.border_strong if self.underMouse() else colors.border_control), 1))
        painter.setBrush(brush)
        painter.drawRoundedRect(box, 5, 5)
        if self.isChecked():
            mark = "#141414" if self.color and QColor(self.color).lightnessF() > 0.55 else "#ffffff"
            painter.setPen(QPen(QColor(mark), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            c = box.center()
            painter.drawLine(c.x() - 4.5, c.y() + 0.5, c.x() - 1.5, c.y() + 3.5)
            painter.drawLine(c.x() - 1.5, c.y() + 3.5, c.x() + 4.5, c.y() - 3)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


class ColorFilter(MultiFilter):
    COLUMNS = 7

    def _build(self) -> None:
        for value, color in NAMED_COLORS:
            self._add(Swatch(self._panel, value, color, color_text(value)), value, self.COLUMNS)
        self.btn_custom = Swatch(self._panel, COLOR_CUSTOM, "", S.color_custom)
        self.btn_custom.setCheckable(True)
        self.btn_custom.clicked.connect(self._on_custom)
        spot = len(self._buttons)
        self._grid.addWidget(self.btn_custom, spot // self.COLUMNS, spot % self.COLUMNS)

    def _text_of(self, value) -> str:
        return color_text(value)

    def custom_color(self) -> str:
        return next((v for v in self._values if is_custom_color(v)), "")

    def set_custom_color(self, value: str) -> None:
        """自訂顏色同時只有一個，固定色票可以一起選；空字串代表取消。"""
        rest = [v for v in self._values if not is_custom_color(v)]
        self.set_values([*rest, value.lower()] if value else rest)

    def refresh_width(self) -> None:
        if hasattr(self, "btn_custom"):
            color = self.custom_color()
            self.btn_custom.color = color
            self.btn_custom.setChecked(bool(color))
            self.btn_custom.update()
        super().refresh_width()

    def _on_custom(self) -> None:
        self.refresh_width()  # 點按會先切換勾選狀態，要等選好顏色才算數
        if self.custom_color():
            self.set_custom_color("")
            return
        popup = self.options_menu
        while popup is not None:  # 收起整串選單，才不會蓋住選色視窗
            popup.close()
            popup = popup.parentWidget() if isinstance(popup.parentWidget(), type(self.options_menu)) else None
        dlg = ColorDialog(self.window())
        if dlg.exec():
            self.set_custom_color(dlg.color())
        dlg.deleteLater()


class ColorDialog(WorkDialog):
    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(S.color_custom_title, parent, size=QSize(420, 480))
        self.body.addWidget(label(S.color_custom_hint, self, secondary=True, wrap=True))
        self.picker = fluent.ColorPicker(self)
        self.picker.setAlphaEnabled(False)
        self.picker.setColor(QColor("#d97757"))
        self._localize()
        self.body.addWidget(self.picker, 1)
        self.add_action(button(S.color_custom_apply, self, style=ButtonStyle.Accent, on_click=self.accept), default=True)
        self.add_action(button(S.color_custom_cancel, self, on_click=self.reject))
        motion.soften_inside(self.picker)

    def _localize(self) -> None:
        """FluentQt 的選色元件只有英文，換成介面語言。"""
        names = {
            "Hex": S.color_label_hex, "Red": S.color_label_red, "Green": S.color_label_green,
            "Blue": S.color_label_blue, "Value": S.color_label_value, "Brightness": S.color_label_value,
        }
        for lbl in self.picker.findChildren(fluent.Label):
            key = lbl.text().rstrip(":")
            if key in names:
                lbl.setText(names[key])
        for edit in self.picker.findChildren(QWidget):
            if edit.accessibleName() in names:
                edit.setAccessibleName(names[edit.accessibleName()])
            elif edit.accessibleName() == "Clear text":
                edit.setAccessibleName(S.filter_clear)
                edit.setToolTip(S.filter_clear)

    def color(self) -> str:
        return self.picker.color().name().lower()
