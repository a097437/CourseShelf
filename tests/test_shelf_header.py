"""課程清單上方：第一排是標題與指令，第二排是篩選與檢視方式。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf.i18n import S
from courseshelf.models import CourseInput, DownloadStatus, SortOrder, ThemeMode, WatchStatus
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


@pytest.fixture
def win(qapp, temp_paths, db, image_store):
    db.add_course(CourseInput(title="甲", download_status=DownloadStatus.ARCHIVED_HDD.value))
    db.add_course(CourseInput(title="乙", watch_status=WatchStatus.WATCHING.value))
    window = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT),
        enable_startup_update_check=False,
    )
    window.show()
    window.resize(1440, 800)
    _settle(qapp)
    yield window
    window.close()


def _settle(app: QApplication) -> None:
    for _ in range(4):
        app.processEvents()


def _filters(win) -> list:
    return [win.download_filter_combo, win.watch_filter_combo, win.attr_filter_combo, win.integrity_filter_combo]


def test_only_active_filters_are_shown(qapp, win) -> None:
    assert win.btn_filter.isVisible() and not any(c.isVisible() for c in _filters(win))
    titles = [a.text() for a in win.filter_menu.actions() if a.isVisible()]
    assert titles == [S.filter_download_name, S.filter_watch_name, S.filter_attr_name, S.filter_integrity_name,
                      S.rating_name, S.color_name, S.filter_added_name, S.filter_size_name]

    menu = win.download_filter_combo.options_menu
    assert menu.actions()[0].text() == S.filter_download_all and menu.actions()[0].isChecked()
    target = win.download_filter_combo.findData(DownloadStatus.ARCHIVED_HDD.value)
    menu.actions()[target].trigger()
    _settle(qapp)
    assert win.course_model.rowCount() == 1
    assert [c for c in _filters(win) if c.isVisible()] == [win.download_filter_combo]
    assert win.download_filter_combo.text() == win.download_filter_combo.currentText()
    assert [a.isChecked() for a in menu.actions()].index(True) == target and win.btn_reset_quick_filters.isVisible()

    menu.actions()[0].trigger()  # 改回「全部」就收起來
    _settle(qapp)
    assert win.course_model.rowCount() == 2 and not win.download_filter_combo.isVisible()

    menu.actions()[target].trigger()
    win.btn_reset_quick_filters.click()
    _settle(qapp)
    assert win.course_model.rowCount() == 2 and not win.download_filter_combo.isVisible()


def test_two_rows_stay_two_rows(qapp, win) -> None:
    """沒有篩選時，任何寬度都不會多折一行；統計文字也不會被指令擠掉。"""
    height = win.btn_filter.height()
    tabs, combo = win.view_selector, win.sort_combo
    for width in (1700, 1440, 1100, 1000, 760):
        win.resize(width, 700)
        _settle(qapp)
        assert win.view_row.height() < 1.5 * height, width
        centers = [w.mapTo(win, w.rect().center()).y() for w in (tabs, combo, win.btn_filter)]
        assert max(centers) - min(centers) <= 1  # 文字在同一條線上
        assert win.btn_filter.width() >= win.btn_filter.sizeHint().width()
        assert win.status_count_label.width() > win.command_row.width() - 4
        assert win.btn_more.isVisible() and win.btn_add.isVisible()


def test_active_filters_move_below_when_there_is_no_room(qapp, win) -> None:
    """選好的條件要嘛在同一排，要嘛整排移到下面，不會一個一排往下疊。"""
    win.rating_filter.set_values([4, 5])
    win.color_filter.toggle("blue")
    for width, below in ((1700, False), (1150, True), (1700, False)):
        win.resize(width, 700)
        _settle(qapp)
        chips = (win.rating_filter, win.color_filter, win.btn_reset_quick_filters)
        tops = [c.mapTo(win.view_row, c.rect().topLeft()).y() for c in chips]
        assert max(tops) - min(tops) <= 2 and (tops[0] > win.btn_filter.height()) is below, width
        assert all(c.width() >= c.sizeHint().width() for c in chips)
        edge = win.rating_filter.mapTo(win, win.rating_filter.rect().topLeft()).x()
        assert not below or edge == win.command_row.mapTo(win, win.command_row.rect().topLeft()).x()


def test_sort_shows_value_and_shrinks_to_icon(qapp, win) -> None:
    combo = win.sort_combo
    assert combo.text() == S.sort_recent
    combo.options_menu.actions()[combo.findData(SortOrder.TITLE.value)].trigger()
    assert win.get_current_sort_order() == SortOrder.TITLE and combo.text() == S.sort_title
    win.view_row.setFixedWidth(280)
    _settle(qapp)
    assert combo.text() == "" and combo.toolTip() == S.sort_title and combo.accessibleName() == S.sort_name
    win.view_row.setFixedWidth(700)
    _settle(qapp)
    assert combo.text() == S.sort_title


def test_select_all_shortcut(qapp, win) -> None:
    win.activateWindow()
    win.course_view.setFocus()
    QTest.keyClick(win.course_view, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert len(win.course_model.checked_ids) == 2
    win.action_clear_checked()
    win.search_edit.setText("甲")
    win.focus_search_box()
    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert not win.course_model.checked_ids  # 在搜尋框裡是選取文字
