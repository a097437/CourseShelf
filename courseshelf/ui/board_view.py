"""保存流程看板：五欄由左到右是保存的順序，把課程拖到另一欄就會改下載狀態。

看板只負責顯示與操作，資料一律來自主視窗的 `CourseListModel`；目前選取哪一門課也由主視窗決定。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import math

import fluentqt as fluent
from PySide6.QtCore import (
    QCoreApplication, QEvent, QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QStyleOptionViewItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.models import (
    BOARD_SCALE_DEFAULT,
    BOARD_SCALE_MIN,
    Course,
    DownloadStatus,
    format_size_bytes,
    status_after_hdd_archive,
)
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
from courseshelf.ui.course_model import COURSE_ROLE, EXPIRY_ROLE, CourseListModel, RowsModel
from courseshelf.ui import motion
from courseshelf.ui.fluent import Box, ClearScroll, Role, button, label, tint_icons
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


class LaneModel(RowsModel):
    """一欄的課程：只記得是來源的第幾列，內容都向來源要。"""

    def __init__(self, source: CourseListModel, parent: QWidget) -> None:
        super().__init__(parent)
        self._source = source
        self._rows: list[int] = []
        self._row_by_id: dict[int, int] = {}
        self.facts: dict[int, tuple[int, bool]] = {}  # 第幾列: (課名的寬度, 有沒有膠囊)；拖動大小拉桿時不必每次重量

    def set_rows(self, rows: list[int], ids: list[int]) -> None:
        self.facts.clear()
        self._rows = rows
        self._row_by_id = {course_id: n for n, course_id in enumerate(ids)}
        self.reset_rows(len(rows))

    def _source_index(self, index: QModelIndex) -> QModelIndex:
        ok = index.isValid() and index.row() < len(self._rows)
        return self._source.index(self._rows[index.row()], 0) if ok else QModelIndex()

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        return self._source.data(self._source_index(index), role)

    def course_at(self, index: QModelIndex) -> Course | None:
        return self._source.course_at(self._source_index(index))

    def toggle_checked(self, course_id: int | None) -> bool:
        return self._source.toggle_checked(course_id)

    def course_ids(self) -> list[int]:
        return list(self._row_by_id)

    def find_row_by_id(self, course_id: int) -> int:
        return self._row_by_id.get(course_id, -1)


class BoardDelegate(CourseItemDelegate):
    """看板的卡片：上面大封面，下面課名、講師與大小；有需要注意的事才多一行膠囊。

    往下調時封面從 16:9 漸漸變矮，一次看到更多課程；不換版面，拖動拉桿才不會突然跳一下。
    """

    CARD_MARGIN = 4
    CARD_PAD = 9
    COVER_MIN = 40  # 封面最矮要放得下勾選框與快捷按鈕

    _scale = BOARD_SCALE_DEFAULT

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sizes: dict[tuple[int, int, bool], QSize] = {}  # （欄寬, 課名幾行, 有沒有膠囊）: 格子大小

    def set_scale(self, percent: int) -> None:
        self._scale = percent
        self._sizes.clear()
        self.sizes_changing()

    def _layout_key(self) -> tuple:
        return (self._scale,)

    def _card_width(self, outer: QRect) -> int:
        return outer.width()  # 看板的卡片和欄位同寬

    def _cover_height(self, width: float) -> int:
        full = width * 9 / 16
        part = min(1.0, (self._scale - BOARD_SCALE_MIN) / (BOARD_SCALE_DEFAULT - BOARD_SCALE_MIN))
        return round(self.COVER_MIN + (full - self.COVER_MIN) * part)

    def _title_rows(self, title_width: int, width: int) -> int:
        """課名佔幾行；一行就放得下時不留空白。"""
        return 1 if title_width <= width else 2

    def _content_height(self, outer_width: int, title_width: int) -> int:
        """膠囊以上的高度。"""
        inner = outer_width - 2 * (self.CARD_MARGIN + self.CARD_PAD)
        rows = self._title_rows(title_width, inner)
        return self._cover_height(inner) + 8 + rows * self._title_fm.height() + 3 + self._caption_fm.height()

    def _facts(self, index: QModelIndex) -> tuple[int, bool]:
        facts, row = index.model().facts, index.row()
        if row not in facts:
            course = index.data(COURSE_ROLE)
            if course is None:
                return 0, False
            pill = self.pill_for(course, index.data(EXPIRY_ROLE), self.upload_percent(course))
            facts[row] = self._advance(course.title, title=True), pill is not None
        return facts[row]

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        """沒有需要注意的事就不留膠囊那一行，同樣的高度能看到更多課程。"""
        view = option.widget
        width = view.viewport().width() if view is not None else 200
        title_width, has_pill = self._facts(index)
        pad = 2 * (self.CARD_MARGIN + self.CARD_PAD)
        key = width, self._title_rows(title_width, width - pad), has_pill
        size = self._sizes.get(key)
        if size is None:  # 每一欄可能有幾百門課，排版時每門都會問一次
            height = self._content_height(width, title_width) + pad
            size = self._sizes[key] = QSize(width, height + 7 + self._pill_height() if has_pill else height)
        return size

    def thumb_rect(self, outer: QRect) -> QRectF:
        card = self._card_rect(outer)
        width = card.width() - 2 * self.CARD_PAD
        return QRectF(card.left() + self.CARD_PAD, card.top() + self.CARD_PAD, width, self._cover_height(width))

    def checkbox_hit_rect(self, outer_rect: QRect) -> QRect:
        return self.checkbox_rect(outer_rect).adjusted(-5, -5, 5, 5)

    def hover_action_rects(self, outer_rect: QRect, course: Course) -> list[tuple[str, QRect]]:
        """欄位很窄時，放不下的按鈕從最後面開始省略（按兩下也能編輯）。"""
        actions = self.actions_for(course)
        step = self.ACTION_SIZE + self.ACTION_GAP
        right, top = self._actions_origin(outer_rect)
        room = right - self.checkbox_hit_rect(outer_rect).right() - 4  # 不可以蓋到勾選框
        actions = actions[: max(1, (room + self.ACTION_GAP) // step)]
        left = right - len(actions) * step + self.ACTION_GAP
        return [(a, QRect(left + n * step, top, self.ACTION_SIZE, self.ACTION_SIZE)) for n, a in enumerate(actions)]

    def actions_for(self, course: Course) -> list[str]:
        first = [ACTION_NEXT_STEP] if lane_of(course) < ARCHIVE_LANE else []
        return first + hover_actions_for(course)

    def action_tip(self, action: str, course: Course) -> str:
        if action == ACTION_NEXT_STEP:
            return S.qa_next_step.format(lane=lane_names()[lane_of(course) + 1])
        return super().action_tip(action, course)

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
        back = self._frame_colors(state)[0]
        card = self._card_rect(outer_rect)
        self._paint_card_frame(painter, card, state)
        thumb = self.thumb_rect(outer_rect)
        self._paint_rounded_cover(painter, thumb, course, radius=6, font_pt=18)

        tfm, cfm = self._title_fm, self._caption_fm
        left, right = int(card.left()) + self.CARD_PAD, int(card.right()) - self.CARD_PAD
        width, y = right - left, int(thumb.bottom()) + 8
        rows = self._title_rows(self._advance(course.title, title=True), width)
        for n, line in enumerate(wrap_two_lines(course.title, tfm, width)[:rows]):
            self._text(painter, left, y + n * tfm.height(), width, line, c.text_primary, back, title=True)
        y += rows * tfm.height() + 3

        name = course.instructor.strip() or S.card_no_instructor
        meta = f"{name} · {format_size_bytes(course.folder_size_bytes)}" if course.folder_size_bytes else name
        meta = cfm.elidedText(meta, Qt.TextElideMode.ElideRight, width)
        self._text(painter, left, y, width, meta, c.text_secondary, back)

        if pill := self.pill_for(course, expiry, self.upload_percent(course)):
            text, tone, icon = pill
            wide = min(width, self._advance(text) + (34 if icon else 18))
            height = self._pill_height()
            self._pill(painter, QRectF(left, card.bottom() - self.CARD_PAD - height, wide, height), text, tone, icon)


class _LaneList(CourseListView):
    """一欄裡的課程；左右鍵換到隔壁欄，加上 Ctrl 就是把課程移過去。"""

    lane_step = Signal(int)
    move_step = Signal(int)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step:
            mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            for wanted, signal in (
                (Qt.KeyboardModifier.NoModifier, self.lane_step), (Qt.KeyboardModifier.ControlModifier, self.move_step),
            ):
                if mods == wanted:
                    signal.emit(step)
                    event.accept()
                    return
        super().keyPressEvent(event)


class _StageBar(QWidget):
    """看板上方的進度條：每一段的長度是那個階段的課程數，下面直接寫數量與名稱。"""

    BAR = 8
    GAP = 3
    LEFT, RIGHT = CourseItemDelegate.CARD_MARGIN, 12  # 和下面的欄位對齊

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.colors: ThemeColors = LIGHT_COLORS
        self._stages: list[tuple[str, int]] = []
        self._strong = fluent.font_for_role(fluent.FontRole.BodyStrong)
        self._small = fluent.font_for_role(fluent.FontRole.Caption)
        self._line = QFontMetrics(self._strong).height()
        self.setFixedHeight(4 + self.BAR + 5 + self._line + 6)

    def set_stages(self, stages: list[tuple[str, int]]) -> None:
        self._stages = stages
        self.setAccessibleName(S.fmt_status_separator.join(self.tip(n) for n in range(len(stages))))
        self.update()

    def tip(self, n: int) -> str:
        name, count = self._stages[n]
        total = sum(c for _name, c in self._stages)
        return S.board_lane_tip.format(name=name, count=count, percent=round(100 * count / total) if total else 0)

    def segments(self) -> list[QRectF]:
        """每一段的位置：照數量分配長度，但至少放得下自己的文字。"""
        if not self._stages:
            return []
        strong, small = QFontMetrics(self._strong), QFontMetrics(self._small)
        room = self.width() - self.LEFT - self.RIGHT - self.GAP * (len(self._stages) - 1)
        least = [strong.horizontalAdvance(str(c)) + 5 + small.horizontalAdvance(name) + 6 for name, c in self._stages]
        if sum(least) >= room:
            widths = [w * room / sum(least) for w in least]
        else:
            widths = [0.0] * len(least)
            free = set(range(len(least)))
            while True:  # 比例太小的先給最小長度，剩下的再依數量分
                left = room - sum(least[n] for n in range(len(least)) if n not in free)
                total = sum(self._stages[n][1] for n in free)
                share = {n: left * self._stages[n][1] / total if total else left / len(free) for n in free}
                short = {n for n in free if share[n] < least[n]}
                if not short:
                    break
                free -= short
            widths = [share[n] if n in free else least[n] for n in range(len(least))]
        x, result = float(self.LEFT), []
        for width in widths:
            result.append(QRectF(x, 4, width, self.BAR))
            x += width + self.GAP
        return result

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            x = event.pos().x()
            hit = next((n for n, box in enumerate(self.segments()) if box.left() <= x <= box.right()), None)
            QToolTip.showText(event.globalPos(), "" if hit is None else self.tip(hit), self)
            return True
        return super().event(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = self.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        strong, small = QFontMetrics(self._strong), QFontMetrics(self._small)
        for (name, count), box, color in zip(self._stages, self.segments(), c.stages):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color if count else c.step_rail))
            painter.drawRoundedRect(box, self.BAR / 2, self.BAR / 2)
            top, number = box.bottom() + 5, str(count)
            painter.setFont(self._strong)
            painter.setPen(QColor(c.text_primary))
            painter.drawText(QPointF(box.left() + 1, top + strong.ascent()), number)
            x = box.left() + 1 + strong.horizontalAdvance(number) + 5
            painter.setFont(self._small)
            painter.setPen(QColor(c.text_secondary))
            text = small.elidedText(name, Qt.TextElideMode.ElideRight, int(box.right() - x))
            painter.drawText(QPointF(x, top + strong.ascent()), text)
        painter.end()


class _LaneHeader(QWidget):
    """欄名、數量，以及下一步要做什麼；顏色和上方進度條的那一段相同。"""

    PAD = 12

    def __init__(self, icon: str, stage: int, parent: QWidget) -> None:
        super().__init__(parent)
        self._icon, self._stage, self._name, self._hint = icon, stage, "", ""
        self._count = 0
        self.colors: ThemeColors = LIGHT_COLORS
        role = fluent.FontRole
        self._strong, self._big, self._small = (
            fluent.font_for_role(r) for r in (role.BodyStrong, role.Subtitle, role.Caption)
        )
        self._top = QFontMetrics(self._big).height()
        self.setFixedHeight(10 + self._top + 6 + 3 + 7 + QFontMetrics(self._small).height() + 6)

    def set_content(self, name: str, count: int, hint: str, tip: str) -> None:
        self._name, self._count, self._hint = name, count, hint
        self.setAccessibleName(tip)
        self.setToolTip(f"{tip}\n{hint}")
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        c, left, right = self.colors, self.PAD, self.width() - self.PAD
        stage = QColor(c.stages[self._stage])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        row = QRectF(left, 10, right - left, self._top)
        draw_icon(painter, self._icon, QRectF(left, row.center().y() - 8, 16, 16), stage)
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
        line = QRectF(left, row.bottom() + 6, right - left, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(stage)
        painter.drawRoundedRect(line, 1.5, 1.5)
        painter.setFont(self._small)
        painter.setPen(QColor(c.text_secondary))
        fm = QFontMetrics(self._small)
        painter.drawText(
            QRectF(left, line.bottom() + 7, right - left, fm.height()), Qt.AlignmentFlag.AlignLeft,
            fm.elidedText(self._hint, Qt.TextElideMode.ElideRight, right - left),
        )
        painter.end()


class LaneWidget(QFrame):
    """看板的一欄；整欄都可以放下課程。"""

    FOOT = 8  # 最下面的圓角；拖動視窗時，這一段以上可以沿用原本的畫面（見 motion.Still）

    courses_dropped = Signal(list)

    def __init__(self, stage: int, source: CourseListModel, delegate: BoardDelegate, parent: QWidget) -> None:
        super().__init__(parent)
        self._colors = LIGHT_COLORS
        self._drop_target = False
        self.on_drag_move: Callable[[QPoint | None], None] = lambda _pos: None
        self.setAcceptDrops(True)
        self.model = LaneModel(source, self)
        self.header = _LaneHeader(LANES[stage].icon, stage, self)
        self.list = _LaneList(self)
        view = self.list
        view.setObjectName("CourseListView")
        view.setModel(self.model)
        view.setItemDelegate(delegate)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setMouseTracking(True)
        view.setDragEnabled(True)
        view.setAcceptDrops(False)  # 放下由整欄處理
        view.viewport().setAcceptDrops(False)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.empty = label(S.board_empty, self, Role.Caption, secondary=True, wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.empty.setContentsMargins(12, 20, 12, 0)
        self.empty.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, self.FOOT)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        inner = QVBoxLayout()
        inner.setContentsMargins(5, 0, 5, 0)
        inner.addWidget(view, 1)
        inner.addWidget(self.empty, 1)
        lay.addLayout(inner, 1)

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
            motion.soften(self)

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
        self.on_drag_move(None)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.set_drop_target(False)
        self.on_drag_move(None)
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
            painter.setBrush(QColor(c.bg_surface))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        painter.end()


class _LaneRow(QHBoxLayout):
    """五欄並排。100% 時平分看得到的寬度；往上調每一欄變寬，可以左右捲動。"""

    LANE_MIN = 190
    LANE_SMALLEST = 140  # 拉桿在最小時的欄寬
    GAP = 8
    AROUND = CourseItemDelegate.CARD_MARGIN + 12 + (len(LANES) - 1) * GAP  # 欄位以外的寬度
    STEP = 12  # 拖動視窗邊緣時，一欄一次最多改這麼多

    def __init__(self, body: QWidget, view: QWidget) -> None:
        super().__init__(body)
        self._view = view
        self.scale = BOARD_SCALE_DEFAULT
        self.rolling = False
        self.setContentsMargins(CourseItemDelegate.CARD_MARGIN, 4, 12, 8)
        self.setSpacing(self.GAP)

    def _least(self) -> int:
        """每一欄至少多寬。"""
        if self.scale > BOARD_SCALE_DEFAULT:
            fit = (self._view.width() - self.AROUND) / len(LANES)
            return round(max(self.LANE_MIN, fit) * self.scale / BOARD_SCALE_DEFAULT)
        part = (self.scale - BOARD_SCALE_MIN) / (BOARD_SCALE_DEFAULT - BOARD_SCALE_MIN)
        return round(self.LANE_SMALLEST + (self.LANE_MIN - self.LANE_SMALLEST) * part)

    def minimumSize(self) -> QSize:  # noqa: N802
        return QSize(self.AROUND + len(LANES) * self._least(), super().minimumSize().height())

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        """拖動視窗邊緣時，每一步只調整差最多的一兩欄，其他欄沿用原本的畫面，每一格才來得及畫完。"""
        if not self.rolling:
            super().setGeometry(rect)
            return
        lanes = [self.itemAt(n).widget() for n in range(self.count())]
        widths = [lane.width() for lane in lanes]
        change = rect.width() - self.AROUND - sum(widths)
        behind = sorted(range(len(lanes)), key=widths.__getitem__, reverse=change < 0)
        behind = behind[:math.ceil(abs(change) / self.STEP)]
        for k, n in enumerate(behind):
            part = round(change / (len(behind) - k))
            widths[n] += part
            change -= part
        inner = rect.marginsRemoved(self.contentsMargins())
        x = inner.left()
        for lane, width in zip(lanes, widths):
            lane.setGeometry(x, inner.top(), width, inner.height())
            x += width + self.GAP


class BoardView(QWidget):
    """保存流程看板。欄位放不下時可以左右捲動。"""

    course_selected = Signal(object)  # 課程編號；None 是取消選取
    move_requested = Signal(list, int)  # 課程編號, 第幾欄
    undo_requested = Signal()
    lane_menu_requested = Signal(int, QPoint)  # 第幾欄, 螢幕位置

    EDGE = 56  # 拖到離左右邊緣這麼近時自動捲動
    UNDO_MS = 12000

    def __init__(self, source: CourseListModel, delegate: BoardDelegate, parent: QWidget) -> None:
        super().__init__(parent)
        self._source = source
        self._delegate = delegate
        self._syncing = False
        self.scroll = ClearScroll(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        body = QWidget()
        self._row = _LaneRow(body, self.scroll.viewport())
        self.lanes: list[LaneWidget] = []
        for n in range(len(LANES)):
            lane = LaneWidget(n, source, delegate, body)
            lane.on_drag_move = self._scroll_while_dragging
            lane.courses_dropped.connect(lambda ids, n=n: self.move_requested.emit(ids, n))
            lane.list.selectionModel().selectionChanged.connect(lambda *_a, n=n: self._on_lane_selection(n))
            lane.list.lane_step.connect(lambda step, n=n: self._step_from(n, step))
            lane.list.move_step.connect(lambda step, n=n: self._move_from(n, step))
            lane.header.customContextMenuRequested.connect(
                lambda pos, n=n: self.lane_menu_requested.emit(n, self.lanes[n].header.mapToGlobal(pos))
            )
            self._row.addWidget(lane, 1)
            self.lanes.append(lane)
        self.scroll.setWidget(body)
        self._edge_scroll = motion.EdgeScroll(self.scroll.horizontalScrollBar())
        self.undo_bar = Box(self)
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
        self.stage_bar = _StageBar(self)
        lay.addWidget(self.stage_bar)
        lay.addWidget(self.scroll, 1)
        lay.addWidget(self.undo_bar)
        source.dataChanged.connect(self._on_source_changed)

    # ---- 內容 ----
    def _forget_facts(self) -> None:
        for lane in self.lanes:
            lane.model.facts.clear()

    def _on_source_changed(self, *_args) -> None:
        self._forget_facts()
        for lane in self.lanes:
            lane.list.dataChanged(QModelIndex(), QModelIndex())  # 例如封面剛載入好：漸漸換上

    def reload(self) -> None:
        """依來源重新分欄。"""
        rows: list[list[int]] = [[] for _ in LANES]
        ids: list[list[int]] = [[] for _ in LANES]
        dual = 0
        for n, course in enumerate(self._source.courses):
            lane = lane_of(course)
            rows[lane].append(n)
            ids[lane].append(int(course.id))
            dual += course.download_status == DownloadStatus.DUAL_BACKUP.value
        archived = len(rows[ARCHIVE_LANE])
        hints = (
            S.board_hint_download, S.board_hint_extract, S.board_hint_upload, S.board_hint_cloud,
            S.board_hint_archive.format(drive=archived - dual, dual=dual),
        )
        names = lane_names()
        self.stage_bar.set_stages([(name, len(lane_rows)) for name, lane_rows in zip(names, rows)])
        self._syncing = True
        for n, lane in enumerate(self.lanes):
            lane.set_rows(rows[n], ids[n])
            lane.header.set_content(names[n], len(rows[n]), hints[n], self.stage_bar.tip(n))
            lane.list.setAccessibleName(lane.header.accessibleName())
        self._syncing = False

    # ---- 大小 ----
    def set_scale(self, percent: int) -> None:
        """100% 時五欄剛好放滿；往上調欄位變寬（可以左右捲動），往下調封面變矮。"""
        tops = [
            lane.list.indexAt(QPoint(20, 12)) if lane.list.verticalScrollBar().value() else None for lane in self.lanes
        ]
        self._delegate.set_scale(percent)
        self._row.scale = percent
        for lane in self.lanes:
            lane.list.scheduleDelayedItemsLayout()
        # 欄位先變成新的寬度，每一欄只排版一次；寬度沒變的那幾欄在下面排
        QCoreApplication.sendEvent(self.scroll, QEvent(QEvent.Type.LayoutRequest))
        for lane, top in zip(self.lanes, tops):
            lane.list.executeDelayedItemsLayout()
            if top is not None and top.isValid():  # 原本在最上面的課程留在最上面
                lane.list.scrollTo(top, lane.list.ScrollHint.PositionAtTop)

    def set_rolling(self, going: bool) -> None:
        """使用者開始或結束拖動視窗；放開後五欄才平分寬度。"""
        self._row.rolling = going
        if not going and self.isVisible():
            motion.changing(self.scroll, area=self.scroll.viewport())
            self._row.invalidate()
            self._row.activate()

    @staticmethod
    def full_width() -> int:
        """五欄都看得到所需的寬度。"""
        return _LaneRow.AROUND + len(LANES) * _LaneRow.LANE_MIN

    def lane_ids(self, n: int) -> list[int]:
        return self.lanes[n].model.course_ids()

    def set_uploads(self, uploads: dict[int, int]) -> None:
        """上傳開始或結束時，卡片會多一行或少一行。"""
        changed = self._delegate.uploading_ids() != set(uploads)
        self._delegate.set_uploads(uploads)
        if changed:
            self._forget_facts()
            for lane in self.lanes:
                lane.list.scheduleDelayedItemsLayout()

    def repaint_cards(self) -> None:
        for lane in self.lanes:
            lane.list.viewport().update()

    def set_colors(self, colors: ThemeColors) -> None:
        self.stage_bar.colors = colors
        self.stage_bar.update()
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

    def _move_from(self, n: int, step: int) -> None:
        course = self.lanes[n].model.course_at(self.lanes[n].list.currentIndex())
        if course is not None and 0 <= n + step < len(self.lanes):
            self.move_requested.emit([int(course.id)], n + step)
            self.focus_list()

    def focus_list(self) -> None:
        lanes = [lane for lane in self.lanes if lane.model.rowCount()]
        chosen = next((lane for lane in lanes if lane.list.selectedIndexes()), lanes[0] if lanes else None)
        if chosen is not None:
            chosen.list.setFocus()

    # ---- 拖曳與復原 ----
    def _scroll_while_dragging(self, where: QPoint | None) -> None:
        """where 是滑鼠在螢幕上的位置；離開或放下時是 None。"""
        x, width = -1 if where is None else self.scroll.viewport().mapFromGlobal(where).x(), self.scroll.viewport().width()
        self._edge_scroll.push(0 if where is None else (x > width - self.EDGE) - (x < self.EDGE))

    def show_moved(self, text: str) -> None:
        self.lbl_moved.setText(text)
        self.lbl_moved.setToolTip(text)
        self.undo_bar.show()
        self._undo_timer.start()

    def hide_moved(self) -> None:
        self._undo_timer.stop()
        self.undo_bar.hide()
