"""概念 A「封面書架」：導覽窗格＋封面卡片牆＋常駐詳細面板。

特色：每張封面卡片底部的 5 格「保存刻度」，一眼看出這門課保存到哪一步。
"""

from __future__ import annotations

import fluentqt as f
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QFontMetrics, QPainter, QPen, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from common import (
    Chip,
    Role,
    StepStrip,
    StepTrack,
    TextRole,
    button,
    color,
    cover_label,
    font_icon,
    glyph_icon,
    hbox,
    label,
    stage_tone,
)
from fixture import (
    COURSES,
    LOCATIONS,
    OWNED,
    QUICK_VIEWS,
    SELECTED,
    SPENT,
    STAGE_COUNTS,
    STAGE_INFO,
    STEPS,
    TAG_COUNTS,
    TOTAL,
    Course,
)
from shell import app_title_bar, new_window

ACCENT = "#2855B8"  # 程式圖示的書架藍
NAV_WIDTH = 240
INSPECTOR_WIDTH = 344
COLUMNS = 4

TRAILING_ROLE = Qt.ItemDataRole.UserRole + 20
SECTION_ROLE = Qt.ItemDataRole.UserRole + 21


def nav_list(parent: QWidget, rows, *, current=None, row_height: int = 36) -> f.ListView:
    """一段導覽清單：圖示＋名稱＋右側數量。"""
    view = f.ListView(parent)
    model = QStandardItemModel(view)
    for name, count, icon in rows:
        item = QStandardItem(name)
        item.setData(glyph_icon(icon, 16), Qt.ItemDataRole.DecorationRole)
        item.setData(f"{count:,}", TRAILING_ROLE)
        item.setSizeHint(QSize(0, row_height))
        model.appendRow(item)
    view.setModel(model)
    view.setTrailingTextRole(TRAILING_ROLE)
    view.setBackgroundVisible(False)
    view.setBorderVisible(False)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setFixedHeight(len(rows) * (row_height + 4) + 4)
    if current is not None:
        view.setCurrentIndex(model.index(current, 0))
    view.setAccessibleName("課程分類導覽")
    return view


def _nav(parent: QWidget) -> QWidget:
    pane = QWidget(parent)
    pane.setFixedWidth(NAV_WIDTH)
    lay = QVBoxLayout(pane)
    lay.setContentsMargins(8, 0, 4, 12)
    lay.setSpacing(0)

    sections = (
        ("快速檢視", [(name, count, icon) for name, count, icon in QUICK_VIEWS]),
        ("歸檔位置", [(name, count, "Storage") for name, count in LOCATIONS]),
        ("分類標籤", [(name, count, "Pin") for name, count in TAG_COUNTS]),
    )
    for index, (section, rows) in enumerate(sections):
        head = label(pane, section, Role.Caption, TextRole.Secondary)
        head.setContentsMargins(12, 10 if index else 0, 0, 2)
        lay.addWidget(head)
        lay.addWidget(nav_list(pane, rows, current=0 if index == 0 else None))
    lay.addStretch(1)

    settings = button(pane, "設定", "Settings", "subtle")
    lay.addWidget(settings, 0, Qt.AlignmentFlag.AlignLeft)
    return pane


class ShelfCard(f.Card):
    def __init__(self, course: Course, width: int, parent=None, *, selected=False):
        super().__init__(parent)
        self._selected = selected
        self.setAppearance(f.Card.Appearance.Layer)
        self.setFixedWidth(width)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 10)
        lay.setSpacing(6)
        inner = width - 16
        lay.addWidget(cover_label(self, course, inner, round(inner * 10 / 16), 6))

        title = label(self, course.title, Role.BodyStrong, wrap=True)
        fm = QFontMetrics(title.font())
        title.setFixedHeight(fm.lineSpacing() * 2 + 2)
        title.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(title)
        lay.addWidget(label(self, f"{course.instructor} · {course.domain}", Role.Caption,
                            TextRole.Secondary, elide=True))

        row = hbox(spacing=6)
        row.addWidget(label(self, course.price, Role.Caption, TextRole.Primary))
        row.addStretch(1)
        row.addWidget(_status_chip(course, self))
        lay.addLayout(row)
        lay.addSpacing(2)
        lay.addWidget(StepStrip(course, self))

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


def _status_chip(course: Course, parent) -> Chip:
    if not course.owned:
        return Chip("願望清單", parent, "neutral", "Heart")
    if course.expires_in_days is not None:
        return Chip(f"{course.expires_in_days} 天後到期", parent, "caution", "Clock")
    name = STAGE_INFO[course.stage][1]
    if course.progress is not None:
        verb = "上傳中" if course.stage == "pending_upload" else "下載中"
        return Chip(f"{verb} {course.progress}%", parent, "accent")
    return Chip(name, parent, stage_tone(course.stage))


def _shelf(parent: QWidget, width: int) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    lay.setContentsMargins(24, 12, 24, 0)
    lay.setSpacing(12)

    head = hbox(spacing=12)
    titles = QVBoxLayout()
    titles.setSpacing(2)
    titles.addWidget(label(page, "全部課程", Role.Title))
    downloaded = OWNED - STAGE_COUNTS["not_downloaded"] - STAGE_COUNTS["downloading"]
    titles.addWidget(label(page, f"{TOTAL} 門 · 已下載 {downloaded} 門 · 花費 {SPENT}",
                           Role.Body, TextRole.Secondary))
    head.addLayout(titles, 1)
    add = f.SplitButton("新增課程", page)
    add.setFluentStyle(f.Button.ButtonStyle.Accent)
    add.setIconGlyph(f.Icons.Add)
    add.setFluentLayout(f.Button.ButtonLayout.IconBefore)
    head.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
    lay.addLayout(head)

    tools = hbox(spacing=8)
    commands = f.CommandBar(page)
    for text, icon in (("批次查重", "Search"), ("複製清單", "Copy"), ("備份", "Save")):
        act = QAction(glyph_icon(icon, 16), text, commands)
        commands.addPrimaryAction(act)
    commands.setLabelPosition(f.CommandBar.LabelPosition.Right)
    commands.setBackgroundVisible(False)
    commands.setDynamicOverflowEnabled(False)
    commands.setMinimumWidth(360)
    tools.addWidget(commands)
    tools.addStretch(1)
    sort = f.DropDownButton("最近加入", page)
    sort.setFluentStyle(f.Button.ButtonStyle.Subtle)
    tools.addWidget(sort)
    views = f.SelectorBar(page)
    for text in ("卡片", "清單"):
        views.addItem(text)
    views.setSelectedIndex(0)
    tools.addWidget(views)
    lay.addLayout(tools)

    filters = hbox(spacing=6)
    for text in ("保存狀態", "觀看進度", "字幕", "完整性", "購買管道"):
        drop = f.DropDownButton(text, page)
        drop.setFluentSize(f.Button.ButtonSize.Small)
        filters.addWidget(drop)
    filters.addStretch(1)
    filters.addWidget(label(page, f"顯示 12 / {TOTAL} 門", Role.Caption, TextRole.Tertiary))
    lay.addLayout(filters)

    bar = f.InfoBar(page)
    bar.setSeverity(f.InfoBar.InfoBarSeverity.Warning)
    bar.setTitle("3 門課的雲端連結快過期")
    bar.setMessage("最快的一門 3 天後失效。")
    bar.setActionWidget(button(bar, "查看", style="standard", small=True))
    bar.setIsOpen(True)
    lay.addWidget(bar)

    scroll = f.ScrollView(page)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollMode(f.ScrollView.ScrollMode.Disabled)
    grid_host = _ShelfHost(scroll)
    grid = QGridLayout(grid_host)
    grid.setContentsMargins(0, 0, 0, 12)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(12)
    card_width = (width - 48 - 12 * (COLUMNS - 1)) // COLUMNS
    for i, course in enumerate(COURSES):
        card = ShelfCard(course, card_width, grid_host, selected=course is SELECTED)
        grid.addWidget(card, i // COLUMNS, i % COLUMNS, Qt.AlignmentFlag.AlignTop)
    grid.setRowStretch(len(COURSES) // COLUMNS + 1, 1)
    scroll.setOwnedContentWidget(grid_host)
    lay.addWidget(scroll, 1)
    return page


def _inspector(parent: QWidget) -> f.Card:
    c = SELECTED
    card = f.Card(parent)
    card.setAppearance(f.Card.Appearance.Layer)
    card.setFixedWidth(INSPECTOR_WIDTH)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(10)
    inner = INSPECTOR_WIDTH - 32
    lay.addWidget(cover_label(card, c, inner, round(inner * 9 / 16), 8))
    lay.addWidget(label(card, c.title, Role.Subtitle, wrap=True))
    lay.addWidget(label(card, f"{c.instructor} · {c.domain}", Role.Body, TextRole.Secondary))
    tags = hbox(spacing=6)
    for tag in c.tags:
        tags.addWidget(Chip(tag, card))
    tags.addStretch(1)
    lay.addLayout(tags)
    lay.addWidget(f.Divider(Qt.Orientation.Horizontal, card))

    head = hbox()
    head.addWidget(label(card, "保存流程", Role.BodyStrong))
    head.addStretch(1)
    head.addWidget(label(card, "第 3 步，共 5 步", Role.Caption, TextRole.Secondary))
    lay.addLayout(head)
    lay.addWidget(StepTrack(c, card))
    lay.addWidget(label(card, f"上傳中 {c.progress}% · 3.2 / 5.1 GB · 剩 2 分 30 秒",
                        Role.Body, TextRole.Primary))
    lay.addWidget(label(card, "目的地 gdrive:課程/插畫", Role.Caption, TextRole.Secondary))
    lay.addWidget(f.Divider(Qt.Orientation.Horizontal, card))

    facts = QGridLayout()
    facts.setHorizontalSpacing(16)
    facts.setVerticalSpacing(6)
    for row, (key, value) in enumerate((
        ("價格", c.price), ("購買管道", c.channel), ("購買日", c.bought),
        ("字幕", c.subtitle), ("觀看進度", c.watch),
    )):
        facts.addWidget(label(card, key, Role.Body, TextRole.Secondary), row, 0)
        facts.addWidget(label(card, value, Role.Body), row, 1)
    facts.setColumnStretch(1, 1)
    lay.addLayout(facts)

    folder = hbox(spacing=8)
    folder.addWidget(font_icon(card, "Folder", 16, color("textSecondary", card)), 0, Qt.AlignmentFlag.AlignTop)
    where = QVBoxLayout()
    where.setSpacing(2)
    where.addWidget(label(card, f"{c.volume} › 課程 › 插畫 › 光影與色彩敘事", Role.Body, elide=True))
    where.addWidget(label(card, f"外接硬碟 · {c.size} · {c.videos} 部影片", Role.Caption, TextRole.Secondary))
    folder.addLayout(where, 1)
    lay.addLayout(folder)
    lay.addStretch(1)

    actions = hbox(spacing=8)
    actions.addWidget(button(card, "編輯", "Edit", "accent"))
    actions.addWidget(button(card, "開啟資料夾", "Folder"))
    actions.addStretch(1)
    actions.addWidget(button(card, "更多動作", "More", "subtle", icon_only=True))
    lay.addLayout(actions)
    return card


class _ShelfHost(QWidget):
    """卡片格的容器。ScrollView 會替容器與檢視區填上視窗底色，
    這裡在顯示時關掉，讓卡片直接落在外層表面上。"""

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.setAutoFillBackground(False)
        if self.parentWidget() is not None:
            self.parentWidget().setAutoFillBackground(False)


def build(width: int = 1440, height: int = 900) -> f.Window:
    win = new_window("課程收藏簿")
    app_title_bar(win, search_placeholder="搜尋課程、講師或標籤（Ctrl+K）", search_align="center")
    root = QWidget()
    lay = hbox(spacing=12, margins=(0, 0, 12, 12))
    root.setLayout(lay)
    lay.addWidget(_nav(root))
    shelf_width = width - NAV_WIDTH - INSPECTOR_WIDTH - 12 * 3
    surface = f.Card(root)
    surface.setAppearance(f.Card.Appearance.Layer)
    s_lay = QVBoxLayout(surface)
    s_lay.setContentsMargins(0, 0, 0, 0)
    s_lay.addWidget(_shelf(surface, shelf_width))
    lay.addWidget(surface, 1)
    lay.addWidget(_inspector(root))
    win.setContentWidget(root)
    return win
