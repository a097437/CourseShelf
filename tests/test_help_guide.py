"""使用說明與新手導覽：三種語言的內容一致、找得到東西，「帶我去」指得到畫面上的位置。"""

from __future__ import annotations

import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from courseshelf import help_topics
from courseshelf.db import QUICK_VIEW_BOARD, QUICK_VIEW_BROWSER, QUICK_VIEW_TRASH
from courseshelf.help_topics import KEYS, OPEN, TOUR, plain, search, topics
from courseshelf.i18n import ENGLISH, LANGUAGE_CHOICES, SIMPLIFIED, S, Strings, set_language
from courseshelf.models import CourseInput, Ownership
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.help_dialog import HelpDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.ui.work_dialog import WorkDialog

SETTINGS_PAGES = {
    SettingsDialog.PAGE_GENERAL, SettingsDialog.PAGE_APPEARANCE, SettingsDialog.PAGE_FOLDER, SettingsDialog.PAGE_CLOUD,
    SettingsDialog.PAGE_ABOUT,
}


@pytest.fixture(params=[code for code, _ in LANGUAGE_CHOICES] if LANGUAGE_CHOICES else ["zh_TW"])
def language(request):
    set_language(request.param)
    yield request.param
    set_language("zh_TW")


@pytest.fixture
def make_window(qapp, temp_paths, db, image_store):
    made: list[MainWindow] = []

    def make(width: int = 1400, height: int = 860) -> MainWindow:
        window = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp))
        window.resize(width, height)
        window.show()
        qapp.processEvents()
        made.append(window)
        return window

    yield make
    for window in made:
        window.close()


@pytest.fixture
def win(make_window, db):
    db.add_course(CourseInput(title="插畫", instructor="甲", url="https://a.example.org/1"))
    return make_window()


def _all_shows() -> list[str]:
    return [s.show for topic in topics() for s in topic.sections if s.show]


# ---------------------------------------------------------------- 內容


def test_every_topic_is_complete_and_names_real_buttons(language) -> None:
    for topic in topics():
        assert topic.title and topic.sections
        for section in topic.sections:
            assert section.title and section.body, section
            assert not re.search(r"[{}]|&\w|\.\.\.|…|  ", section.title + section.body), section
    assert len({topic.key for topic in topics()}) == len(topics())


def test_help_has_the_same_sections_in_every_language() -> None:
    zh = Strings()
    texts = [n for n in Strings.__dataclass_fields__ if getattr(zh, n).startswith("# ")]
    assert len(texts) == 10
    for name in texts:
        assert len({t.count("\n# ") for t in (getattr(zh, name), ENGLISH[name], SIMPLIFIED[name])}) == 1, name


def test_version_without_google_does_not_mention_it() -> None:
    cloud = next(t for t in topics(cloud=False) if t.key == "cloud")
    assert [s.show for s in cloud.sections] == [OPEN + "cloud"]


def test_button_names_have_no_menu_marks() -> None:
    assert plain("匯出備份(&E)...") == "匯出備份"
    assert plain("&Export backup...") == "Export backup"
    assert plain("＋ 新增第一門課程") == "新增第一門課程"
    assert plain("連結到期：") == "連結到期"
    assert plain("Purchase & status") == "Purchase & status"


def test_search_ignores_chinese_variants_and_puts_titles_first() -> None:
    traditional, simplified = search(topics(), "備份"), search(topics(), "备份")
    assert traditional and traditional == simplified
    assert "備份" in traditional[0].title
    assert search(topics(), "  ") == [] == search(topics(), "zzz")
    assert all("封面" in s.title + s.body and "Ctrl" in s.title + s.body for s in search(topics(), "封面 ctrl"))


# ---------------------------------------------------------------- 說明視窗


def test_searching_lists_answers_and_clearing_returns_to_the_topic(qapp, win) -> None:
    dlg = win.open_help("cloud")
    assert dlg.current_topic() == "cloud"
    dlg.search.setText("回收桶")
    assert dlg.current_topic() == "" and dlg.found()
    assert all("回收桶" in s.title + s.body for s in dlg.found())
    assert not dlg.lbl_none_title.isVisible()
    dlg.search.setText("沒有這種東西")
    assert dlg.found() == [] and dlg.lbl_none_title.isVisible()
    assert "沒有這種東西" in dlg.lbl_none_title.text()
    dlg.search.clear()
    assert dlg.current_topic() == "cloud"


def test_picking_a_topic_ends_the_search(qapp, win) -> None:
    dlg = win.open_help()
    dlg.search.setText("封面")
    row = dlg.nav.row_of("steps")
    QTest.mouseClick(dlg.nav.viewport(), Qt.MouseButton.LeftButton, pos=dlg.nav.visualRect(dlg.nav.model().index(row, 0)).center())
    assert dlg.current_topic() == "steps" and dlg.search.text() == ""


def test_escape_clears_the_search_before_closing(qapp, win) -> None:
    dlg = win.open_help()
    dlg.search.setText("封面")
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    assert dlg.isVisible() and dlg.search.text() == ""
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    assert not dlg.isVisible()


def test_shortcuts_come_from_the_menus(qapp, win) -> None:
    rows = dict(row for _, group in win.shortcut_groups() for row in group)
    assert rows[plain(S.action_help)] == "F1"
    assert rows[plain(S.action_view_browser)] == "Ctrl+L"
    dlg = win.open_help(KEYS)
    assert dlg.current_topic() == KEYS
    dlg.search.setText("Ctrl+L")
    assert dlg.found()[-1].topic == KEYS and S.action_view_browser in dlg.found()[-1].body


def test_f1_opens_the_topic_for_the_current_view(qapp, win) -> None:
    for view, topic in ((QUICK_VIEW_BOARD, "steps"), (QUICK_VIEW_TRASH, "safe"), (QUICK_VIEW_BROWSER, "add")):
        win.sidebar.set_quick_view(view)
        win.act_help.trigger()
        assert win._help_dialog.current_topic() == topic
    assert win.browser.shortcuts["F1"] == win.action_show_help


def test_help_window_opens_only_once(qapp, win) -> None:
    first = win.open_help("find")
    first.accept()
    assert win.open_help() is first and first.current_topic() == "find"


# ---------------------------------------------------------------- 帶我去


@pytest.mark.parametrize(("width", "collapsed"), [(1400, False), (1400, True), (1000, False), (800, False)])
def test_show_me_always_points_at_something_visible(qapp, make_window, width, collapsed) -> None:
    window = make_window(width)
    if collapsed:
        window.act_collapse_sidebar.trigger()
    qapp.processEvents()
    for key in sorted({s for s in _all_shows() if s != TOUR and not s.startswith(OPEN) and s != "cloud"}):
        window._prepare_for_guide()
        spot = window.spot(key)
        if spot is None:
            assert key == "size" and width < 1100, key  # 空間不夠時，拉桿會先收起來
            continue
        spot.scroll_into_view()
        area = spot.rect_in(window)
        assert area.width() > 10 and area.height() > 10, key


def test_short_window_scrolls_to_the_place(qapp, make_window) -> None:
    """視窗很矮時，左側的圖示不可疊在一起；要指的位置在畫面外就先捲過去。"""
    window = make_window(800, 600)
    bar = window.sidebar
    assert bar.is_compact()
    shown = [w for w in (bar.rail_expand, bar.rail_scroll, bar.rail_stats, bar.rail_settings) if w.isVisible()]
    assert all(a.geometry().bottom() < b.geometry().top() for a, b in zip(shown, shown[1:]))
    middle = [w for w in (bar.rail_list, bar.rail_folders, bar.rail_media, bar.rail_tags) if w.isVisible()]
    assert all(a.geometry().bottom() < b.geometry().top() for a, b in zip(middle, middle[1:]))
    spot = window.spot("folders")
    spot.scroll_into_view()
    assert spot.rect_in(window).height() >= bar.rail_folders.height() - 1


def test_every_open_button_goes_to_a_real_settings_page() -> None:
    assert {s.removeprefix(OPEN) for s in _all_shows() if s.startswith(OPEN)} <= SETTINGS_PAGES


def test_show_me_closes_help_and_can_come_back(qapp, win) -> None:
    dlg = win.open_help("organize")
    section = next(t for t in topics() if t.key == "organize").sections[0]
    win.show_from_help(section)
    assert not dlg.isVisible() and win.tour.is_running()
    assert win.tour.current().title == section.title
    assert win.tour.btn_next.text() == S.tour_got_it and win.tour.lbl_progress.text() == ""
    win.tour.btn_extra.click()
    assert not win.tour.is_running() and dlg.isVisible() and dlg.current_topic() == "organize"


def test_show_me_opens_the_right_settings_page(qapp, win, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(win, "action_open_settings", lambda *, page: opened.append(page))
    look = next(t for t in topics() if t.key == "look")
    win.open_help("look")
    win.show_from_help(look.sections[0])
    assert opened == [SettingsDialog.PAGE_APPEARANCE] and not win.tour.is_running()


def test_narrow_window_says_the_button_is_inside_more(qapp, make_window) -> None:
    window = make_window(800)
    window.btn_health.setVisible(False)
    window.open_help("safe")
    window.show_from_help(next(t for t in topics() if t.key == "safe").sections[3])
    assert S.btn_more in window.tour.lbl_text.text()
    assert window.tour.current().find().widget is window.btn_more


def test_show_me_unfolds_a_folded_section(qapp, win) -> None:
    win.sidebar.section_quick.set_expanded(False)
    win.open_help("safe")
    win.show_from_help(next(t for t in topics() if t.key == "safe").sections[2])
    assert win.sidebar.section_quick.is_expanded() and win.tour.is_running()


# ---------------------------------------------------------------- 導覽


def test_tour_goes_forward_back_and_ends(qapp, win) -> None:
    win.start_tour()
    tour, seen = win.tour, []
    assert not tour.btn_back.isVisibleTo(tour.mark) and tour.btn_skip.isVisibleTo(tour.mark)
    while tour.is_running() and len(seen) < 10:
        seen.append(tour.current().title)
        assert tour.mark.isOpen()
        tour.btn_next.click()
    assert len(seen) == 6 and len(set(seen)) == 6
    assert not any(ring.isVisible() for ring in tour._rings)
    win.start_tour()
    tour.btn_next.click()
    tour.btn_back.click()
    assert tour.current().title == seen[0]
    tour.btn_skip.click()
    assert not tour.is_running() and not tour.mark.isOpen()


def test_escape_ends_the_tour(qapp, win) -> None:
    win.start_tour()
    QTest.keyClick(win.tour.btn_next, Qt.Key.Key_Escape)
    assert not win.tour.is_running() and not any(ring.isVisible() for ring in win.tour._rings)


def test_tour_does_not_block_the_button_it_points_at(qapp, win) -> None:
    win.start_tour()
    centre = win.btn_add.mapTo(win, QPoint(20, win.btn_add.height() // 2))
    assert win.childAt(centre) is win.btn_add


def test_tour_follows_the_layout_and_skips_what_disappears(qapp, win) -> None:
    win.start_tour()
    tour = win.tour
    before = tour._rings[0].geometry()
    win.resize(1250, 800)
    qapp.processEvents()
    tour._follow()
    assert tour._rings[0].geometry() != before
    assert tour._rings[0].geometry().contains(tour.current().find().rect_in(win))
    while tour.current().title != S.tour_drawer_title:
        tour.next()
    win.set_drawer_visible(False)
    qapp.processEvents()
    tour._follow()
    assert tour.current().title == S.tour_help_title


def test_narrow_window_leaves_out_the_panel(qapp, make_window) -> None:
    window = make_window(900)
    window.start_tour()
    titles = [stop.title for stop in window.tour._stops]
    assert S.tour_drawer_title not in titles and len(titles) == 5


def test_tour_leaves_the_browser_first(qapp, win) -> None:
    win.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
    win.start_tour()
    assert not win.shows_browser() and win.tour.is_running()


# ---------------------------------------------------------------- 第一次使用


def test_new_user_gets_the_tour_once(qapp, make_window) -> None:
    window = make_window()
    window._offer_guide()
    assert window.tour.is_running() and len(window.tour._stops) == 6
    window.tour.close()
    assert window.settings_store.load().guide_seen
    window._offer_guide()
    assert not window.tour.is_running()


def test_existing_user_only_gets_a_pointer_to_help(qapp, win) -> None:
    win._offer_guide()
    assert [stop.title for stop in win.tour._stops] == [S.guide_tip_title]
    win.tour.btn_extra.click()
    assert win.tour.is_running() and len(win.tour._stops) == 6


def test_guide_waits_while_another_window_is_open(qapp, win) -> None:
    dlg = WorkDialog("其他視窗", win)
    dlg.setModal(True)
    dlg.show()
    qapp.processEvents()
    win._offer_guide()
    assert not win.tour.is_running() and not win._settings.guide_seen
    dlg.done(0)


def test_update_window_waits_for_the_tour(qapp, win) -> None:
    win._pending_update = object()
    win.start_tour()
    win._show_pending_update()
    assert win._pending_update is not None


def test_empty_library_offers_the_tour(qapp, make_window) -> None:
    window = make_window()
    btn = next(b for b in window.empty_page.findChildren(type(window.btn_batch_check)) if b.text() == S.empty_btn_tour)
    btn.click()
    assert window.tour.is_running()


# ---------------------------------------------------------------- 其他視窗的說明按鈕


def test_every_work_window_has_help_or_a_reason_not_to() -> None:
    without = {kind.__name__ for kind in WorkDialog.__subclasses__() if not kind.help_topic}
    assert {n for n in without if not n.startswith("_")} == {"HelpDialog", "UpdateDialog", "ColorDialog"}
    known = {topic.key for topic in topics()}
    assert {k.help_topic for k in WorkDialog.__subclasses__() if isinstance(k.help_topic, str) and k.help_topic} <= known


def test_help_opens_over_a_window_in_use(qapp, win, db, image_store) -> None:
    dlg = CourseFormDialog(db, image_store, parent=win)
    dlg.setModal(True)
    dlg.show()
    qapp.processEvents()
    assert isinstance(dlg.focusWidget(), QLineEdit)  # 說明按鈕不可搶走第一個輸入框的焦點
    dlg.btn_dialog_help.click()
    helper = dlg.findChild(HelpDialog)
    assert helper.isVisible() and helper.current_topic() == "add"
    assert not [e for e in helper.findChildren(type(win.btn_batch_check)) if e.text() == S.help_show_me]
    helper.accept()
    dlg.done(0)


def test_settings_help_matches_the_page(qapp, tmp_path) -> None:
    dlg = SettingsDialog(tmp_path, ThemeManager(qapp), page=SettingsDialog.PAGE_CLOUD)
    assert dlg.help_topic == "cloud"
    dlg.pages.show_page(SettingsDialog.PAGE_APPEARANCE)
    assert dlg.help_topic == "look"


def test_wishlist_wording_exists_in_the_form() -> None:
    """說明提到的欄位名稱都是畫面上真的有的字。"""
    assert Ownership.WISHLIST and help_topics.with_names("{ownership_wishlist}") == S.ownership_wishlist
