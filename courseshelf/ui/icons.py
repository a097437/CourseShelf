"""小圖示：取自 FluentQt 內附的 Fluent UI System Icons（MIT 授權），以向量圖形上色繪製。"""

from __future__ import annotations

from functools import lru_cache
import json
import math

import fluentqt
from PySide6.QtCore import QFile, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap, QTransform

from courseshelf.logging_setup import get_logger

_FONT = "FluentQt Icons"
_CATALOG = ":/res/icons/FluentQtIcons.json"
# 同一個圖示有多種設計尺寸，尺寸越小細節越少
_DESIGN_SIZES = (12, 16, 20, 24, 28, 32)
_EM = 1000
# 常見的螢幕縮放各準備一張，圖示才不會因為縮放而模糊
_SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)

# 程式裡的用途 → Fluent UI System Icons 的名稱（不含尺寸與樣式）
ICONS: dict[str, str] = {
    "add": "add",
    "ascending": "arrow_up",
    "alert": "error_circle",
    "back": "arrow_left",
    "backup": "archive",
    "board": "grid_kanban",
    "browse": "globe_search",
    "check": "checkmark",
    "checklist": "task_list_ltr",
    "clock": "clock",
    "close": "dismiss",
    "cloud": "cloud",
    "cloud_drive": "cloud_sync",
    "collapse": "panel_left_contract",
    "color": "color",
    "copy": "copy",
    "descending": "arrow_down",
    "download": "arrow_download",
    "drive": "hard_drive",
    "edit": "edit",
    "expand": "panel_left_expand",
    "extract": "folder_zip",
    "filter": "filter",
    "folder": "folder",
    "guide": "book_open_lightbulb",
    "health": "heart_pulse",
    "heart": "heart",
    "help": "question",
    "info": "info",
    "keyboard": "keyboard",
    "library": "library",
    "maximize": "maximize",
    "minimize": "subtract",
    "more": "more_horizontal",
    "next": "arrow_right",
    "open": "open",
    "options": "options",
    "panel": "panel_right",
    "reload": "arrow_clockwise",
    "search": "search",
    "scan": "folder_search",
    "shuffle": "arrow_shuffle",
    "star": "star",
    "stats": "data_histogram",
    "restore": "arrow_undo",
    "settings": "settings",
    "sort": "arrow_sort",
    "tag": "tag",
    "terminal": "window_console",
    "translate": "translate",
    "trash": "delete",
    "tree": "text_bullet_list_tree",
    "unfiled": "folder_prohibited",
    "unmaximize": "square_multiple",
    "upload": "cloud_arrow_up",
}
# 主題色系選單用的實心色塊，不是 Fluent 圖示
SWATCH = "swatch"


@lru_cache(maxsize=1)
def _glyphs() -> dict[str, dict[int, str]]:
    """每個圖示在各設計尺寸對應的字元。"""
    fluentqt.initialize_resources()
    file = QFile(_CATALOG)
    if not file.open(QIODevice.OpenModeFlag.ReadOnly):
        get_logger().warning("FluentQt icon catalog is missing; icons will be blank")
        return {}
    catalog = json.loads(bytes(file.readAll().data()))
    return {
        name: {
            size: chr(catalog[key])
            for size in _DESIGN_SIZES
            if (key := f"ic_fluent_{fluent_name}_{size}_regular") in catalog
        }
        for name, fluent_name in ICONS.items()
    }


@lru_cache(maxsize=256)
def _shape(name: str, size: int) -> QPainterPath:
    """圖示的外形，邊長換算成 1；挑最接近 size 的設計尺寸。"""
    path = QPainterPath()
    if name == SWATCH:
        path.addRoundedRect(QRectF(0.06, 0.06, 0.88, 0.88), 0.2, 0.2)
        return path
    if name not in ICONS:
        raise ValueError(f"unknown icon: {name}")
    glyphs = _glyphs().get(name)
    if not glyphs:
        return path
    font = QFont(_FONT)
    font.setPixelSize(_EM)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    path.addText(QPointF(0, _EM), font, glyphs[min(glyphs, key=lambda s: abs(s - size))])
    return QTransform.fromScale(1 / _EM, 1 / _EM).map(path)


@lru_cache(maxsize=8)
def outline_and_filled(name: str) -> tuple[QPainterPath, QPainterPath]:
    """圖示的線條款與實心款，邊長 1；FluentQt 只有線條款，實心款取它的外框。"""
    outline = _shape(name, 16)
    filled = QPainterPath()
    parts = outline.toSubpathPolygons()
    if parts:
        filled.addPolygon(max(parts, key=lambda p: p.boundingRect().width()))
    return outline, filled


def nearest_pixel(value: float) -> int:
    """四捨五入到螢幕像素。不用 round()：它遇到 .5 會取偶數，同一張卡片畫在不同地方時會差一個像素。"""
    return math.floor(value + 0.5)


def draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    """在 rect 正中央畫出指定圖示。"""
    side = min(rect.width(), rect.height())
    shape = _shape(name, round(side))
    origin = QPointF(rect.center().x() - side / 2, rect.center().y() - side / 2)
    # 對齊螢幕像素，細線才不會糊成兩排
    to_device = painter.deviceTransform()
    from_device, invertible = to_device.inverted()
    if invertible:
        point = to_device.map(origin)
        origin = from_device.map(QPointF(nearest_pixel(point.x()), nearest_pixel(point.y())))

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(origin)
    painter.scale(side, side)
    painter.fillPath(shape, color)
    painter.restore()


def make_icon(name: str, color: str | QColor, size: int = 16) -> QIcon:
    """產生各種螢幕縮放都清楚的 QIcon。"""
    _shape(name, size)  # 名稱不對要在動筆前就報錯；畫到一半中斷會讓 Qt 直接結束程式
    icon = QIcon()
    for scale in _SCALES:
        side = round(size * scale)
        px = QPixmap(side, side)
        px.setDevicePixelRatio(scale)
        px.fill(Qt.GlobalColor.transparent)
        painter = QPainter(px)
        draw_icon(painter, name, QRectF(0, 0, size, size), QColor(color))
        painter.end()
        icon.addPixmap(px)
    return icon
