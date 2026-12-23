"""左側導覽欄：快速檢視、我的資料夾、Google 雲端硬碟、歸檔位置、分類標籤五個可收合區段，下方固定顯示統計摘要與設定。

視窗太窄或使用者收合時，改用只有圖示的窄列（`set_compact`），資料夾、歸檔位置與標籤改從選單挑選。
"""

from __future__ import annotations

import time
from typing import Callable

import fluentqt as fluent
from PySide6.QtCore import QItemSelectionModel, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QVBoxLayout, QWidget

from courseshelf.db import (
    FOLDER_NONE,
    QUICK_VIEW_ALL,
    QUICK_VIEW_BOARD,
    QUICK_VIEW_BROWSER,
    QUICK_VIEW_CLOUD,
    QUICK_VIEW_EXPIRING,
    QUICK_VIEW_NEEDS_REFILL,
    QUICK_VIEW_PENDING_WORK,
    QUICK_VIEW_TRASH,
    QUICK_VIEW_WISHLIST,
)
from courseshelf.gdrive import FolderRow
from courseshelf.i18n import S
from courseshelf.models import Folder, QuickStats, QuickViewCounts, TagCount
from courseshelf.ui.course_drag import MIME_COURSES, dragged_ids
from courseshelf.ui import motion
from courseshelf.ui.fluent import Button, ButtonStyle, ClearScroll, Role, button, label, menu, tint_icons
from courseshelf.ui.icons import make_icon
from courseshelf.ui.stats_summary import StatsSummary
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors

KEY_ROLE = Qt.ItemDataRole.UserRole
COUNT_ROLE = Qt.ItemDataRole.UserRole + 1
ICON_ROLE = Qt.ItemDataRole.UserRole + 2

SECTION_QUICK = "quick"
SECTION_FOLDERS = "folders"
SECTION_CLOUD = "cloud"
SECTION_MEDIA = "media"
SECTION_TAGS = "tags"
SECTION_STATS = "stats"

# Google 雲端硬碟區段的狀態
CLOUD_SIGNED_OUT = "signed_out"
CLOUD_SIGNING_IN = "signing_in"
CLOUD_READY = "ready"
# 雲端資料夾的操作
CLOUD_NEW = "new"
CLOUD_PICK = "pick"
CLOUD_RENAME = "rename"
CLOUD_OPEN = "open"
CLOUD_REFRESH = "refresh"
CLOUD_SIGN_OUT = "sign_out"
CLOUD_UPLOAD_CHECKED = "upload_checked"

ITEM_HEIGHT = 36
ROW_HEIGHT = ITEM_HEIGHT + 4  # FluentQt 清單會在每列上下各加 2 像素
QUICK_ICONS = {
    QUICK_VIEW_ALL: "library",
    QUICK_VIEW_BOARD: "board",
    QUICK_VIEW_BROWSER: "browse",
    QUICK_VIEW_WISHLIST: "heart",
    QUICK_VIEW_EXPIRING: "clock",
    QUICK_VIEW_PENDING_WORK: "checklist",
    QUICK_VIEW_NEEDS_REFILL: "alert",
    QUICK_VIEW_CLOUD: "cloud",
    QUICK_VIEW_TRASH: "trash",
}

QUICK_VIEW_ITEMS: tuple[tuple[str, str, str], ...] = (
    # (key, 名稱欄位, 提示欄位)
    (QUICK_VIEW_ALL, "nav_all", ""),
    (QUICK_VIEW_BOARD, "nav_board", "nav_board_tip"),
    (QUICK_VIEW_BROWSER, "nav_browser", "nav_browser_tip"),
    (QUICK_VIEW_WISHLIST, "nav_wishlist", "nav_wishlist_tip"),
    (QUICK_VIEW_EXPIRING, "nav_expiring", "nav_expiring_tip"),
    (QUICK_VIEW_PENDING_WORK, "nav_pending_work", "nav_pending_work_tip"),
    (QUICK_VIEW_NEEDS_REFILL, "nav_needs_refill", "nav_needs_refill_tip"),
    (QUICK_VIEW_CLOUD, "nav_cloud", "nav_cloud_tip"),
    (QUICK_VIEW_TRASH, "nav_trash", "nav_trash_tip"),
)


def indented(text: str, depth: int) -> str:
    """子資料夾的名稱往右縮排。"""
    return "\u2003" * min(depth, 6) + text


class NavList(motion.SoftRows, motion.Appears, fluent.ListView):
    """導覽清單：左邊圖示與名稱、右邊數量；高度跟著項目數走，由外層統一捲動。"""

    ROW_INSET = 14  # 最左邊的選取標記會自己滑過去，是 FluentQt 的動畫

    changed = Signal()
    courses_dropped = Signal(str, list)  # 放到哪一項, 課程編號

    def __init__(self, parent: QWidget, *, name: str, multi: bool = False, icons_only: bool = False) -> None:
        super().__init__(parent)
        self._icons_only = icons_only
        self._multi = multi
        self._colors = LIGHT_COLORS
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self.setTrailingTextRole(COUNT_ROLE)
        # FluentQt 1.13.5 的 ListView.setSelectionMode 會出錯（NameError），改呼叫 Qt 原本的方法
        mode = QAbstractItemView.SelectionMode
        QAbstractItemView.setSelectionMode(self, mode.MultiSelection if multi else mode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setBackgroundVisible(False)
        self.setBorderVisible(False)
        self.setScrollChainingEnabled(True)
        self.setIconSize(QSize(16, 16))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName(name)
        self._underlay: QColor | None = None
        self._can_drop: Callable[[str], bool] | None = None
        self._drop_row = -1
        self.selectionModel().selectionChanged.connect(self._on_selection_changed)

    def _on_selection_changed(self, selected, _deselected) -> None:
        if self._multi or len(self.selectedIndexes()) < 2:
            self.changed.emit()
        else:  # 朗讀程式會先清空再選；清空時已經退回第一項，只留下它要的
            self.selectionModel().select(selected, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    # ---- 內容 ----
    def clear(self) -> None:
        self._model.removeRows(0, self._model.rowCount())

    def add(self, text: str, key: str, icon: str, *, count: int | None = None, tip: str = "", enabled: bool = True) -> None:
        item = QStandardItem("" if self._icons_only else text)
        item.setData(key, KEY_ROLE)
        item.setData(icon, ICON_ROLE)
        item.setData(text, Qt.ItemDataRole.AccessibleTextRole)
        item.setToolTip(tip or text)
        if icon:
            item.setIcon(make_icon(icon, self._colors.text_primary))
        item.setSizeHint(QSize(0, ITEM_HEIGHT))
        if not enabled:
            item.setFlags(Qt.ItemFlag.NoItemFlags)
        self._model.appendRow(item)
        if count is not None:
            self.set_count(self._model.rowCount() - 1, count)

    def count(self) -> int:
        return self._model.rowCount()

    def text(self, row: int) -> str:
        return self._model.item(row).text()

    def set_text(self, row: int, text: str, tip: str) -> None:
        item = self._model.item(row)
        if not self._icons_only:
            item.setText(text)
        item.setData(text, Qt.ItemDataRole.AccessibleTextRole)
        item.setToolTip(tip)

    def key(self, row: int) -> str:
        return str(self._model.item(row).data(KEY_ROLE) or "")

    def row_of(self, key: str) -> int:
        wanted = key.casefold()
        return next((r for r in range(self.count()) if self.key(r).casefold() == wanted), -1)

    def set_count(self, row: int, count: int) -> None:
        item = self._model.item(row)
        if not self._icons_only:
            item.setData(str(count), COUNT_ROLE)
        item.setData(str(count), Qt.ItemDataRole.AccessibleDescriptionRole)

    def count_of(self, key: str) -> int:
        row = self.row_of(key)
        return int(self._model.item(row).data(Qt.ItemDataRole.AccessibleDescriptionRole) or 0) if row >= 0 else 0

    def fit_to_rows(self) -> None:
        self.setFixedHeight(max(1, self.count()) * ROW_HEIGHT + 2 * self.frameWidth())

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        for row in range(self.count()):
            item = self._model.item(row)
            if item.data(ICON_ROLE):
                item.setIcon(make_icon(item.data(ICON_ROLE), colors.text_primary))

    def set_glass(self, colors: ThemeColors) -> None:
        self._underlay = QColor(colors.glass_window) if colors.is_glass else None
        self.viewport().update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._underlay is not None:
            # 半透明視窗上，FluentQt 的清單會先把自己的範圍清成全透明，要把視窗底色補回文字底下
            painter = QPainter(self.viewport())
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
            painter.fillRect(event.rect(), self._underlay)
            painter.end()
        if self._drop_row >= 0:
            box = QRectF(self.visualRect(self._model.index(self._drop_row, 0))).adjusted(5, 3, -5, -3)
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(self._colors.accent), 2))
            painter.drawRoundedRect(box, 5, 5)
            painter.end()

    # ---- 把課程拖進來 ----
    def accept_courses(self, can_drop: Callable[[str], bool]) -> None:
        self._can_drop = can_drop
        self.setAcceptDrops(True)

    def _set_drop_row(self, row: int) -> None:
        if row != self._drop_row:
            old, self._drop_row = self._drop_row, row
            self.viewport().update()
            for changed in (old, row):
                motion.soften(self.viewport(), part=self.visualRect(self._model.index(changed, 0)))

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        self.dragMoveEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        index = self.indexAt(event.position().toPoint())
        ok = (
            self._can_drop is not None and event.mimeData().hasFormat(MIME_COURSES)
            and index.isValid() and self._can_drop(self.key(index.row()))
        )
        self._set_drop_row(index.row() if ok else -1)
        if ok:
            event.acceptProposedAction()
        elif event.mimeData().hasFormat(MIME_COURSES):
            # 進入事件一定要接受，之後移到可以放的項目才收得到移動事件
            event.setDropAction(Qt.DropAction.IgnoreAction)
            event.setAccepted(event.type() == event.Type.DragEnter)
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._set_drop_row(-1)

    def dropEvent(self, event) -> None:  # noqa: N802
        row = self._drop_row
        self._set_drop_row(-1)
        if row < 0:
            event.ignore()
            return
        event.acceptProposedAction()
        self.courses_dropped.emit(self.key(row), dragged_ids(event.mimeData()))

    # ---- 選取 ----
    def is_selected(self, row: int) -> bool:
        return self.selectionModel().isSelected(self._model.index(row, 0))

    def set_selected(self, row: int, selected: bool = True) -> None:
        index = self._model.index(row, 0)
        flag = QItemSelectionModel.SelectionFlag
        if QAbstractItemView.selectionMode(self) == QAbstractItemView.SelectionMode.SingleSelection:
            self.selectionModel().setCurrentIndex(index, flag.ClearAndSelect if selected else flag.Deselect)
        else:
            self.selectionModel().select(index, flag.Select if selected else flag.Deselect)

    def selected_keys(self) -> list[str]:
        return [self.key(r) for r in range(self.count()) if self.is_selected(r)]


class _Section(motion.Appears, QWidget):
    """標題可點擊收合的區段。"""

    toggled = Signal(bool)

    def __init__(self, key: str, title: str, body: QWidget, parent=None, trailing: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.body = body
        self._expanded = True
        self.moving = lambda: motion.changing(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.header = Button(title, self)
        self.header.setFluentStyle(ButtonStyle.Subtle)
        self.header.setFluentSize(fluent.Button.ButtonSize.Small)
        self.header.setFluentLayout(fluent.Button.ButtonLayout.IconAfter)
        self.header.setFontRole(Role.Caption)
        self.header.setTextColorRole(fluent.Button.TextColorRole.Secondary)
        self.header.clicked.connect(lambda: self.set_expanded(not self._expanded))
        self._sync_header()
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.header)
        top.addStretch(1)
        if trailing is not None:
            top.addWidget(trailing)
        lay.addLayout(top)
        lay.addWidget(body)

    def _sync_header(self) -> None:
        icons = fluent.Icons
        self.header.setIconGlyph(icons.ChevronUpMed if self._expanded else icons.ChevronDownMed, 10)
        self.header.setAccessibleDescription(S.nav_section_expanded if self._expanded else S.nav_section_collapsed)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self.moving()
        self._sync_header()
        self.body.setVisible(expanded)
        self.toggled.emit(expanded)


class SidebarPanel(QWidget):
    """主視窗左側導覽欄。"""

    quick_view_changed = Signal(str)
    media_label_changed = Signal(str)
    tags_changed = Signal()
    settings_requested = Signal()
    collapse_requested = Signal(bool)  # True = 收合成圖示窄列
    stats_requested = Signal()
    folder_changed = Signal(object)  # 資料夾編號，None = 不限
    folder_add_requested = Signal()
    folder_rename_requested = Signal(int)
    folder_delete_requested = Signal(int)
    folder_move_requested = Signal(int, int)  # 編號, 往上 -1／往下 1
    courses_filed = Signal(int, list)  # 資料夾編號, 課程編號
    courses_trashed = Signal(list)
    cloud_sign_in_requested = Signal()
    cloud_cancel_requested = Signal()
    cloud_folder_changed = Signal(str)  # 雲端資料夾編號，空白 = 不限
    cloud_action_requested = Signal(str, str)  # 操作, 雲端資料夾編號（空白 = 最外層）
    courses_to_cloud = Signal(str, list)  # 雲端資料夾編號, 課程編號

    MIN_WIDTH = 200
    MAX_WIDTH = 320
    COMPACT_WIDTH = 52
    DRAG_EDGE = 16  # 拖到離上下邊緣這麼近時自動捲動；不到半列，停在最後一列上時才不會捲走
    DRAG_BEYOND = 40  # 稍微超出邊緣也算
    DRAG_PAUSE = 250  # 毫秒；停這麼久才開始捲，只是經過時不會動
    DRAG_STEP = 5

    def __init__(self, colors: ThemeColors = LIGHT_COLORS, parent=None) -> None:
        super().__init__(parent)
        self._suppress = False
        self._compact = False
        self._colors = colors
        self._cloud_state = ""
        self._shown: dict[str, tuple] = {}
        self._cloud_writable: set[str] = set()
        self.checked_count: Callable[[], int] = lambda: 0  # 主視窗勾選了幾門課
        self._drag_way = 0  # 拖曳時往哪個方向捲：-1 往上、1 往下
        self._drag_since = 0.0
        self._drag_timer = QTimer(self)
        self._drag_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._drag_timer.setInterval(16)
        self._drag_timer.timeout.connect(
            lambda: self.scroll_for_drag(self.scroll.viewport().mapFromGlobal(QCursor.pos()))
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.full = QWidget(self)
        self.rail = QWidget(self)
        outer.addWidget(self.full)
        outer.addWidget(self.rail)
        self._build_full()
        self._build_rail()
        self._lists = (self.quick_list, self.folder_list, self.cloud_list, self.media_list, self.tag_list, self.rail_list)
        self._sections = (
            self.section_quick, self.section_folders, self.section_cloud, self.section_media, self.section_tags,
            self.section_stats,
        )
        self.quick_list.set_selected(0)
        self.quick_list.changed.connect(self._on_quick_changed)
        self.folder_list.changed.connect(self._on_folder_changed)
        self.media_list.changed.connect(self._on_media_changed)
        self.cloud_list.changed.connect(self._on_cloud_changed)
        self.cloud_list.accept_courses(self._can_drop_on_cloud)
        self.cloud_list.courses_dropped.connect(self.courses_to_cloud)
        for nav in (self.quick_list, self.rail_list):
            nav.accept_courses(lambda key: key == QUICK_VIEW_TRASH and self.current_quick_view() != QUICK_VIEW_TRASH)
            nav.courses_dropped.connect(lambda _key, ids: self.courses_trashed.emit(ids))
        self.folder_list.accept_courses(
            lambda key: key not in ("", str(FOLDER_NONE)) and self.current_quick_view() != QUICK_VIEW_TRASH
        )
        self.folder_list.courses_dropped.connect(lambda key, ids: self.courses_filed.emit(int(key), ids))
        self.tag_list.changed.connect(self._on_tags_changed)
        self.rail_list.changed.connect(self._on_rail_changed)
        self._sync_rail()
        self.set_colors(colors)
        self.rail.hide()
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setMaximumWidth(self.MAX_WIDTH)

    # ---- 拖曳時捲動 ----
    def set_dragging(self, dragging: bool) -> None:
        """拖著課程靠近側欄的上下邊緣時自動捲動，下面的資料夾才放得到。"""
        self._drag_way = 0
        if dragging:
            self._drag_timer.start()
        else:
            self._drag_timer.stop()

    def scroll_for_drag(self, pos: QPoint) -> None:
        """pos：滑鼠在側欄捲動區裡的位置。一靠近就捲的話，要放的資料夾會從滑鼠底下跑掉。"""
        area, way = self.scroll.viewport().rect(), 0
        if 0 <= pos.x() < area.width():
            if -self.DRAG_BEYOND <= pos.y() < self.DRAG_EDGE:
                way = -1
            elif area.height() - self.DRAG_EDGE <= pos.y() < area.height() + self.DRAG_BEYOND:
                way = 1
        if way != self._drag_way:
            self._drag_way, self._drag_since = way, time.perf_counter()
        if way and time.perf_counter() - self._drag_since >= self.DRAG_PAUSE / 1000:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + way * self.DRAG_STEP)

    def _build_full(self) -> None:
        root = QVBoxLayout(self.full)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        self.scroll = scroll = ClearScroll(self.full)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget(scroll)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(12)

        # 1. 快速檢視
        self.quick_list = NavList(host, name=S.nav_section_quick)
        for key, label_attr, tip_attr in QUICK_VIEW_ITEMS:
            self.quick_list.add(
                getattr(S, label_attr), key, QUICK_ICONS[key], count=None if key == QUICK_VIEW_BROWSER else 0,
                tip=getattr(S, tip_attr) if tip_attr else "",
            )
        self.quick_list.fit_to_rows()
        self.btn_collapse = button(
            "", host, icon="collapse", style=ButtonStyle.Subtle, small=True, tip=S.nav_collapse,
            on_click=lambda: self.collapse_requested.emit(True),
        )
        self.section_quick = _Section(
            SECTION_QUICK, S.nav_section_quick, self.quick_list, host, trailing=self.btn_collapse
        )
        lay.addWidget(self.section_quick)

        # 2. 使用者自己建立的資料夾
        folder_body = QWidget(host)
        folder_lay = QVBoxLayout(folder_body)
        folder_lay.setContentsMargins(0, 0, 0, 0)
        self.folder_list = NavList(folder_body, name=S.nav_section_folders)
        self.folder_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.folder_list.customContextMenuRequested.connect(self._popup_folder_actions)
        folder_lay.addWidget(self.folder_list)
        self.lbl_folders_empty = label(S.nav_folders_empty, folder_body, Role.Caption, secondary=True, wrap=True)
        self.lbl_folders_empty.setContentsMargins(12, 2, 4, 4)
        folder_lay.addWidget(self.lbl_folders_empty)
        self.btn_add_folder = button(
            "", host, icon="add", style=ButtonStyle.Subtle, small=True, tip=S.folder_new_title,
            on_click=self.folder_add_requested.emit,
        )
        self.section_folders = _Section(
            SECTION_FOLDERS, S.nav_section_folders, folder_body, host, trailing=self.btn_add_folder
        )
        lay.addWidget(self.section_folders)

        # 3. Google 雲端硬碟；沒有附上登入代碼的版本整段隱藏
        lay.addWidget(self._build_cloud(host))

        # 4. 歸檔位置（硬碟標籤）
        media_body = QWidget(host)
        media_lay = QVBoxLayout(media_body)
        media_lay.setContentsMargins(0, 0, 0, 0)
        self.media_list = NavList(media_body, name=S.nav_section_media)
        media_lay.addWidget(self.media_list)
        self.lbl_media_empty = label(S.nav_media_empty, media_body, Role.Caption, secondary=True, wrap=True)
        self.lbl_media_empty.setContentsMargins(12, 2, 4, 4)
        media_lay.addWidget(self.lbl_media_empty)
        self.section_media = _Section(SECTION_MEDIA, S.nav_section_media, media_body, host)
        lay.addWidget(self.section_media)

        # 5. 分類標籤（可多選，單擊即可切換，不必按住 Ctrl）
        tags_body = QWidget(host)
        tags_lay = QVBoxLayout(tags_body)
        tags_lay.setContentsMargins(0, 0, 0, 0)
        tags_lay.setSpacing(4)
        self.lbl_tags_hint = label(S.nav_tags_hint, tags_body, Role.Caption, secondary=True, wrap=True)
        self.lbl_tags_hint.setContentsMargins(12, 0, 4, 0)
        tags_lay.addWidget(self.lbl_tags_hint)
        self.btn_clear_tags = button(
            S.sidebar_clear_tags, tags_body, icon="close", style=ButtonStyle.Subtle, small=True,
            on_click=lambda: self.clear_tags(emit=True),
        )
        self.btn_clear_tags.hide()
        tags_lay.addWidget(self.btn_clear_tags, alignment=Qt.AlignmentFlag.AlignLeft)
        self.tag_list = NavList(tags_body, name=S.nav_section_tags, multi=True)
        tags_lay.addWidget(self.tag_list)
        self.section_tags = _Section(SECTION_TAGS, S.nav_section_tags, tags_body, host)
        lay.addWidget(self.section_tags)

        lay.addStretch(1)
        scroll.setWidget(host)
        motion.stage(scroll)
        root.addWidget(scroll, 1)
        self.btn_settings = button(
            S.btn_settings, self.full, icon="settings", style=ButtonStyle.Subtle, on_click=self.settings_requested.emit
        )
        row = QVBoxLayout()
        row.setContentsMargins(12, 0, 0, 0)
        row.setSpacing(8)
        # 統計摘要固定在下方，捲動導覽時也看得到
        self.stats_summary = StatsSummary(self.full)
        self.stats_summary.clicked.connect(self.stats_requested)
        self.btn_stats = button(
            "", self.full, icon="stats", style=ButtonStyle.Subtle, small=True, tip=S.stats_open,
            on_click=self.stats_requested.emit,
        )
        self.section_stats = _Section(
            SECTION_STATS, S.stats_title, self.stats_summary, self.full, trailing=self.btn_stats
        )
        row.addWidget(self.section_stats)
        row.addWidget(self.btn_settings, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addLayout(row)
        motion.stage(self.full)
        # 這一段往上展開，過場的範圍要包含上面的導覽
        self.section_stats.moving = self._stats_moving

    def _build_cloud(self, host: QWidget) -> _Section:
        body = QWidget(host)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.lbl_cloud = label("", body, Role.Caption, secondary=True, wrap=True)
        self.lbl_cloud.setContentsMargins(12, 2, 4, 2)
        lay.addWidget(self.lbl_cloud)
        self.btn_cloud_sign_in = button(
            S.cloud_sign_in, body, icon="cloud", small=True, on_click=self.cloud_sign_in_requested.emit
        )
        self.btn_cloud_cancel = button(S.form_btn_cancel, body, small=True, on_click=self.cloud_cancel_requested.emit)
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 4, 4)
        row.addWidget(self.btn_cloud_sign_in)
        row.addWidget(self.btn_cloud_cancel)
        row.addStretch(1)
        lay.addLayout(row)
        self.cloud_list = NavList(body, name=S.nav_section_cloud)
        self.cloud_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cloud_list.customContextMenuRequested.connect(self._popup_cloud_actions)
        lay.addWidget(self.cloud_list)
        self.btn_add_cloud = button(
            "", host, icon="add", style=ButtonStyle.Subtle, small=True, tip=S.cloud_add_tip,
            on_click=lambda: self._popup(self.btn_add_cloud, lambda m: self._fill_cloud_actions(m, "")),
        )
        self.section_cloud = _Section(SECTION_CLOUD, S.nav_section_cloud, body, host, trailing=self.btn_add_cloud)
        self.section_cloud.hide()
        return self.section_cloud

    def _build_rail(self) -> None:
        lay = QVBoxLayout(self.rail)
        lay.setContentsMargins(6, 0, 0, 0)
        lay.setSpacing(6)
        self.rail_expand = button(
            "", self.rail, icon="expand", style=ButtonStyle.Subtle, tip=S.nav_expand,
            on_click=lambda: self.collapse_requested.emit(False),
        )
        lay.addWidget(self.rail_expand)
        # 視窗比較矮時放不下全部的圖示，中間這段可以捲動，統計與設定固定在下面
        self.rail_scroll = scroll = ClearScroll(self.rail)
        scroll.setHorizontalScrollMode(ClearScroll.ScrollMode.Disabled)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        host = QWidget(scroll)
        middle = QVBoxLayout(host)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(6)
        scroll.setWidget(host)
        self.rail_list = NavList(host, name=S.nav_section_quick, icons_only=True)
        for key, label_attr, _tip in QUICK_VIEW_ITEMS:
            self.rail_list.add(getattr(S, label_attr), key, QUICK_ICONS[key], count=0)
        self.rail_list.fit_to_rows()
        middle.addWidget(self.rail_list)
        subtle = ButtonStyle.Subtle
        self.rail_folders = button(
            "", host, icon="folder", style=subtle, tip=S.nav_section_folders, on_click=self._popup_folders
        )
        self.rail_cloud = button(
            "", host, icon="cloud_drive", style=subtle, tip=S.nav_section_cloud, on_click=self._popup_cloud
        )
        self.rail_cloud.hide()
        self.rail_media = button(
            "", host, icon="drive", style=subtle, tip=S.nav_section_media, on_click=self._popup_media
        )
        self.rail_tags = button("", host, icon="tag", style=subtle, tip=S.nav_section_tags, on_click=self._popup_tags)
        self.rail_stats = button(
            "", self.rail, icon="stats", style=subtle, tip=S.stats_title, on_click=self.stats_requested.emit
        )
        self.rail_settings = button(
            "", self.rail, icon="settings", style=subtle, tip=S.btn_settings, on_click=self.settings_requested.emit
        )
        for btn in (self.rail_folders, self.rail_cloud, self.rail_media, self.rail_tags):
            middle.addWidget(btn)
        middle.addStretch(1)
        lay.addWidget(scroll, 1)
        lay.addWidget(self.rail_stats)
        lay.addWidget(self.rail_settings)

    # ---- 主題與寬度 ----
    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        for nav in self._lists:
            nav.set_colors(colors)
        tint_icons(self, colors)

    def set_glass(self, colors: ThemeColors) -> None:
        for nav in self._lists:
            nav.set_glass(colors)

    def is_compact(self) -> bool:
        return self._compact

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        had_focus = (self.btn_collapse if compact else self.rail_expand).hasFocus()
        self.full.setVisible(not compact)
        self.rail.setVisible(compact)
        if had_focus:  # 用鍵盤操作時，再按一次就能切回來
            (self.rail_expand if compact else self.btn_collapse).setFocus()
        if compact:
            self.setFixedWidth(self.COMPACT_WIDTH)
        else:
            self.setMinimumWidth(self.MIN_WIDTH)
            self.setMaximumWidth(self.MAX_WIDTH)

    def set_can_expand(self, allowed: bool) -> None:
        """視窗太窄時一律是窄列，不顯示展開按鈕。"""
        self.rail_expand.setVisible(allowed)

    def _popup(self, anchor: QWidget, fill) -> None:
        m = menu(self)
        fill(m)
        m.aboutToHide.connect(m.deleteLater)
        m.popup(anchor.mapToGlobal(anchor.rect().topRight()))

    def _popup_folders(self) -> None:
        def fill(m) -> None:
            for row in range(self.folder_list.count()):
                act = m.addAction(self.folder_list.text(row).replace("&", "&&"))
                act.setCheckable(True)
                act.setChecked(self.folder_list.is_selected(row))
                act.triggered.connect(lambda _c=False, key=self.folder_list.key(row): self._select(self.folder_list, key, True))
            if self.folder_list.count():
                m.addSeparator()
            m.addAction(S.folder_new).triggered.connect(self.folder_add_requested.emit)

        self._popup(self.rail_folders, fill)

    def folder_actions(self, folder_id: int) -> list[tuple[str, Callable[[], None], bool]]:
        """右鍵選單的內容：（文字, 動作, 能不能用）。"""
        folders = [r for r in range(self.folder_list.count()) if self.folder_list.key(r) not in ("", str(FOLDER_NONE))]
        at = folders.index(self.folder_list.row_of(str(folder_id)))
        return [
            (S.folder_rename, lambda: self.folder_rename_requested.emit(folder_id), True),
            (S.folder_up, lambda: self.folder_move_requested.emit(folder_id, -1), at > 0),
            (S.folder_down, lambda: self.folder_move_requested.emit(folder_id, 1), at < len(folders) - 1),
            (S.folder_delete, lambda: self.folder_delete_requested.emit(folder_id), True),
        ]

    def _popup_folder_actions(self, pos: QPoint) -> None:
        index = self.folder_list.indexAt(pos)
        key = self.folder_list.key(index.row()) if index.isValid() else ""
        m = menu(self)
        if key and key != str(FOLDER_NONE):
            for text, action, enabled in self.folder_actions(int(key)):
                act = m.addAction(text)
                act.setEnabled(enabled)
                act.triggered.connect(lambda _c=False, run=action: run())
            m.addSeparator()
        m.addAction(S.folder_new).triggered.connect(self.folder_add_requested.emit)
        m.aboutToHide.connect(m.deleteLater)
        m.popup(self.folder_list.viewport().mapToGlobal(pos))

    def _popup_cloud(self) -> None:
        def fill(m) -> None:
            for row in range(self.cloud_list.count()):
                act = m.addAction(self.cloud_list.text(row).replace("&", "&&"))
                act.setCheckable(True)
                act.setChecked(self.cloud_list.is_selected(row))
                act.triggered.connect(lambda _c=False, key=self.cloud_list.key(row): self.set_cloud_folder(key))
            if self.cloud_list.count():
                m.addSeparator()
            self._fill_cloud_actions(m, "")

        self._popup(self.rail_cloud, fill)

    def cloud_actions(self, folder_id: str) -> list[tuple[str, str, bool]]:
        """右鍵與「＋」選單的內容：（文字, 操作, 能不能用）；空白是分隔線。folder_id 空白代表最外層。"""
        if not folder_id:
            return [
                (S.cloud_new_folder, CLOUD_NEW, True),
                (S.cloud_pick_folders, CLOUD_PICK, True),
                ("", "", True),
                (S.cloud_refresh, CLOUD_REFRESH, True),
                (S.cloud_sign_out, CLOUD_SIGN_OUT, True),
            ]
        can_add, count = folder_id in self._cloud_writable, self.checked_count()
        return [
            (S.cloud_upload_checked.format(count=count), CLOUD_UPLOAD_CHECKED, can_add and count > 0),
            (S.cloud_open_folder, CLOUD_OPEN, True),
            ("", "", True),
            (S.cloud_new_subfolder, CLOUD_NEW, can_add),
            (S.cloud_rename, CLOUD_RENAME, can_add),
            (S.cloud_refresh, CLOUD_REFRESH, True),
        ]

    def _fill_cloud_actions(self, m, folder_id: str) -> None:
        if self._cloud_state == CLOUD_SIGNING_IN:
            m.addAction(S.cloud_signing_in).setEnabled(False)
            m.addAction(S.form_btn_cancel).triggered.connect(lambda: self.cloud_cancel_requested.emit())
            return
        if self._cloud_state == CLOUD_SIGNED_OUT:
            m.addAction(S.cloud_sign_in).triggered.connect(lambda: self.cloud_sign_in_requested.emit())
            return
        for text, action, enabled in self.cloud_actions(folder_id):
            if not action:
                m.addSeparator()
                continue
            act = m.addAction(text)
            act.setEnabled(enabled)
            act.triggered.connect(lambda _c=False, a=action: self.cloud_action_requested.emit(a, folder_id))

    def _popup_cloud_actions(self, pos: QPoint) -> None:
        index = self.cloud_list.indexAt(pos)
        m = menu(self)
        self._fill_cloud_actions(m, self.cloud_list.key(index.row()) if index.isValid() else "")
        m.aboutToHide.connect(m.deleteLater)
        m.popup(self.cloud_list.viewport().mapToGlobal(pos))

    def _popup_media(self) -> None:
        def fill(m) -> None:
            if not self.media_list.count():
                m.addAction(S.nav_media_empty).setEnabled(False)
            for row in range(self.media_list.count()):
                act = m.addAction(self.media_list.text(row).replace("&", "&&"))
                act.setCheckable(True)
                act.setChecked(self.media_list.is_selected(row))
                act.triggered.connect(lambda _c=False, key=self.media_list.key(row): self.set_media_label(key))

        self._popup(self.rail_media, fill)

    def _popup_tags(self) -> None:
        def fill(m) -> None:
            for row in range(self.tag_list.count()):
                act = m.addAction(self.tag_list.text(row).replace("&", "&&"))
                if not self.tag_list.key(row):
                    act.setEnabled(False)
                    continue
                act.setCheckable(True)
                act.setChecked(self.tag_list.is_selected(row))
                act.triggered.connect(lambda checked, r=row: self.tag_list.set_selected(r, checked))

        self._popup(self.rail_tags, fill)

    def _sync_rail(self) -> None:
        """窄列的選取狀態跟著完整導覽走；有篩選時圖示按鈕改用標準樣式提示。"""
        row = self.rail_list.row_of(self.current_quick_view())
        if row >= 0 and not self.rail_list.is_selected(row):
            suppress, self._suppress = self._suppress, True
            try:
                self.rail_list.set_selected(row)
            finally:
                self._suppress = suppress
        for btn, active in (
            (self.rail_folders, self.current_folder() is not None),
            (self.rail_cloud, self.current_cloud_folder()),
            (self.rail_media, self.current_media_label()),
            (self.rail_tags, self.selected_tags()),
        ):
            btn.setFluentStyle(ButtonStyle.Standard if active else ButtonStyle.Subtle)
            tint_icons(btn, self._colors)
            motion.soften(btn)

    def _on_rail_changed(self) -> None:
        if self._suppress:
            return
        keys = self.rail_list.selected_keys()
        self.set_quick_view(keys[0] if keys else QUICK_VIEW_ALL)
        self._sync_rail()

    # ---- 快速檢視 ----
    def current_quick_view(self) -> str:
        keys = self.quick_list.selected_keys()
        return keys[0] if keys else QUICK_VIEW_ALL

    def set_quick_view(self, key: str, *, emit: bool = True) -> None:
        self._select(self.quick_list, key, emit)

    def _select(self, nav: NavList, key: str, emit: bool) -> None:
        row = nav.row_of(key)
        if row < 0:
            return
        suppress, self._suppress = self._suppress, not emit
        try:
            nav.set_selected(row)
        finally:
            self._suppress = suppress
        self._sync_rail()

    def quick_name(self, key: str) -> str:
        return self.quick_list.text(self.quick_list.row_of(key))

    def set_quick_names(self, names: dict[str, str]) -> None:
        """使用者自己取的名稱；沒有取名的用預設文字。"""
        motion.changing(self.section_quick)
        for key, label_attr, tip_attr in QUICK_VIEW_ITEMS:
            text = names.get(key) or getattr(S, label_attr)
            for nav in (self.quick_list, self.rail_list):
                tip = getattr(S, tip_attr) if tip_attr and nav is self.quick_list else text
                nav.set_text(nav.row_of(key), text, tip)

    def _stats_moving(self) -> None:
        above_settings = QRect(0, 0, self.full.width(), self.btn_settings.y())
        motion.changing(self.section_stats, area=self.full, part=above_settings)

    def update_stats(self, stats: QuickStats) -> None:
        self._stats_moving()
        self.stats_summary.set_stats(stats)

    def update_quick_counts(self, counts: QuickViewCounts) -> None:
        motion.changing(self.section_quick)
        for nav in (self.quick_list, self.rail_list):
            for row in range(nav.count()):
                if nav.key(row) != QUICK_VIEW_BROWSER:  # 找課程沒有數量
                    nav.set_count(row, int(getattr(counts, nav.key(row), 0)))

    def quick_count(self, key: str) -> int:
        return self.quick_list.count_of(key)

    def _on_quick_changed(self) -> None:
        if not self.quick_list.selected_keys():
            # 永遠保持一項選中；取消選取時回到「全部課程」
            self.set_quick_view(QUICK_VIEW_ALL, emit=not self._suppress)
            return
        self._sync_rail()
        if not self._suppress:
            self.quick_view_changed.emit(self.current_quick_view())

    # ---- 我的資料夾 ----
    def current_folder(self) -> int | None:
        """選取的資料夾編號；None = 不限，FOLDER_NONE = 還沒放進任何資料夾。"""
        keys = self.folder_list.selected_keys()
        return int(keys[0]) if keys and keys[0] else None

    def set_folder(self, folder_id: int | None, *, emit: bool = True) -> None:
        self._select(self.folder_list, "" if folder_id is None else str(folder_id), emit)

    def folder_name(self, folder_id: int) -> str:
        row = self.folder_list.row_of(str(folder_id))
        return self.folder_list.text(row) if row >= 0 else ""

    def _same(self, section: str, *content: object) -> bool:
        """和上次一樣就不必重建那一段；每次重新整理都會呼叫，大部分的區段其實沒有變。"""
        if self._shown.get(section) == content:
            return True
        self._shown[section] = content
        return False

    def update_folders(self, folders: list[Folder], total: int, unfiled: int) -> None:
        if self._same("folders", tuple(folders), total, unfiled):
            return
        motion.changing(self.section_folders)
        current = self.current_folder()
        self._suppress = True
        try:
            self.folder_list.clear()
            if folders:
                self.folder_list.add(S.nav_folders_all, "", "library", count=total)
                for folder in folders:
                    self.folder_list.add(folder.name, str(folder.id), "folder", count=folder.count)
                self.folder_list.add(S.nav_folders_none, str(FOLDER_NONE), "unfiled", count=unfiled)
                wanted = "" if current is None else str(current)
                self.folder_list.set_selected(max(0, self.folder_list.row_of(wanted)))
        finally:
            self._suppress = False
        self.folder_list.setVisible(bool(folders))
        self.lbl_folders_empty.setVisible(not folders)
        self.folder_list.fit_to_rows()
        self._sync_rail()
        # 原本選的資料夾已不存在 → 通知主視窗改回不限
        if current is not None and self.current_folder() is None:
            self.folder_changed.emit(None)

    def _on_folder_changed(self) -> None:
        if self._suppress:
            return
        if not self.folder_list.selected_keys() and self.folder_list.count():
            self.set_folder(None, emit=False)
        self._sync_rail()
        self.folder_changed.emit(self.current_folder())

    # ---- Google 雲端硬碟 ----
    def current_cloud_folder(self) -> str:
        """選取的雲端資料夾編號；空白 = 不限。"""
        keys = self.cloud_list.selected_keys()
        return keys[0] if keys else ""

    def set_cloud_folder(self, folder_id: str, *, emit: bool = True) -> None:
        self._select(self.cloud_list, folder_id, emit)

    def show_cloud(self) -> None:
        """登入後把雲端區段展開並捲到看得到的位置。"""
        self.section_cloud.set_expanded(True)
        bar = self.scroll.verticalScrollBar()
        QTimer.singleShot(50, self, lambda: motion.glide(bar, self.section_cloud.y() - bar.value()))

    def _can_drop_on_cloud(self, folder_id: str) -> bool:
        return folder_id in self._cloud_writable and self.current_quick_view() != QUICK_VIEW_TRASH

    def update_cloud(self, state: str, rows: list[tuple[FolderRow, int]], hint: str = "") -> None:
        """rows：（資料夾, 已上傳到這裡的課程數）；hint 是登入中、連不上等情況的說明。"""
        facts = tuple((r.folder.id, r.folder.name, r.folder.can_add, r.depth, r.path, count) for r, count in rows)
        if self._same("cloud", state, facts, hint):
            return
        motion.changing(self.section_cloud)
        self._cloud_state = state
        self._cloud_writable = {row.folder.id for row, _count in rows if row.folder.can_add}
        current = self.current_cloud_folder()
        self._suppress = True
        try:
            self.cloud_list.clear()
            if rows:
                self.cloud_list.add(S.cloud_all, "", "cloud_drive", tip=S.cloud_all_tip)
                for row, count in rows:
                    tip = S.cloud_folder_tip if row.folder.can_add else S.cloud_folder_tip_readonly
                    self.cloud_list.add(
                        indented(row.folder.name, row.depth), row.folder.id, "folder", count=count,
                        tip=tip.format(path=row.path),
                    )
                self.cloud_list.set_selected(max(0, self.cloud_list.row_of(current)))
        finally:
            self._suppress = False
        signed_out = state == CLOUD_SIGNED_OUT
        if signed_out and not hint:
            hint = S.cloud_sign_in_hint
        self.lbl_cloud.setText(hint)
        self.lbl_cloud.setVisible(bool(hint))
        self.btn_cloud_sign_in.setVisible(signed_out)
        self.btn_cloud_cancel.setVisible(state == CLOUD_SIGNING_IN)
        self.btn_add_cloud.setVisible(state == CLOUD_READY)
        self.cloud_list.setVisible(bool(rows))
        self.cloud_list.fit_to_rows()
        self.section_cloud.show()
        self.rail_cloud.show()
        self._sync_rail()
        # 原本選的資料夾已不存在 → 通知主視窗改回不限
        if current and not self.current_cloud_folder():
            self.cloud_folder_changed.emit("")

    def _on_cloud_changed(self) -> None:
        if self._suppress:
            return
        if not self.cloud_list.selected_keys() and self.cloud_list.count():
            self.set_cloud_folder("", emit=False)
        self._sync_rail()
        self.cloud_folder_changed.emit(self.current_cloud_folder())

    # ---- 歸檔位置 ----
    def current_media_label(self) -> str:
        keys = self.media_list.selected_keys()
        return keys[0] if keys else ""

    def set_media_label(self, media_label: str, *, emit: bool = True) -> None:
        self._select(self.media_list, media_label, emit)

    def update_media_labels(self, labels: list[TagCount], total: int) -> None:
        if self._same("media", tuple(labels), total):
            return
        motion.changing(self.section_media)
        current = self.current_media_label()
        self._suppress = True
        try:
            self.media_list.clear()
            if labels:
                self.media_list.add(S.nav_media_all, "", "drive", count=total)
                for tc in labels:
                    self.media_list.add(tc.name, tc.name, "drive", count=tc.count)
                self.media_list.set_selected(max(0, self.media_list.row_of(current)))
        finally:
            self._suppress = False
        self.media_list.setVisible(bool(labels))
        self.lbl_media_empty.setVisible(not labels)
        self.media_list.fit_to_rows()
        self._sync_rail()
        # 原本選的標籤已不存在 → 通知主視窗改回全部位置
        if current and self.current_media_label() == "":
            self.media_label_changed.emit("")

    def _on_media_changed(self) -> None:
        if self._suppress:
            return
        if not self.media_list.selected_keys() and self.media_list.count():
            self.set_media_label("", emit=False)
        self._sync_rail()
        self.media_label_changed.emit(self.current_media_label())

    # ---- 分類標籤 ----
    def selected_tags(self) -> list[str]:
        return [key for key in self.tag_list.selected_keys() if key]

    def select_tag(self, name: str, selected: bool = True) -> None:
        row = self.tag_list.row_of(name)
        if row >= 0:
            self.tag_list.set_selected(row, selected)

    def update_tags(self, tag_counts: list[TagCount]) -> None:
        if self._same("tags", tuple(tag_counts)):
            return
        motion.changing(self.section_tags)
        previously = {t.casefold() for t in self.selected_tags()}
        self._suppress = True
        try:
            self.tag_list.clear()
            for tc in tag_counts:
                self.tag_list.add(tc.name, tc.name, "tag", count=tc.count)
                if tc.name.casefold() in previously:
                    self.tag_list.set_selected(self.tag_list.count() - 1)
            if not tag_counts:
                self.tag_list.add(S.sidebar_no_tags, "", "", enabled=False)
        finally:
            self._suppress = False
        self.tag_list.fit_to_rows()
        self._sync_tags()

    def clear_tags(self, *, emit: bool = False) -> None:
        self._suppress = True
        try:
            self.tag_list.clearSelection()
        finally:
            self._suppress = False
        self._sync_tags()
        if emit:
            self.tags_changed.emit()

    def _sync_tags(self) -> None:
        self.btn_clear_tags.setVisible(bool(self.selected_tags()))
        self._sync_rail()

    def _on_tags_changed(self) -> None:
        if self._suppress:
            return
        self._sync_tags()
        self.tags_changed.emit()

    # ---- 區段收合狀態 ----
    def collapsed_sections(self) -> list[str]:
        return [sec.key for sec in self._sections if not sec.is_expanded()]

    def set_collapsed_sections(self, keys: list[str] | None) -> None:
        wanted = set(keys or [])
        for sec in self._sections:
            sec.set_expanded(sec.key not in wanted)
