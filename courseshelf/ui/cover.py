"""卡片、詳細面板與表單共用的無圖封面。"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen


def paint_placeholder(
    painter: QPainter, rect: QRectF, label: str, background: str, font_pt: int,
    *, label_area: QRectF | None = None,
) -> None:
    """沿用講師色票與縮寫，在兩角繪製錯開的書頁。"""
    painter.save()
    painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    painter.fillRect(rect, QColor(background))
    h = rect.height()
    for corner in (rect.topLeft(), rect.bottomRight()):
        painter.save()
        painter.translate(corner)
        painter.rotate(32)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 1))
        painter.setBrush(QColor(255, 255, 255, 16))
        for factor in (0.55, 0.43, 0.31):
            r = factor * h
            painter.drawRoundedRect(QRectF(-r, -r, 2 * r, 2 * r), h * 0.16, h * 0.16)
        painter.restore()
    font = QFont(painter.font())
    font.setPointSize(font_pt)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.white)
    painter.drawText(label_area or rect, Qt.AlignmentFlag.AlignCenter, label)
    painter.restore()
