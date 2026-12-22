"""卡片、詳細面板與表單共用的無圖封面。"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPixmapCache

_muted = False


def set_muted_covers(muted: bool) -> None:
    """莫蘭迪色系下，無圖封面也改用灰調，由 ThemeManager 切換主題時設定。"""
    global _muted
    _muted = muted


def cover_color(background: str) -> QColor:
    """無圖封面實際使用的底色；灰調時降低彩度並稍微提亮，白字仍有 4.5:1 以上的對比。"""
    color = QColor(background)
    if not _muted:
        return color
    hue, saturation, lightness, _alpha = color.getHslF()
    return QColor.fromHslF(hue, saturation * 0.45, lightness * 1.12)


def _pages(color: QColor, width: float, height: float, dpr: float) -> QPixmap:
    """底色加上兩角錯開的書頁。捲動時會大量重複繪製，所以依顏色與尺寸快取。"""
    w, h = max(1, round(width * dpr)), max(1, round(height * dpr))
    key = f"cover:{color.name()}:{w}x{h}@{dpr}"
    pixmap = QPixmap()
    if QPixmapCache.find(key, pixmap):
        return pixmap
    pixmap = QPixmap(w, h)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(color)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(0, 0, w / dpr, h / dpr)
    side = rect.height()
    for corner in (rect.topLeft(), rect.bottomRight()):
        painter.save()
        painter.translate(corner)
        painter.rotate(32)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 1))
        painter.setBrush(QColor(255, 255, 255, 16))
        for factor in (0.55, 0.43, 0.31):
            r = factor * side
            painter.drawRoundedRect(QRectF(-r, -r, 2 * r, 2 * r), side * 0.16, side * 0.16)
        painter.restore()
    painter.end()
    QPixmapCache.insert(key, pixmap)
    return pixmap


def paint_placeholder(
    painter: QPainter, rect: QRectF, label: str, background: str, font_pt: int,
    *, label_area: QRectF | None = None,
) -> None:
    """沿用講師色票與縮寫，在兩角繪製錯開的書頁。"""
    painter.save()
    painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    pages = _pages(cover_color(background), rect.width(), rect.height(), painter.device().devicePixelRatioF())
    painter.drawPixmap(rect, pages, QRectF(pages.rect()))
    font = QFont(painter.font())
    font.setPointSize(font_pt)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.white)
    painter.drawText(label_area or rect, Qt.AlignmentFlag.AlignCenter, label)
    painter.restore()
