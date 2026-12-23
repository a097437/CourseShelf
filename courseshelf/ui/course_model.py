"""課程清單 Qt ListModel（搭配虛擬化繪製支援大量課程順暢捲動）。"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QModelIndex, QStringListModel, Qt, Signal

from courseshelf.i18n import S
from courseshelf.models import Course, ExpiryState, format_size_bytes
from courseshelf.url_parser import extract_site_label

COURSE_ROLE = Qt.ItemDataRole.UserRole + 1
SITE_LABEL_ROLE = Qt.ItemDataRole.UserRole + 2
NOTES_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 3
CHECKED_ROLE = Qt.ItemDataRole.UserRole + 4
EXPIRY_ROLE = Qt.ItemDataRole.UserRole + 5
INFO_ROLE = Qt.ItemDataRole.UserRole + 6

INFO_NOTES = "notes"
INFO_FOLDER = "folder"


def _make_notes_preview(notes: str) -> list[str]:
    """預先擷取前兩段非空筆記行，減少繪製時的字串處理開銷。"""
    if not notes.strip():
        return []
    lines = [ln.strip() for ln in notes.splitlines() if ln.strip()]
    return lines[:2]


def make_info_line(course: Course) -> tuple[str, list[str], bool]:
    """卡片最下方的一行資訊：有筆記顯示筆記；沒有筆記改顯示本機資料夾資訊；都沒有就留白。

    回傳（種類, 文字行, 是否警示）。
    """
    notes = _make_notes_preview(course.notes)
    if notes:
        return INFO_NOTES, notes, False
    if course.folder_scanned_at:
        text = S.card_folder_info.format(
            size=format_size_bytes(course.folder_size_bytes),
            videos=course.folder_video_count or 0,
        )
        if course.folder_has_archives:
            text += f" · {S.card_folder_archives}"
        return INFO_FOLDER, [text], course.folder_has_archives
    if course.local_folder.strip():
        return INFO_FOLDER, [course.local_folder.strip()], False
    return "", [], False


class RowsModel(QStringListModel):
    """列數由 Qt 自己記的清單模型。

    排版時每門課都會問兩次列數，用 Python 回答，幾百門課每排一次就要多花一兩毫秒。
    子類別不可以再實作 rowCount，換好資料後呼叫 reset_rows。
    """

    _FLAGS = (
        Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDragEnabled
        | Qt.ItemFlag.ItemNeverHasChildren
    )

    def reset_rows(self, count: int) -> None:
        self.setStringList([""] * count)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        return self._FLAGS if index.isValid() else Qt.ItemFlag.NoItemFlags


class CourseListModel(RowsModel):
    """提供給 QListView 的高效能課程資料模型。"""

    # 勾選狀態改變時發出（參數為目前已勾選的總數）
    checked_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # 依 course.id 記錄勾選；跨搜尋／標籤篩選保留
        self._checked_ids: set[int] = set()
        self._courses: list[Course] = []
        self._site_labels: list[str] = []
        self._label_by_url: dict[str, str] = {}
        self._notes_previews: list[list[str]] = []
        self._expiry: list[ExpiryState] = []
        self._info: list[tuple[str, list[str], bool]] = []
        self._image_to_rows: dict[str, list[int]] = {}
        self._row_by_id: dict[int, int] = {}

    def set_courses(self, courses: list[Course], *, today: date | None = None) -> None:
        today = today or date.today()
        self._courses = list(courses)
        self._site_labels = [self._label_of(c.url) for c in self._courses]
        self._notes_previews = [_make_notes_preview(c.notes) for c in self._courses]
        self._expiry = [c.expiry_state(today) for c in self._courses]
        self._info = [make_info_line(c) for c in self._courses]
        self._row_by_id = {c.id: row for row, c in enumerate(self._courses) if c.id is not None}
        self._image_to_rows.clear()
        for row, course in enumerate(self._courses):
            if course.image_filename:
                self._image_to_rows.setdefault(course.image_filename, []).append(row)
        self.reset_rows(len(self._courses))

    def _label_of(self, url: str) -> str:
        """網址解析一次之後記著，重新整理時不必每門課都再算一次。"""
        if url not in self._label_by_url:
            self._label_by_url[url] = extract_site_label(url)
        return self._label_by_url[url]

    @property
    def courses(self) -> list[Course]:
        return list(self._courses)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._courses):
            return None

        course = self._courses[row]
        if role == Qt.ItemDataRole.DisplayRole:
            return course.title
        if role == COURSE_ROLE:
            return course
        if role == SITE_LABEL_ROLE:
            return self._site_labels[row]
        if role == NOTES_PREVIEW_ROLE:
            return self._notes_previews[row]
        if role == CHECKED_ROLE:
            return course.id is not None and course.id in self._checked_ids
        if role == EXPIRY_ROLE:
            return self._expiry[row]
        if role == INFO_ROLE:
            return self._info[row]
        return None

    # ---- 勾選狀態管理 ----
    @property
    def checked_ids(self) -> set[int]:
        return set(self._checked_ids)

    def is_checked(self, course_id: int | None) -> bool:
        return course_id is not None and course_id in self._checked_ids

    def _emit_row_changed(self, course_id: int) -> None:
        row = self.find_row_by_id(course_id)
        if row >= 0:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [CHECKED_ROLE])

    def _emit_all_changed(self) -> None:
        if self._courses:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self._courses) - 1, 0), [CHECKED_ROLE]
            )
        self.checked_changed.emit(len(self._checked_ids))

    def set_checked(self, course_id: int | None, checked: bool) -> None:
        if course_id is None:
            return
        if checked == (course_id in self._checked_ids):
            return
        if checked:
            self._checked_ids.add(course_id)
        else:
            self._checked_ids.discard(course_id)
        self._emit_row_changed(course_id)
        self.checked_changed.emit(len(self._checked_ids))

    def toggle_checked(self, course_id: int | None) -> bool:
        """切換勾選，回傳切換後是否為已勾選。"""
        if course_id is None:
            return False
        new_state = course_id not in self._checked_ids
        self.set_checked(course_id, new_state)
        return new_state

    def set_checked_ids(self, ids) -> None:
        self._checked_ids = {int(i) for i in ids if i is not None}
        self._emit_all_changed()

    def check_all_visible(self) -> None:
        for course in self._courses:
            if course.id is not None:
                self._checked_ids.add(course.id)
        self._emit_all_changed()

    def clear_checked(self) -> None:
        if not self._checked_ids:
            return
        self._checked_ids.clear()
        self._emit_all_changed()

    def prune_valid_ids(self, valid_ids) -> None:
        """移除已不存在（被刪除／匯入取代）的課程勾選。"""
        valid = set(valid_ids)
        stale = self._checked_ids - valid
        if stale:
            self._checked_ids -= stale
            self._emit_all_changed()

    def course_at(self, index: QModelIndex) -> Course | None:
        if not index.isValid():
            return None
        row = index.row()
        if 0 <= row < len(self._courses):
            return self._courses[row]
        return None

    def find_row_by_id(self, course_id: int) -> int:
        return self._row_by_id.get(course_id, -1)

    def course_by_id(self, course_id: int | None) -> Course | None:
        row = self._row_by_id.get(course_id, -1) if course_id is not None else -1
        return self._courses[row] if row >= 0 else None

    def notify_thumbnail_loaded(self, image_filename: str) -> None:
        rows = self._image_to_rows.get(image_filename, [])
        for row in rows:
            if 0 <= row < len(self._courses):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])
