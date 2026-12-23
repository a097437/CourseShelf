"""設定與編輯課程視窗共用：左邊選分類，右邊一次只顯示那一頁。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from courseshelf.ui.fluent import ClearScroll, Pages, Role, label
from courseshelf.ui.sidebar import NavList
from courseshelf.ui.theme import current_colors
from courseshelf.ui.work_dialog import MARGIN


class CategoryPages(Pages):
    """每一頁的內容；`nav` 是對應的分類清單，由視窗自己決定放在哪裡。"""

    def __init__(self, parent: QWidget, name: str) -> None:
        super().__init__(parent, vertical=True)
        self.nav = NavList(parent, name=name)
        self.nav.set_colors(current_colors())
        self.nav.changed.connect(self._on_nav_changed)

    def add_page(self, key: str, title: str, icon: str) -> QWidget:
        """新增一個分類。每頁各自捲動：螢幕較矮的筆電也看得到底部的按鈕。"""
        page = self.add_loose_page(title)
        self.nav.add(title, key, icon)
        self.nav.fit_to_rows()
        return page

    def add_loose_page(self, title: str) -> QWidget:
        """不在分類清單裡的一頁，例如搜尋結果；要加在所有分類的後面。"""
        scroll = ClearScroll(self)
        scroll.setHorizontalScrollMode(ClearScroll.ScrollMode.Disabled)
        scroll.setWidgetResizable(True)
        page = QWidget(scroll)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 0, MARGIN, 16)
        lay.setSpacing(6)
        lay.addWidget(label(title, page, Role.Subtitle))
        lay.addSpacing(6)
        scroll.setWidget(page)
        self.addWidget(scroll)
        return page

    def show_loose_page(self, page: QWidget) -> None:
        """顯示不屬於任何分類的一頁，左邊就不標示。"""
        index = next(i for i in range(self.count()) if self.widget(i).widget() is page)
        if index != self.currentIndex():
            self.setCurrentIndex(index)
            self.nav.clearSelection()

    def show_page(self, key: str) -> None:
        self.nav.set_selected(max(0, self.nav.row_of(key)))

    def content_width(self) -> int:
        """不會切到任何欄位的最小寬度。"""
        return max(
            self.widget(i).widget().minimumSizeHint().width() + self.widget(i).verticalScrollBar().sizeHint().width()
            for i in range(self.count())
        )

    def _on_nav_changed(self) -> None:
        row = next((r for r in range(self.nav.count()) if self.nav.is_selected(r)), -1)
        if row >= 0:
            self.setCurrentIndex(row)
        elif self.currentIndex() < self.nav.count():  # Ctrl＋點擊會取消選取；左邊一定要標出目前的分類
            QTimer.singleShot(0, self, lambda: self.nav.set_selected(self.currentIndex()))

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.nav.set_colors(current_colors())
