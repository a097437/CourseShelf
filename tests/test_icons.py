"""小圖示：取自 FluentQt 內附的圖示字型。"""

from __future__ import annotations

from pathlib import Path
import re

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor

from courseshelf.ui.icons import ICONS, SWATCH, _glyphs, make_icon


def _ink(name: str, color: str = "#204080", scale: float = 1.0):
    """圖示裡有顏色的像素位置與顏色。"""
    image = make_icon(name, color).pixmap(QSize(16, 16), scale).toImage()
    pixels = ((x, y, image.pixelColor(x, y)) for x in range(image.width()) for y in range(image.height()))
    return [(x, y, c) for x, y, c in pixels if c.alpha() > 40]


@pytest.mark.parametrize("name", [*ICONS, SWATCH])
def test_every_icon_is_drawn_in_the_requested_color(qapp, name) -> None:
    ink = _ink(name)
    assert len(ink) >= 6
    strongest = max(ink, key=lambda item: item[2].alpha())[2]
    wanted = QColor("#204080")
    assert abs(strongest.red() - wanted.red()) < 12 and abs(strongest.blue() - wanted.blue()) < 12


def test_icon_names_exist_in_the_bundled_catalog(qapp) -> None:
    """升級 FluentQt 後若有圖示改名，這裡會先發現。"""
    assert [name for name, sizes in _glyphs().items() if not sizes] == []
    assert set(_glyphs()) == set(ICONS)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 1.75, 2.0, 3.0])
def test_icons_are_sharp_at_common_display_scales(qapp, scale) -> None:
    pixmap = make_icon("settings", "#000000").pixmap(QSize(16, 16), scale)
    assert pixmap.width() == round(16 * scale)
    assert pixmap.devicePixelRatio() == pytest.approx(scale)


def test_unknown_icon_is_rejected(qapp) -> None:
    with pytest.raises(ValueError):
        make_icon("no-such-icon", "#000000")


def test_no_icon_is_defined_without_being_used() -> None:
    package = Path(__file__).resolve().parents[1] / "courseshelf"
    source = "\n".join(p.read_text(encoding="utf-8") for p in package.rglob("*.py") if p.name != "icons.py")
    assert [name for name in ICONS if not re.search(rf'"{name}"', source)] == []
