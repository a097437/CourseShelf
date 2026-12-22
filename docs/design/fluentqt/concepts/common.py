"""概念圖共用的小工具：文字、圖示、封面、標籤與保存刻度條。

只用 FluentQt 元件與 FluentQt 的主題色票；自己畫的小元件也從色票取色，
深淺色切換時能跟著變。
"""

from __future__ import annotations

import random

import fluentqt as f
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QSizePolicy, QWidget

from fixture import STAGE_INFO, STEPS, Course

Role = f.FontRole
TextRole = f.Label.TextColorRole


def tokens(widget: QWidget | None = None):
    return f.widget_theme_tokens(widget or QWidget())["colors"]


def color(name: str, widget: QWidget | None = None) -> QColor:
    return QColor(tokens(widget)[name])


def label(
    parent: QWidget,
    text: str,
    role=Role.Body,
    tone=None,
    *,
    elide: bool = False,
    wrap: bool = False,
    align=None,
) -> f.Label:
    lab = f.Label(text, parent)
    lab.setFluentTypography(role)
    if tone is not None:
        lab.setTextColorRole(tone)
    if elide:
        lab.setTextElideMode(Qt.TextElideMode.ElideRight)
        lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    if wrap:
        lab.setWordWrap(True)
    if align is not None:
        lab.setAlignment(align)
    return lab


def glyph(name: str) -> str:
    return getattr(f.Icons, name)


def glyph_pixmap(name: str, px: int, tint: QColor | None = None) -> QPixmap:
    icon = f.FontIcon()
    icon.setGlyph(glyph(name))
    icon.setIconSize(px)
    if tint is not None:
        icon.setColor(tint)
    icon.resize(px, px)
    dpr = QApplication.primaryScreen().devicePixelRatio()
    pm = QPixmap(round(px * dpr), round(px * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    icon.render(pm, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return pm


def glyph_icon(name: str, px: int = 16, tint: QColor | None = None) -> QIcon:
    return QIcon(glyph_pixmap(name, px, tint))


def font_icon(parent: QWidget, name: str, px: int = 16, tint: QColor | None = None) -> f.FontIcon:
    icon = f.FontIcon(parent)
    icon.setGlyph(glyph(name))
    icon.setIconSize(px)
    icon.setFixedSize(px + 4, px + 4)
    if tint is not None:
        icon.setColor(tint)
    return icon


def button(parent, text="", icon=None, style="standard", *, small=False, icon_only=False):
    btn = f.Button(text, parent)
    btn.setFluentStyle({
        "accent": f.Button.ButtonStyle.Accent,
        "standard": f.Button.ButtonStyle.Standard,
        "subtle": f.Button.ButtonStyle.Subtle,
    }[style])
    if icon:
        btn.setIconGlyph(glyph(icon))
        btn.setFluentLayout(
            f.Button.ButtonLayout.IconOnly if icon_only else f.Button.ButtonLayout.IconBefore
        )
    if small:
        btn.setFluentSize(f.Button.ButtonSize.Small)
    if icon_only and text:
        btn.setAccessibleName(text)
        btn.setToolTip(text)
        btn.setText("")
    return btn


def hbox(*, spacing=8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


# ---------------------------------------------------------------- 封面

CATEGORY_COLORS = {
    "插畫": ("#F2A46B", "#B84E78"),
    "3D": ("#6F8DFF", "#27307F"),
    "攝影": ("#86B9A9", "#21545A"),
    "動態設計": ("#F6C453", "#D9573A"),
    "剪輯": ("#9C88D6", "#35286A"),
    "調色": ("#E08A5F", "#28394D"),
    "水彩": ("#BFE0C9", "#4F8F69"),
}
CATEGORY_GLYPH = {
    "插畫": "Brush", "3D": "View", "攝影": "Camera", "動態設計": "Play",
    "剪輯": "Movie", "調色": "Color", "水彩": "Brush",
}


def cover_pixmap(course: Course, w: int, h: int, radius: float = 6) -> QPixmap:
    """依課程分類合成一張抽象封面（示範用，正式版顯示使用者自己的封面圖）。"""
    dpr = QApplication.primaryScreen().devicePixelRatio()
    pm = QPixmap(round(w * dpr), round(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    c1, c2 = CATEGORY_COLORS.get(course.category, ("#8AA0B8", "#34465A"))
    rng = random.Random(course.seed)
    shift = rng.uniform(-16, 16)

    def _shifted(hex_color: str) -> QColor:
        h, s_, v, a = QColor(hex_color).getHsvF()
        return QColor.fromHsvF(((h * 360 + shift) % 360) / 360, s_, v, a)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(clip)
    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0, _shifted(c1))
    grad.setColorAt(1, _shifted(c2))
    p.fillRect(QRectF(0, 0, w, h), grad)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(3):
        r = rng.uniform(0.25, 0.6) * h
        cx, cy = rng.uniform(0, w), rng.uniform(0, h)
        p.setBrush(QColor(255, 255, 255, rng.randint(22, 46)))
        p.drawEllipse(QPointF(cx, cy), r, r)
    wave = QPainterPath()
    y0 = h * rng.uniform(0.55, 0.75)
    wave.moveTo(-10, y0)
    wave.cubicTo(w * 0.3, y0 - h * 0.25, w * 0.6, y0 + h * 0.2, w + 10, y0 - h * 0.05)
    p.setPen(QPen(QColor(255, 255, 255, 60), max(2.0, h * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(wave)
    gpx = int(min(w, h) * 0.34)
    if gpx >= 12:
        g = glyph_pixmap(CATEGORY_GLYPH.get(course.category, "Document"), gpx, QColor(255, 255, 255, 215))
        p.drawPixmap(QPoint(int(w - gpx - h * 0.12), int(h - gpx - h * 0.12)), g)
    p.end()
    return pm


def cover_label(parent: QWidget, course: Course, w: int, h: int, radius: float = 6) -> QLabel:
    lab = QLabel(parent)
    lab.setPixmap(cover_pixmap(course, w, h, radius))
    lab.setFixedSize(w, h)
    lab.setAccessibleName(f"{course.title} 封面")
    return lab


# ---------------------------------------------------------------- 標籤（膠囊）

class Chip(QWidget):
    """小膠囊標籤。tone：neutral、accent、caution、success、critical。"""

    def __init__(self, text: str, parent=None, tone: str = "neutral", icon: str | None = None):
        super().__init__(parent)
        self._text = text
        self._tone = tone
        self._icon = icon
        self._font = f.font_for_role(Role.Caption)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font)
        extra = 16 if self._icon else 0
        return QSize(fm.horizontalAdvance(self._text) + 16 + extra, 22)

    def _colors(self):
        t = tokens(self)
        if self._tone == "accent":
            bg = QColor(t["accentDefault"]); bg.setAlphaF(0.12)
            return bg, QColor(t["textAccentPrimary"])
        if self._tone == "caution":
            return QColor(t["systemCautionBg"]), QColor(t["systemCaution"]).darker(150)
        if self._tone == "success":
            return QColor(t["systemSuccessBg"]), QColor(t["systemSuccess"])
        if self._tone == "critical":
            return QColor(t["systemCriticalBg"]), QColor(t["systemCritical"])
        return QColor(t["subtleSecondary"]), QColor(t["textSecondary"])

    def paintEvent(self, _event) -> None:
        bg, fg = self._colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        x = 8
        if self._icon:
            p.drawPixmap(QPoint(7, 4), glyph_pixmap(self._icon, 14, fg))
            x = 24
        p.setPen(fg)
        p.setFont(self._font)
        p.drawText(QRectF(x, 0, self.width() - x - 8, self.height()), Qt.AlignmentFlag.AlignVCenter, self._text)
        p.end()


# ---------------------------------------------------------------- 保存刻度條

class StepStrip(QWidget):
    """5 格保存刻度：下載 → 解壓 → 上傳 → 歸檔 → 雙備份。進行中的一格依百分比填入。"""

    def __init__(self, course: Course, parent=None, *, height: int = 4, gap: int = 3):
        super().__init__(parent)
        self._course = course
        self._gap = gap
        self.setFixedHeight(height)
        self.setAccessibleName(f"保存進度：{STAGE_INFO[course.stage][1]}")

    def paintEvent(self, _event) -> None:
        t = tokens(self)
        done, _ = STAGE_INFO[self._course.stage]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        n = len(STEPS)
        seg = (self.width() - self._gap * (n - 1)) / n
        h = self.height()
        rail = QColor(t["strokeDefault"]) if self._course.owned else QColor(t["strokeDivider"])
        for i in range(n):
            r = QRectF(i * (seg + self._gap), 0, seg, h)
            p.setBrush(rail)
            p.drawRoundedRect(r, h / 2, h / 2)
            if not self._course.owned:
                continue
            if i < done:
                p.setBrush(QColor(t["accentDefault"]))
                p.drawRoundedRect(r, h / 2, h / 2)
            elif i == done and self._course.progress is not None:
                part = QRectF(r.x(), 0, seg * self._course.progress / 100, h)
                p.setBrush(QColor(t["accentDefault"]))
                p.drawRoundedRect(part, h / 2, h / 2)
        p.end()


class StepTrack(QWidget):
    """放大版保存刻度：5 格加上步驟名稱，目前這一步用強調色粗體。"""

    def __init__(self, course: Course, parent=None):
        super().__init__(parent)
        self._course = course
        self._font = f.font_for_role(Role.Caption)
        self._strong = f.font_for_role(Role.BodyStrong)
        self.setFixedHeight(40)
        self.setAccessibleName(f"保存進度：{STAGE_INFO[course.stage][1]}")

    def paintEvent(self, _event) -> None:
        t = tokens(self)
        done, _ = STAGE_INFO[self._course.stage]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n, gap, h = len(STEPS), 4, 6
        seg = (self.width() - gap * (n - 1)) / n
        for i, name in enumerate(STEPS):
            r = QRectF(i * (seg + gap), 0, seg, h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["strokeDefault"]))
            p.drawRoundedRect(r, h / 2, h / 2)
            if i < done:
                p.setBrush(QColor(t["accentDefault"]))
                p.drawRoundedRect(r, h / 2, h / 2)
            elif i == done and self._course.progress is not None:
                p.setBrush(QColor(t["accentDefault"]))
                p.drawRoundedRect(QRectF(r.x(), 0, seg * self._course.progress / 100, h), h / 2, h / 2)
            current = i == done
            p.setFont(self._strong if current else self._font)
            p.setPen(QColor(t["textAccentPrimary"] if current else (t["textPrimary"] if i < done else t["textTertiary"])))
            p.drawText(QRectF(r.x(), h + 6, seg, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, name)
        p.end()


class StatusDot(QWidget):
    def __init__(self, tint: QColor, parent=None, size: int = 8):
        super().__init__(parent)
        self._tint = tint
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._tint)
        p.drawEllipse(QRectF(self.rect()))
        p.end()


def dot_pixmap(tint: QColor, size: int = 8, box: int = 16) -> QPixmap:
    dpr = QApplication.primaryScreen().devicePixelRatio()
    pm = QPixmap(round(box * dpr), round(box * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(tint)
    o = (box - size) / 2
    p.drawEllipse(QRectF(o, o, size, size))
    p.end()
    return pm


def stage_tone(stage: str) -> str:
    return {
        "not_downloaded": "neutral",
        "downloading": "accent",
        "pending_extract": "caution",
        "pending_upload": "accent",
        "uploaded_cloud": "accent",
        "archived_hdd": "success",
        "dual_backup": "success",
    }[stage]


def stage_color(stage: str, widget=None) -> QColor:
    t = tokens(widget)
    return QColor({
        "not_downloaded": t["textTertiary"],
        "downloading": t["accentDefault"],
        "pending_extract": t["systemCaution"],
        "pending_upload": t["accentDefault"],
        "uploaded_cloud": t["systemInfo"],
        "archived_hdd": t["systemSuccess"],
        "dual_backup": t["systemSuccess"],
    }[stage])


class Spacer(QWidget):
    def __init__(self, w=0, h=0, parent=None):
        super().__init__(parent)
        self.setFixedSize(w, h)
