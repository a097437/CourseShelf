"""FluentQt 主視窗：保存刻度、卡片狀態、寬度切換、選單與內建文字。"""

from datetime import date
import re

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QAccessible, QEnterEvent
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
from courseshelf.ui.title_bar import CIRCLE, EDGE, SPACE
from courseshelf.ui.window_corners import RADIUS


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
    commands = [win.btn_batch_check, win.btn_copy_list]
    assert all(b.isVisible() for b in commands)
    win.command_row.setFixedWidth(360)
    _settle(qapp)
    shown = [b.isVisible() for b in commands]
    assert shown == sorted(shown, reverse=True) and not all(shown)


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en"])
@pytest.mark.parametrize("width", [760, 900, 1000, 1440])
def test_title_bar_buttons_fit_and_collapse_in_order(qapp, make_window, language, width):
    original = current_language()
    set_language(language)
    try:
        win = make_window(width)
        host = win.btn_more.parentWidget()
        assert win.titleBar().isAncestorOf(win.btn_more)
        shown = [b for b in win.title_buttons if b.isVisible()]
        assert shown == win.title_buttons[-len(shown):] and win.btn_more in shown  # 由左往右收，「更多」一定留著
        assert width < 900 or len(shown) == len(win.title_buttons)
        boxes = [host._title.geometry(), win.search_edit.geometry(), *(b.geometry() for b in shown)]
        assert all(a.right() < b.left() for a, b in zip(boxes, boxes[1:]))
        assert boxes[-1].right() < host.width() and win.search_edit.width() >= host.SEARCH_MIN
        for b in win.title_buttons:
            assert b.toolTip() and b.accessibleName() == b.toolTip()
    finally:
        set_language(original)


def _title_circles(win) -> list[QRectF]:
    """頂部每個圓形按鈕在視窗裡的範圍，由左到右。"""
    look = win.caption_buttons
    centers = [b.mapTo(win, QPointF(b.width() / 2, b.height() / 2)) for b in win.title_buttons if b.isVisible()]
    centers += [b.mapTo(win, look.center(b)) for b in look.buttons]
    return [QRectF(c.x() - CIRCLE / 2, c.y() - CIRCLE / 2, CIRCLE, CIRCLE) for c in centers]


@pytest.mark.parametrize("width", [760, 1000, 1440])
def test_title_bar_circles_keep_their_distance(qapp, make_window, width):
    win = make_window(width)
    circles = _title_circles(win)
    last = circles[-1]
    assert last.top() == EDGE and win.width() - last.right() == EDGE
    assert win.contentWidget().mapTo(win, QPoint(0, 0)).y() - last.bottom() == EDGE
    # 圓心比視窗圓角的圓心更裡面，離弧線才不會比離直線邊還近
    assert EDGE + CIRCLE / 2 >= RADIUS
    gaps = [b.left() - a.right() for a, b in zip(circles, circles[1:])]
    assert set(gaps[:-3] + gaps[-2:]) == {SPACE}
    assert gaps[-3] == 2 * SPACE + 1  # 中間是分隔線
    for btn in win.caption_buttons.buttons:  # 圓形沒有被按鈕的邊緣切掉
        assert CIRCLE / 2 <= win.caption_buttons.center(btn).x() <= btn.width() - CIRCLE / 2


def test_content_lines_up_with_the_close_button(qapp, make_window):
    """有詳細面板時對齊面板的右緣；面板收起來或視窗太窄時，對齊「新增課程」。"""
    win = make_window(1440)

    def off(widget) -> float:
        _settle(qapp)
        return widget.mapTo(win, QPoint(widget.width(), 0)).x() - _title_circles(win)[-1].right()

    assert off(win.drawer) == 0
    win.set_drawer_visible(False)
    assert off(win.btn_add) == 0
    win.set_drawer_visible(True)
    assert off(win.drawer) == 0
    win.resize(1000, 800)
    assert off(win.btn_add) == 0


def test_maximized_window_closes_from_the_screen_corner(qapp, make_window):
    win = make_window(1000)
    corner, close = win.caption_buttons.corner, win.caption_buttons.buttons[-1]
    assert corner.isHidden()  # 平常視窗邊緣是用來改變大小的，不可以變成關閉
    win.showMaximized()
    _settle(qapp)
    assert win.width() - _title_circles(win)[-1].right() == EDGE
    for y in (0, win.titleBar().height() - 1):
        assert win.childAt(win.width() - 1, y) is corner
    assert corner.accessibleName() == corner.toolTip() == S.btn_window_close

    spot = close.mapTo(win, win.caption_buttons.center(close).toPoint()) - QPoint(11, 0)
    calm = win.grab().toImage().pixelColor(spot * win.devicePixelRatio())
    spot_in_corner = QPointF(corner.width() - 1, 0)
    qapp.sendEvent(corner, QEnterEvent(spot_in_corner, spot_in_corner, spot_in_corner))
    assert corner.underMouse()  # 滑鼠在角落時，關閉按鈕也要變色
    alert = win.grab().toImage().pixelColor(spot * win.devicePixelRatio())
    assert calm != alert and alert.name() == win.theme_manager.colors.solid_tone(Tone.CRITICAL)[0].lower()

    win.showNormal()
    _settle(qapp)
    assert corner.isHidden()
    win.showMaximized()
    _settle(qapp)
    QTest.mouseClick(corner, Qt.MouseButton.LeftButton)
    assert not win.isVisible()


def test_title_bar_buttons_run_their_actions(qapp, make_window, monkeypatch):
    win = make_window()
    ran = []
    win.act_reload.triggered.connect(lambda: ran.append("reload"))
    monkeypatch.setattr(win, "action_health_check", lambda: ran.append("health"))
    win.btn_reload.click()
    win.btn_health.click()
    assert ran == ["reload", "health"]
    for btn in (win.btn_folder_tools, win.btn_backup, win.btn_help, win.btn_more):
        btn.click()
        popup = qapp.activePopupWidget()
        assert popup is not None and popup.actions()
        assert popup.x() <= btn.mapToGlobal(btn.rect().topRight()).x()
        popup.close()


@pytest.mark.parametrize("mode", [ThemeMode.LIGHT, ThemeMode.DARK, ThemeMode.HIGH_CONTRAST])
def test_title_bar_blends_into_the_window(qapp, make_window, mode):
    win = make_window()
    win.theme_manager.set_theme_mode(mode)
    _settle(qapp)
    image = win.grab().toImage()
    ratio = image.width() / win.width()

    def at(widget, x, y):
        p = widget.mapTo(win, QPoint(x, y)) * ratio
        return image.pixelColor(p).name()

    title = at(win.titleBar(), 300, 5)
    assert title == at(win.shelf, 8, 8) == at(win.shelf, 8, win.shelf.height() - 8) == at(win.sidebar, 2, 2)
    # 視窗按鈕畫成圓形：角落露出底色，圓心附近是按鈕的顏色
    close = win.caption_buttons.buttons[-1]
    assert at(close, 2, 2) == title
    row = close.height() // 2 - 13
    assert at(close, close.width() // 2 - 4, row) != title or mode == ThemeMode.HIGH_CONTRAST


def test_maximize_icon_follows_the_window_state(qapp, make_window):
    win = make_window()
    button = win.caption_buttons.buttons[1]
    before = button.grab().toImage()
    win.showMaximized()
    _settle(qapp)
    assert button.grab().toImage() != before
    win.showNormal()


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
