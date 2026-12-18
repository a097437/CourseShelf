"""課程清單 Qt ListModel（搭配虛擬化繪製支援大量課程順暢捲動）。"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal

from courseshelf.models import Course
from courseshelf.url_parser import extract_site_label

COURSE_ROLE = Qt.ItemDataRole.UserRole + 1
SITE_LABEL_ROLE = Qt.ItemDataRole.UserRole + 2
NOTES_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 3
CHECKED_ROLE = Qt.ItemDataRole.UserRole + 4


def _make_notes_preview(notes: str) -> list[str]:
    """預先擷取前兩段非空筆記行，減少繪製時的字串處理開銷。"""
    if not notes.strip():
        return []
    lines = [ln.strip() for ln in notes.splitlines() if ln.strip()]
    return lines[:2]


class CourseListModel(QAbstractListModel):
    """提供給 QListView 的高效能課程資料模型。"""

    # 勾選狀態改變時發出（參數為目前已勾選的總數）
    checked_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # 依 course.id 記錄勾選；跨搜尋／標籤篩選保留
        self._checked_ids: set[int] = set()
        self._courses: list[Course] = []
        self._site_labels: list[str] = []
        self._notes_previews: list[list[str]] = []
        self._image_to_rows: dict[str, list[int]] = {}

    def set_courses(self, courses: list[Course]) -> None:
        self.beginResetModel()
        self._courses = list(courses)
        self._site_labels = [extract_site_label(c.url) for c in self._courses]
        self._notes_previews = [_make_notes_preview(c.notes) for c in self._courses]
        self._image_to_rows.clear()
        for row, course in enumerate(self._courses):
            if course.image_filename:
                self._image_to_rows.setdefault(course.image_filename, []).append(row)
        self.endResetModel()

    @property
    def courses(self) -> list[Course]:
        return list(self._courses)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._courses)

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
        for row, course in enumerate(self._courses):
            if course.id == course_id:
                return row
        return -1

    def notify_thumbnail_loaded(self, image_filename: str) -> None:
        rows = self._image_to_rows.get(image_filename, [])
        for row in rows:
            if 0 <= row < len(self._courses):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])
