"""三款概念圖共用的 FluentQt 視窗外框（標題列放程式圖示、名稱與搜尋框）。"""

from __future__ import annotations

from pathlib import Path

import fluentqt as f
from fluentqt.windowing import BackdropEffect, Window
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from common import Role, TextRole, hbox, label

ICON = Path(__file__).resolve().parents[4] / "assets" / "icon.png"


def new_window(title: str) -> Window:
    win = Window()
    win.setWindowTitle(title)
    win.setBackdropEffect(BackdropEffect.Solid)
    win.titleBar().setTitleBarHeight(48)
    return win


def app_mark(parent: QWidget, px: int = 18) -> QLabel:
    mark = QLabel(parent)
    dpr = QApplication.primaryScreen().devicePixelRatio()
    pm = QPixmap(str(ICON)).scaled(
        round(px * dpr), round(px * dpr),
        Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
    )
    pm.setDevicePixelRatio(dpr)
    mark.setPixmap(pm)
    mark.setFixedSize(px, px)
    return mark


def app_title_bar(
    win: Window,
    *,
    search_placeholder: str | None = None,
    search_align: str = "center",
    search_width: int = 400,
    trailing: QWidget | None = None,
) -> QWidget:
    bar = QWidget()
    lay = hbox(spacing=10, margins=(16, 0, 8, 0))
    bar.setLayout(lay)
    lay.addWidget(app_mark(bar))
    lay.addWidget(label(bar, "課程收藏簿", Role.Caption, TextRole.Primary))
    if search_placeholder:
        search = f.AutoSuggestBox(bar)
        search.setPlaceholderText(search_placeholder)
        search.setFixedWidth(search_width)
        search.setAccessibleName("搜尋課程")
        lay.addStretch(1)
        lay.addWidget(search, 0, Qt.AlignmentFlag.AlignVCenter)
        if search_align == "center":
            lay.addStretch(1)
    else:
        lay.addStretch(1)
    if trailing is not None:
        lay.addWidget(trailing)
    win.titleBar().setContentWidget(bar)
    return bar
