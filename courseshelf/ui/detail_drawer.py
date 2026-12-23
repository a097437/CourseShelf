"""右側可收合的課程詳細面板（取代舊的詳細資訊對話框），以及開啟連結／資料夾等共用工具。"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable

import fluentqt as fluent
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from courseshelf.hanzi import fold
from courseshelf.cover_colors import Palette, color_name as name_of_color
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore, get_placeholder_info
from courseshelf.models import (
    Course,
    CourseSnapshot,
    DownloadStatus,
    ExpiryState,
    IntegrityStatus,
    SubtitleType,
    WatchStatus,
    format_iso_to_local,
    format_price,
    format_size_bytes,
)
from courseshelf.ui.cover import paint_placeholder
from courseshelf.ui.flow_layout import FlowLayout
from courseshelf.ui.fluent import (
    ButtonStyle,
    Chip,
    ClearScroll,
    Notice,
    Role,
    Surface,
    button,
    label,
    menu,
    tint_icons,
)
from courseshelf.ui.messages import inform
from courseshelf.ui.filter_picker import Swatch, color_text
from courseshelf.ui.star_rating import StarRating
from courseshelf.ui.steps import STEP_COUNT, StepTrack, step_state
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors, Tone
from courseshelf.url_parser import detect_cloud_provider_label, extract_site_label, is_safe_https_url

# ----------------------------------------------------------------------
# 共用工具（主視窗與面板都會用到）
# ----------------------------------------------------------------------


def download_status_label(value: str) -> str:
    mapping = {
        DownloadStatus.NOT_DOWNLOADED.value: S.dl_not_downloaded,
        DownloadStatus.DOWNLOADING.value: S.dl_downloading,
        DownloadStatus.PENDING_EXTRACT.value: S.dl_pending_extract,
        DownloadStatus.PENDING_UPLOAD.value: S.dl_pending_upload,
        DownloadStatus.UPLOADED_CLOUD.value: S.dl_uploaded_cloud,
        DownloadStatus.ARCHIVED_HDD.value: S.dl_archived_hdd,
        DownloadStatus.DUAL_BACKUP.value: S.dl_dual_backup,
    }
    return mapping.get(value, S.dl_not_downloaded)


def watch_status_label(value: str) -> str:
    mapping = {
        WatchStatus.UNWATCHED.value: S.watch_unwatched,
        WatchStatus.WATCHING.value: S.watch_watching,
        WatchStatus.COMPLETED.value: S.watch_completed,
    }
    return mapping.get(value, S.watch_unwatched)


def subtitle_type_label(value: str) -> str:
    mapping = {
        SubtitleType.ZH_TW.value: S.sub_zh_tw,
        SubtitleType.ZH_CN.value: S.sub_zh_cn,
        SubtitleType.MACHINE_ZH.value: S.sub_machine_zh,
        SubtitleType.FOREIGN.value: S.sub_foreign,
        SubtitleType.NONE.value: S.sub_none,
    }
    return mapping.get(value, "")


def integrity_status_label(value: str) -> str:
    mapping = {
        IntegrityStatus.UNKNOWN.value: S.integrity_unknown,
        IntegrityStatus.VERIFIED.value: S.integrity_verified,
        IntegrityStatus.ONGOING.value: S.integrity_ongoing,
        IntegrityStatus.DEFECTIVE.value: S.integrity_defective,
    }
    return mapping.get(value, S.integrity_unknown)


def open_course_url_safely(parent: QWidget | None, url: str) -> bool:
    """用系統預設瀏覽器開啟課程頁或雲端連結，嚴格限制僅接受 https:// 網址。"""
    cleaned = url.strip()
    if not is_safe_https_url(cleaned):
        inform(parent, S.url_invalid_scheme_title, S.url_invalid_scheme_msg)
        return False
    return QDesktopServices.openUrl(QUrl(cleaned))


FOLDER_ACTION_OPEN = "open"
FOLDER_ACTION_SCAN = "scan"
FOLDER_ACTION_RENAME = "rename"
FOLDER_ACTION_EXTRACT = "extract"
FOLDER_ACTION_TREE = "tree"
FOLDER_ACTION_UPLOAD = "upload"
FOLDER_ACTION_RCLONE_CMD = "rclone_cmd"


def open_local_folder_safely(parent: QWidget | None, folder_path: str) -> bool:
    """開啟本機課程資料夾，若路徑不存在（例如外接硬碟未連接）則顯示友善提醒。"""
    cleaned = folder_path.strip()
    if not cleaned:
        return False
    target = Path(cleaned)
    if not target.is_dir():
        inform(parent, S.detail_folder_missing_title, S.detail_folder_missing_msg.format(path=cleaned))
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))


def expiry_message(course: Course, today: date | None = None) -> tuple[str, bool]:
    """回傳（提醒文字, 是否為警示）。沒有到期日時回傳空字串。"""
    if not course.source_expires_on:
        return "", False
    today = today or date.today()
    state = course.expiry_state(today)
    exp = course.source_expires_on
    if state == ExpiryState.EXPIRED:
        return S.drawer_expiry_expired.format(date=exp), True
    if state == ExpiryState.SOON:
        days = (date.fromisoformat(exp) - today).days
        if days <= 0:
            return S.drawer_expiry_today.format(date=exp), True
        return S.drawer_expiry_soon.format(date=exp, days=days), True
    return S.drawer_expiry_set.format(date=exp), False


# ----------------------------------------------------------------------
# 面板元件
# ----------------------------------------------------------------------


class _Cover(QWidget):
    """16:9 封面（沒有圖片時顯示講師色塊）；高度跟著寬度走，捲軸出現讓內容變窄時也一樣。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._label = ""
        self._bg = "#3A4A6B"
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return round(width * 9 / 16)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, self.heightForWidth(240))

    def set_cover(self, pixmap: QPixmap | None, instructor: str, title: str) -> None:
        self._pixmap = pixmap
        self._label, self._bg = get_placeholder_info(instructor, title)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 8.0, 8.0)
        painter.setClipPath(path)
        pix = self._pixmap
        if pix is not None and not pix.isNull():
            # 等比例填滿並置中裁切
            pw, ph = pix.width(), pix.height()
            target = rect.width() / max(1.0, rect.height())
            if pw / max(1, ph) > target:
                cw = ph * target
                src = QRectF((pw - cw) / 2, 0, cw, ph)
            else:
                ch = pw / target
                src = QRectF(0, (ph - ch) / 2, pw, ch)
            painter.drawPixmap(rect, pix, src)
            return
        paint_placeholder(painter, rect, self._label, self._bg, 30)


class _Parts:
    """面板內容的元件庫。

    元件第一次建立與顯示都很慢，每換一門課就重建六十幾個，畫面會頓一下；所以收回來重複使用，只換內容。
    """

    def __init__(self, body: QWidget) -> None:
        self._body = body
        self._free: dict[str, list[QWidget]] = {}
        self._used: list[tuple[str, QWidget]] = []

    def recycle(self) -> None:
        for kind, widget in reversed(self._used):
            self._free.setdefault(kind, []).append(widget)
        self._used = []

    def take(self, kind: str, make: Callable[[QWidget], QWidget]) -> QWidget:
        free = self._free.get(kind)
        widget = free.pop() if free else make(self._body)
        self._used.append((kind, widget))
        return widget

    def show_used(self, hidden: set[QWidget]) -> None:
        """沒用到的藏起來；hidden 是這門課用不到、要維持隱藏的。"""
        for widgets in self._free.values():
            for widget in widgets:
                widget.hide()
        for _kind, widget in self._used:
            widget.setVisible(widget not in hidden)


class _Section(QWidget):
    """分隔線與區塊名稱，右邊可以再放一個元件。"""

    def __init__(self, parent: QWidget, make_trailing: Callable[[QWidget], QWidget] | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(fluent.Divider(Qt.Orientation.Horizontal, self))
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        self.name = label("", self, Role.BodyStrong)
        row.addWidget(self.name, 1)
        self.trailing = make_trailing(self) if make_trailing is not None else None
        if self.trailing is not None:
            row.addWidget(self.trailing)
        lay.addLayout(row)


class _ButtonRow(QWidget):
    """一排會自動換行的小按鈕，最後可以再接一段說明。"""

    def __init__(self, parent: QWidget, icons: tuple[str, ...], colors: ThemeColors) -> None:
        super().__init__(parent)
        flow = FlowLayout(self, h_spacing=6, v_spacing=6)
        self._actions: list[Callable[[], None]] = [lambda: None] * len(icons)
        self.buttons = [button(" ", self, icon=icon, small=True) for icon in icons]
        for n, btn in enumerate(self.buttons):
            btn.clicked.connect(lambda _checked=False, n=n: self._actions[n]())
            flow.addWidget(btn)
        self.note = label("", self, Role.Caption, secondary=True)
        flow.addWidget(self.note)
        tint_icons(self, colors)

    def fill(self, *items: tuple[str, Callable[[], None]] | None, note: str = "") -> list[fluent.Button]:
        """每顆按鈕的（文字, 動作）；None 是不顯示。"""
        for n, (btn, item) in enumerate(zip(self.buttons, items, strict=True)):
            btn.setVisible(item is not None)
            btn.setEnabled(True)
            btn.setToolTip("")
            if item is not None:
                btn.setText(item[0])
                self._actions[n] = item[1]
        self.note.setText(note)
        self.note.setVisible(bool(note))
        return self.buttons


class _Facts(QWidget):
    """欄位名稱與內容兩欄；沒有內容的欄位不顯示。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(16)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._rows: list[tuple[fluent.Label, fluent.Label]] = []

    def fill(self, facts: list[tuple[str, str]]) -> None:
        while len(self._rows) < len(facts):
            pair = label("", self, secondary=True), _value_label(self)
            for column, lbl in enumerate(pair):
                self._grid.addWidget(lbl, len(self._rows), column, Qt.AlignmentFlag.AlignTop)
            self._rows.append(pair)
        for n, pair in enumerate(self._rows):
            for lbl, text in zip(pair, facts[n] if n < len(facts) else ("", "")):
                lbl.setText(text)
                lbl.setVisible(n < len(facts))


class _Tags(QWidget):
    def __init__(self, parent: QWidget, colors: ThemeColors) -> None:
        super().__init__(parent)
        self._colors = colors
        self._chips: list[Chip] = []
        FlowLayout(self, h_spacing=6, v_spacing=6)

    def fill(self, tags: list[str]) -> None:
        while len(self._chips) < len(tags):
            self._chips.append(Chip("", self, self._colors))
            self.layout().addWidget(self._chips[-1])
        for n, chip in enumerate(self._chips):
            chip.setText(tags[n] if n < len(tags) else "")
            chip.setVisible(n < len(tags))


def _value_label(parent: QWidget, *, muted: bool = False) -> fluent.Label:
    lbl = label("", parent, Role.Body, secondary=muted, wrap=True, selectable=True)
    # 網址與路徑沒有空白可以換行，寬度不能反過來撐開面板
    lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
    return lbl


class DetailDrawer(Surface):
    """課程詳細面板：寬視窗固定在右側，窄視窗由主視窗放進滑出的抽屜（`set_overlay`）。"""

    edit_requested = Signal(int)
    delete_requested = Signal(int)
    collapse_requested = Signal()
    status_message = Signal(str)
    folder_action_requested = Signal(str, int)  # FOLDER_ACTION_*, course_id
    purchase_requested = Signal(int)  # 願望清單「轉為已購買」
    rating_changed = Signal(int, int)  # course_id, 0～5
    color_requested = Signal(str)  # 找出封面顏色相近的課程，#rrggbb
    restore_requested = Signal(int)  # 從回收桶還原
    copy_cover_requested = Signal(int)

    COVER_DECODE_WIDTH = 760
    # 這門課才有的內容元件；換課程時先清掉，外部才不會拿到上一門課的
    _BODY_REFS = (
        "btn_open_url", "btn_copy_url", "btn_open_cloud", "btn_copy_passcode", "btn_copy_archive_pwd",
        "btn_open_archive", "btn_scan_folder", "btn_rename_folder", "btn_extract", "btn_view_tree",
        "btn_upload", "btn_rclone_cmd", "btn_mark_purchased", "lbl_expiry", "lbl_title", "lbl_notes",
        "steps", "lbl_step", "lbl_status", "btn_outline", "btn_copy_outline", "outline_box", "lbl_outline_match",
        "rating", "colors_box",
    )
    MAX_COLORS = 5
    MAX_OUTLINE_MATCHES = 3

    def __init__(self, image_store: ImageStore, colors: ThemeColors = LIGHT_COLORS, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(300)
        self._image_store = image_store
        self._colors = colors
        self._course: Course | None = None
        self._upload: tuple[int, str] | None = None  # 正在上傳這門課時的（百分比, 說明文字）
        self.cover: _Cover | None = None
        self._cover_cache: tuple[str, QPixmap | None] = ("", None)
        self.today: date | None = None  # 測試時可固定日期
        # 由主視窗提供；快照是長文字，顯示到這門課時才從資料庫讀取
        self.load_snapshot: Callable[[int], CourseSnapshot] = lambda _course_id: CourseSnapshot()
        self.load_folders: Callable[[int], list[str]] = lambda _course_id: []
        self.load_palette: Callable[[str], Palette] = lambda _filename: []
        self.load_thumb: Callable[[str], QPixmap | None] = lambda _filename: None  # 已經在記憶體裡的縮圖
        self.search_text = ""  # 目前的搜尋字；大綱裡有符合的內容時直接列出來
        self._outline_open = False
        self._build = 0  # 第幾次換內容

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        # 標頭只在抽屜模式出現；固定在右側時用指令列的按鈕收合
        self.header = QWidget(self)
        header = QHBoxLayout(self.header)
        header.setContentsMargins(16, 10, 8, 2)
        header.addWidget(label(S.btn_toggle_drawer, self.header, Role.BodyStrong), 1)
        self.btn_collapse = button(
            "", self.header, icon="close", style=ButtonStyle.Subtle, small=True,
            tip=S.drawer_collapse_tip, on_click=self.collapse_requested.emit,
        )
        header.addWidget(self.btn_collapse)
        self.header.hide()
        root.addWidget(self.header)

        # 可捲動內容
        self.scroll = ClearScroll(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.scroll, stretch=1)

        # 底部固定按鈕
        self.footer = QWidget(self)
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(16, 10, 12, 14)
        foot.setSpacing(8)
        self.btn_edit = button(
            S.drawer_btn_edit, self.footer, icon="edit", style=ButtonStyle.Accent, tip="Ctrl+E", on_click=self._on_edit
        )
        foot.addWidget(self.btn_edit)
        self.btn_restore = button(
            S.trash_restore, self.footer, icon="restore", style=ButtonStyle.Accent, on_click=self._on_restore
        )
        self.btn_restore.hide()
        foot.addWidget(self.btn_restore)
        self.btn_open_folder = button(
            S.drawer_btn_open_folder, self.footer, icon="folder",
            on_click=lambda: self._emit_folder_action(FOLDER_ACTION_OPEN),
        )
        foot.addWidget(self.btn_open_folder)
        foot.addStretch(1)
        self.more_menu = menu(self)
        self.act_copy_cover = self.more_menu.addAction(S.action_copy_cover)
        self.act_copy_cover.triggered.connect(self._on_copy_cover)
        self.cover_menu = menu(self)  # 在封面上按右鍵
        self.cover_menu.addAction(self.act_copy_cover)
        self.more_menu.addSeparator()
        self.act_delete = self.more_menu.addAction(S.drawer_delete_course)
        self.act_delete.triggered.connect(self._on_delete)
        self.btn_more = button(
            "", self.footer, icon="more", style=ButtonStyle.Subtle, tip=S.btn_more, on_click=self._popup_more
        )
        foot.addWidget(self.btn_more)
        root.addWidget(self.footer)

        tint_icons(self, colors)
        self._new_body()
        self.set_course(None)

    # ------------------------------------------------------------------
    @property
    def course(self) -> Course | None:
        return self._course

    def content_rect(self) -> QRect:
        """換課程時會移動的範圍；外框、標頭與底部的按鈕不動。"""
        return self.scroll.geometry()

    def set_overlay(self, overlay: bool) -> None:
        self.header.setVisible(overlay)

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        tint_icons(self, colors)
        self._new_body()
        self.set_course(self._course)

    def set_upload(self, course_id: int | None, percent: int = 0, detail: str = "") -> None:
        """主視窗在上傳進度變動時呼叫；不是目前這門課就只清掉進度。"""
        mine = self._course is not None and course_id is not None and self._course.id == course_id
        upload = (percent, detail) if mine else None
        if upload != self._upload:
            self._upload = upload
            self._refresh_steps()

    def _new_body(self) -> None:
        """建立空的內容容器；換課程時沿用同一個，只有換配色才重建。"""
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(16, 15, 16, 12)
        self.body_layout.setSpacing(8)
        self._parts = _Parts(self.body)
        self._reset_refs()
        self.scroll.setWidget(self.body)  # 舊內容由 QScrollArea 刪除
        self.scroll.clear_fill()

    def _start_body(self) -> None:
        self._build += 1
        self._reset_refs()
        self._hidden: set[QWidget] = set()
        self._parts.recycle()
        while self.body_layout.takeAt(0) is not None:
            pass

    def _show_body(self) -> None:
        self._parts.show_used(self._hidden)
        # 元件會重複使用，建立的先後和畫面上的順序不同，Tab 鍵的順序要重排
        stops = [
            widget for n in range(self.body_layout.count()) if (top := self.body_layout.itemAt(n).widget()) is not None
            for widget in (top, *top.findChildren(QWidget)) if widget.focusPolicy() & Qt.FocusPolicy.TabFocus
        ]
        for before, after in zip(stops, stops[1:]):
            QWidget.setTabOrder(before, after)
        QCoreApplication.sendPostedEvents(self.body, QEvent.Type.LayoutRequest.value)  # 馬上排好，不會先擠成一團

    def _reset_refs(self) -> None:
        if (box := getattr(self, "outline_box", None)) is not None:
            box.hide()
            box.deleteLater()
        for attr in self._BODY_REFS:
            if hasattr(self, attr):
                delattr(self, attr)
        self.cover = None

    def _put(self, kind: str, make: Callable[[QWidget], QWidget], *, left: bool = False) -> QWidget:
        """把一個元件接在內容最下面；同一種元件會重複使用。left：不撐滿寬度，靠左。"""
        widget = self._parts.take(kind, make)
        self.body_layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignLeft if left else Qt.AlignmentFlag(0))
        return widget

    def _content_width(self) -> int:
        m = self.body_layout.contentsMargins()
        return max(120, self.scroll.viewport().width() - m.left() - m.right())

    def _load_cover(self, course: Course) -> QPixmap | None:
        name = course.image_filename
        if not name:
            return None
        if self._cover_cache[0] == name:
            return self._cover_cache[1]
        thumb = self.load_thumb(name)
        if thumb is not None and thumb.width() >= self._content_width() * self.devicePixelRatioF():
            return thumb  # 縮圖就夠清楚，不必再讀一次原圖
        pix: QPixmap | None = None
        path = self._image_store.get_image_path(name) or self._image_store.get_thumb_path(name)
        if path is not None:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and size.width() > self.COVER_DECODE_WIDTH:
                reader.setScaledSize(
                    QSize(self.COVER_DECODE_WIDTH, round(size.height() * self.COVER_DECODE_WIDTH / size.width()))
                )
            img = reader.read()
            if not img.isNull():
                pix = QPixmap.fromImage(img)
        self._cover_cache = (name, pix)
        return pix

    def invalidate_cover(self, image_filename: str = "") -> None:
        if not image_filename or self._cover_cache[0] == image_filename:
            self._cover_cache = ("", None)

    # ------------------------------------------------------------------
    def set_course(self, course: Course | None) -> None:
        changed = course is None or self._course is None or course.id != self._course.id
        if changed:
            self._upload = None
        self._course = course
        self._start_body()
        self.footer.setVisible(course is not None)
        if course is None:
            self._build_empty()
            self._show_body()
            return
        self.btn_open_folder.setVisible(bool(course.local_folder.strip()))
        self.btn_edit.setVisible(not course.is_trashed)
        self.btn_restore.setVisible(course.is_trashed)
        self.act_copy_cover.setEnabled(self._has_cover_file(course))
        self.act_delete.setText(S.trash_delete_forever if course.is_trashed else S.drawer_delete_course)
        self._build_header(course)
        self._build_steps(course)
        self._build_facts(course)
        self._build_links(course)
        self._build_local(course)
        self._build_notes(course)
        self._build_outline(course)
        self.body_layout.addStretch(1)
        self._show_body()
        if changed:
            self.scroll.verticalScrollBar().setValue(0)

    def _build_empty(self) -> None:
        self.body_layout.addStretch(1)
        for text, role, secondary in (
            (S.drawer_empty_title, Role.BodyStrong, False),
            (S.drawer_empty_body, Role.Body, True),
        ):
            lbl = self._put(f"empty {role}", lambda p: label("", p, role, secondary=secondary, wrap=True))  # noqa: B023
            lbl.setText(text)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_layout.addStretch(2)

    # ---- 小元件 ----
    def _section_title(
        self, text: str, kind: str = "", make_trailing: Callable[[QWidget], QWidget] | None = None
    ) -> QWidget | None:
        """回傳右邊的元件。"""
        section = self._put(f"section {kind}", lambda p: _Section(p, make_trailing))
        section.name.setText(text)
        return section.trailing

    def _value(self, text: str, *, muted: bool = False, tip: str = "") -> fluent.Label:
        lbl = self._put(f"value {muted}", lambda p: _value_label(p, muted=muted))
        lbl.setText(text)
        lbl.setToolTip(tip)
        return lbl

    def _caption(self, text: str) -> None:
        self._put("caption", lambda p: label("", p, Role.Caption, secondary=True, wrap=True)).setText(text)

    def _buttons(self, *icons: str) -> _ButtonRow:
        return self._put(f"buttons {icons}", lambda p: _ButtonRow(p, icons, self._colors))

    def _copy(self, btn: QPushButton, text: str) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        original, build = btn.text(), self._build
        if original == S.drawer_copied:  # 連按兩次，等第一次排的恢復原狀
            return
        btn.setText(S.drawer_copied)
        self.status_message.emit(S.status_copied_text)
        # 換成別門課後，同一顆按鈕已經有新的文字，不可以再改回來
        QTimer.singleShot(1300, btn, lambda: btn.setText(original) if build == self._build else None)

    def _link_row(
        self,
        caption: str,
        url: str,
        *,
        open_attr: str = "",
        copy_attr: str = "",
        always_open_button: bool = False,
    ) -> None:
        """名稱＋網址（可選取）＋「開啟」「複製」按鈕。"""
        self._caption(caption)
        shown = url if len(url) <= 72 else url[:69] + "…"
        self._value(shown, tip=url if shown != url else "")
        safe = is_safe_https_url(url)
        can_open = safe or always_open_button
        row = self._buttons("open", "copy")
        btn_open, btn_copy = row.fill(
            (S.drawer_btn_open, lambda: open_course_url_safely(self, url)) if can_open else None,
            (S.drawer_btn_copy, lambda: self._copy(btn_copy, url)),
        )
        btn_open.setEnabled(safe)
        if not safe:
            btn_open.setToolTip(S.drawer_open_url_disabled_tip)
        if open_attr and can_open:
            setattr(self, open_attr, btn_open)
        if copy_attr:
            setattr(self, copy_attr, btn_copy)

    def _secret_row(self, passcode: str, archive_pwd: str, *, primary: bool) -> None:
        if not passcode and not archive_pwd:
            return
        btn, btn2 = self._buttons("copy", "copy").fill(
            (S.drawer_passcode.format(code=passcode), lambda: self._copy(btn, passcode)) if passcode else None,
            (S.drawer_btn_copy_archive_pwd, lambda: self._copy(btn2, archive_pwd)) if archive_pwd else None,
        )
        btn.setToolTip(S.drawer_btn_copy_passcode)
        if primary and passcode:
            self.btn_copy_passcode = btn
        if primary and archive_pwd:
            self.btn_copy_archive_pwd = btn2

    def refresh_colors(self) -> None:
        """重畫封面顏色；背景分析完成後也會呼叫。"""
        if self._course is None:
            return
        flow = self.colors_box.layout()
        palette = self.load_palette(self._course.image_filename)[: self.MAX_COLORS]
        for n in range(max(flow.count(), len(palette))):
            if n >= flow.count():
                swatch = Swatch(self.colors_box, "", "", "")
                swatch.clicked.connect(lambda _checked=False, s=swatch: self._on_swatch(s))
                flow.addWidget(swatch)
            swatch = flow.itemAt(n).widget()
            swatch.setVisible(n < len(palette))
            if n < len(palette):
                rgb, share = palette[n]
                code = "#%02x%02x%02x" % rgb
                name = color_text(name_of_color(rgb))
                swatch.set_color(code, code, S.color_swatch_tip.format(name=name, code=code.upper(), share=share))
        self.colors_box.setVisible(bool(palette))
        if not palette:
            self._hidden.add(self.colors_box)

    def _on_swatch(self, swatch: Swatch) -> None:
        color = swatch.color
        # 篩選後面板內容會換掉，要等目前的滑鼠事件處理完
        QTimer.singleShot(0, self, lambda: self.color_requested.emit(color))

    def _on_rated(self, rating: int) -> None:
        course_id = int(self._course.id)
        QTimer.singleShot(0, self, lambda: self.rating_changed.emit(course_id, rating))

    # ---- 各區塊 ----
    def _build_header(self, course: Course) -> None:
        self.cover = self._put("cover", self._make_cover)
        self.cover.set_cover(self._load_cover(course), course.instructor, course.title)
        has_file, policy = self._has_cover_file(course), Qt.ContextMenuPolicy
        self.cover.setToolTip(S.cover_copy_tip if has_file else "")
        self.cover.setContextMenuPolicy(policy.CustomContextMenu if has_file else policy.DefaultContextMenu)

        self.lbl_title = self._put("title", lambda p: label("", p, Role.Subtitle, wrap=True, selectable=True))
        self.lbl_title.setText(course.title)

        meta_parts = [course.instructor.strip() or S.card_no_instructor]
        site = extract_site_label(course.url)
        if site:
            meta_parts.append(site)
        self._secondary(" · ".join(meta_parts))

        self.rating = self._put("rating", self._make_rating, left=True)
        self.rating.set_rating(course.rating)
        self.rating.setEnabled(not course.is_trashed)

        self.colors_box = self._put("colors", self._make_colors_box)
        self.refresh_colors()

        if course.tags:
            self._put("tags", lambda p: _Tags(p, self._colors)).fill(course.tags)

        msg, warn = expiry_message(course, self.today)
        if warn:
            self.lbl_expiry = self._put("notice", lambda p: Notice(p, Tone.CAUTION))
            self.lbl_expiry.setText(msg)
        elif msg:
            self.lbl_expiry = self._secondary(msg)

        if course.is_wishlist and not course.is_trashed:
            self.btn_mark_purchased = self._put("purchase", self._make_purchase_button, left=True)

    def _secondary(self, text: str) -> fluent.Label:
        lbl = self._put("secondary", lambda p: label("", p, secondary=True, wrap=True))
        lbl.setText(text)
        return lbl

    def _make_cover(self, parent: QWidget) -> _Cover:
        cover = _Cover(parent)
        cover.customContextMenuRequested.connect(self._popup_cover_menu)
        return cover

    def _make_rating(self, parent: QWidget) -> StarRating:
        rating = StarRating(parent)
        rating.rated.connect(self._on_rated)
        return rating

    def _make_colors_box(self, parent: QWidget) -> QWidget:
        box = QWidget(parent)
        box.setAccessibleName(S.color_name)
        FlowLayout(box, h_spacing=6, v_spacing=6)
        return box

    def _make_purchase_button(self, parent: QWidget) -> fluent.Button:
        btn = button(
            S.drawer_btn_mark_purchased, parent, icon="check",
            on_click=lambda: self.purchase_requested.emit(int(self._course.id)),
        )
        tint_icons(btn, self._colors)
        return btn

    def _build_steps(self, course: Course) -> None:
        self.lbl_step = self._section_title(
            S.drawer_section_steps, "steps", lambda p: label("", p, Role.Caption, secondary=True)
        )
        self.steps = self._put("steps", lambda p: StepTrack(p, self._colors))
        self.lbl_status = self._put("status", lambda p: label("", p, wrap=True))
        self._refresh_steps()

    def _refresh_steps(self) -> None:
        course = self._course
        if course is None or not hasattr(self, "steps"):
            return
        percent, detail = self._upload or (None, "")
        state = step_state(course, percent)
        self.steps.set_state(state, highlight=not course.is_wishlist)
        if course.is_wishlist:
            self.lbl_step.setText("")
            self.lbl_status.setText(S.ownership_wishlist)
            return
        if state.done >= STEP_COUNT:
            self.lbl_step.setText(S.drawer_steps_done)
        else:
            self.lbl_step.setText(S.drawer_step_of.format(step=state.done + 1, total=STEP_COUNT))
        if percent is None:
            self.lbl_status.setText(download_status_label(course.download_status))
        else:
            self.lbl_status.setText(detail or S.card_uploading.format(percent=percent))

    def _build_facts(self, course: Course) -> None:
        """欄位名稱＋內容兩欄；沒填的欄位不顯示。"""
        integrity = course.integrity_status
        volume = course.local_volume_label.strip()
        if serial := course.local_volume_serial.strip():
            note = S.drawer_volume_serial.format(serial=serial)
            volume = S.fmt_paren.format(text=volume, note=note) if volume else note
        facts = (
            (S.drawer_price, format_price(course.price_amount, course.price_currency)),
            (S.drawer_channel, course.purchase_channel.strip()),
            (S.drawer_date, course.purchase_date or ""),
            (S.drawer_watch, watch_status_label(course.watch_status)),
            (S.drawer_subtitle, subtitle_type_label(course.subtitle_type)),
            (S.drawer_assets, S.attr_has_assets if course.has_assets else ""),
            (S.drawer_integrity, "" if integrity == IntegrityStatus.UNKNOWN.value else integrity_status_label(integrity)),
            (S.drawer_folders, S.fmt_list_separator.join(self.load_folders(int(course.id)))),
            (S.drawer_media_label, course.archive_media_label.strip()),
            (S.drawer_volume, volume),
            (S.drawer_added_label, format_iso_to_local(course.created_at)[:10]),
        )
        self._put("divider", lambda p: fluent.Divider(Qt.Orientation.Horizontal, p))
        self._put("facts", _Facts).fill([(name, value) for name, value in facts if value])

    def _build_links(self, course: Course) -> None:
        self._section_title(S.drawer_section_links)
        if course.url.strip():
            self._link_row(
                S.drawer_source_link,
                course.url.strip(),
                open_attr="btn_open_url",
                copy_attr="btn_copy_url",
                always_open_button=True,
            )
        else:
            self._value(S.detail_no_url, muted=True)
        if course.cloud_url.strip():
            provider = detect_cloud_provider_label(course.cloud_url)
            self._link_row(S.fmt_paren.format(text=S.drawer_cloud_link, note=provider), course.cloud_url.strip(), open_attr="btn_open_cloud")
        self._secret_row(course.cloud_passcode.strip(), course.archive_password.strip(), primary=True)
        if course.archive_url.strip():
            self._link_row(S.drawer_archive_link, course.archive_url.strip(), open_attr="btn_open_archive")
        for n, res in enumerate(course.resources, start=1):
            caption = res.label.strip() or S.drawer_resource_unnamed.format(n=n)
            if res.url.strip():
                self._link_row(caption, res.url.strip())
            else:
                self._caption(caption)
            self._secret_row(res.passcode.strip(), res.archive_password.strip(), primary=False)

    def _emit_folder_action(self, action: str) -> None:
        if self._course is not None and self._course.id is not None:
            self.folder_action_requested.emit(action, int(self._course.id))

    def _build_local(self, course: Course) -> None:
        folder = course.local_folder.strip()
        if not folder:
            return
        self._section_title(S.drawer_section_local)
        self._value(folder)
        if course.folder_scanned_at:
            info = S.drawer_folder_scan.format(
                size=format_size_bytes(course.folder_size_bytes), videos=course.folder_video_count or 0
            )
            self._caption(info + " · " + S.drawer_scanned_at.format(date=format_iso_to_local(course.folder_scanned_at)[:10]))
            if course.folder_has_archives:
                self._put(
                    "archives", lambda p: Chip(S.drawer_folder_archives, p, self._colors, Tone.CAUTION, "alert"), left=True
                )
        else:
            self._caption(S.drawer_folder_not_scanned)
        actions = (
            ("btn_scan_folder", S.drawer_btn_scan, "scan", FOLDER_ACTION_SCAN),
            ("btn_rename_folder", S.drawer_btn_rename, "edit", FOLDER_ACTION_RENAME),
            ("btn_extract", S.drawer_btn_extract, "extract", FOLDER_ACTION_EXTRACT),
            ("btn_view_tree", S.drawer_btn_tree if course.folder_scanned_at else "", "tree", FOLDER_ACTION_TREE),
            ("btn_upload", S.drawer_btn_upload, "upload", FOLDER_ACTION_UPLOAD),
            ("btn_rclone_cmd", S.drawer_btn_rclone_cmd, "terminal", FOLDER_ACTION_RCLONE_CMD),
        )
        row = self._buttons(*(icon for _attr, _text, icon, _action in actions))
        buttons = row.fill(*(
            (text, lambda a=action: self._emit_folder_action(a)) if text else None for _attr, text, _icon, action in actions
        ))
        for (attr, text, _icon, _action), btn in zip(actions, buttons):
            if text:
                setattr(self, attr, btn)

    def _build_notes(self, course: Course) -> None:
        self._section_title(S.drawer_section_notes)
        notes = course.notes.strip()
        self.lbl_notes = self._value(notes or S.drawer_no_notes, muted=not notes)

    def _build_outline(self, course: Course) -> None:
        snapshot = self.load_snapshot(int(course.id))
        if snapshot.is_empty:
            self._section_title(S.drawer_section_outline)
            self._caption(S.drawer_outline_none)
            return
        self.btn_outline = self._section_title(
            S.drawer_section_outline, "outline",
            lambda p: button("", p, style=ButtonStyle.Subtle, small=True, on_click=self._toggle_outline),
        )

        text = "\n\n".join(part for part in (snapshot.description, snapshot.syllabus) if part)
        keyword = self.search_text.strip()
        matches = [line.strip() for line in text.splitlines() if keyword and fold(keyword) in fold(line)]
        if matches:
            self._caption(S.drawer_outline_match.format(keyword=keyword))
            self.lbl_outline_match = self._put("plain", self._plain_text)
            self.lbl_outline_match.setText("\n".join(matches[: self.MAX_OUTLINE_MATCHES]))

        captured = format_iso_to_local(snapshot.captured_at)[:10] if snapshot.captured_at else ""
        (self.btn_copy_outline,) = self._buttons("copy").fill(
            (S.drawer_outline_copy, lambda: self._copy(self.btn_copy_outline, text)),
            note=S.outline_captured_at.format(date=captured) if captured else "",
        )

        # 內容可能很長，每門課都用新的，展開時才放進去
        self.outline_box = QWidget(self.body)
        QVBoxLayout(self.outline_box).setContentsMargins(0, 0, 0, 0)
        self._outline_parts = [
            (S.drawer_outline_description, snapshot.description), (S.drawer_outline_syllabus, snapshot.syllabus)
        ]
        self.body_layout.addWidget(self.outline_box)
        self._sync_outline()

    @staticmethod
    def _plain_text(parent: QWidget) -> fluent.Label:
        lbl = _value_label(parent)
        lbl.setTextFormat(Qt.TextFormat.PlainText)  # 網頁文字可能含有角括號，不可當成 HTML
        return lbl

    def _toggle_outline(self) -> None:
        self._outline_open = not self._outline_open
        self._sync_outline()

    def _sync_outline(self) -> None:
        """第一次展開才放進長文字，切換課程時就不必每次重新排版。"""
        opened = self._outline_open
        layout = self.outline_box.layout()
        if opened and layout.count() == 0:
            for caption, text in self._outline_parts:
                if text:
                    layout.addWidget(label(caption, self.outline_box, Role.Caption, secondary=True))
                    lbl = self._plain_text(self.outline_box)
                    lbl.setText(text)
                    layout.addWidget(lbl)
        self.outline_box.setVisible(opened)
        self.btn_outline.setText(S.drawer_outline_hide if opened else S.drawer_outline_show)
        self.btn_outline.setAccessibleName(S.drawer_outline_hide_name if opened else S.drawer_outline_show_name)

    # ------------------------------------------------------------------
    def _has_cover_file(self, course: Course) -> bool:
        return bool(course.image_filename) and self._image_store.get_image_path(course.image_filename) is not None

    def _popup_cover_menu(self, pos: QPoint) -> None:
        self.cover_menu.popup(self.cover.mapToGlobal(pos))

    def _on_copy_cover(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.copy_cover_requested.emit(int(self._course.id))

    def _popup_more(self) -> None:
        # 按鈕在面板右下角，選單往上開才不會超出視窗
        size = self.more_menu.sizeHint()
        self.more_menu.popup(self.btn_more.mapToGlobal(self.btn_more.rect().topRight()) - QPoint(size.width(), size.height()))

    def _on_edit(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.edit_requested.emit(int(self._course.id))

    def _on_restore(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.restore_requested.emit(int(self._course.id))

    def _on_delete(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.delete_requested.emit(int(self._course.id))
