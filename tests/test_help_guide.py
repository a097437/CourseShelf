"""使用說明與新手導覽：三種語言的內容一致、找得到東西，「帶我去」指得到畫面上的位置。"""

from __future__ import annotations

import re

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit
from shiboken6 import isValid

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
from courseshelf.ui.motion import blend
from courseshelf.ui.theme import ThemeManager
from courseshelf.ui.work_dialog import WorkDialog
from film import enter, is_gradual, leave, without_motion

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
            assert width < 1100, key  # 空間不夠時，有些按鈕會收進「更多」
            spot = window._spot_or_more(key)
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
    assert win.tour.card.btn_next.text() == S.tour_got_it and win.tour.card.lbl_progress.text() == ""
    win.tour.card.btn_extra.click()
    assert not win.tour.is_running() and dlg.isVisible() and dlg.current_topic() == "organize"


def test_show_me_opens_the_right_settings_page(qapp, win, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(win, "action_open_settings", lambda *, page: opened.append(page))
    look = next(t for t in topics() if t.key == "look")
    win.open_help("look")
    win.show_from_help(look.sections[0])
    assert opened == [SettingsDialog.PAGE_APPEARANCE] and not win.tour.is_running()


def test_show_me_works_from_every_view(qapp, win) -> None:
    """看板與回收桶沒有篩選、排序這些按鈕，要先回到課程清單。"""
    sections = {s.show: s for t in topics() for s in t.sections if s.show and s.show not in ("cloud", TOUR)}
    for view in (QUICK_VIEW_BOARD, QUICK_VIEW_TRASH, QUICK_VIEW_BROWSER):
        for key, section in sections.items():
            if key.startswith(OPEN):
                continue
            win.sidebar.set_quick_view(view)
            win.open_help(section.topic)
            win.show_from_help(section)
            assert win.tour.is_running(), (view, key)
            assert win.tour.current().find().widget is not win.btn_more, (view, key)
            win.tour.close()


def test_card_explanations_point_at_one_card(qapp, win, make_window) -> None:
    spot = win.spot("cards")
    assert spot.part == win.course_view.visualRect(win.course_model.index(0, 0))
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)  # 裡面沒有課程
    assert win.spot("cards").widget is win.content_stack


def test_narrow_window_says_the_button_is_inside_more(qapp, make_window) -> None:
    window = make_window(800)
    window.btn_health.setVisible(False)
    window.open_help("safe")
    window.show_from_help(next(t for t in topics() if t.key == "safe").sections[3])
    assert S.btn_more in window.tour.card.lbl_text.text()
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
    assert not tour.card.btn_back.isVisibleTo(tour.card.mark) and tour.card.btn_skip.isVisibleTo(tour.card.mark)
    while tour.is_running() and len(seen) < 10:
        seen.append(tour.current().title)
        assert tour.card.mark.isOpen()
        tour.card.btn_next.click()
    assert len(seen) == 6 and len(set(seen)) == 6
    assert not any(card.ring.is_on() for card in tour._cards)
    win.start_tour()
    tour.card.btn_next.click()
    tour.card.btn_back.click()
    assert tour.current().title == seen[0]
    tour.card.btn_skip.click()
    assert not tour.is_running() and not tour.card.mark.isOpen()


def test_escape_ends_the_tour(qapp, win) -> None:
    win.start_tour()
    QTest.keyClick(win.tour.card.btn_next, Qt.Key.Key_Escape)
    assert not win.tour.is_running() and not any(card.ring.is_on() for card in win.tour._cards)


def test_keyboard_goes_back_to_where_it_was(qapp, win) -> None:
    win.course_view.setFocus()
    win.start_tour()
    assert win.tour.card.mark.isAncestorOf(win.focusWidget())
    win.tour.card.btn_next.click()
    win.tour.card.btn_skip.click()
    assert win.focusWidget() is win.course_view


def test_paste_is_ready_after_the_first_tour(qapp, make_window) -> None:
    """導覽教人按 Ctrl+V 加入課程；焦點留在搜尋框的話，網址會貼到那裡。"""
    window = make_window()
    window._offer_guide()
    while window.tour.is_running():
        window.tour.card.btn_next.click()
    assert not isinstance(window.focusWidget(), QLineEdit)


def test_closing_the_tour_leaves_the_keyboard_alone_when_in_use(qapp, win) -> None:
    win.start_tour()
    win.search_edit.setFocus()
    typing_in = win.focusWidget()
    win.tour.close()
    assert win.focusWidget() is typing_in


def test_cards_stay_in_place_while_they_fade(qapp, win, moving) -> None:
    """按鈕的過場結束時，小卡不可以跟著跳動；上一張在原地淡出，下一張一開始就在定位。"""
    win.start_tour()
    QTest.qWait(300)
    old, moved = win.tour.card, []

    class Watch(QObject):
        def eventFilter(self, mark, event) -> bool:  # noqa: N802
            if event.type() == QEvent.Type.Paint:
                moved.append((mark is old.mark, mark.pos()))
            return False

    watch = Watch()
    for card in win.tour._cards:
        card.mark.installEventFilter(watch)
    blend(win.btn_add)
    win.tour.next()
    QTest.qWait(400)
    assert win.tour.card is not old and not old.mark.isVisible() and old.ring.size().isEmpty()
    assert {was_old for was_old, _pos in moved} == {True, False}
    assert len({(was_old, pos.x(), pos.y()) for was_old, pos in moved}) == 2


def test_ring_fades_in_and_out(qapp, win, film) -> None:
    win.start_tour()
    ring, seen = win.tour.card.ring, []
    for _ in range(20):
        film.tick()
        seen.append(ring._strength)
    assert 0 < seen[0] < 1 and seen == sorted(seen) and seen[-1] == 1
    assert without_motion(win.tour.card.mark) == []
    win.tour.close()
    film.tick()
    assert ring.is_on() and ring._strength < 1
    film.tick(20)
    assert not ring.is_on()
    QTest.qWait(300)  # 小卡的淡出由 FluentQt 自己計時
    assert ring.size().isEmpty()


def test_buttons_on_the_card_react_gradually(qapp, win, film) -> None:
    """小卡會把自己移到最上層，按鈕的過場不可以被它蓋住。"""
    win.start_tour()
    QTest.qWait(300)
    film.tick(20)
    for btn in (win.tour.card.btn_next, win.tour.card.btn_skip):
        assert is_gradual(film.play(btn, lambda btn=btn: enter(btn))), btn.text()
        assert is_gradual(film.play(btn, lambda btn=btn: leave(btn))), btn.text()


def test_tour_can_start_again_right_after_closing(qapp, win, moving) -> None:
    """上一次還在淡出時又打開，不可被晚到的關閉通知結束。"""
    win._offer_guide()
    QTest.qWait(50)
    win.tour.card.btn_extra.click()
    QTest.qWait(300)
    assert win.tour.is_running() and win.tour.card.mark.isOpen() and len(win.tour._stops) == 6


def test_tour_does_not_block_the_button_it_points_at(qapp, win) -> None:
    win.start_tour()
    centre = win.btn_add.mapTo(win, QPoint(20, win.btn_add.height() // 2))
    assert win.childAt(centre) is win.btn_add


def test_tour_follows_the_layout_and_skips_what_disappears(qapp, win) -> None:
    win.start_tour()
    tour = win.tour
    before = tour.card.ring.geometry()
    win.resize(1250, 800)
    qapp.processEvents()
    tour._follow()
    assert tour.card.ring.geometry() != before
    assert tour.card.ring.geometry().contains(tour.current().find().rect_in(win))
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
    assert win.content_stack.currentWidget() is win.course_view and win.btn_add.isVisible()
    assert len(win.tour._stops) == 6


# ---------------------------------------------------------------- 第一次使用


def test_new_user_gets_the_tour_once(qapp, make_window, monkeypatch) -> None:
    window = make_window()
    raised = []
    monkeypatch.setattr(window, "activateWindow", lambda: raised.append(True))
    window._offer_guide()
    assert window.tour.is_running() and len(window.tour._stops) == 6
    assert not raised, "開機後自動打開時，不要把正在用的程式蓋掉"
    window.tour.close()
    assert window.settings_store.load().guide_seen
    window._offer_guide()
    assert not window.tour.is_running()


def test_existing_user_only_gets_a_pointer_to_help(qapp, win) -> None:
    win._offer_guide()
    assert [stop.title for stop in win.tour._stops] == [S.guide_tip_title]
    win.tour.card.btn_extra.click()
    assert win.tour.is_running() and len(win.tour._stops) == 6


def test_paste_shortcut_works_on_the_welcome_page(qapp, make_window, db) -> None:
    """歡迎頁寫著可以按 Ctrl+V；焦點在搜尋框的話，會貼到那裡。"""
    window = make_window()
    assert window.focusWidget() is window.btn_first_course
    course = db.add_course(CourseInput(title="插畫"))
    window.refresh_all()
    window.course_view.setFocus()
    window.move_to_trash([course.id])
    assert window.content_stack.currentWidget() is window.empty_page
    assert window.focusWidget() is window.btn_first_course


def test_help_closes_together_with_the_main_window(qapp, win) -> None:
    dlg = win.open_help()
    win.start_tour()
    win.close()
    assert not dlg.isVisible()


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


def test_help_over_a_window_opens_once_and_closes_with_it(qapp, win, db, image_store) -> None:
    dlg = CourseFormDialog(db, image_store, parent=win)
    dlg.show()
    dlg.btn_dialog_help.click()
    dlg.show_help()
    helpers = dlg.findChildren(HelpDialog)
    assert len(helpers) == 1 and helpers[0].isVisible()
    dlg.done(0)
    assert not isValid(helpers[0]) or not helpers[0].isVisible()


def test_settings_help_matches_the_page(qapp, tmp_path) -> None:
    dlg = SettingsDialog(tmp_path, ThemeManager(qapp), page=SettingsDialog.PAGE_CLOUD)
    assert dlg.help_topic == "cloud"
    dlg.pages.show_page(SettingsDialog.PAGE_APPEARANCE)
    assert dlg.help_topic == "look"


def test_wishlist_wording_exists_in_the_form() -> None:
    """說明提到的欄位名稱都是畫面上真的有的字。"""
    assert Ownership.WISHLIST and help_topics.with_names("{ownership_wishlist}") == S.ownership_wishlist
