"""標題改名、側欄統計、卡片上的星星與封面顏色、卡片大小。"""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST
from courseshelf.i18n import S
from courseshelf.library_stats import collect_stats
from courseshelf.models import (
    CARD_SIZE_DEFAULT,
    CARD_SIZE_MAX,
    CARD_SIZE_MIN,
    CourseInput,
    FolderScanResult,
    QuickStats,
    ThemeMode,
    ViewMode,
)
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import course_delegate
from courseshelf.ui.course_model import make_info_line
from courseshelf.ui.filter_picker import Swatch
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


@pytest.fixture()
def open_window(qapp, db, image_store, temp_paths):
    windows = []

    def _open() -> MainWindow:
        window = MainWindow(
            temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT)
        )
        window.resize(1440, 900)
        window.show()
        qapp.processEvents()
        windows.append(window)
        return window

    yield _open
    for window in windows:
        window._stop_library()
        window.hide()


@pytest.fixture()
def win(open_window):
    return open_window()


def _rename(win, text: str, key=Qt.Key.Key_Return) -> None:
    title = win.lbl_view_title
    QTest.mouseClick(title, Qt.MouseButton.LeftButton, pos=QPoint(10, title.height() // 2))
    assert title.editor.isVisible()
    title.editor.setText(text)
    QTest.keyClick(title.editor, key)
    assert not title.editor.isVisible()


# ---- 標題 ----
def test_heading_is_renamed_in_place_and_remembered(open_window, temp_paths):
    win = open_window()
    _rename(win, "  我的  收藏 ")
    assert win.lbl_view_title.text() == "我的 收藏"
    assert win.sidebar.quick_name(QUICK_VIEW_ALL) == "我的 收藏"
    assert json.loads(temp_paths.settings_path.read_text(encoding="utf-8"))["view_names"] == {QUICK_VIEW_ALL: "我的 收藏"}
    win.sidebar.set_quick_view(QUICK_VIEW_WISHLIST)
    assert win.lbl_view_title.text() == S.nav_wishlist

    again = open_window()
    assert again.lbl_view_title.text() == "我的 收藏"
    _rename(again, "")
    assert again.lbl_view_title.text() == S.nav_all
    assert again._settings.view_names == {}


def test_escape_keeps_the_old_name(win):
    _rename(win, "不要存", Qt.Key.Key_Escape)
    assert win.lbl_view_title.text() == S.nav_all


def test_editor_covers_the_heading(win):
    title = win.lbl_view_title
    title.start_edit()
    text, box = title.mapToGlobal(QPoint(0, title.height() // 2)), title.editor.rect()
    left = title.editor.mapToGlobal(box.topLeft())
    assert left.x() == text.x()
    assert abs(title.editor.mapToGlobal(box.center()).y() - text.y()) <= 2


def test_leaving_the_view_does_not_rename_the_next_one(win):
    win.lbl_view_title.start_edit()
    win.lbl_view_title.editor.setText("半途")
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)
    assert not win.lbl_view_title.editor.isVisible()
    assert win.lbl_view_title.text() == S.nav_trash


def test_heading_renames_the_open_folder(win, db):
    folder = db.add_folder("練習")
    win.refresh_all()
    win.sidebar.set_folder(folder.id)
    assert win.lbl_view_title.text() == "練習"
    _rename(win, "練習曲")
    assert [f.name for f in db.list_folders()] == ["練習曲"]
    assert win.lbl_view_title.text() == "練習曲"
    _rename(win, "")
    assert [f.name for f in db.list_folders()] == ["練習曲"]


# ---- 側欄統計 ----
def test_quick_stats_match_the_full_statistics(db):
    for n in range(4):
        course = db.add_course(CourseInput(
            title=f"課{n}", rating=n, price_amount=100.0 * n, price_currency="USD" if n == 3 else "TWD",
            ownership="wishlist" if n == 2 else "owned", watch_status="completed" if n else "not_started",
        ))
        db.save_folder_scan(course.id, FolderScanResult(1000 * n, 1, 0, "", "2026-12-01T00:00:00+00:00"))
    db.trash_courses([course.id])
    quick, full = db.quick_stats(), collect_stats(db.list_courses())
    assert (quick.total, quick.owned, quick.finished) == (full.total, full.owned, full.finished) == (3, 2, 2)
    assert quick.average_rating == full.average_rating
    assert quick.file_bytes == full.file_bytes
    assert dict(quick.spending) == {s.currency: s.total for s in full.spending} == {"TWD": 100.0}


def test_quick_stats_of_an_empty_library(db):
    assert db.quick_stats() == QuickStats()


def test_sidebar_summary_updates_and_opens_the_window(win, db, monkeypatch):
    values = win.sidebar.stats_summary.values
    assert values["owned"].text() == "0"
    db.add_course(CourseInput(title="課", rating=4))
    win.refresh_all()
    assert (values["owned"].text(), values["rating"].text()) == ("1", "★4.0")
    opened = []
    monkeypatch.setattr(win, "action_show_stats", lambda: opened.append(True))
    QTest.mouseClick(win.sidebar.stats_summary, Qt.MouseButton.LeftButton)
    win.sidebar.btn_stats.click()
    win.sidebar.rail_stats.click()
    assert len(opened) == 3


def test_summary_lists_only_the_common_currencies(win):
    spending = (("TWD", 10.0), ("USD", 20.0), ("JPY", 30.0), ("CNY", 40.0))
    win.sidebar.update_stats(QuickStats(total=4, owned=4, spending=spending))
    spent = win.sidebar.stats_summary.values["spent"]
    assert spent.text().splitlines()[-1] == S.stats_more_currencies.format(count=2)
    assert len(spent.toolTip().splitlines()) == 4


# ---- 星星與封面顏色 ----
def _ink(win, course_id: int, color: str) -> int:
    """這門課的卡片上，和指定顏色幾乎相同的像素數。"""
    view = win.course_view
    index = win.course_model.index(win.course_model.find_row_by_id(course_id), 0)
    image = view.viewport().grab(view.visualRect(index)).toImage()
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    count = 0
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            count += max(abs(c.red() - rgb[0]), abs(c.green() - rgb[1]), abs(c.blue() - rgb[2])) < 12
    return count


@pytest.mark.parametrize("mode", [ViewMode.GRID, ViewMode.LIST])
def test_more_stars_are_filled_for_a_higher_rating(win, db, mode):
    ids = [db.add_course(CourseInput(title="課", rating=n)).id for n in (0, 2, 5)]
    win.set_view_mode(mode)
    win.refresh_all()
    win.course_view.clearSelection()
    QApplication.processEvents()
    none, two, five = (_ink(win, cid, win.theme_manager.colors.accent) for cid in ids)
    assert none < two < five


@pytest.mark.parametrize("mode", [ViewMode.GRID, ViewMode.LIST])
def test_cover_colors_show_on_the_card_and_in_the_panel(win, db, mode):
    course = db.add_course(CourseInput(title="課", image_filename="a.jpg"))
    win.set_view_mode(mode)
    win.refresh_all()
    win.show_course_in_drawer(course.id)
    QApplication.processEvents()
    assert win.drawer.colors_box.isHidden()
    before = _ink(win, course.id, "#12c060")

    win._on_cover_colors({"a.jpg": "12c060:70,ff2d2d:20"})  # 背景分析完成
    QApplication.processEvents()
    assert _ink(win, course.id, "#12c060") > before + 30
    swatches = win.drawer.colors_box.findChildren(Swatch)
    assert len(swatches) == 2 and not win.drawer.colors_box.isHidden()

    swatches[0].click()
    QApplication.processEvents()
    assert win.color_filter.values() == ["#12c060"]
    assert [c.id for c in win.course_model.courses] == [course.id]


# ---- 卡片大小 ----
def _item_size(win):
    return win.course_view.visualRect(win.course_model.index(0, 0)).size()


def test_slider_resizes_cards_and_rows(win, db):
    db.add_course(CourseInput(title="課"))
    win.refresh_all()
    assert win.card_slider.isVisible() and win.card_slider.value() == CARD_SIZE_DEFAULT
    for mode in (ViewMode.GRID, ViewMode.LIST):
        win.set_view_mode(mode)
        heights = []
        for size in (CARD_SIZE_MIN, CARD_SIZE_DEFAULT, CARD_SIZE_MAX):
            win.card_slider.setValue(size)
            QApplication.processEvents()
            heights.append(_item_size(win).height())
        assert heights[0] < heights[1] < heights[2]


@pytest.mark.parametrize("mode", [ViewMode.GRID, ViewMode.LIST])
@pytest.mark.parametrize("width", [800, 1184, 1700])
def test_cards_follow_the_slider_smoothly(win, db, mode, width):
    """拉桿每動一段，卡片都要跟著變大，而且不可以突然跳很多。"""
    for n in range(12):
        db.add_course(CourseInput(title=f"課{n}"))
    win.resize(width, 800)
    win.set_view_mode(mode)
    win.refresh_all()
    covers = []
    for size in range(CARD_SIZE_MIN, CARD_SIZE_MAX + 1, 5):
        win.card_slider.setValue(size)
        QApplication.processEvents()
        rect = win.course_view.visualRect(win.course_model.index(0, 0))
        covers.append(win.course_delegate.thumb_rect(rect).height())
    steps = [b - a for a, b in zip(covers, covers[1:])]
    assert min(steps) > 0 and max(steps) <= 5, covers


@pytest.mark.parametrize("width", [420, 1300])
@pytest.mark.parametrize("extra", [{}, {"tags": ["插畫", "色彩學", "光影構圖", "人物"]}, {"download_status": "uploaded_cloud"}])
def test_list_row_keeps_folder_inside(win, monkeypatch, width, extra):
    """清單縮到最小時，資料夾圖示與路徑仍在卡片裡，而且看得到。"""
    delegate = win.course_delegate
    delegate.set_view_mode(ViewMode.LIST)
    course = win.db.add_course(CourseInput(title="課", local_folder=r"D:\courses\watercolor", **extra))
    icons = []
    monkeypatch.setattr(course_delegate, "draw_icon", lambda _p, name, rect, _c: icons.append((name, rect)))
    for size in range(CARD_SIZE_MIN, CARD_SIZE_MAX + 1, 20):
        delegate.set_card_size(size)
        height = delegate.list_row_height()
        image = QImage(width, height + 60, QImage.Format.Format_ARGB32)
        image.fill(0)
        for hovered in (False, True):
            icons.clear()
            painter = QPainter(image)
            outer = QRect(0, 0, width, height)
            delegate._paint_list_row(painter, outer, course, "", (False, hovered, False), None, make_info_line(course))
            painter.end()
            folders = [rect for name, rect in icons if name == "folder"]
            if width > 1000:
                assert len(folders) == 1, size
            assert all(delegate._row_rect(outer).contains(rect) for rect in folders), (size, folders)
        assert not any(image.pixel(x, y) for y in range(height, height + 60) for x in range(0, width, 3)), size


def test_ctrl_wheel_and_menu_change_the_size(win):
    def _wheel(delta: int, modifiers) -> None:
        view = win.course_view.viewport()
        pos = QPointF(20, 20)
        QApplication.sendEvent(view, QWheelEvent(
            pos, QPointF(view.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, delta),
            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False,
        ))

    _wheel(120, Qt.KeyboardModifier.NoModifier)
    assert win.card_slider.value() == CARD_SIZE_DEFAULT
    _wheel(120, Qt.KeyboardModifier.ControlModifier)
    assert win.card_slider.value() > CARD_SIZE_DEFAULT
    win.set_card_size(9999)
    assert win.card_slider.value() == CARD_SIZE_MAX
    win.set_card_size(CARD_SIZE_DEFAULT)
    assert win._settings.card_size == CARD_SIZE_DEFAULT


@pytest.mark.parametrize("saved, expected", [(300, 300), (5, CARD_SIZE_MIN), ("x", CARD_SIZE_DEFAULT), (None, CARD_SIZE_DEFAULT)])
def test_saved_card_size_is_checked(temp_paths, saved, expected):
    temp_paths.settings_path.parent.mkdir(parents=True, exist_ok=True)
    temp_paths.settings_path.write_text(json.dumps({"card_size": saved, "view_names": ["x"]}), encoding="utf-8")
    settings = SettingsStore(temp_paths.settings_path).load()
    assert settings.card_size == expected
    assert settings.view_names == {}


def test_slider_gives_way_when_the_window_is_narrow(win, qapp):
    win.resize(760, 640)
    qapp.processEvents()
    win.color_filter.set_values(["red"])
    qapp.processEvents()
    row = win.view_row
    visible = [w for w in row._fixed if not w.isHidden()]
    assert all(w.geometry().right() <= row.width() for w in visible)
