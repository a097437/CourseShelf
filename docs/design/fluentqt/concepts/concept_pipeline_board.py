"""概念 B「保存流程看板」：精簡側欄＋流程比例條＋五條流程欄＋傳輸佇列。

特色：畫面本身就是保存流程。每一欄是一個步驟，課程卡片從左往右移動；
頂端的比例條顯示 468 門已購買課程在各步驟的分布。
"""

from __future__ import annotations

import fluentqt as f
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QVBoxLayout, QWidget

from common import (
    Chip,
    Role,
    TextRole,
    button,
    color,
    cover_label,
    font_icon,
    hbox,
    label,
)
from fixture import COURSES, EXPIRING, OWNED, STAGE_COUNTS, TRANSFERS, WISHLIST, Course
from shell import app_title_bar, new_window

ACCENT = "#0F7C74"  # 程式圖示的青綠書本，加深到白底文字對比 4.5 以上

BY_KEY = {c.key: c for c in COURSES}

# 五條流程欄：名稱、圖示、色相（取自程式圖示的書本顏色）、數量、下一步、可見課程、按鈕
LANES = (
    ("待下載", "Download", "#5B6B82",
     STAGE_COUNTS["not_downloaded"] + STAGE_COUNTS["downloading"], "下一步：下載到本機",
     ("studio", "watercolor"), "開始下載"),
    ("待解壓", "Folder", "#B7791F", STAGE_COUNTS["pending_extract"], "下一步：解壓與改名",
     ("blender",), "解壓"),
    ("待上傳", "Upload", "#D2553F", STAGE_COUNTS["pending_upload"], "下一步：上傳到雲端",
     ("light",), "上傳"),
    ("已上雲端", "Cloud", "#2855B8", STAGE_COUNTS["uploaded_cloud"], "下一步：搬到外接硬碟",
     ("kinetic", "ae"), "歸檔"),
    ("已歸檔", "Storage", "#1F8A5B", STAGE_COUNTS["archived_hdd"] + STAGE_COUNTS["dual_backup"],
     "硬碟 179 · 雙重備份 122", ("stylized3d", "story", "landscape"), None),
)


class PipelineRibbon(QWidget):
    """468 門已購買課程在 5 個步驟的比例條，下面標出每段的名稱與數量。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._font = f.font_for_role(Role.Caption)
        self._strong = f.font_for_role(Role.BodyStrong)
        self.setFixedHeight(44)
        self.setAccessibleName("保存流程分布")

    def paintEvent(self, _event) -> None:
        total = sum(lane[3] for lane in LANES)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h, gap = 10, 3
        usable = self.width() - gap * (len(LANES) - 1)
        x = 0.0
        text = color("textPrimary", self)
        muted = color("textSecondary", self)
        min_w = 92
        widths = [max(min_w, usable * lane[3] / total) for lane in LANES]
        scale = (usable - sum(w for w in widths if w == min_w)) / sum(w for w in widths if w != min_w)
        widths = [w if w == min_w else w * scale for w in widths]
        for lane, w in zip(LANES, widths):
            name, _, hue, count = lane[:4]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(hue))
            p.drawRoundedRect(QRectF(x, 0, w, h), h / 2, h / 2)
            p.setFont(self._strong)
            p.setPen(text)
            num = f"{count}"
            p.drawText(QRectF(x, h + 8, w, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, num)
            nw = QFontMetrics(self._strong).horizontalAdvance(num) + 6
            p.setFont(self._font)
            p.setPen(muted)
            p.drawText(QRectF(x + nw, h + 8, w - nw, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
            x += w + gap
        p.end()


class LaneHeader(QWidget):
    def __init__(self, hue: str, parent=None):
        super().__init__(parent)
        self._hue = QColor(hue)
        self.setFixedHeight(3)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._hue)
        p.drawRoundedRect(QRectF(self.rect()), 1.5, 1.5)
        p.end()


class Tile(f.Card):
    def __init__(self, course: Course, action: str | None, parent=None, *, selected=False):
        super().__init__(parent)
        self._selected = selected
        self.setAppearance(f.Card.Appearance.Layer)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        top = hbox(spacing=10)
        top.addWidget(cover_label(self, course, 40, 40, 6), 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = label(self, course.title, Role.BodyStrong, wrap=True)
        title.setFixedHeight(QFontMetrics(title.font()).lineSpacing() * 2 + 2)
        title.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        text.addWidget(title)
        meta = f"{course.instructor} · {course.size}" if course.size else course.instructor
        text.addWidget(label(self, meta, Role.Caption, TextRole.Secondary, elide=True))
        top.addLayout(text, 1)
        lay.addLayout(top)

        if course.progress is not None:
            bar = f.ProgressBar(self)
            bar.setRange(0, 100)
            bar.setValue(course.progress)
            bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            lay.addWidget(bar)
            verb = "上傳中" if course.stage == "pending_upload" else "下載中"
            row = hbox()
            row.addWidget(label(self, f"{verb} {course.progress}%", Role.Caption, TextRole.Accent))
            row.addStretch(1)
            row.addWidget(label(self, "剩 2 分 30 秒" if verb == "上傳中" else "剩 6 分鐘",
                                Role.Caption, TextRole.Secondary))
            lay.addLayout(row)
            return
        row = hbox(spacing=6)
        if course.expires_in_days is not None:
            row.addWidget(Chip(f"連結 {course.expires_in_days} 天後到期", self, "caution", "Clock"))
        elif course.stage == "pending_extract":
            row.addWidget(Chip(f"{course.extra.get('archives', 1)} 個壓縮檔", self, "neutral", "Folder"))
        elif course.stage == "dual_backup":
            row.addWidget(Chip("雙重備份", self, "success", "Shield"))
        elif course.stage == "archived_hdd":
            row.addWidget(Chip(course.volume, self, "neutral", "Storage"))
        elif course.stage == "uploaded_cloud":
            row.addWidget(Chip("Google 雲端", self, "neutral", "Cloud"))
        else:
            row.addWidget(Chip(course.price, self))
        row.addStretch(1)
        if action:
            row.addWidget(button(self, action, style="subtle", small=True))
        lay.addLayout(row)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._selected:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(color("accentDefault", self), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
        p.end()


class WishHint(QWidget):
    """虛線框提示：願望清單的課程購買後會從這一欄開始。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = hbox(spacing=8, margins=(12, 10, 12, 10))
        self.setLayout(lay)
        lay.addWidget(font_icon(self, "Heart", 16, color("textSecondary", self)))
        lay.addWidget(label(self, f"願望清單 {WISHLIST} 門，購買後從這裡開始", Role.Caption,
                            TextRole.Secondary, wrap=True), 1)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color("strokeStrong", self), 1, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        p.end()


def _lane(parent, lane, width: int) -> f.Card:
    name, icon, hue, count, hint, keys, action = lane
    card = f.Card(parent)
    card.setFixedWidth(width)
    card.setAppearance(f.Card.Appearance.LayerAlt)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(10, 0, 10, 10)
    lay.setSpacing(8)
    lay.addWidget(LaneHeader(hue, card))
    head = hbox(spacing=6, margins=(2, 6, 2, 0))
    head.addWidget(font_icon(card, icon, 16, QColor(hue)))
    head.addWidget(label(card, name, Role.BodyStrong))
    head.addStretch(1)
    head.addWidget(label(card, f"{count}", Role.Subtitle))
    lay.addLayout(head)
    lay.addWidget(label(card, hint, Role.Caption, TextRole.Tertiary))
    if name == "已上雲端":
        warn = hbox(spacing=6)
        warn.addWidget(Chip(f"{EXPIRING} 個連結快過期", card, "caution", "Clock"))
        warn.addStretch(1)
        warn.addWidget(button(card, "查看", style="subtle", small=True))
        lay.addLayout(warn)
    for key in keys:
        course = BY_KEY[key]
        lay.addWidget(Tile(course, action, card, selected=course.key == "light"))
    if name == "待下載":
        lay.addWidget(WishHint(card))
    more = count - len(keys)
    if more > 0:
        lay.addWidget(button(card, f"還有 {more} 門", "ChevronDown", "subtle", small=True),
                      0, Qt.AlignmentFlag.AlignLeft)
    lay.addStretch(1)
    return card


def _rail(parent) -> QWidget:
    rail = QWidget(parent)
    rail.setFixedWidth(56)
    lay = QVBoxLayout(rail)
    lay.setContentsMargins(8, 0, 8, 12)
    lay.setSpacing(4)
    for text, icon, selected in (
        ("全部課程", "AllApps", False), ("保存流程", "Sync", True), ("願望清單", "Heart", False),
        ("統計", "Calendar", False), ("雲端資源", "Cloud", False),
    ):
        btn = button(rail, text, icon, "subtle", icon_only=True)
        btn.setFixedSize(40, 36)
        if selected:
            btn.setCheckable(True)
            btn.setChecked(True)
            _Mark(btn).setGeometry(0, 10, 3, 16)
        lay.addWidget(btn)
    lay.addStretch(1)
    settings = button(rail, "設定", "Settings", "subtle", icon_only=True)
    settings.setFixedSize(40, 36)
    lay.addWidget(settings)
    return rail


class _Mark(QWidget):
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color("accentDefault", self))
        p.drawRoundedRect(QRectF(self.rect()), 1.5, 1.5)
        p.end()


def _dock(parent) -> f.Card:
    card = f.Card(parent)
    card.setAppearance(f.Card.Appearance.LayerAlt)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(8)
    head = hbox(spacing=8)
    head.addWidget(font_icon(card, "Sync", 16))
    head.addWidget(label(card, "傳輸佇列", Role.BodyStrong))
    head.addWidget(label(card, "1 個進行中 · 2 個等待", Role.Caption, TextRole.Secondary))
    head.addStretch(1)
    head.addWidget(button(card, "全部暫停", "Pause", "subtle", small=True))
    head.addWidget(button(card, "開啟日誌", "Document", "subtle", small=True))
    lay.addLayout(head)
    grid = QGridLayout()
    grid.setHorizontalSpacing(16)
    grid.setVerticalSpacing(0)
    grid.setColumnMinimumWidth(1, 300)
    grid.setColumnMinimumWidth(2, 170)
    grid.setColumnStretch(5, 1)
    for i, (kind, title, target, progress, status) in enumerate(TRANSFERS):
        r = i * 2
        grid.addWidget(f.Divider(Qt.Orientation.Horizontal, card), r, 0, 1, 6)
        grid.setRowMinimumHeight(r + 1, 36)
        grid.addWidget(font_icon(card, "Upload" if kind == "upload" else "Folder", 16,
                                 color("textSecondary", card)), r + 1, 0)
        grid.addWidget(label(card, title, Role.Body), r + 1, 1)
        grid.addWidget(label(card, f"→ {target}", Role.Caption, TextRole.Secondary), r + 1, 2)
        if progress is not None:
            bar = f.ProgressBar(card)
            bar.setRange(0, 100)
            bar.setValue(progress)
            bar.setFixedWidth(240)
            grid.addWidget(bar, r + 1, 3)
            grid.addWidget(label(card, f"{progress}%", Role.BodyStrong), r + 1, 4)
        else:
            grid.addWidget(Chip("等待中", card), r + 1, 3, Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(label(card, status, Role.Caption, TextRole.Secondary), r + 1, 5)
    lay.addLayout(grid)
    return card


def build(width: int = 1440, height: int = 900) -> f.Window:
    win = new_window("課程收藏簿")
    app_title_bar(win, search_placeholder="搜尋課程（Ctrl+K）", search_align="center", search_width=360)
    root = QWidget()
    lay = hbox(spacing=0, margins=(0, 0, 12, 12))
    root.setLayout(lay)
    lay.addWidget(_rail(root))
    surface = f.Card(root)
    surface.setAppearance(f.Card.Appearance.Layer)
    s = QVBoxLayout(surface)
    s.setContentsMargins(24, 16, 24, 16)
    s.setSpacing(14)

    head = hbox(spacing=12)
    titles = QVBoxLayout()
    titles.setSpacing(2)
    titles.addWidget(label(surface, "保存流程", Role.Title))
    titles.addWidget(label(surface, f"{OWNED} 門已購買課程 · 1 個傳輸進行中 · {EXPIRING} 個連結快過期",
                           Role.Body, TextRole.Secondary))
    head.addLayout(titles, 1)
    scope = f.SelectorBar(surface)
    for text in ("全部", "本週新增", "Studio-SSD", "HDD-02"):
        scope.addItem(text)
    scope.setSelectedIndex(0)
    head.addWidget(scope, 0, Qt.AlignmentFlag.AlignVCenter)
    add = f.SplitButton("新增課程", surface)
    add.setFluentStyle(f.Button.ButtonStyle.Accent)
    add.setIconGlyph(f.Icons.Add)
    add.setFluentLayout(f.Button.ButtonLayout.IconBefore)
    head.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
    s.addLayout(head)
    s.addWidget(PipelineRibbon(surface))

    lanes = hbox(spacing=12)
    lane_width = (width - 56 - 12 - 48 - 12 * (len(LANES) - 1)) // len(LANES)
    for lane in LANES:
        lanes.addWidget(_lane(surface, lane, lane_width))
    s.addLayout(lanes, 1)
    s.addWidget(_dock(surface))
    lay.addWidget(surface, 1)
    win.setContentWidget(root)
    return win
