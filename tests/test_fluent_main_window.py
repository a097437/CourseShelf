"""FluentQt 主視窗：保存刻度、卡片狀態、寬度切換、選單與內建文字。"""

from datetime import date
import re

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QWidget

from courseshelf.i18n import S, current_language, set_language
from courseshelf.models import CourseInput, DownloadStatus, ExpiryState, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.course_delegate import card_pill_for
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.sidebar import QUICK_VIEW_EXPIRING, SidebarPanel
from courseshelf.ui.steps import STEP_COUNT, step_names, step_state
from courseshelf.ui.theme import ThemeManager, Tone


@pytest.fixture
def make_window(qapp, temp_paths, db, image_store):
    windows = []

    def make(width: int = 1440) -> MainWindow:
        win = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                         ThemeManager(qapp, ThemeMode.LIGHT), enable_startup_update_check=False)
        windows.append(win)
        win.show()
        win.resize(width, 800)
        _settle(qapp)
        return win

    yield make
    for win in windows:
        win.close()


def test_panels_keep_their_color_after_switching_theme(qapp, make_window) -> None:
    """換主題時 FluentQt 會替捲動區加回底色，詳細面板會變成一塊灰色。"""
    win = make_window()
    for mode in (ThemeMode.DARK, ThemeMode.LIGHT):
        win.theme_manager.set_theme_mode(mode)
        _settle(qapp)
        image = win.drawer.grab().toImage()
        shown = image.pixelColor(image.width() // 2, image.height() - 80).name()
        assert shown == win.theme_manager.colors.bg_surface


def _settle(app) -> None:
    for _ in range(4):
        app.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        app.processEvents()


def test_steps_follow_download_status(db):
    done = {}
    for status in DownloadStatus:
        course = db.add_course(CourseInput(title=status.value, download_status=status.value))
        done[status] = step_state(course).done
    assert done[DownloadStatus.NOT_DOWNLOADED] == 0
    assert done[DownloadStatus.PENDING_UPLOAD] == 2
    assert done[DownloadStatus.DUAL_BACKUP] == STEP_COUNT == len(step_names()) == 5
    assert sorted(done.values()) == list(done.values())  # 狀態往後走，刻度不會倒退

    course = db.add_course(CourseInput(title="上傳中", download_status="pending_upload"))
    state = step_state(course, 62)
    assert state.done == 2 and state.current == pytest.approx(0.62)
    wish = db.add_course(CourseInput(title="想買", ownership="wishlist"))
    assert step_state(wish).done == 0


def test_card_pill_priority(db):
    def course(**kwargs):
        return db.add_course(CourseInput(title="課程", **kwargs))

    pending = course(download_status="pending_upload", source_expires_on=date.today().isoformat())
    assert card_pill_for(pending, None)[0] == S.dl_short_pending_upload
    assert card_pill_for(pending, None, 62)[0] == S.card_uploading.format(percent=62)
    # 連結快過期最急，優先於其他狀態
    assert card_pill_for(pending, ExpiryState.SOON, 62) == (S.card_expires_today, Tone.CAUTION, "clock")
    assert card_pill_for(pending, ExpiryState.EXPIRED)[1] == Tone.CRITICAL
    assert card_pill_for(course(ownership="wishlist"), None)[0] == S.ownership_wishlist
    assert card_pill_for(course(integrity_status="defective"), None)[1] == Tone.CRITICAL


def test_width_breakpoints_move_detail_panel(qapp, db, make_window):
    course = db.add_course(CourseInput(title="面板課程", tags=["3D"]))
    win = make_window(1440)
    win.show_course_in_drawer(course.id)
    assert win.drawer.parent() is win.splitter and win.drawer.isVisible()
    assert win.drawer.header.isHidden()
    before = win.splitter.sizes()

    # 窄視窗：面板離開版面，點課程才滑出；導覽收成圖示窄列
    win.resize(850, 800)
    _settle(qapp)
    assert win.splitter.count() == 2 and not win.is_drawer_visible()
    assert win.sidebar.is_compact()
    assert win.splitter.sizes()[0] == SidebarPanel.COMPACT_WIDTH
    win.course_view.clicked.emit(win.course_model.index(0, 0))
    assert win._overlay_timer.isActive()  # 等按兩下的時間過了才滑出
    win._open_overlay()
    _settle(qapp)
    assert win.is_drawer_visible() and win.drawer.course.id == course.id
    assert win.drawer.header.isVisibleTo(win)
    win.drawer.btn_collapse.click()
    assert not win.is_drawer_visible()
    assert win._settings.drawer_visible  # 只關這一次，不影響寬視窗的設定

    win.resize(1440, 800)
    _settle(qapp)
    assert win.drawer.parent() is win.splitter and win.drawer.isVisible()
    assert not win.sidebar.is_compact()
    win._save_current_state()
    sizes = win._settings.splitter_sizes
    assert len(sizes) == 3 and sizes[0] >= SidebarPanel.MIN_WIDTH and sizes[2] >= win.MIN_DRAWER_WIDTH
    assert win.splitter.sizes() == before  # 縮小再放大，欄寬要回到原樣


def test_double_click_does_not_open_overlay(qapp, db, make_window, monkeypatch):
    db.add_course(CourseInput(title="面板課程"))
    win = make_window(1000)
    edited = []
    monkeypatch.setattr(win, "_edit_course_by_id", lambda cid, *a, **k: edited.append(cid))
    index = win.course_model.index(0, 0)
    win.course_view.clicked.emit(index)
    win.course_view.doubleClicked.emit(index)
    assert edited and not win._overlay_timer.isActive()


def test_expiring_bar_and_heading_follow_navigation(qapp, db, make_window):
    db.add_course(CourseInput(title="快到期", source_expires_on=date.today().isoformat()))
    win = make_window()
    assert win.lbl_view_title.text() == S.nav_all
    assert win.expiring_bar.isVisible() and "1" in win.expiring_bar.title()
    win.btn_view_expiring.click()
    _settle(qapp)
    assert win.sidebar.current_quick_view() == QUICK_VIEW_EXPIRING
    assert win.lbl_view_title.text() == S.nav_expiring
    assert not win.expiring_bar.isVisible()
    win.clear_all_filters()
    assert win.expiring_bar.isVisible()
    win._on_expiring_bar_closed()
    win.refresh_all()
    assert not win.expiring_bar.isVisible()  # 關掉後這次執行不再出現


def test_every_menu_action_is_reachable_and_shortcuts_work(qapp, make_window):
    win = make_window()

    def leaves(menu):
        for act in menu.actions():
            sub = act.menu() if menu is win.more_menu else None
            yield from leaves(sub) if sub is not None else [act]

    listed = {id(a) for a in leaves(win.more_menu)}
    declared = {name: a for name, a in vars(win).items() if name.startswith("act_")}
    assert len(declared) > 15
    missing = [name for name, act in declared.items() if id(act) not in listed]
    assert missing == []
    attached = {id(a) for a in win.actions()}
    assert [n for n, a in declared.items() if not a.shortcut().isEmpty() and id(a) not in attached] == []

    win.activateWindow()
    win.course_view.setFocus()
    QTest.keyClick(win.course_view, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert win.search_edit.hasFocus() or win.search_edit.isAncestorOf(qapp.focusWidget())


def test_commands_visible_when_wide_and_collapse_in_order(qapp, make_window):
    win = make_window(1440)
    commands = [win.btn_batch_check, win.btn_copy_list, win.btn_backup, win.btn_check_all_visible]
    assert all(b.isVisible() for b in commands)
    win.command_row.setFixedWidth(480)
    _settle(qapp)
    shown = [b.isVisible() for b in commands]
    assert shown == sorted(shown, reverse=True) and not all(shown)
    assert win.btn_more.isVisible()


@pytest.mark.parametrize("language", ["zh-TW", "en"])
def test_fluent_builtin_texts_are_translated(qapp, db, make_window, language):
    """FluentQt 元件自帶英文提示與朗讀名稱，中文介面不可出現；英文介面也不可出現中文。"""
    original = current_language()
    set_language(language)
    try:
        db.add_course(CourseInput(title="Course", source_expires_on=date.today().isoformat()))
        win = make_window()
        win.show_course_in_drawer(1)
        _settle(qapp)
        wrong = re.compile(r"[A-Za-z]{4,}") if language == "zh-TW" else re.compile(r"[\u4e00-\u9fff]")
        allowed = {"CourseShelf", "Course", "Ctrl", "Shift"}
        found = []
        for w in win.findChildren(QWidget):
            if not w.isVisible():
                continue
            texts = [w.toolTip(), w.accessibleName(), w.accessibleDescription()]
            if isinstance(w, QAbstractButton):
                texts.append(w.text())
            for text in texts:
                hits = [h for h in wrong.findall(text) if h not in allowed]
                if hits:
                    found.append((type(w).__name__, w.objectName(), text))
        assert found == []
        spoken = QAccessible.queryAccessibleInterface(win.expiring_bar).text(QAccessible.Text.Description)
        assert spoken == S.severity_warning
        unnamed = [
            b for b in win.findChildren(QAbstractButton)
            if b.isVisible() and not (b.text() or b.accessibleName() or b.toolTip())
        ]
        assert unnamed == []
    finally:
        set_language(original)
