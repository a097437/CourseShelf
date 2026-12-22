"""保存流程看板：五欄由左到右是保存的順序，把課程拖到另一欄就會改下載狀態。

看板只負責顯示與操作，資料一律來自主視窗的 `CourseListModel`；目前選取哪一門課也由主視窗決定。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import fluentqt as fluent
from PySide6.QtCore import QAbstractListModel, QModelIndex, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.models import Course, DownloadStatus, format_size_bytes, status_after_hdd_archive
from courseshelf.ui.course_delegate import (
    ACTION_NEXT_STEP,
    CourseItemDelegate,
    attention_pill_for,
    hover_actions_for,
    status_badge_for,
    wrap_two_lines,
)
from courseshelf.ui.course_drag import MIME_COURSES, dragged_ids
from courseshelf.ui.course_list import CourseListView
from courseshelf.ui.course_model import CourseListModel
from courseshelf.ui.fluent import ButtonStyle, ClearScroll, Role, button, label, paint_chip, tint_icons
from courseshelf.ui.icons import draw_icon
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors, Tone


@dataclass(frozen=True)
class Lane:
    """一欄包含哪些下載狀態；拖進來的課程會改成第一個。"""

    icon: str
    statuses: tuple[str, ...]


LANES = (
    Lane("download", (DownloadStatus.NOT_DOWNLOADED.value, DownloadStatus.DOWNLOADING.value)),
    Lane("extract", (DownloadStatus.PENDING_EXTRACT.value,)),
    Lane("upload", (DownloadStatus.PENDING_UPLOAD.value,)),
    Lane("cloud", (DownloadStatus.UPLOADED_CLOUD.value,)),
    Lane("drive", (DownloadStatus.ARCHIVED_HDD.value, DownloadStatus.DUAL_BACKUP.value)),
)
ARCHIVE_LANE = len(LANES) - 1
_LANE_OF = {status: n for n, lane in enumerate(LANES) for status in lane.statuses}


def lane_names() -> tuple[str, ...]:
    return (
        S.board_lane_download, S.dl_short_pending_extract, S.dl_short_pending_upload,
        S.dl_short_uploaded_cloud, S.dl_short_archived_hdd,
    )


def lane_of(course: Course) -> int:
    return _LANE_OF.get(course.download_status, 0)


def status_for_lane(lane: int, current: str) -> str:
    """課程移到這一欄之後的下載狀態；已經在這一欄就不變。"""
    if current in LANES[lane].statuses:
        return current
    if lane == ARCHIVE_LANE:  # 雲端已經有一份的，再存到硬碟就是雙備份
        return status_after_hdd_archive(current)
    return LANES[lane].statuses[0]


class LaneModel(QAbstractListModel):
    """一欄的課程：只記得是來源的第幾列，內容都向來源要。"""

    def __init__(self, source: CourseListModel, parent: QWidget) -> None:
        super().__init__(parent)
        self._source = source
        self._rows: list[int] = []
        self._row_by_id: dict[int, int] = {}

    def set_rows(self, rows: list[int], ids: list[int]) -> None:
        self.beginResetModel()
        self._rows = rows
        self._row_by_id = {course_id: n for n, course_id in enumerate(ids)}
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self._rows)

    def _source_index(self, index: QModelIndex) -> QModelIndex:
        ok = index.isValid() and index.row() < len(self._rows)
        return self._source.index(self._rows[index.row()], 0) if ok else QModelIndex()

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        return self._source.data(self._source_index(index), role)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        return flags | Qt.ItemFlag.ItemIsDragEnabled if index.isValid() else flags

    def course_at(self, index: QModelIndex) -> Course | None:
        return self._source.course_at(self._source_index(index))

    def toggle_checked(self, course_id: int | None) -> bool:
        return self._source.toggle_checked(course_id)

    def find_row_by_id(self, course_id: int) -> int:
        return self._row_by_id.get(course_id, -1)


class BoardDelegate(CourseItemDelegate):
    """看板的小卡片：左邊小封面，右邊課名與講師，下面是大小與需要注意的事。"""

    CARD_MARGIN = 4
    CARD_PAD = 9
    COVER = 46

    def sizeHint(self, option: QStyleOptionViewItem, _index: QModelIndex) -> QSize:  # noqa: N802
        text = 2 * self._title_fm.height() + 2 + self._caption_fm.height()
        height = max(self.COVER, text) + 7 + self._pill_height() + 2 * (self.CARD_MARGIN + self.CARD_PAD)
        view = option.widget
        return QSize(view.viewport().width() if view is not None else 200, height)

    def thumb_rect(self, outer: QRect) -> QRectF:
        card = self._card_rect(outer)
        return QRectF(card.left() + self.CARD_PAD, card.top() + self.CARD_PAD, self.COVER, self.COVER)

    def actions_for(self, course: Course) -> list[str]:
        first = [ACTION_NEXT_STEP] if lane_of(course) < ARCHIVE_LANE else []
        return first + hover_actions_for(course)

    def action_tip(self, action: str, course: Course) -> str:
        if action == ACTION_NEXT_STEP:
            return S.qa_next_step.format(lane=lane_names()[lane_of(course) + 1])
        return super().action_tip(action, course)

    def _actions_origin(self, outer: QRect) -> tuple[int, int]:
        card = self._card_rect(outer)
        return int(card.right()) - 6, int(card.bottom()) - 6 - self.ACTION_SIZE

    @staticmethod
    def pill_for(course: Course, expiry, percent: int | None) -> tuple[str, Tone, str] | None:
        """欄名已經說明狀態，這裡只寫欄名看不出來的事。"""
        pill = attention_pill_for(course, expiry, percent)
        if pill is None and course.download_status in (
            DownloadStatus.DOWNLOADING.value, DownloadStatus.DUAL_BACKUP.value,
        ):
            pill = *status_badge_for(course), ""
        if pill is None and course.folder_has_archives:
            pill = S.card_folder_archives, Tone.NEUTRAL, ""
        if pill is None and lane_of(course) == ARCHIVE_LANE and course.archive_media_label.strip():
            pill = course.archive_media_label.strip(), Tone.NEUTRAL, "drive"
        return pill

    def _paint_grid_card(self, painter, outer_rect, course, _site_label, state, expiry, _info) -> None:
        c = self._colors
        card = self._card_rect(outer_rect)
        self._paint_card_frame(painter, card, state)
        thumb = self.thumb_rect(outer_rect)
        self._paint_rounded_cover(painter, thumb, course, radius=5, font_pt=10)

        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        tfm, cfm = self._title_fm, self._caption_fm
        left = int(thumb.right()) + 9
        width = int(card.right()) - self.CARD_PAD - left
        y = int(thumb.top()) - 2
        painter.setFont(self._title_font)
        painter.setPen(QColor(c.text_primary))
        for n, line in enumerate(wrap_two_lines(course.title, tfm, width)):
            painter.drawText(QRect(left, y + n * tfm.height(), width, tfm.height()), align, line)
        y += 2 * tfm.height() + 2
        painter.setFont(self._caption_font)
        painter.setPen(QColor(c.text_secondary))
        name = course.instructor.strip() or S.card_no_instructor
        painter.drawText(
            QRect(left, y, width, cfm.height()), align, cfm.elidedText(name, Qt.TextElideMode.ElideRight, width)
        )

        height = self._pill_height()
        x, room = int(thumb.left()), int(card.width()) - 2 * self.CARD_PAD
        top = int(card.bottom()) - self.CARD_PAD - height
        percent = self.upload_percent(course)
        if pill := self.pill_for(course, expiry, percent):
            text, tone, icon = pill
            wide = min(room, cfm.horizontalAdvance(text) + (34 if icon else 18))
            paint_chip(painter, QRectF(x, top, wide, height), text, c, tone, icon)
            x, room = x + wide + 8, room - wide - 8
        if course.folder_size_bytes and room > 30:
            painter.setPen(QColor(c.text_secondary))
            size = cfm.elidedText(format_size_bytes(course.folder_size_bytes), Qt.TextElideMode.ElideRight, room)
            painter.drawText(QRect(x, top, room, height), align, size)


class _LaneList(CourseListView):
    """一欄裡的課程；左右鍵換到隔壁欄。"""

    lane_step = Signal(int)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
            self.lane_step.emit(step)
            event.accept()
            return
        super().keyPressEvent(event)


class _LaneHeader(QWidget):
    """欄名、數量、這一欄佔的比例，以及下一步要做什麼。"""

    PAD = 12

    def __init__(self, icon: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._icon, self._name, self._hint = icon, "", ""
        self._count, self._share = 0, 0.0
        self.colors: ThemeColors = LIGHT_COLORS
        role = fluent.FontRole
        self._strong, self._big, self._small = (
            fluent.font_for_role(r) for r in (role.BodyStrong, role.Subtitle, role.Caption)
        )
        self._top = QFontMetrics(self._big).height()
        self.setFixedHeight(10 + self._top + 6 + 4 + 7 + QFontMetrics(self._small).height() + 6)

    def set_content(self, name: str, count: int, share: float, hint: str) -> None:
        self._name, self._count, self._share, self._hint = name, count, share, hint
        tip = S.board_lane_tip.format(name=name, count=count, percent=round(share * 100))
        self.setAccessibleName(tip)
        self.setToolTip(f"{tip}\n{hint}")
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        c, left, right = self.colors, self.PAD, self.width() - self.PAD
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        row = QRectF(left, 10, right - left, self._top)
        draw_icon(painter, self._icon, QRectF(left, row.center().y() - 8, 16, 16), QColor(c.text_accent))
        number = str(self._count)
        number_w = QFontMetrics(self._big).horizontalAdvance(number)
        painter.setPen(QColor(c.text_primary))
        painter.setFont(self._big)
        painter.drawText(row, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, number)
        painter.setFont(self._strong)
        room = row.width() - 24 - number_w - 8
        name = QFontMetrics(self._strong).elidedText(self._name, Qt.TextElideMode.ElideRight, int(room))
        painter.drawText(
            QRectF(left + 24, row.top(), room, row.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name,
        )
        track = QRectF(left, row.bottom() + 6, right - left, 4)
        if c.is_high_contrast:  # 高對比不靠深淺分辨，軌道只畫外框
            painter.setPen(QPen(QColor(c.text_primary), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.step_rail))
            painter.drawRoundedRect(track, 2, 2)
        if self._share > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.accent))
            painter.drawRoundedRect(QRectF(track.left(), track.top(), max(4.0, track.width() * self._share), 4), 2, 2)
        painter.setFont(self._small)
        painter.setPen(QColor(c.text_secondary))
        fm = QFontMetrics(self._small)
        painter.drawText(
            QRectF(left, track.bottom() + 7, right - left, fm.height()), Qt.AlignmentFlag.AlignLeft,
            fm.elidedText(self._hint, Qt.TextElideMode.ElideRight, right - left),
        )
        painter.end()


class LaneWidget(QFrame):
    """看板的一欄；整欄都可以放下課程。"""

    courses_dropped = Signal(list)

    def __init__(self, lane: Lane, source: CourseListModel, delegate: BoardDelegate, parent: QWidget) -> None:
        super().__init__(parent)
        self._colors = LIGHT_COLORS
        self._drop_target = False
        self.on_drag_move: Callable[[QPoint], None] = lambda _pos: None
        self.setAcceptDrops(True)
        self.model = LaneModel(source, self)
        self.header = _LaneHeader(lane.icon, self)
        self.list = _LaneList(self)
        view = self.list
        view.setObjectName("CourseListView")
        view.setModel(self.model)
        view.setItemDelegate(delegate)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setUniformItemSizes(True)
        view.setMouseTracking(True)
        view.setDragEnabled(True)
        view.setAcceptDrops(False)  # 放下由整欄處理
        view.viewport().setAcceptDrops(False)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.empty = label(S.board_empty, self, Role.Caption, secondary=True, wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.empty.setContentsMargins(12, 20, 12, 0)
        self.empty.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 6)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        inner = QVBoxLayout()
        inner.setContentsMargins(5, 0, 5, 0)
        inner.addWidget(view, 1)
        inner.addWidget(self.empty, 1)
        lay.addLayout(inner, 1)
        self.footer = QVBoxLayout()
        self.footer.setContentsMargins(6, 4, 6, 0)
        lay.addLayout(self.footer)

    def set_rows(self, rows: list[int], ids: list[int]) -> None:
        bar = self.list.verticalScrollBar()
        position = bar.value()
        self.model.set_rows(rows, ids)
        self.list.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        if position:
            self.list.doItemsLayout()
            bar.setValue(position)

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = self.header.colors = colors
        self.header.update()
        self.update()

    def set_drop_target(self, on: bool) -> None:
        if on != self._drop_target:
            self._drop_target = on
            self.update()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(MIME_COURSES):
            self.set_drop_target(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        self.on_drag_move(self.mapToGlobal(event.position().toPoint()))
        event.acceptProposedAction()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self.set_drop_target(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.set_drop_target(False)
        event.acceptProposedAction()
        self.courses_dropped.emit(dragged_ids(event.mimeData()))

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(c.accent if self._drop_target else c.border), 2 if self._drop_target else 1))
        if self._drop_target:
            painter.setBrush(QColor(c.bg_card_selected))
        elif c.is_glass:  # 玻璃已經有一層底色，再疊會看不清楚文字
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setBrush(QColor(c.bg_window))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        painter.end()


class BoardView(QWidget):
    """保存流程看板。欄位放不下時可以左右捲動。"""

    course_selected = Signal(object)  # 課程編號；None 是取消選取
    move_requested = Signal(list, int)  # 課程編號, 第幾欄
    undo_requested = Signal()
    wishlist_requested = Signal()

    LANE_MIN = 184
    GAP = 8
    EDGE = 56  # 拖到離左右邊緣這麼近時自動捲動
    UNDO_MS = 12000

    def __init__(self, source: CourseListModel, delegate: BoardDelegate, parent: QWidget) -> None:
        super().__init__(parent)
        self._source = source
        self._syncing = False
        self.scroll = ClearScroll(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(CourseItemDelegate.CARD_MARGIN, 4, 12, 8)
        row.setSpacing(self.GAP)
        self.lanes: list[LaneWidget] = []
        for n, spec in enumerate(LANES):
            lane = LaneWidget(spec, source, delegate, body)
            lane.setMinimumWidth(self.LANE_MIN)
            lane.on_drag_move = self._scroll_while_dragging
            lane.courses_dropped.connect(lambda ids, n=n: self.move_requested.emit(ids, n))
            lane.list.selectionModel().selectionChanged.connect(lambda *_a, n=n: self._on_lane_selection(n))
            lane.list.lane_step.connect(lambda step, n=n: self._step_from(n, step))
            row.addWidget(lane, 1)
            self.lanes.append(lane)
        self.scroll.setWidget(body)
        self.btn_wishlist = button(
            S.board_wishlist.format(count=0), self.lanes[0], icon="heart", style=ButtonStyle.Subtle, small=True, on_click=self.wishlist_requested.emit
        )
        self.btn_wishlist.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.lanes[0].footer.addWidget(self.btn_wishlist)

        self.undo_bar = QWidget(self)
        bar = QHBoxLayout(self.undo_bar)
        bar.setContentsMargins(CourseItemDelegate.CARD_MARGIN, 0, 12, 4)
        self.lbl_moved = label("", self.undo_bar)
        self.lbl_moved.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.lbl_moved.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.btn_undo = button(S.board_undo, self.undo_bar, icon="restore", small=True, on_click=self.undo_requested.emit)
        bar.addWidget(self.lbl_moved, 1)
        bar.addWidget(self.btn_undo)
        self.undo_bar.hide()
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.setInterval(self.UNDO_MS)
        self._undo_timer.timeout.connect(self.undo_bar.hide)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.scroll, 1)
        lay.addWidget(self.undo_bar)
        source.dataChanged.connect(lambda *_a: self.repaint_cards())

    # ---- 內容 ----
    def reload(self) -> None:
        """依來源重新分欄；願望清單還沒開始保存，只在第一欄下面提示數量。"""
        rows: list[list[int]] = [[] for _ in LANES]
        ids: list[list[int]] = [[] for _ in LANES]
        wishes = dual = 0
        for n, course in enumerate(self._source.courses):
            if course.is_wishlist:
                wishes += 1
                continue
            lane = lane_of(course)
            rows[lane].append(n)
            ids[lane].append(int(course.id))
            dual += course.download_status == DownloadStatus.DUAL_BACKUP.value
        total = sum(map(len, rows))
        archived = len(rows[ARCHIVE_LANE])
        hints = (
            S.board_hint_download, S.board_hint_extract, S.board_hint_upload, S.board_hint_cloud,
            S.board_hint_archive.format(drive=archived - dual, dual=dual),
        )
        self._syncing = True
        for lane, name, hint, lane_rows, lane_ids in zip(self.lanes, lane_names(), hints, rows, ids):
            lane.set_rows(lane_rows, lane_ids)
            lane.header.set_content(name, len(lane_rows), len(lane_rows) / total if total else 0.0, hint)
            lane.list.setAccessibleName(lane.header.accessibleName())
        self._syncing = False
        self.btn_wishlist.setText(S.board_wishlist.format(count=wishes))
        self.btn_wishlist.setToolTip(S.board_wishlist_tip)
        self.btn_wishlist.setVisible(wishes > 0)

    def repaint_cards(self) -> None:
        for lane in self.lanes:
            lane.list.viewport().update()

    def set_colors(self, colors: ThemeColors) -> None:
        for lane in self.lanes:
            lane.set_colors(colors)
        tint_icons(self, colors)
        self.repaint_cards()

    # ---- 選取 ----
    def _find(self, course_id: int | None) -> tuple[int, int]:
        if course_id is not None:
            for n, lane in enumerate(self.lanes):
                if (row := lane.model.find_row_by_id(course_id)) >= 0:
                    return n, row
        return -1, -1

    def select(self, course_id: int | None) -> None:
        """跟著主視窗標示目前的課程，不會再發出訊號。"""
        target, row = self._find(course_id)
        self._syncing = True
        for n, lane in enumerate(self.lanes):
            if n != target:
                lane.list.clearSelection()
            elif lane.list.currentIndex().row() != row or not lane.list.selectedIndexes():
                lane.list.setCurrentIndex(lane.model.index(row, 0))
        self._syncing = False

    def reveal(self, course_id: int) -> None:
        n, row = self._find(course_id)
        if n >= 0:
            self.lanes[n].list.scrollTo(self.lanes[n].model.index(row, 0))
            self.scroll.ensureWidgetVisible(self.lanes[n], 0, 0)

    def _on_lane_selection(self, n: int) -> None:
        if self._syncing:
            return
        lane = self.lanes[n]
        chosen = lane.list.selectedIndexes()
        course = lane.model.course_at(chosen[0]) if chosen else None
        self._syncing = True
        for other in self.lanes:
            if other is not lane:
                other.list.clearSelection()
        self._syncing = False
        self.course_selected.emit(int(course.id) if course is not None else None)

    def _step_from(self, n: int, step: int) -> None:
        """跳到旁邊第一個有課程的欄，盡量停在同樣的高度。"""
        row = max(0, self.lanes[n].list.currentIndex().row())
        n += step
        while 0 <= n < len(self.lanes):
            if count := self.lanes[n].model.rowCount():
                view = self.lanes[n].list
                view.setFocus()
                view.setCurrentIndex(self.lanes[n].model.index(min(row, count - 1), 0))
                self.scroll.ensureWidgetVisible(self.lanes[n], 0, 0)
                return
            n += step

    def focus_list(self) -> None:
        lanes = [lane for lane in self.lanes if lane.model.rowCount()]
        chosen = next((lane for lane in lanes if lane.list.selectedIndexes()), lanes[0] if lanes else None)
        if chosen is not None:
            chosen.list.setFocus()

    # ---- 拖曳與復原 ----
    def _scroll_while_dragging(self, where: QPoint) -> None:
        x, bar = self.scroll.viewport().mapFromGlobal(where).x(), self.scroll.horizontalScrollBar()
        if x < self.EDGE:
            bar.setValue(bar.value() - 24)
        elif x > self.scroll.viewport().width() - self.EDGE:
            bar.setValue(bar.value() + 24)

    def show_moved(self, text: str) -> None:
        self.lbl_moved.setText(text)
        self.lbl_moved.setToolTip(text)
        self.undo_bar.show()
        self._undo_timer.start()

    def hide_moved(self) -> None:
        self._undo_timer.stop()
        self.undo_bar.hide()
