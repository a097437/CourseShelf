"""以 QPainter 繪製的小型向量圖示（不依賴圖示字型或 SVG 外掛，深淺主題都清楚）。"""

from __future__ import annotations

from pathlib import Path
import tempfile

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

ICON_NAMES = (
    "open", "folder", "copy", "edit", "chevron", "close", "panel", "trash",
    "scan", "extract", "tree", "upload", "terminal", "grid", "list", "library",
    "heart", "clock", "alert", "cloud", "tag", "checklist", "settings", "add", "check",
)


def draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    """在 rect 內畫出指定圖示（線條風格，約 1.6px 粗）。"""
    s = min(rect.width(), rect.height())
    x0 = rect.left() + (rect.width() - s) / 2.0
    y0 = rect.top() + (rect.height() - s) / 2.0

    def p(fx: float, fy: float) -> QPointF:
        return QPointF(x0 + fx * s, y0 + fy * s)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, max(1.2, s * 0.085))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "add":
        painter.drawLine(p(0.15, 0.5), p(0.85, 0.5))
        painter.drawLine(p(0.5, 0.15), p(0.5, 0.85))
    elif name == "grid":
        for x in (0.12, 0.57):
            for y in (0.12, 0.57):
                painter.drawRoundedRect(QRectF(p(x, y), p(x + 0.31, y + 0.31)), s * 0.05, s * 0.05)
    elif name == "list":
        for y in (0.2, 0.5, 0.8):
            painter.drawPoint(p(0.14, y))
            painter.drawLine(p(0.35, y), p(0.88, y))
    elif name == "library":
        for x in (0.13, 0.38):
            painter.drawRoundedRect(QRectF(p(x, 0.16), p(x + 0.18, 0.84)), s * 0.03, s * 0.03)
        painter.drawLine(p(0.67, 0.19), p(0.87, 0.81))
    elif name == "heart":
        path = QPainterPath(p(0.5, 0.85))
        path.cubicTo(p(-0.3, 0.28), p(0.28, -0.08), p(0.5, 0.26))
        path.cubicTo(p(0.72, -0.08), p(1.3, 0.28), p(0.5, 0.85))
        painter.drawPath(path)
    elif name in ("clock", "alert"):
        painter.drawEllipse(QRectF(p(0.1, 0.1), p(0.9, 0.9)))
        painter.drawLine(p(0.5, 0.28), p(0.5, 0.52))
        if name == "clock":
            painter.drawLine(p(0.5, 0.52), p(0.67, 0.62))
        else:
            painter.drawPoint(p(0.5, 0.7))
    elif name == "check":
        painter.drawPolyline([p(0.12, 0.5), p(0.38, 0.76), p(0.88, 0.24)])
    elif name == "checklist":
        for y in (0.3, 0.7):
            painter.drawPolyline([p(0.1, y), p(0.2, y + 0.08), p(0.35, y - 0.1)])
            painter.drawLine(p(0.5, y), p(0.9, y))
    elif name == "settings":
        painter.drawEllipse(QRectF(p(0.21, 0.21), p(0.79, 0.79)))
        painter.drawEllipse(QRectF(p(0.41, 0.41), p(0.59, 0.59)))
        painter.translate(p(0.5, 0.5))
        for _ in range(8):
            painter.drawLine(QPointF(0, s * 0.29), QPointF(0, s * 0.4))
            painter.rotate(45)
    elif name == "tag":
        painter.drawPolygon([p(0.14, 0.14), p(0.5, 0.14), p(0.9, 0.54), p(0.54, 0.9), p(0.14, 0.5)])
        painter.drawPoint(p(0.34, 0.34))
    elif name == "open":  # 方框＋右上箭頭
        path = QPainterPath(p(0.45, 0.2))
        path.lineTo(p(0.2, 0.2))
        path.lineTo(p(0.2, 0.8))
        path.lineTo(p(0.8, 0.8))
        path.lineTo(p(0.8, 0.55))
        painter.drawPath(path)
        painter.drawLine(p(0.5, 0.5), p(0.84, 0.16))
        arrow = QPainterPath(p(0.58, 0.16))
        arrow.lineTo(p(0.84, 0.16))
        arrow.lineTo(p(0.84, 0.42))
        painter.drawPath(arrow)
    elif name == "folder":
        path = QPainterPath(p(0.12, 0.3))
        path.lineTo(p(0.4, 0.3))
        path.lineTo(p(0.48, 0.38))
        path.lineTo(p(0.88, 0.38))
        path.lineTo(p(0.88, 0.8))
        path.lineTo(p(0.12, 0.8))
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "copy":  # 兩張重疊的紙
        painter.drawRoundedRect(QRectF(p(0.34, 0.32), p(0.84, 0.86)), s * 0.08, s * 0.08)
        back = QPainterPath(p(0.66, 0.2))
        back.lineTo(p(0.66, 0.14))
        back.lineTo(p(0.16, 0.14))
        back.lineTo(p(0.16, 0.68))
        back.lineTo(p(0.24, 0.68))
        painter.drawPath(back)
    elif name == "edit":  # 鉛筆
        painter.drawLine(p(0.22, 0.78), p(0.72, 0.28))
        painter.drawLine(p(0.62, 0.18), p(0.82, 0.38))
        painter.drawLine(p(0.22, 0.78), p(0.18, 0.84))
        painter.drawLine(p(0.18, 0.84), p(0.3, 0.8))
    elif name == "chevron":  # 向下箭頭
        path = QPainterPath(p(0.2, 0.36))
        path.lineTo(p(0.5, 0.66))
        path.lineTo(p(0.8, 0.36))
        painter.drawPath(path)
    elif name == "close":
        painter.drawLine(p(0.25, 0.25), p(0.75, 0.75))
        painter.drawLine(p(0.75, 0.25), p(0.25, 0.75))
    elif name == "panel":  # 右側面板
        painter.drawRoundedRect(QRectF(p(0.12, 0.2), p(0.88, 0.8)), s * 0.07, s * 0.07)
        painter.drawLine(p(0.6, 0.2), p(0.6, 0.8))
    elif name == "trash":
        painter.drawLine(p(0.16, 0.26), p(0.84, 0.26))
        painter.drawLine(p(0.4, 0.26), p(0.42, 0.14))
        painter.drawLine(p(0.42, 0.14), p(0.58, 0.14))
        painter.drawLine(p(0.58, 0.14), p(0.6, 0.26))
        body = QPainterPath(p(0.24, 0.26))
        body.lineTo(p(0.3, 0.86))
        body.lineTo(p(0.7, 0.86))
        body.lineTo(p(0.76, 0.26))
        painter.drawPath(body)
    elif name == "scan":  # 放大鏡
        painter.drawEllipse(QRectF(p(0.16, 0.16), p(0.64, 0.64)))
        painter.drawLine(p(0.6, 0.6), p(0.84, 0.84))
    elif name == "extract":  # 盒子＋向下箭頭
        box = QPainterPath(p(0.14, 0.5))
        box.lineTo(p(0.14, 0.84))
        box.lineTo(p(0.86, 0.84))
        box.lineTo(p(0.86, 0.5))
        painter.drawPath(box)
        painter.drawLine(p(0.5, 0.14), p(0.5, 0.64))
        head = QPainterPath(p(0.32, 0.46))
        head.lineTo(p(0.5, 0.64))
        head.lineTo(p(0.68, 0.46))
        painter.drawPath(head)
    elif name == "tree":  # 樹狀清單
        painter.drawLine(p(0.22, 0.18), p(0.22, 0.74))
        painter.drawLine(p(0.22, 0.46), p(0.44, 0.46))
        painter.drawLine(p(0.22, 0.74), p(0.44, 0.74))
        painter.drawLine(p(0.12, 0.18), p(0.6, 0.18))
        painter.drawLine(p(0.56, 0.46), p(0.88, 0.46))
        painter.drawLine(p(0.56, 0.74), p(0.88, 0.74))
    elif name in ("upload", "cloud"):
        cloud = QPainterPath(p(0.3, 0.74))
        cloud.cubicTo(p(0.08, 0.74), p(0.08, 0.44), p(0.28, 0.44))
        cloud.cubicTo(p(0.3, 0.2), p(0.62, 0.16), p(0.68, 0.38))
        cloud.cubicTo(p(0.92, 0.38), p(0.94, 0.74), p(0.7, 0.74))
        if name == "cloud":
            cloud.closeSubpath()
        else:
            painter.drawLine(p(0.5, 0.86), p(0.5, 0.5))
            painter.drawPolyline([p(0.38, 0.62), p(0.5, 0.5), p(0.62, 0.62)])
        painter.drawPath(cloud)
    elif name == "terminal":  # 終端機提示字元
        painter.drawRoundedRect(QRectF(p(0.1, 0.18), p(0.9, 0.82)), s * 0.07, s * 0.07)
        prompt = QPainterPath(p(0.26, 0.38))
        prompt.lineTo(p(0.4, 0.5))
        prompt.lineTo(p(0.26, 0.62))
        painter.drawPath(prompt)
        painter.drawLine(p(0.48, 0.64), p(0.7, 0.64))
    painter.restore()


def make_icon(name: str, color: str | QColor, size: int = 16) -> QIcon:
    """產生 1x 與 2x 兩種解析度的 QIcon，高 DPI 螢幕上也銳利。"""
    icon = QIcon()
    for scale in (1, 2):
        px = QPixmap(size * scale, size * scale)
        px.fill(Qt.GlobalColor.transparent)
        painter = QPainter(px)
        draw_icon(painter, name, QRectF(0, 0, size * scale, size * scale), QColor(color))
        painter.end()
        px.setDevicePixelRatio(scale)
        icon.addPixmap(px)
    return icon


def _theme_asset_dir() -> Path:
    path = Path(tempfile.gettempdir()) / "CourseShelf_theme"
    path.mkdir(parents=True, exist_ok=True)
    return path


def icon_png_path(name: str, color: str, size: int = 24) -> str:
    """把圖示寫成 PNG（樣式表 url() 只能讀檔案），回傳正斜線路徑；同色同名只產生一次。"""
    safe_color = color.lstrip("#").lower()
    target = _theme_asset_dir() / f"{name}-{safe_color}-{size}.png"
    if not target.is_file():
        img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        draw_icon(painter, name, QRectF(0, 0, size, size), QColor(color))
        painter.end()
        tmp = target.with_suffix(".tmp.png")
        img.save(str(tmp), "PNG")
        tmp.replace(target)
    return target.as_posix()
