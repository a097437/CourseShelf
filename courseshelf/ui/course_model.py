"""課程清單 Qt ListModel（搭配虛擬化繪製支援大量課程順暢捲動）。"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt

from courseshelf.models import Course
from courseshelf.url_parser import extract_site_label

COURSE_ROLE = Qt.ItemDataRole.UserRole + 1
SITE_LABEL_ROLE = Qt.ItemDataRole.UserRole + 2
NOTES_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 3


def _make_notes_preview(notes: str) -> list[str]:
    """預先擷取前兩段非空筆記行，減少繪製時的字串處理開銷。"""
    if not notes.strip():
        return []
    lines = [ln.strip() for ln in notes.splitlines() if ln.strip()]
    return lines[:2]


class CourseListModel(QAbstractListModel):
    """提供給 QListView 的高效能課程資料模型。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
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
        return None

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
