"""概念 C「目錄帳本」：篩選面板＋帳本摘要列＋密集表格＋詳細面板。

特色：頂端的「帳本摘要列」，用大數字與迷你走勢圖交代收藏、花費、
備份與待處理；表格的金額靠右對齊，像帳簿一樣好比對。
"""

from __future__ import annotations

import fluentqt as f
from fluentqt import charts
from PySide6.QtCore import QItemSelectionModel, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QGridLayout, QHeaderView, QSizePolicy, QVBoxLayout, QWidget

from common import (
    Chip,
    Role,
    TextRole,
    button,
    color,
    cover_label,
    cover_pixmap,
    dot_pixmap,
    glyph_icon,
    hbox,
    label,
    stage_color,
)
from fixture import (
    COURSES,
    EXPIRING,
    FACETS,
    MONTHLY_ADDS,
    MONTHLY_SPEND,
    OWNED,
    SELECTED,
    SPENT,
    SPENT_THIS_YEAR,
    STAGE_COUNTS,
    STAGE_INFO,
    STEPS,
    TOTAL,
    Course,
)
from shell import app_title_bar, new_window

ACCENT = "#1A3578"  # 程式圖示背景的深藍，只用在選取與唯一的主要按鈕
ACCENT_DARK = "#7FA2E6"  # 深色主題改用同色系的淺藍，維持文字對比
FACET_WIDTH = 248
DETAIL_WIDTH = 340


def _facets(parent) -> QWidget:
    pane = QWidget(parent)
    pane.setFixedWidth(FACET_WIDTH)
    lay = QVBoxLayout(pane)
    lay.setContentsMargins(20, 4, 12, 12)
    lay.setSpacing(2)
    head = hbox()
    head.addWidget(label(pane, "篩選", Role.BodyStrong))
    head.addStretch(1)
    head.addWidget(f.HyperlinkButton("清除", pane))
    lay.addLayout(head)
    for group, options in FACETS:
        lay.addSpacing(10)
        lay.addWidget(label(pane, group, Role.Caption, TextRole.Secondary))
        for name, count in options:
            row = hbox(spacing=6)
            box = f.CheckBox(name, pane)
            row.addWidget(box, 1)
            row.addWidget(label(pane, f"{count:,}", Role.Caption, TextRole.Tertiary,
                                align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            lay.addLayout(row)
    lay.addStretch(1)
    return pane


def _sparkline(parent, values, suffix="") -> f.Sparkline:
    spark = f.Sparkline(parent)
    model = charts.ChartModel(spark)
    model.setPoints([QPointF(i, v) for i, v in enumerate(values)], [f"{i + 1} 月" for i in range(len(values))])
    spark.setModel(model)
    spark.setFixedSize(96, 28)
    spark.setAccessibleName("近 12 個月走勢")
    return spark


def _summary(parent) -> f.Card:
    card = f.Card(parent)
    card.setAppearance(f.Card.Appearance.LayerAlt)
    lay = hbox(spacing=0, margins=(0, 12, 0, 12))
    card.setLayout(lay)
    archived = STAGE_COUNTS["archived_hdd"] + STAGE_COUNTS["dual_backup"]
    cells = (
        ("收藏", f"{TOTAL}", "門 · 本月新增 38", MONTHLY_ADDS, None),
        ("累計花費", SPENT, f"今年 {SPENT_THIS_YEAR}", MONTHLY_SPEND, None),
        ("已歸檔", f"{archived} / {OWNED}", "硬碟 179 · 雙重備份 122", None, archived * 100 // OWNED),
        ("待處理", "32", "門要下載、解壓或上傳", None, "chip"),
    )
    for i, (title, value, note, series, extra) in enumerate(cells):
        if i:
            lay.addWidget(f.Divider(Qt.Orientation.Vertical, card))
        cell = QWidget(card)
        c = QVBoxLayout(cell)
        c.setContentsMargins(20, 0, 20, 0)
        c.setSpacing(2)
        row = hbox(spacing=8)
        row.addWidget(label(cell, title, Role.Caption, TextRole.Secondary), 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        if series:
            row.addWidget(_sparkline(cell, series))
        c.addLayout(row)
        c.addWidget(label(cell, value, Role.Subtitle))
        if isinstance(extra, int):
            bar = f.ProgressBar(cell)
            bar.setRange(0, 100)
            bar.setValue(extra)
            bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            c.addWidget(bar)
        c.addWidget(label(cell, note, Role.Caption, TextRole.Tertiary))
        if extra == "chip":
            c.addWidget(Chip(f"{EXPIRING} 個連結快過期", cell, "caution", "Clock"))
        lay.addWidget(cell, 1)
    return card


def _status_text(course: Course) -> str:
    if not course.owned:
        return "願望清單"
    if course.expires_in_days is not None:
        return f"{course.expires_in_days} 天後到期"
    if course.progress is not None:
        verb = "上傳中" if course.stage == "pending_upload" else "下載中"
        return f"{verb} {course.progress}%"
    return STAGE_INFO[course.stage][1]


def _ledger(parent) -> f.DataGrid:
    grid = f.DataGrid(parent)
    columns = ("課程", "講師", "價格", "購買日", "保存狀態", "觀看")
    model = QStandardItemModel(0, len(columns), grid)
    model.setHorizontalHeaderLabels(columns)
    for i in (2,):
        model.horizontalHeaderItem(i).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    for course in COURSES:
        title = QStandardItem(course.title)
        title.setData(QIcon(cover_pixmap(course, 36, 24, 3)), Qt.ItemDataRole.DecorationRole)
        price = QStandardItem(course.price)
        price.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        status = QStandardItem(_status_text(course))
        tint = color("systemCaution", grid) if course.expires_in_days is not None else (
            color("textTertiary", grid) if not course.owned else stage_color(course.stage, grid))
        status.setData(QIcon(dot_pixmap(tint)), Qt.ItemDataRole.DecorationRole)
        row = [title, QStandardItem(course.instructor), price, QStandardItem(course.bought),
               status, QStandardItem(course.watch if course.owned else "—")]
        model.appendRow(row)
    grid.setModel(model)
    grid.setIconSize(QSize(36, 24))
    grid.verticalHeader().setDefaultSectionSize(40)
    header = grid.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for col, width in ((1, 92), (2, 104), (3, 108), (4, 140), (5, 76)):
        header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
        grid.setColumnWidth(col, width)
    grid.setSelectionMode(f.SelectionMode.Single)
    grid.setCurrentIndex(model.index(0, 0))
    grid.selectionModel().select(
        model.index(0, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )
    grid.setAccessibleName("課程帳本")
    return grid


def _content(parent) -> f.Card:
    card = f.Card(parent)
    card.setAppearance(f.Card.Appearance.Layer)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(12)
    head = hbox(spacing=12)
    titles = QVBoxLayout()
    titles.setSpacing(2)
    titles.addWidget(label(card, "全部課程", Role.Title))
    titles.addWidget(label(card, f"{TOTAL} 門 · 依購買日排序", Role.Body, TextRole.Secondary))
    head.addLayout(titles, 1)
    add = button(card, "新增課程", "Add", "accent")
    head.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
    lay.addLayout(head)
    lay.addWidget(_summary(card))

    tools = hbox(spacing=8)
    commands = f.CommandBar(card)
    for text, icon in (("批次查重", "Search"), ("匯出", "Share"), ("複製清單", "Copy"), ("備份", "Save")):
        commands.addPrimaryAction(QAction(glyph_icon(icon, 16), text, commands))
    commands.setLabelPosition(f.CommandBar.LabelPosition.Right)
    commands.setBackgroundVisible(False)
    commands.setDynamicOverflowEnabled(False)
    commands.setMinimumWidth(420)
    tools.addWidget(commands)
    tools.addStretch(1)
    sort = f.DropDownButton("購買日（新到舊）", card)
    sort.setFluentStyle(f.Button.ButtonStyle.Subtle)
    tools.addWidget(sort)
    views = f.SelectorBar(card)
    for text in ("卡片", "帳本"):
        views.addItem(text)
    views.setSelectedIndex(1)
    tools.addWidget(views)
    lay.addLayout(tools)
    lay.addWidget(_ledger(card), 1)
    lay.addWidget(label(card, f"顯示 1–12 / 共 {TOTAL} 門", Role.Caption, TextRole.Tertiary))
    return card


class LedgerRow(QWidget):
    """「名稱 ⋯⋯ 值」的帳本列，中間用點線連起來。"""

    def __init__(self, key: str, value: str, parent=None):
        super().__init__(parent)
        self._key, self._value = key, value
        self._font = f.font_for_role(Role.Body)
        self.setFixedHeight(26)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setFont(self._font)
        fm = p.fontMetrics()
        kw = fm.horizontalAdvance(self._key)
        vw = fm.horizontalAdvance(self._value)
        p.setPen(color("textSecondary", self))
        p.drawText(QRectF(0, 0, kw + 2, self.height()), Qt.AlignmentFlag.AlignVCenter, self._key)
        p.setPen(color("textPrimary", self))
        p.drawText(QRectF(self.width() - vw - 1, 0, vw + 1, self.height()), Qt.AlignmentFlag.AlignVCenter, self._value)
        pen = QPen(color("strokeDefault", self), 1, Qt.PenStyle.DotLine)
        p.setPen(pen)
        y = self.height() / 2 + fm.ascent() / 2 - 1
        p.drawLine(QPointF(kw + 8, y), QPointF(self.width() - vw - 8, y))
        p.end()


def _detail(parent) -> f.Card:
    c = SELECTED
    card = f.Card(parent)
    card.setAppearance(f.Card.Appearance.Layer)
    card.setFixedWidth(DETAIL_WIDTH)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 12, 16, 16)
    lay.setSpacing(10)
    tabs = f.Pivot(card)
    for text in ("摘要", "檔案", "雲端資源"):
        tabs.addItem(text)
    tabs.setSelectedIndex(0)
    tabs.setFixedHeight(44)
    lay.addWidget(tabs)
    top = hbox(spacing=12)
    top.addWidget(cover_label(card, c, 96, 64, 6), 0, Qt.AlignmentFlag.AlignTop)
    names = QVBoxLayout()
    names.setSpacing(2)
    names.addWidget(label(card, c.title, Role.BodyStrong, wrap=True))
    names.addWidget(label(card, f"{c.instructor} · {c.domain}", Role.Caption, TextRole.Secondary, elide=True))
    top.addLayout(names, 1)
    lay.addLayout(top)
    for key, value in (
        ("價格", c.price), ("購買管道", c.channel), ("購買日", c.bought),
        ("字幕", c.subtitle), ("觀看進度", c.watch), ("資料夾大小", f"{c.size} · {c.videos} 部影片"),
    ):
        lay.addWidget(LedgerRow(key, value, card))
    lay.addSpacing(4)
    lay.addWidget(label(card, "保存歷程", Role.BodyStrong))
    stepper = f.Stepper(card)
    stepper.setOrientation(Qt.Orientation.Vertical)
    notes = ("2026-11-10 完成 · 12.4 GB", "2026-11-10 完成 · Studio-SSD",
             "62% · gdrive:課程/插畫 · 剩 2 分 30 秒", "尚未開始", "尚未開始")
    for step, note in zip(STEPS, notes):
        item = f.StepperItem()
        item.text = step
        item.description = note
        stepper.addItem(item)
    stepper.setItemState(0, f.Stepper.State.Completed)
    stepper.setItemState(1, f.Stepper.State.Completed)
    stepper.setCurrentIndex(2)
    lay.addWidget(stepper, 1)
    actions = hbox(spacing=8)
    actions.addWidget(button(card, "編輯", "Edit", "standard"))
    actions.addWidget(button(card, "開啟資料夾", "Folder"))
    actions.addStretch(1)
    actions.addWidget(button(card, "更多動作", "More", "subtle", icon_only=True))
    lay.addLayout(actions)
    return card


def build(width: int = 1440, height: int = 900) -> f.Window:
    win = new_window("課程收藏簿")
    app_title_bar(win, search_placeholder="搜尋課程、講師、標籤（Ctrl+K）", search_align="right", search_width=340)
    root = QWidget()
    lay = hbox(spacing=12, margins=(0, 0, 12, 12))
    root.setLayout(lay)
    lay.addWidget(_facets(root))
    lay.addWidget(_content(root), 1)
    lay.addWidget(_detail(root))
    win.setContentWidget(root)
    return win
