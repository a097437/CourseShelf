"""側欄的統計摘要：幾個重點數字，點一下打開完整的資料庫統計。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QWidget

from courseshelf.i18n import S
from courseshelf.models import QuickStats, format_price, format_size_bytes
from courseshelf.ui.fluent import Role, label


class StatsSummary(QWidget):
    clicked = Signal()

    MAX_CURRENCIES = 2

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(S.stats_open)
        grid = QGridLayout(self)
        grid.setContentsMargins(12, 2, 12, 2)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(1, 1)
        self.values = {}
        for row, (key, name) in enumerate((
            ("owned", S.stats_owned),
            ("finished", S.stats_finished),
            ("rating", S.stats_average_rating),
            ("files", S.stats_course_files),
            ("spent", S.stats_spent),
        )):
            top = Qt.AlignmentFlag.AlignTop
            grid.addWidget(label(name, self, Role.Caption, secondary=True), row, 0, top)
            value = label("", self, Role.Caption)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(value, row, 1, top)
            self.values[key] = value

    def set_stats(self, stats: QuickStats) -> None:
        finished = f"{stats.finished:,}"
        if stats.total:
            finished = S.fmt_paren.format(text=finished, note=f"{stats.finished * 100 / stats.total:.0f}%")
        # 不同幣別不能相加，一種一行；太多時只列最常用的，其餘在提示裡
        spent = [format_price(amount, currency) for currency, amount in stats.spending]
        shown = spent[: self.MAX_CURRENCIES]
        if len(spent) > len(shown):
            shown.append(S.stats_more_currencies.format(count=len(spent) - len(shown)))
        for key, text in (
            ("owned", f"{stats.owned:,}"),
            ("finished", finished),
            ("rating", f"★{stats.average_rating:.1f}" if stats.average_rating else "—"),
            ("files", format_size_bytes(stats.file_bytes) if stats.file_bytes else "—"),
            ("spent", "\n".join(shown) or "—"),
        ):
            self.values[key].setText(text)
        self.values["spent"].setToolTip("\n".join(spent) if len(spent) > self.MAX_CURRENCIES else S.stats_open)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
