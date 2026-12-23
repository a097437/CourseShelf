"""找課程：切換畫面、搜尋、翻譯、加入收藏、已收藏的提示，以及清除瀏覽資料。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QItemSelectionModel, QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QWidget

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_BROWSER, QUICK_VIEW_WISHLIST
from courseshelf.i18n import LANGUAGE_CHOICES, S, set_language
from courseshelf.models import CourseInput, Ownership, ThemeMode
from courseshelf.search_sites import translated_address
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import browser_view
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.ui.webview2 import FOCUS_FIRST, FOCUS_HERE
from fake_browser import FakeWeb

COURSE = "https://fastcampus.co.kr/dgn_online_x"
SEARCH = "https://fastcampus.co.kr/search?keyword=x"


@pytest.fixture
def make_window(qapp, temp_paths, db, image_store):
    windows = []

    def make(width: int = 1400, height: int = 860) -> MainWindow:
        store = SettingsStore(temp_paths.settings_path)
        window = MainWindow(temp_paths, db, image_store, store, ThemeManager(qapp))
        window.resize(width, height)
        window.show()
        windows.append(window)
        qapp.processEvents()
        return window

    yield make
    for window in windows:
        window.close()


@pytest.fixture
def win(make_window, db):
    db.add_course(CourseInput(title="第一門", url="https://example.com/a"))
    db.add_course(CourseInput(title="第二門", url="https://example.com/b"))
    return make_window()


@pytest.fixture
def browser(win):
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    return win.browser


@pytest.fixture
def outside(monkeypatch):
    opened = []
    monkeypatch.setattr(browser_view.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    return opened


def _open(browser, address: str = COURSE, **page) -> FakeWeb:
    """打開一個網頁，並等它顯示出來。"""
    browser.open(address)
    web = FakeWeb.made[-1]
    if not web.is_ready:
        web.start()
    web.show(web.opened[-1], **page)
    web.did.clear()
    return web


def _saved_settings(win):
    return SettingsStore(win.paths.settings_path).load()


# ---- 切換畫面 ----
def test_browser_gets_the_whole_area_and_gives_it_back(win):
    assert win.drawer.isVisible() and win.shelf_head.isVisible()
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    assert win.content_stack.currentWidget() is win.browser and win.act_view_browser.isChecked()
    assert not win.shelf_head.isVisible() and not win.drawer.isVisible()
    assert not win.act_toggle_drawer.isEnabled()
    win.resize(1500, 860)  # 改變大小時面板也不可跑出來
    assert not win.drawer.isVisible()
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win.shelf_head.isVisible() and win.drawer.isVisible() and win.act_toggle_drawer.isEnabled()
    assert win.content_stack.currentWidget() is win.course_view and win._settings.drawer_visible


def test_browser_works_with_an_empty_library(make_window):
    window = make_window()
    assert window.content_stack.currentWidget() is window.empty_page
    window.open_browser()
    assert window.content_stack.currentWidget() is window.browser


def test_browser_has_no_course_count(win):
    row = win.sidebar.quick_list.row_of(QUICK_VIEW_BROWSER)
    assert row > 0 and win.sidebar.quick_list.count_of(QUICK_VIEW_BROWSER) == 0
    from courseshelf.ui.sidebar import COUNT_ROLE

    assert win.sidebar.quick_list._model.item(row).data(COUNT_ROLE) is None


def test_shortcut_opens_the_search_box(win, qapp):
    win.act_view_browser.trigger()
    assert win.shows_browser() and qapp.focusWidget() is win.browser.search_box
    _open(win.browser)
    win.act_view_browser.trigger()  # 正在看網頁時是網址列，打字就能換關鍵字
    assert qapp.focusWidget() is win.browser.address_box
    qapp.processEvents()
    assert win.browser.address_box.selectedText() == win.browser.address_box.text() != ""


def test_clicking_the_sidebar_puts_the_cursor_in_the_search_box(win, qapp):
    nav = win.sidebar.quick_list
    row = nav._model.index(nav.row_of(QUICK_VIEW_BROWSER), 0)
    QTest.mouseClick(nav.viewport(), Qt.MouseButton.LeftButton, pos=nav.visualRect(row).center())
    assert win.shows_browser() and qapp.focusWidget() is win.browser.search_box


def test_screen_readers_can_open_it(win):
    """朗讀程式是先清空選取，再選新的那一項。"""
    nav = win.sidebar.quick_list
    nav.clearSelection()
    row = nav._model.index(nav.row_of(QUICK_VIEW_BROWSER), 0)
    nav.selectionModel().select(row, QItemSelectionModel.SelectionFlag.Select)
    assert nav.selected_keys() == [QUICK_VIEW_BROWSER] and win.shows_browser()


@pytest.mark.parametrize("how", ["search", "folder", "tag", "view"])
def test_looking_for_own_courses_leaves_the_browser(win, db, browser, how):
    course = db.list_courses()[0]
    if how == "search":
        win.search_edit.setText("第一")
        win.flush_search()
        assert [c.title for c in win.course_model.courses] == ["第一門"]
    elif how == "folder":
        folder = db.add_folder("想看")
        db.add_to_folder(folder.id, [course.id])
        win.refresh_all()
        win.sidebar.set_folder(folder.id)
        assert len(win.course_model.courses) == 1
    elif how == "tag":
        win.sidebar.tags_changed.emit()
    else:
        win.act_view_list.trigger()
    assert not win.shows_browser() and win.content_stack.currentWidget() is win.course_view


def test_shortcuts_never_touch_courses_that_are_out_of_sight(win, db):
    first = win.course_model.courses[0]
    win.show_course_in_drawer(first.id)
    assert win.get_selected_course().id == first.id
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    assert win.get_selected_course() is None
    win.act_delete.trigger()
    win.act_edit.trigger()
    assert not win.act_check_all_visible.isEnabled() and not win.act_rename_title.isEnabled()
    assert len(db.list_courses()) == 2
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win.get_selected_course().id == first.id, "回來時要選回原本那一門"
    assert win.act_check_all_visible.isEnabled()


# ---- 搜尋 ----
def test_nothing_is_loaded_until_the_first_search(win, browser):
    assert FakeWeb.made == [] and browser.toolbar.isHidden()
    browser.search_box.setText("插畫")
    browser.btn_search.click()
    web = FakeWeb.made[0]
    assert web.folder == win.paths.browser_dir
    assert web.opened == []  # 還沒準備好
    web.start()
    assert web.opened == [browser.site().address("插畫")]
    assert browser.pages.currentWidget() is browser.start_page and not browser.progress.isHidden()
    web.show(web.opened[0])
    assert browser.shows_page() and browser.toolbar.isVisible() and browser.progress.isHidden()
    browser.search("水彩")
    assert len(FakeWeb.made) == 1 and len(web.opened) == 2


def test_chosen_site_is_remembered(win, browser):
    browser.site_buttons["hahow"].click()
    assert browser.site().key == "hahow" and _saved_settings(win).browser_site == "hahow"
    QTest.keyClicks(browser.search_box, "art")
    QTest.keyClick(browser.search_box, Qt.Key.Key_Return)
    FakeWeb.made[0].start()
    assert FakeWeb.made[0].opened[0].startswith("https://hahow.in/")


def test_unknown_site_in_settings_falls_back(temp_paths, make_window):
    store = SettingsStore(temp_paths.settings_path)
    store.save(replace(store.load(), browser_site="gone", browser_translated=["a.com"]))
    browser = make_window().browser
    assert browser.site().key == "google" and browser.site_buttons["google"].isChecked()


def test_keywords_change_to_the_language_of_the_site(win, browser):
    browser.site_buttons["fastcampus"].click()
    said = []
    browser.message.connect(said.append)
    browser.word_buttons[0].click()
    FakeWeb.made[0].start()
    assert "%EC%9D%BC" in FakeWeb.made[0].opened[0] and "일러스트" in said[0]
    assert browser.hint.isHidden()
    browser.search("很少見的詞")
    assert not browser.hint.isHidden() and "Fast Campus" in browser.hint.message()
    browser.search("插畫")
    assert browser.hint.isHidden()


def test_other_site_searches_the_same_words(browser):
    web = _open(browser, SEARCH)
    browser.search("插畫")
    browser.site_actions["hahow"].trigger()
    assert web.opened[-1] == browser.site().address("插畫") and browser.btn_site.text() == "Hahow"


def test_address_box_accepts_addresses_and_keywords(browser, qapp):
    web = _open(browser, SEARCH)
    box = browser.address_box
    assert box.text() == SEARCH
    box.setFocus()
    box.setText("hahow.in/courses/1")
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert web.opened[-1] == "https://hahow.in/courses/1"
    box.setFocus()
    box.setText("改到一半")
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert box.text() == SEARCH
    QTest.keyClick(box, Qt.Key.Key_Return)  # 沒有改就是重新載入
    assert "reload" in web.did
    box.setFocus()
    box.setText("插畫")
    web.address_changed.emit(COURSE)
    assert box.text() == "插畫", "正在打字時不可被網頁蓋掉"


def test_page_buttons(browser):
    web = _open(browser, COURSE, back=True)
    assert browser.btn_back.isEnabled() and not browser.btn_forward.isEnabled()
    browser.btn_back.click()
    browser.btn_reload.click()
    web.loading_changed.emit(True)
    browser.btn_reload.click()  # 載入中是停止
    assert web.did == ["back", "reload", "stop"] and browser.progress.isHidden()
    browser.btn_home.click()
    assert browser.pages.currentWidget() is browser.start_page and not web.visible
    browser.btn_resume.click()
    assert browser.shows_page() and web.visible


def test_f5_reloads_the_page_only_while_it_is_shown(win, browser, monkeypatch):
    reloaded = []
    monkeypatch.setattr(win, "action_reload", lambda: reloaded.append(True))
    win.act_reload.trigger()
    web = _open(browser)
    win.act_reload.trigger()
    assert reloaded == [True] and web.did == ["reload"]


def test_page_pauses_while_another_view_is_shown(win, browser):
    web = _open(browser)
    assert web.visible
    win.sidebar.set_quick_view(QUICK_VIEW_WISHLIST)
    assert not web.visible
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    assert web.visible and browser.shows_page()


def test_shortcuts_work_while_the_page_has_the_keyboard(win, browser, qapp):
    web = _open(browser)
    assert not web.on_shortcut("Ctrl+F"), "留給網頁自己的尋找"
    assert web.on_shortcut("Ctrl+L")
    QTest.qWait(10)
    assert qapp.focusWidget() is browser.address_box
    web.focused.emit()  # 點進網頁：Qt 要知道焦點離開了，否則打字會送到網頁
    assert qapp.focusWidget() is None
    web.focus_left.emit(True)
    assert qapp.focusWidget() is browser.btn_home


def test_keyboard_moves_into_the_page_after_a_search(browser, qapp):
    browser.focus_input()
    browser.search("插畫")
    web = FakeWeb.made[0]
    web.start()
    web.show(web.opened[0])
    assert web.did == [f"focus {FOCUS_HERE}"] and qapp.focusWidget() is browser._host
    web.did.clear()
    browser.btn_more.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(browser.btn_more, Qt.Key.Key_Tab)  # 用 Tab 進去時停在第一個連結
    assert web.did == [f"focus {FOCUS_FIRST}"]


def test_page_does_not_take_the_keyboard_from_other_boxes(win, browser, qapp):
    browser.search("插畫")
    win.search_edit.setFocus()
    web = FakeWeb.made[0]
    web.start()
    web.show(web.opened[0])
    assert qapp.focusWidget() is win.search_edit and web.did == []


def test_page_follows_light_and_dark(win, browser):
    web = _open(browser)
    win.theme_manager.set_theme_mode(ThemeMode.DARK)
    assert web.dark
    win.theme_manager.set_theme_mode(ThemeMode.LIGHT)
    assert not web.dark


# ---- 翻譯 ----
def test_translation_is_remembered_for_that_site_only(win, browser):
    web = _open(browser)
    browser.btn_translate.click()
    assert web.opened[-1] == translated_address(COURSE, "zh_TW")
    web.show(web.opened[-1])
    assert browser.btn_translate.isChecked() and browser.address_box.text() == COURSE
    assert _saved_settings(win).browser_translated == ["fastcampus.co.kr"]
    browser.open(SEARCH)
    assert ".translate.goog/" in web.opened[-1]
    browser.open("https://hahow.in/courses/1")
    assert web.opened[-1] == "https://hahow.in/courses/1"
    web.show(translated_address(COURSE, "zh_TW"))
    browser.btn_translate.click()
    assert web.opened[-1] == COURSE and _saved_settings(win).browser_translated == []


# ---- 加入收藏 ----
@pytest.fixture
def added(win, monkeypatch):
    calls = []
    monkeypatch.setattr(win, "action_add_course", lambda **values: calls.append(values))
    return calls


def test_add_uses_the_page_that_is_already_open(browser, added):
    _open(browser, source="<title>課</title>")
    browser.btn_add.click()
    QTest.qWait(10)
    browser.act_wishlist.trigger()
    QTest.qWait(10)
    assert added == [
        {"initial_url": COURSE, "ownership": kind.value, "page_html": "<title>課</title>"}
        for kind in (Ownership.OWNED, Ownership.WISHLIST)
    ]


def test_add_does_not_wait_for_a_page_that_hangs(browser, added, monkeypatch):
    monkeypatch.setattr(browser, "READ_TIMEOUT", 20)
    _open(browser, source=None)
    browser.btn_add.click()
    QTest.qWait(60)
    assert added == [{"initial_url": COURSE, "ownership": Ownership.OWNED.value, "page_html": ""}]


def test_translated_page_is_saved_with_the_original_text(browser, added):
    browser._settings.browser_translated = ["fastcampus.co.kr"]
    _open(browser, source="翻譯過的內容")
    browser.btn_add.click()
    QTest.qWait(10)
    assert added == [{"initial_url": COURSE, "ownership": Ownership.OWNED.value, "page_html": ""}]


def test_lists_of_courses_cannot_be_saved(browser, added):
    _open(browser, SEARCH)
    assert not browser.btn_add.isEnabled() and browser.btn_add.toolTip() == S.browser_add_list_tip
    _open(browser, COURSE)
    assert browser.btn_add.isEnabled() and browser.btn_add.toolTip() == S.browser_add_tip


def test_page_shows_when_the_course_is_already_saved(win, db, browser):
    _open(browser)
    assert browser.btn_add.isVisible() and not browser.btn_saved.isVisible()
    course = db.add_course(CourseInput(title="收藏過的", url=COURSE + "?utm_source=mail"))
    win.refresh_all()
    browser.refresh_saved()
    assert browser.btn_saved.isVisible() and not browser.btn_add.isVisible()
    assert "收藏過的" in browser.btn_saved.toolTip()
    browser.btn_saved.click()
    assert not win.shows_browser() and win.get_selected_course().id == course.id
    win.move_to_trash([course.id])
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    assert browser.btn_add.isVisible(), "已經丟進回收桶的不算收藏"


def test_new_course_stays_in_the_browser(win, db, browser, monkeypatch):
    from courseshelf.ui.course_form_dialog import CourseFormDialog

    opened = []

    def save(dialog) -> int:
        opened.append((dialog.url_edit.text(), dialog.ownership_combo.currentData(), dialog._opened_page))
        dialog.title_edit.setText("新課程")
        dialog._on_save_clicked()
        return CourseFormDialog.DialogCode.Accepted

    monkeypatch.setattr(CourseFormDialog, "exec", save)
    _open(browser, source="內容")
    browser.act_wishlist.trigger()
    QTest.qWait(10)
    assert opened == [(COURSE, Ownership.WISHLIST.value, (COURSE, "內容"))]
    assert win.shows_browser() and browser.shows_page() and browser.btn_saved.isVisible()
    assert win.get_selected_course() is None
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win.get_selected_course().title == "新課程"


# ---- 打不開與清除資料 ----
def test_without_the_browser_engine_the_default_browser_opens(win, browser, outside):
    FakeWeb.missing = True
    said = []
    browser.message.connect(said.append)
    browser.search("https://hahow.in/courses/1")
    assert outside == ["https://hahow.in/courses/1"] and said == [S.browser_unavailable]
    assert browser.pages.currentWidget() is browser.start_page and browser.progress.isHidden()
    FakeWeb.missing = False
    browser.search("https://hahow.in/courses/2")
    FakeWeb.made[0].failed.emit()  # 開始之後才失敗
    assert outside[-1] == "https://hahow.in/courses/2" and FakeWeb.made[0].closed


def test_menu_opens_and_copies_the_original_address(browser, outside, qapp):
    browser._settings.browser_translated = ["fastcampus.co.kr"]
    _open(browser)
    browser._open_outside(browser.page_address())
    browser._copy_address()
    assert outside == [COURSE] and qapp.clipboard().text() == COURSE


def test_crashed_page_can_be_opened_again(browser):
    old = _open(browser)
    old.crashed.emit()
    QTest.qWait(10)
    assert old.closed and browser.pages.currentWidget() is browser.crash_page
    browser.crash_page.findChild(QPushButton).click()
    new = FakeWeb.made[-1]
    new.start()
    assert new is not old and new.opened == [COURSE]
    new.show(COURSE)
    assert browser.shows_page()


def test_clearing_asks_first_then_reloads(win, browser, monkeypatch):
    web = _open(browser)
    answers = iter([False, True, True])
    monkeypatch.setattr(browser_view, "confirm", lambda *_: next(answers))
    said = []
    browser.message.connect(said.append)
    browser.clear_data()
    assert web.did == []
    browser.clear_data()
    assert web.did == ["clear", "reload"] and said == [S.browser_cleared]
    web.cleared = False
    browser.clear_data()
    assert said[-1] == S.browser_clear_failed


def test_clearing_before_opening_anything_deletes_the_folder(win, browser, monkeypatch):
    folder = win.paths.browser_dir
    (folder / "EBWebView").mkdir(parents=True)
    (folder / "EBWebView" / "Cookies").write_text("x")
    monkeypatch.setattr(browser_view, "confirm", lambda *_: True)
    browser.clear_data()
    assert not folder.exists() and FakeWeb.made == []


def test_closing_the_window_closes_the_browser(make_window):
    window = make_window()
    window.open_browser()
    web = _open(window.browser)
    window.close()
    assert web.closed


# ---- 過場動畫 ----
def test_transitions_only_borrow_a_page_that_goes_away(win, browser, film, monkeypatch):
    """網頁不是 Qt 畫的，離開時要補進淡出的畫面；留著的就不補，否則會留下舊位置的影子。"""
    from PySide6.QtGui import QColor, QImage

    from courseshelf.ui import motion

    web = _open(browser)
    page = QImage(browser._host.size(), QImage.Format.Format_RGB32)
    page.fill(QColor("#ff0000"))
    monkeypatch.setattr(web, "picture", lambda: page)
    used = []
    fill = motion._fill_in
    monkeypatch.setattr(motion, "_fill_in", lambda image, parts, *at: used.append(len(parts)) or fill(image, parts, *at))
    film.show(win)
    film.play(win, lambda: win.set_sidebar_collapsed(True))
    assert used and not any(used)
    used.clear()
    film.play(win, lambda: win.sidebar.set_quick_view(QUICK_VIEW_ALL))
    assert max(used) == 1


# ---- 版面 ----
def _inside(widget: QWidget, area: QWidget) -> bool:
    return area.rect().contains(QRect(widget.mapTo(area, QPoint(0, 0)), widget.size()))


@pytest.mark.parametrize("language", [code for code, _name in LANGUAGE_CHOICES])
def test_everything_fits_in_every_language(make_window, qapp, desktop_font, language):
    set_language(language)
    try:
        window = make_window()
        window.open_browser()
        browser = window.browser
        for width in (760, 880, 1040, 1280):
            window.resize(width, 640)
            browser.show_start()
            qapp.processEvents()
            page = browser.start_page.widget()
            assert page.width() == browser.start_page.viewport().width()
            for button in (*browser.site_buttons.values(), *browser.word_buttons, browser.btn_search):
                assert _inside(button, page) and button.width() >= button.sizeHint().width(), (width, button.text())
            _open(browser, COURSE)
            qapp.processEvents()
            shown = [w for w in browser.toolbar.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                     if w.isVisible()]
            assert browser.address_box.width() >= 170, width
            for item in shown:
                assert _inside(item, browser.toolbar), (width, item)
                if item is not browser.address_box:
                    assert item.width() >= item.sizeHint().width(), (width, item)
    finally:
        set_language("zh_TW")
