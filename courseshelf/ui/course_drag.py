"""拖曳課程：放到左側資料夾、回收桶，或在手動排序時調整順序。"""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QDrag, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from courseshelf.ui.theme import current_colors

MIME_COURSES = "application/x-courseshelf-courses"


def dragged_ids(mime: QMimeData) -> list[int]:
    raw = bytes(mime.data(MIME_COURSES)).decode("ascii", "ignore")
    return [int(part) for part in raw.split(",") if part.isdigit()]


def course_mime(ids: list[int]) -> QMimeData:
    mime = QMimeData()
    mime.setData(MIME_COURSES, ",".join(str(i) for i in ids).encode("ascii"))
    return mime


def _badge(source: QWidget, text: str) -> QPixmap:
    """跟著滑鼠走的小標籤。"""
    colors = current_colors()
    fm = QFontMetrics(source.font())
    text = fm.elidedText(text, Qt.TextElideMode.ElideRight, 240)
    width, height = fm.horizontalAdvance(text) + 24, fm.height() + 12
    ratio = source.devicePixelRatioF()
    pixmap = QPixmap(round(width * ratio), round(height * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(source.font())
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors.accent))
    painter.drawRoundedRect(QRectF(0, 0, width, height), 6, 6)
    painter.setPen(QColor(colors.accent_fg))
    painter.drawText(QRectF(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap


def start_course_drag(source: QWidget, ids: list[int], text: str) -> None:
    drag = QDrag(source)
    drag.setMimeData(course_mime(ids))
    drag.setPixmap(_badge(source, text))
    drag.setHotSpot(QPoint(-12, -8))
    drag.exec(Qt.DropAction.MoveAction)
