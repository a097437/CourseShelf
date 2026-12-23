"""使用說明：左邊選主題或搜尋，右邊是簡短的說明與「帶我去」。"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import fluentqt as fluent
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from courseshelf import help_topics
from courseshelf.hanzi import fold
from courseshelf.help_topics import KEYS, OPEN, TOUR, Section
from courseshelf.i18n import S
from courseshelf.ui import motion
from courseshelf.ui.category_pages import CategoryPages
from courseshelf.ui.fluent import Box, Chip, Role, SearchBox, button, label, paint_chip
from courseshelf.ui.theme import Tone, current_colors
from courseshelf.ui.work_dialog import WorkDialog

ShortcutGroup = tuple[str, Sequence[tuple[str, str]]]  # 分類名稱, (功能, 按鍵)


class _Key(Chip):
    """一組按鍵；換主題時直接用新的顏色畫。"""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent, current_colors())
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_chip(painter, self.rect().toRectF(), self.text(), current_colors(), Tone.NEUTRAL)


class _Entry(Box):
    """一個小標題和它的說明。`topic_title` 只在搜尋結果裡出現。"""

    def __init__(
        self, section: Section, parent: QWidget, show: Callable[[Section], None] | None, topic_title: str = ""
    ) -> None:
        super().__init__(parent)
        self.section = section
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 16)
        lay.setSpacing(4)
        if topic_title:
            lay.addWidget(label(topic_title, self, Role.Caption, secondary=True))
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(section.title, self, Role.BodyStrong, wrap=True), 1)
        self.btn_show = None
        if section.show and show is not None:
            text = S.help_show_me
            if section.show == TOUR:
                text = S.tour_start
            elif section.show.startswith(OPEN):
                text = S.help_open_it
            self.btn_show = button(text, self, small=True, on_click=lambda: show(section))
            self.btn_show.setAccessibleName(S.help_show_named.format(action=text, title=section.title))
            top.addWidget(self.btn_show, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        for line in section.body.split("\n"):
            lay.addWidget(label(line, self, wrap=True, selectable=True))


class HelpDialog(WorkDialog):
    """不擋住主視窗，可以一邊看一邊操作。`show_me` 留空時沒有「帶我去」，用在從其他視窗打開的時候。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        cloud: bool = True,
        shortcuts: Sequence[ShortcutGroup] = (),
        show_me: Callable[[Section], None] | None = None,
    ) -> None:
        super().__init__(S.help_title, parent)
        self.setMinimumSize(640, 420)
        self.topics = help_topics.topics(cloud=cloud)
        self._show_me = show_me
        self._shortcuts = shortcuts
        self._found: list[_Entry] = []  # 第一次搜尋時才建立，之後只切換要不要顯示
        self._found_keys: _Entry | None = None  # 符合的快捷鍵，每次搜尋都不同
        self._searched_from = self.topics[0].key

        self.search = SearchBox(self)
        self.search.setPlaceholderText(S.help_search_hint)
        self.search.setAccessibleName(S.help_search_hint)
        self.search.setClearButtonAccessibleName(S.search_clear)
        for child in self.search.findChildren(fluent.Button):
            if child is not self.search.clearActionButton():
                child.setAccessibleName(S.search_submit)
        self.pages = CategoryPages(self, S.help_nav_name)
        self.nav = self.pages.nav
        for topic in self.topics:
            page = self.pages.add_page(topic.key, topic.title, topic.icon)
            for section in topic.sections:
                page.layout().addWidget(_Entry(section, page, show_me))
        if shortcuts:
            self._add_shortcuts(self.pages.add_page(KEYS, S.help_keys_title, "keyboard"))
        self.results = self.pages.add_loose_page(S.help_results)
        self.lbl_none_title = label("", self.results, Role.BodyStrong, wrap=True)
        self.lbl_none_body = label(S.help_none_body, self.results, secondary=True, wrap=True)
        self.results.layout().addWidget(self.lbl_none_title)
        self.results.layout().addWidget(self.lbl_none_body)
        for i in range(self.pages.count()):
            self.pages.widget(i).widget().layout().addStretch(1)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.search.setFixedWidth(200)
        self.nav.setFixedWidth(200)
        side.addWidget(self.search)
        side.addWidget(self.nav)
        side.addStretch(1)
        columns = QHBoxLayout()
        columns.setSpacing(8)
        columns.addLayout(side)
        columns.addWidget(self.pages, 1)
        self.body.setContentsMargins(16, 16, 0, 0)
        self.body.addLayout(columns)

        self.btn_close = button(S.btn_window_close, self, on_click=self.accept)
        self.add_action(self.btn_close)
        self.pages.show_page(self.topics[0].key)
        self.search.textChanged.connect(self._on_search)
        self.nav.changed.connect(self._on_topic_picked)
        find = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        find.activated.connect(self.search.setFocus)
        self.fit_to_screen(QSize(860, 620))

    def _add_shortcuts(self, page: QWidget) -> None:
        for name, rows in self._shortcuts:
            page.layout().addWidget(label(name, page, Role.BodyStrong))
            grid = QGridLayout()
            grid.setContentsMargins(0, 2, 0, 16)
            grid.setVerticalSpacing(8)
            grid.setColumnStretch(0, 1)
            for row, (what, keys) in enumerate(rows):
                grid.addWidget(label(what, page, secondary=True, wrap=True), row, 0)
                grid.addWidget(_Key(keys, page), row, 1, Qt.AlignmentFlag.AlignRight)
            page.layout().addLayout(grid)

    # ---- 選主題與搜尋 ----

    def show_topic(self, key: str) -> None:
        self.search.clear()
        self.pages.show_page(key)

    def current_topic(self) -> str:
        row = self.pages.currentIndex()
        return self.nav.key(row) if 0 <= row < self.nav.count() else ""

    def found(self) -> list[Section]:
        """目前列出的搜尋結果。"""
        return [entry.section for entry in self._found if not entry.isHidden()]

    def _on_topic_picked(self) -> None:
        if self.search.text() and any(self.nav.is_selected(r) for r in range(self.nav.count())):
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)

    def _on_search(self, text: str) -> None:
        if not text.strip():
            if self.pages.currentWidget() is self.pages.widget(self.pages.count() - 1):
                self.pages.show_page(self._searched_from)
            return
        if self.current_topic():
            self._searched_from = self.current_topic()
        if not self._found:
            self._build_found()
        with motion.paused():  # 邊打字邊換結果，每個字都過場反而看不清楚
            wanted = help_topics.search(self.topics, text)
            keys = self._matching_keys(text)
            order = [*wanted, *([keys] if keys else [])]
            self._list_found(order)
            self.lbl_none_title.setText(S.help_none_title.format(text=text.strip()))
            for lbl in (self.lbl_none_title, self.lbl_none_body):
                lbl.setVisible(not order)
        self.pages.show_loose_page(self.results)

    def _build_found(self) -> None:
        for topic in self.topics:
            for section in topic.sections:
                self._found.append(_Entry(section, self.results, self._show_me, topic.title))

    def _list_found(self, sections: list[Section]) -> None:
        lay = self.results.layout()
        if self._found_keys is not None:
            self._found.remove(self._found_keys)
            self._found_keys.deleteLater()
            self._found_keys = None
        for entry in self._found:
            entry.setVisible(False)
        if sections and sections[-1].topic == KEYS:
            self._found_keys = _Entry(sections[-1], self.results, None)
            self._found.append(self._found_keys)
        by_section = {entry.section: entry for entry in self._found}
        first = lay.indexOf(self.lbl_none_body) + 1
        for i, section in enumerate(sections):
            entry = by_section[section]
            lay.removeWidget(entry)
            lay.insertWidget(first + i, entry)
            entry.setVisible(True)

    def _matching_keys(self, text: str) -> Section | None:
        words = fold(text).split()
        rows = [
            f"{keys}　{what}"
            for name, group in self._shortcuts
            for what, keys in group
            if help_topics.matches(words, S.help_keys_title, name, what, keys)
        ]
        return Section(KEYS, S.help_keys_title, "\n".join(rows)) if rows else None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self.search.text():  # 先清掉搜尋，再按一次才關閉
            self.search.clear()
            return
        super().keyPressEvent(event)
