"""資料庫統計視窗：上方是重點數字，下方分四頁用橫條圖列出分布。

每張圖只有一個系列，所以一律用同一個強調色；數值直接標在橫條末端，不用只靠長度或顏色判讀。
"""

from __future__ import annotations

from dataclasses import dataclass

import fluentqt as fluent
from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.library_stats import LibraryStats, SpendingYears, collect_stats
from courseshelf.models import format_price, format_size_bytes
from courseshelf.paths import DataPaths
from courseshelf.ui.background import StorageSizeTask
from courseshelf.ui.detail_drawer import download_status_label, watch_status_label
from courseshelf.ui.filter_picker import rating_text
from courseshelf.ui import motion
from courseshelf.ui.fluent import ClearScroll, Pages, Role, TabBar, button, label
from courseshelf.ui.theme import current_colors
from courseshelf.ui.work_dialog import WorkDialog

COLUMNS = 2


@dataclass(frozen=True)
class Bar:
    name: str
    value: float
    text: str


def _percent(part: float, whole: float) -> str:
    return f"{part * 100 / whole:.0f}%" if whole else ""


class BarChart(QWidget):
    """橫條圖：名稱在左、橫條在中間、數值在橫條末端；滑鼠移上去顯示完整名稱與佔比。"""

    ROW = 28
    THICKNESS = 14
    GAP = 10

    def __init__(self, parent: QWidget, title: str, bars: list[Bar]) -> None:
        super().__init__(parent)
        self.bars = bars
        self._hover = -1
        self._total = sum(b.value for b in bars)
        self.setAccessibleName(title)
        self.setAccessibleDescription(S.fmt_list_separator.join(f"{b.name} {b.text}" for b in bars))
        self.setMouseTracking(True)
        self.setFixedHeight(self.ROW * len(bars))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(240)

    def row_at(self, y: float) -> int:
        row = int(y // self.ROW)
        return row if 0 <= row < len(self.bars) else -1

    def _row_rect(self, row: int) -> QRect:
        return QRect(0, row * self.ROW, self.width(), self.ROW)

    def tip(self, row: int) -> str:
        bar = self.bars[row]
        text = S.fmt_label_value.format(label=bar.name, value=bar.text)
        share = _percent(bar.value, self._total)
        return S.fmt_paren.format(text=text, note=share) if share else text

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            row = self.row_at(event.pos().y())
            if row >= 0:
                QToolTip.showText(event.globalPos(), self.tip(row), self)
            return True
        return super().event(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(self.row_at(event.position().y()))

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._set_hover(-1)

    def _set_hover(self, row: int) -> None:
        if row != self._hover:
            old, self._hover = self._hover, row
            for changed in (old, row):
                if changed >= 0:
                    self.update(self._row_rect(changed))
                    motion.soften(self, part=self._row_rect(changed))

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = current_colors()
        fm = QFontMetrics(self.font())
        name_w = min(self.width() * 0.42, max(fm.horizontalAdvance(b.name) for b in self.bars) + 2)
        value_w = max(fm.horizontalAdvance(b.text) for b in self.bars) + 2
        left = name_w + self.GAP
        room = max(8.0, self.width() - left - self.GAP - value_w)
        peak = max(b.value for b in self.bars) or 1
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for row, bar in enumerate(self.bars):
            top = row * self.ROW
            if row == self._hover:
                painter.fillRect(QRectF(0, top, self.width(), self.ROW), QColor(c.subtle_hover))
            painter.setPen(QColor(c.text_primary))
            name = fm.elidedText(bar.name, Qt.TextElideMode.ElideRight, int(name_w))
            painter.drawText(QRectF(0, top, name_w, self.ROW), align, name)
            length = max(3.0, room * bar.value / peak) if bar.value else 0.0
            if length:
                painter.fillPath(
                    self._bar_shape(left, top + (self.ROW - self.THICKNESS) / 2, length), QColor(c.accent)
                )
            painter.setPen(QColor(c.text_secondary))
            x = left + length + (self.GAP if length else 0)
            painter.drawText(QRectF(x, top, value_w, self.ROW), align, bar.text)
        # 所有橫條共用的起點線
        painter.fillRect(QRectF(left - 1, 0, 1, self.height()), QColor(c.border_strong))
        painter.end()

    def _bar_shape(self, x: float, y: float, length: float) -> QPainterPath:
        """起點是直角、末端圓角。"""
        r = min(4.0, length)
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + length - r, y)
        path.quadTo(x + length, y, x + length, y + r)
        path.lineTo(x + length, y + self.THICKNESS - r)
        path.quadTo(x + length, y + self.THICKNESS, x + length - r, y + self.THICKNESS)
        path.lineTo(x, y + self.THICKNESS)
        path.closeSubpath()
        return path


class StatsDialog(WorkDialog):
    help_topic = "organize"

    def __init__(self, db: CourseDatabase, paths: DataPaths, parent: QWidget | None = None) -> None:
        super().__init__(S.stats_title, parent, size=QSize(860, 660))
        self._paths = paths
        self.stats: LibraryStats = collect_stats(db.list_courses())
        self.storage: dict[str, tuple[int, int]] | None = None
        self.charts: dict[str, BarChart] = {}
        s = self.stats

        self.body.addWidget(self._tiles((
            (S.stats_courses, f"{s.total:,}"),
            (S.stats_owned, f"{s.owned:,}"),
            (S.stats_wishlist, f"{s.wishlist:,}"),
            (S.stats_finished, f"{s.finished:,}"),
            (S.stats_average_rating, f"★{s.average_rating:.1f}" if s.average_rating else S.stats_none),
        )))
        self.tabs = TabBar(self)
        self.tabs.setAccessibleName(S.stats_title)
        self.pages = Pages(self)
        for title, build in (
            (S.stats_tab_overview, self._build_overview),
            (S.stats_tab_content, self._build_content),
            (S.stats_tab_spending, self._build_spending),
            (S.stats_tab_storage, self._build_storage),
        ):
            self.tabs.addItem(title)
            self.pages.addWidget(build())
        self.tabs.setBackgroundVisible(False)
        self.tabs.setSelectedIndex(0)
        # SelectorBar 預設要求 520 像素寬，改成剛好放得下全部項目
        self.tabs.resize(self.tabs.sizeHint())
        self.tabs.setFixedWidth(self.tabs.itemGeometry(self.tabs.itemCount() - 1).right() + 9)
        self.tabs.selectedIndexChanged.connect(self.pages.setCurrentIndex)
        self.body.addWidget(self.tabs)
        self.body.addWidget(self.pages, 1)
        self.btn_close = button(S.stats_close, self, on_click=self.accept)
        self.add_action(self.btn_close, default=True)

        self._task = StorageSizeTask(paths.db_path, paths.images_dir, paths.backups_dir)
        self._task.done.connect(self._on_storage)
        self._task.start()

    # ---- 版面 ----
    def _tiles(self, items) -> QWidget:
        host = QWidget(self)
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        for name, value in items:
            card = fluent.Card(host)
            lay = QVBoxLayout(card)
            lay.setContentsMargins(16, 12, 16, 12)
            lay.setSpacing(2)
            lay.addWidget(label(name, card, Role.Caption, secondary=True))
            number = label(value, card, Role.Subtitle)
            number.setAccessibleName(f"{name} {value}")
            lay.addWidget(number)
            row.addWidget(card, 1)
        return host

    def _page(self, sections: list[tuple[str, QWidget]], note: str = "") -> QWidget:
        scroll = ClearScroll(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget(scroll)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 4, 12, 4)
        lay.setSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(12)
        for n, (title, content) in enumerate(sections):
            card = fluent.Card(host)
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 14, 16, 14)
            box.setSpacing(8)
            box.addWidget(label(title, card, Role.BodyStrong))
            box.addWidget(content)
            box.addStretch(1)
            wide = len(sections) == 1
            grid.addWidget(card, n // COLUMNS, 0 if wide else n % COLUMNS, 1, COLUMNS if wide else 1)
        for col in range(COLUMNS):
            grid.setColumnStretch(col, 1)
        lay.addLayout(grid)
        if note:
            lay.addWidget(label(note, host, Role.Caption, secondary=True, wrap=True))
        lay.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def _chart(self, key: str, title: str, bars: list[Bar]) -> tuple[str, QWidget]:
        if not any(b.value for b in bars):
            return title, label(S.stats_none, self, secondary=True)
        if len(bars) == 1:  # 只有一條時沒有東西可以比較，直接列出數字
            facts = QWidget(self)
            self._fill_facts(facts, ((bars[0].name, bars[0].text),))
            return title, facts
        chart = BarChart(self, title, bars)
        self.charts[key] = chart
        return title, chart

    def _counts(self, key: str, title: str, rows: list[tuple[str, int]], name=lambda v: v or S.stats_not_set):
        return self._chart(key, title, [Bar(name(value), count, f"{count:,}") for value, count in rows])

    # ---- 各頁 ----
    def _build_overview(self) -> QWidget:
        s = self.stats
        return self._page([
            self._counts("download", S.stats_download, s.download, download_status_label),
            self._counts("watch", S.stats_watch, s.watch, watch_status_label),
            self._counts("rating", S.stats_rating, s.ratings, rating_text),
            self._counts("added", S.stats_added_year, s.added_years),
        ])

    def _build_content(self) -> QWidget:
        return self._page([
            self._counts("instructors", S.stats_instructors, self.stats.instructors),
            self._counts("tags", S.stats_tags, self.stats.tags),
        ])

    def _build_spending(self) -> QWidget:
        def yearly(item: SpendingYears) -> tuple[str, QWidget]:
            bars = [Bar(y or S.stats_undated, v, format_price(v, item.currency)) for y, v in item.by_year]
            return self._chart(f"spent_{item.currency}", S.stats_spent_year.format(currency=item.currency), bars)

        # 金額和幣別之間不換行，幣別很多時才不會拆成兩截
        total = " · ".join(
            format_price(item.total, item.currency).replace(" ", "\u00a0") for item in self.stats.spending
        ) or S.stats_none
        self.lbl_spent = label(total, self, Role.Subtitle, wrap=True)
        return self._page([
            (S.stats_spent, self.lbl_spent),
            self._counts("channels", S.stats_channels, self.stats.channels),
            *(yearly(item) for item in self.stats.spending),
        ])

    def _build_storage(self) -> QWidget:
        s = self.stats
        media = [Bar(name or S.stats_not_set, size, format_size_bytes(size)) for name, size in s.media]
        files = QWidget(self)
        self._fill_facts(files, (
            (S.stats_total_size, format_size_bytes(s.file_bytes)),
            (S.stats_videos, f"{s.videos:,}"),
            (S.stats_scanned, f"{s.scanned:,}"),
        ))
        own = QWidget(self)
        self._storage_labels = self._fill_facts(own, (
            (S.stats_database, S.stats_calculating),
            (S.stats_covers, S.stats_calculating),
            (S.stats_backups, S.stats_calculating),
        ))
        return self._page(
            [(S.stats_course_files, files), (S.stats_program_files, own), self._chart("media", S.stats_media, media)],
            S.stats_size_note,
        )

    @staticmethod
    def _fill_facts(host: QWidget, rows) -> list[fluent.Label]:
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        values = []
        for n, (name, value) in enumerate(rows):
            grid.addWidget(label(name, host, secondary=True), n, 0)
            values.append(label(value, host))
            grid.addWidget(values[-1], n, 1)
        return values

    def _on_storage(self, sizes: dict[str, tuple[int, int]]) -> None:
        self.storage = sizes
        for key, lbl in zip(("database", "covers", "backups"), self._storage_labels):
            count, size = sizes[key]
            text = format_size_bytes(size)
            lbl.setText(text if key == "database" else S.stats_files.format(count=f"{count:,}", size=text))
