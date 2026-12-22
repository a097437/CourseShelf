"""封面主色分析：從圖片取出幾個主要顏色，供「封面顏色」篩選比對。

結果存成短字串（例如 `d97757:62,1f1e1d:30`，數字是佔畫面的百分比），以圖片檔名為鍵，圖片不變就不必重算。
"""

from __future__ import annotations

import colorsys
from pathlib import Path
import re

from PIL import Image, UnidentifiedImageError

Rgb = tuple[int, int, int]
Palette = list[tuple[Rgb, int]]

COLOR_MONO = "mono"  # 整張都是黑白灰
# 固定色票：識別字與畫面上顯示的顏色
NAMED_COLORS: tuple[tuple[str, str], ...] = (
    (COLOR_MONO, ""),
    ("black", "#141414"),
    ("white", "#ffffff"),
    ("gray", "#9a9a9a"),
    ("brown", "#a47f57"),
    ("pink", "#ff85b3"),
    ("red", "#ff2d2d"),
    ("orange", "#ffa14a"),
    ("yellow", "#ffd93b"),
    ("green", "#46c68e"),
    ("teal", "#4fc4c4"),
    ("blue", "#2f78ea"),
    ("purple", "#7650ea"),
)

_SAMPLE_SIZE = 72
_MIN_SHARE = 3  # 佔不到這個百分比的顏色不記錄
_MATCH_SHARE = 12  # 固定色票至少要佔這麼多才算
_CUSTOM_SHARE = 6
_CUSTOM_DISTANCE = 24.0  # Lab 色差；約略是「看起來是同一種顏色」的範圍
_NEUTRAL_CHROMA = 10.0
_HEX_RE = re.compile(r"^#[0-9a-f]{6}$")


def _lab(rgb: Rgb) -> tuple[float, float, float]:
    def linear(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    r, g, b = (linear(v) for v in rgb)
    x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047)
    y = f(0.2126 * r + 0.7152 * g + 0.0722 * b)
    z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def _distance(a: Rgb, b: Rgb) -> float:
    return sum((p - q) ** 2 for p, q in zip(_lab(a), _lab(b))) ** 0.5


def color_name(rgb: Rgb) -> str:
    """把任意顏色歸到固定色票的其中一種。"""
    light, a, b = _lab(rgb)
    chroma = (a * a + b * b) ** 0.5
    if light < 14 or (light < 24 and chroma < 14):
        return "black"
    if chroma < _NEUTRAL_CHROMA:
        return "white" if light > 91 else "gray"
    hue = colorsys.rgb_to_hsv(*(v / 255 for v in rgb))[0] * 360
    if hue < 14 or hue >= 345:
        return "pink" if light > 68 else "red"
    if hue < 44:
        return "brown" if light < 62 and chroma < 62 else "orange"
    if hue < 68:
        return "brown" if light < 52 else "yellow"
    if hue < 164:
        return "green"
    if hue < 194:
        return "teal"
    if hue < 252:
        return "blue"
    if hue < 290:
        return "purple"
    return "pink" if light > 45 else "purple"


def extract_palette(path: Path | str) -> str:
    """分析一張圖片；讀不到或格式不支援時回傳空字串。"""
    try:
        with Image.open(path) as source:
            source.draft("RGB", (_SAMPLE_SIZE * 2, _SAMPLE_SIZE * 2))
            source.thumbnail((_SAMPLE_SIZE, _SAMPLE_SIZE))
            rgba = source.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
        quantized = image.quantize(12, method=Image.Quantize.MEDIANCUT).convert("RGB")
        counts = quantized.getcolors(256) or []
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        return ""
    total = sum(n for n, _rgb in counts) or 1
    merged: list[list] = []
    for n, rgb in sorted(counts, reverse=True):
        near = next((m for m in merged if _distance(m[0], rgb) < 12), None)
        if near is not None:
            near[1] += n
        else:
            merged.append([rgb, n])
    shares = [(rgb, round(n * 100 / total)) for rgb, n in merged]
    return ",".join("%02x%02x%02x:%d" % (*rgb, share) for rgb, share in shares if share >= _MIN_SHARE)


def parse_palette(text: str) -> Palette:
    result: Palette = []
    for part in text.split(","):
        code, _, share = part.partition(":")
        if len(code) == 6 and share.isdigit():
            result.append(((int(code[:2], 16), int(code[2:4], 16), int(code[4:], 16)), int(share)))
    return result


def is_custom_color(value: str) -> bool:
    return bool(_HEX_RE.match(value.lower()))


def palette_matches(palette: Palette, wanted: str) -> bool:
    """wanted 是固定色票的識別字，或自訂顏色 `#rrggbb`。"""
    if not palette:
        return False
    if is_custom_color(wanted):
        target = (int(wanted[1:3], 16), int(wanted[3:5], 16), int(wanted[5:7], 16))
        return any(share >= _CUSTOM_SHARE and _distance(rgb, target) <= _CUSTOM_DISTANCE for rgb, share in palette)
    shares: dict[str, int] = {}
    for rgb, share in palette:
        name = color_name(rgb)
        shares[name] = shares.get(name, 0) + share
    if wanted == COLOR_MONO:
        return not set(shares) - {"black", "white", "gray"}
    return shares.get(wanted, 0) >= _MATCH_SHARE
