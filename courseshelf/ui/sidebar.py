"""左側導覽欄：快速檢視、歸檔位置、分類標籤三個可收合區段（含數量、選中膠囊與左側強調線）。"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from courseshelf.db import (
    QUICK_VIEW_ALL,
    QUICK_VIEW_CLOUD,
    QUICK_VIEW_EXPIRING,
    QUICK_VIEW_NEEDS_REFILL,
    QUICK_VIEW_PENDING_WORK,
    QUICK_VIEW_WISHLIST,
)
from courseshelf.i18n import S
from courseshelf.models import QuickViewCounts, TagCount
from courseshelf.ui.icons import draw_icon
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors

KEY_ROLE = Qt.ItemDataRole.UserRole
COUNT_ROLE = Qt.ItemDataRole.UserRole + 1
WARN_ROLE = Qt.ItemDataRole.UserRole + 2

SECTION_QUICK = "quick"
SECTION_MEDIA = "media"
SECTION_TAGS = "tags"

ROW_HEIGHT = 34
ICON_ROLE = Qt.ItemDataRole.UserRole + 3
QUICK_ICONS = {
    QUICK_VIEW_ALL: "library",
    QUICK_VIEW_WISHLIST: "heart",
    QUICK_VIEW_EXPIRING: "clock",
    QUICK_VIEW_PENDING_WORK: "checklist",
    QUICK_VIEW_NEEDS_REFILL: "alert",
    QUICK_VIEW_CLOUD: "cloud",
}


class NavItemDelegate(QStyledItemDelegate):
    """導覽項目：左邊名稱、右邊數量；選中時畫圓角膠囊與左側強調線。"""

    def __init__(self, colors: ThemeColors = LIGHT_COLORS, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(max(80, option.rect.width()), ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        c = self._colors
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rect = QRectF(option.rect.adjusted(2, 1, -2, -1))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if selected or hovered:
            path = QPainterPath()
            path.addRoundedRect(rect, 5.0, 5.0)
            painter.fillPath(path, QColor(c.tag_bg if selected else c.bg_card_hover))
        if selected:
            bar = QRectF(rect.left(), rect.top() + 6, 3.0, rect.height() - 12)
            bar_path = QPainterPath()
            bar_path.addRoundedRect(bar, 1.5, 1.5)
            painter.fillPath(bar_path, QColor(c.accent))
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QPen(QColor(c.text_primary), 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, 5, 5)

        font = QFont(option.font)
        font.setBold(selected)
        painter.setFont(font)
        fm = QFontMetrics(font)

        count = index.data(COUNT_ROLE)
        count_text = "" if count is None else str(count)
        count_w = 0
        if count_text:
            count_w = fm.horizontalAdvance(count_text) + 4
            warn = bool(index.data(WARN_ROLE)) and int(count) > 0
            painter.setPen(QColor(c.warn_fg if warn else (c.tag_fg if selected else c.text_muted)))
            painter.drawText(
                QRect(int(rect.right()) - 10 - count_w, int(rect.top()), count_w, int(rect.height())),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                count_text,
            )

        label = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        left = int(rect.left()) + 12
        icon = index.data(ICON_ROLE)
        if icon:
            icon_rect = QRectF(left, rect.center().y() - 8, 16, 16)
            draw_icon(painter, icon, icon_rect, QColor(c.accent if selected else c.text_secondary))
            left += 24
        avail = int(rect.right()) - 14 - count_w - left
        painter.setPen(QColor(c.tag_fg if selected else c.text_primary))
        painter.drawText(
            QRect(left, int(rect.top()), max(10, avail), int(rect.height())),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm.elidedText(label, Qt.TextElideMode.ElideRight, max(10, avail)),
        )
        painter.restore()


class _NavList(QListWidget):
    """不自己捲動、高度跟著項目數走的導覽清單（標籤清單除外）。"""

    def __init__(self, *, fit_height: bool, parent=None) -> None:
        super().__init__(parent)
        self._fit_height = fit_height
        self.setObjectName("NavList")
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        if fit_height:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def fit_to_rows(self) -> None:
        if self._fit_height:
            self.setFixedHeight(max(ROW_HEIGHT, self.count() * ROW_HEIGHT + 4))


class _Section(QWidget):
    """標題列可點擊收合的區段。"""

    toggled = Signal(bool)

    def __init__(self, key: str, title: str, body: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.body = body
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        self.header = QToolButton(self)
        self.header.setObjectName("SectionHeader")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.ArrowType.DownArrow)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.toggled.connect(self._on_toggled)
        lay.addWidget(self.header, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(body)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        self.header.setChecked(expanded)

    def _on_toggled(self, expanded: bool) -> None:
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)
        self.toggled.emit(expanded)


QUICK_VIEW_ITEMS: tuple[tuple[str, str, str, bool], ...] = (
    # (key, 名稱欄位, 提示欄位, 數量是否用警示色)
    (QUICK_VIEW_ALL, "nav_all", "", False),
    (QUICK_VIEW_WISHLIST, "nav_wishlist", "nav_wishlist_tip", False),
    (QUICK_VIEW_EXPIRING, "nav_expiring", "nav_expiring_tip", True),
    (QUICK_VIEW_PENDING_WORK, "nav_pending_work", "nav_pending_work_tip", False),
    (QUICK_VIEW_NEEDS_REFILL, "nav_needs_refill", "nav_needs_refill_tip", False),
    (QUICK_VIEW_CLOUD, "nav_cloud", "nav_cloud_tip", False),
)


class SidebarPanel(QFrame):
    """主視窗左側導覽欄。"""

    quick_view_changed = Signal(str)
    media_label_changed = Signal(str)
    tags_changed = Signal()
    collapsed_changed = Signal()

    def __init__(self, colors: ThemeColors = LIGHT_COLORS, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SidebarPanel")
        self.setMinimumWidth(190)
        self.setMaximumWidth(320)
        self._suppress = False
        self._delegate = NavItemDelegate(colors, self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setObjectName("NavigationScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        host = QWidget(scroll)
        host.setAutoFillBackground(False)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        # 1. 快速檢視
        self.quick_list = _NavList(fit_height=True, parent=host)
        self.quick_list.setItemDelegate(self._delegate)
        self.quick_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for key, label_attr, tip_attr, warn in QUICK_VIEW_ITEMS:
            item = QListWidgetItem(getattr(S, label_attr), self.quick_list)
            item.setData(KEY_ROLE, key)
            item.setData(ICON_ROLE, QUICK_ICONS[key])
            item.setData(COUNT_ROLE, 0)
            item.setData(WARN_ROLE, warn)
            if tip_attr:
                item.setToolTip(getattr(S, tip_attr))
        self.quick_list.fit_to_rows()
        self.quick_list.setCurrentRow(0)
        self.quick_list.itemSelectionChanged.connect(self._on_quick_changed)
        self.section_quick = _Section(SECTION_QUICK, S.nav_section_quick, self.quick_list, host)
        lay.addWidget(self.section_quick)

        # 2. 歸檔位置（硬碟標籤）
        media_body = QWidget(host)
        media_lay = QVBoxLayout(media_body)
        media_lay.setContentsMargins(0, 0, 0, 0)
        media_lay.setSpacing(2)
        self.media_list = _NavList(fit_height=True, parent=media_body)
        self.media_list.setItemDelegate(self._delegate)
        self.media_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.media_list.itemSelectionChanged.connect(self._on_media_changed)
        media_lay.addWidget(self.media_list)
        self.lbl_media_empty = QLabel(S.nav_media_empty, media_body)
        self.lbl_media_empty.setObjectName("MutedLabel")
        self.lbl_media_empty.setWordWrap(True)
        self.lbl_media_empty.setContentsMargins(12, 2, 4, 4)
        media_lay.addWidget(self.lbl_media_empty)
        self.section_media = _Section(SECTION_MEDIA, S.nav_section_media, media_body, host)
        lay.addWidget(self.section_media)

        # 3. 分類標籤（可多選）
        tags_body = QWidget(host)
        tags_lay = QVBoxLayout(tags_body)
        tags_lay.setContentsMargins(0, 0, 0, 0)
        tags_lay.setSpacing(2)
        self.lbl_tags_hint = QLabel(S.nav_tags_hint, tags_body)
        self.lbl_tags_hint.setObjectName("MutedLabel")
        self.lbl_tags_hint.setWordWrap(True)
        hint_font = QFont(self.lbl_tags_hint.font())
        hint_font.setPointSize(8)
        self.lbl_tags_hint.setFont(hint_font)
        self.lbl_tags_hint.setContentsMargins(12, 0, 4, 2)
        tags_lay.addWidget(self.lbl_tags_hint)
        self.tag_list = _NavList(fit_height=True, parent=tags_body)
        self.tag_list.setObjectName("TagListWidget")
        self.tag_list.setItemDelegate(self._delegate)
        # MultiSelection：單擊即可切換多個標籤，不必按住 Ctrl
        self.tag_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.tag_list.itemSelectionChanged.connect(self._on_tags_changed)
        tags_lay.addWidget(self.tag_list)
        self.section_tags = _Section(SECTION_TAGS, S.nav_section_tags, tags_body, host)
        self.btn_clear_tags = QPushButton(S.sidebar_clear_tags, self.section_tags)
        self.btn_clear_tags.setVisible(False)
        self.btn_clear_tags.clicked.connect(lambda: self.clear_tags(emit=True))
        # 標題與清除按鈕同列會撐寬英文版側欄。
        self.section_tags.layout().insertWidget(1, self.btn_clear_tags)
        lay.addWidget(self.section_tags)

        lay.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)

        self._sections = (self.section_quick, self.section_media, self.section_tags)
        for sec in self._sections:
            sec.toggled.connect(lambda _e: self.collapsed_changed.emit())

    # ---- 主題 ----
    def set_colors(self, colors: ThemeColors) -> None:
        self._delegate.set_colors(colors)
        for lst in (self.quick_list, self.media_list, self.tag_list):
            lst.viewport().update()

    # ---- 快速檢視 ----
    def current_quick_view(self) -> str:
        item = self.quick_list.currentItem()
        if item is None or not item.isSelected():
            return QUICK_VIEW_ALL
        return str(item.data(KEY_ROLE) or QUICK_VIEW_ALL)

    def set_quick_view(self, key: str, *, emit: bool = True) -> None:
        for row in range(self.quick_list.count()):
            if self.quick_list.item(row).data(KEY_ROLE) == key:
                self._suppress = not emit
                try:
                    self.quick_list.setCurrentRow(row)
                finally:
                    self._suppress = False
                return

    def update_quick_counts(self, counts: QuickViewCounts) -> None:
        for row in range(self.quick_list.count()):
            item = self.quick_list.item(row)
            item.setData(COUNT_ROLE, int(getattr(counts, str(item.data(KEY_ROLE)), 0)))

    def quick_count(self, key: str) -> int:
        for row in range(self.quick_list.count()):
            item = self.quick_list.item(row)
            if item.data(KEY_ROLE) == key:
                return int(item.data(COUNT_ROLE) or 0)
        return 0

    def _on_quick_changed(self) -> None:
        if not self.quick_list.selectedItems():
            # 永遠保持一項選中；點到空白處時回到「全部課程」
            self.set_quick_view(QUICK_VIEW_ALL, emit=not self._suppress)
            return
        if not self._suppress:
            self.quick_view_changed.emit(self.current_quick_view())

    # ---- 歸檔位置 ----
    def current_media_label(self) -> str:
        items = self.media_list.selectedItems()
        return str(items[0].data(KEY_ROLE) or "") if items else ""

    def set_media_label(self, label: str, *, emit: bool = True) -> None:
        for row in range(self.media_list.count()):
            if str(self.media_list.item(row).data(KEY_ROLE)).casefold() == label.casefold():
                self._suppress = not emit
                try:
                    self.media_list.setCurrentRow(row)
                finally:
                    self._suppress = False
                return

    def update_media_labels(self, labels: list[TagCount], total: int) -> None:
        current = self.current_media_label()
        self._suppress = True
        try:
            self.media_list.clear()
            if labels:
                all_item = QListWidgetItem(S.nav_media_all, self.media_list)
                all_item.setData(ICON_ROLE, "folder")
                all_item.setData(KEY_ROLE, "")
                all_item.setData(COUNT_ROLE, total)
                for tc in labels:
                    item = QListWidgetItem(tc.name, self.media_list)
                    item.setData(ICON_ROLE, "folder")
                    item.setData(KEY_ROLE, tc.name)
                    item.setData(COUNT_ROLE, tc.count)
                target = 0
                for row in range(self.media_list.count()):
                    key = str(self.media_list.item(row).data(KEY_ROLE))
                    if current and key.casefold() == current.casefold():
                        target = row
                self.media_list.setCurrentRow(target)
        finally:
            self._suppress = False
        self.media_list.setVisible(bool(labels))
        self.lbl_media_empty.setVisible(not labels)
        self.media_list.fit_to_rows()
        # 原本選的標籤已不存在 → 通知主視窗改回全部位置
        if current and self.current_media_label() == "":
            self.media_label_changed.emit("")

    def _on_media_changed(self) -> None:
        if self._suppress:
            return
        if not self.media_list.selectedItems() and self.media_list.count():
            self.set_media_label("", emit=False)
        self.media_label_changed.emit(self.current_media_label())

    # ---- 分類標籤 ----
    def selected_tags(self) -> list[str]:
        tags: list[str] = []
        for item in self.tag_list.selectedItems():
            name = item.data(KEY_ROLE)
            if isinstance(name, str) and name:
                tags.append(name)
        return tags

    def update_tags(self, tag_counts: list[TagCount]) -> None:
        previously = {t.casefold() for t in self.selected_tags()}
        self._suppress = True
        try:
            self.tag_list.clear()
            for tc in tag_counts:
                item = QListWidgetItem(tc.name, self.tag_list)
                item.setData(ICON_ROLE, "tag")
                item.setData(KEY_ROLE, tc.name)
                item.setData(COUNT_ROLE, tc.count)
                if tc.name.casefold() in previously:
                    item.setSelected(True)
            if not tag_counts:
                placeholder = QListWidgetItem(S.sidebar_no_tags, self.tag_list)
                placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        finally:
            self._suppress = False
        self.tag_list.fit_to_rows()
        self.btn_clear_tags.setVisible(bool(self.tag_list.selectedItems()))

    def clear_tags(self, *, emit: bool = False) -> None:
        self._suppress = True
        try:
            self.tag_list.clearSelection()
        finally:
            self._suppress = False
        self.btn_clear_tags.setVisible(False)
        if emit:
            self.tags_changed.emit()

    def _on_tags_changed(self) -> None:
        if self._suppress:
            return
        self.btn_clear_tags.setVisible(bool(self.tag_list.selectedItems()))
        self.tags_changed.emit()

    # ---- 區段收合狀態 ----
    def collapsed_sections(self) -> list[str]:
        return [sec.key for sec in self._sections if not sec.is_expanded()]

    def set_collapsed_sections(self, keys: list[str] | None) -> None:
        wanted = set(keys or [])
        for sec in self._sections:
            sec.set_expanded(sec.key not in wanted)
