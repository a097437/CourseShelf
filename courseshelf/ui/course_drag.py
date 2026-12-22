"""拖曳課程：放到左側資料夾、回收桶，或在手動排序時調整順序。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QMimeData, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QDrag, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from courseshelf.ui.theme import current_colors

MIME_COURSES = "application/x-courseshelf-courses"

PaintCover = Callable[[QPainter, QRectF], None]


def dragged_ids(mime: QMimeData) -> list[int]:
    raw = bytes(mime.data(MIME_COURSES)).decode("ascii", "ignore")
    return [int(part) for part in raw.split(",") if part.isdigit()]


def course_mime(ids: list[int]) -> QMimeData:
    mime = QMimeData()
    mime.setData(MIME_COURSES, ",".join(str(i) for i in ids).encode("ascii"))
    return mime


def drag_card(source: QWidget, text: str, paint_cover: PaintCover, *, stacked: bool = False) -> QPixmap:
    """跟著滑鼠走的小卡片：封面與名稱；一次拖好幾門課時，後面多疊一張。"""
    colors = current_colors()
    fm = QFontMetrics(source.font())
    text = fm.elidedText(text, Qt.TextElideMode.ElideRight, 170)
    cover, behind = QRectF(7, 7, 58, 36), 5 if stacked else 0
    text_width = fm.horizontalAdvance(text)
    card = QRectF(1, 1, cover.right() + 10 + text_width + 12, 48)
    ratio = source.devicePixelRatioF()
    pixmap = QPixmap(round((card.right() + behind + 1) * ratio), round((card.bottom() + behind + 1) * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    painter.setPen(QPen(QColor(colors.accent), 1.5))
    painter.setBrush(QColor(colors.bg_elevated))
    if stacked:
        painter.drawRoundedRect(card.translated(behind, behind), 8, 8)
    painter.drawRoundedRect(card, 8, 8)
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(cover, 4, 4)
    painter.setClipPath(clip)
    paint_cover(painter, cover)
    painter.restore()
    painter.setFont(source.font())
    painter.setPen(QColor(colors.text_primary))
    painter.drawText(
        QRectF(cover.right() + 10, card.top(), text_width + 2, card.height()),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        text,
    )
    painter.end()
    return pixmap


def start_course_drag(source: QWidget, ids: list[int], text: str, paint_cover: PaintCover) -> None:
    drag = QDrag(source)
    drag.setMimeData(course_mime(ids))
    drag.setPixmap(drag_card(source, text, paint_cover, stacked=len(ids) > 1))
    drag.setHotSpot(QPoint(-12, -8))
    drag.exec(Qt.DropAction.MoveAction)
