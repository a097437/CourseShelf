"""保存流程看板：分欄、拖曳改狀態、復原，以及和主視窗的選取同步。"""

from __future__ import annotations

import pytest
from fluentqt import Theme
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_BOARD, QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST
from courseshelf.i18n import S
from courseshelf.models import BOARD_SCALE_MAX, BOARD_SCALE_MIN, ColorFamily, CourseInput, DownloadStatus as D, Ownership
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import course_delegate, library_actions
from courseshelf.ui.board_view import LANES, lane_names, status_for_lane
from courseshelf.ui.course_delegate import ACTION_NEXT_STEP, wrap_two_lines
from courseshelf.ui.course_drag import course_mime
from courseshelf.ui.fluent import menu
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager, theme_colors


@pytest.fixture
def make_window(qapp, temp_paths, db, image_store):
    windows = []

    def make() -> MainWindow:
        store = SettingsStore(temp_paths.settings_path)
        window = MainWindow(temp_paths, db, image_store, store, ThemeManager(qapp))
        window.resize(1500, 860)
        window.show()
        windows.append(window)
        qapp.processEvents()
        return window

    yield make
    for window in windows:
        window.close()


@pytest.fixture
def add(db):
    return lambda title, status=D.NOT_DOWNLOADED, **values: db.add_course(
        CourseInput(title=title, download_status=status.value, **values)
    ).id


@pytest.fixture
def win(make_window, add):
    for n, status in enumerate(D):
        add(f"課{n}", status)
    add("想買", ownership=Ownership.WISHLIST.value)
    window = make_window()
    window.sidebar.set_quick_view(QUICK_VIEW_BOARD)
    return window


def _titles(win) -> list[list[str]]:
    return [
        [lane.model.course_at(lane.model.index(n, 0)).title for n in range(lane.model.rowCount())]
        for lane in win.board.lanes
    ]


def _id(win, title: str) -> int:
    return next(c.id for c in win.db.list_courses() if c.title == title)


def _status(win, title: str) -> str:
    return win.db.get_course(_id(win, title)).download_status


def _drop(lane, ids: list[int]) -> None:
    mime, pos = course_mime(ids), QPoint(30, 200)
    args = (Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    enter = QDragEnterEvent(pos, *args)
    lane.dragEnterEvent(enter)
    assert enter.isAccepted()
    lane.dragMoveEvent(QDragMoveEvent(pos, *args))
    lane.dropEvent(QDropEvent(QPointF(pos), *args))


def test_every_status_has_exactly_one_lane() -> None:
    assert sorted(s for lane in LANES for s in lane.statuses) == sorted(s.value for s in D)
    assert len(lane_names()) == len(LANES)


def test_courses_are_grouped_by_step(win) -> None:
    assert win.content_stack.currentWidget() is win.board
    assert [sorted(t) for t in _titles(win)] == [["課0", "課1"], ["課2"], ["課3"], ["課4"], ["課5", "課6"]]
    first, last = win.board.lanes[0], win.board.lanes[-1]
    assert first.header.accessibleName() == S.board_lane_tip.format(name=S.board_lane_download, count=2, percent=29)
    assert S.board_hint_archive.format(drive=1, dual=1) in last.header.toolTip()
    # 還沒買的課程不在流程裡，左側的數量也不算
    assert win.sidebar.quick_count(QUICK_VIEW_BOARD) == 7 and win.sidebar.quick_count(QUICK_VIEW_ALL) == 8
    win.action_check_all_visible()
    assert _id(win, "想買") not in win.course_model.checked_ids


def test_drop_changes_status_and_can_be_undone(win) -> None:
    _drop(win.board.lanes[2], [_id(win, "課0"), _id(win, "課2")])
    assert _status(win, "課0") == _status(win, "課2") == D.PENDING_UPLOAD.value
    assert sorted(_titles(win)[2]) == ["課0", "課2", "課3"]
    assert win.board.undo_bar.isVisible() and win.act_undo_move.isEnabled()
    assert win.board.lbl_moved.text() == S.board_moved_many.format(count=2, lane=S.dl_short_pending_upload)
    win.board.btn_undo.click()
    assert _status(win, "課0") == D.NOT_DOWNLOADED.value and _status(win, "課2") == D.PENDING_EXTRACT.value
    assert not win.board.undo_bar.isVisible() and not win.act_undo_move.isEnabled()


def test_undo_keeps_a_status_changed_afterwards(win) -> None:
    course_id = _id(win, "課0")
    win.move_to_lane([course_id], 1)
    win.db.batch_update([course_id], download_status=D.UPLOADED_CLOUD.value)
    win.act_undo_move.trigger()
    assert _status(win, "課0") == D.UPLOADED_CLOUD.value


def test_drop_that_changes_nothing(win) -> None:
    wish = _id(win, "想買")
    _drop(win.board.lanes[0], [_id(win, "課1"), wish])
    assert _status(win, "課1") == D.DOWNLOADING.value and not win.act_undo_move.isEnabled()
    _drop(win.board.lanes[3], [wish])
    assert _status(win, "想買") == D.NOT_DOWNLOADED.value


def test_archiving_a_cloud_course_makes_two_backups(win) -> None:
    assert status_for_lane(4, D.UPLOADED_CLOUD.value) == D.DUAL_BACKUP.value
    assert status_for_lane(4, D.PENDING_UPLOAD.value) == D.ARCHIVED_HDD.value
    assert status_for_lane(4, D.DUAL_BACKUP.value) == D.DUAL_BACKUP.value
    assert status_for_lane(3, D.DUAL_BACKUP.value) == D.UPLOADED_CLOUD.value


def test_moving_keeps_the_other_fields(make_window, add) -> None:
    course_id = add("課", cloud_url="https://pan.baidu.com/s/1a", archive_url="gdrive:A", rating=4, tags=["水彩"])
    win = make_window()
    before = win.db.get_course(course_id)
    win.move_to_lane([course_id], 3)
    after = win.db.get_course(course_id)
    for name in ("cloud_url", "archive_url", "rating", "tags", "title"):
        assert getattr(after, name) == getattr(before, name)


def test_click_selects_course_everywhere(qapp, win) -> None:
    win.resize(1800, 860)  # 詳細面板固定在右側
    _settle(qapp)

    def click(lane: int) -> None:
        view = win.board.lanes[lane].list
        spot = view.visualRect(view.model().index(0, 0)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)

    for lane, title in ((1, "課2"), (3, "課4")):
        click(lane)
        assert win.get_selected_course().title == title == win.drawer.course.title
        assert [bool(x.list.selectedIndexes()) for x in win.board.lanes].count(True) == 1
    win.show_course_in_drawer(_id(win, "課3"))
    assert [bool(x.list.selectedIndexes()) for x in win.board.lanes] == [False, False, True, False, False]
    win.move_to_lane([_id(win, "課3")], 0)  # 移動之後仍選著同一門
    assert win.get_selected_course().title == "課3" and win.board.lanes[0].list.selectedIndexes()


def test_arrow_keys_cross_lanes(win) -> None:
    win.show_course_in_drawer(_id(win, "課2"))
    win.move_to_lane([_id(win, "課3")], 3)  # 中間那欄變空
    win.board.focus_list()
    QTest.keyClick(win.board.lanes[1].list, Qt.Key.Key_Right)
    assert win.board.lanes[3].list.selectedIndexes()
    QTest.keyClick(win.board.lanes[3].list, Qt.Key.Key_Left)
    assert win.get_selected_course().title == "課2"


@pytest.mark.parametrize("title, room, first", [
    ("光影與色彩敘事：數位插畫", "光影與色彩敘事", "光影與色彩敘"),  # 冒號不放在行首
    ("電影感調色：DaVinci 實務", "電影感調色：Da", "電影感調色："),  # 單字不拆開
    ("Learning Blender basics", "Learning Blen", "Learning"),
    ("Supercalifragilistic", "Supercal", "Supercal"),
])
def test_titles_break_at_sensible_places(title, room, first) -> None:
    class Metrics:  # 離屏模式沒有中文字型，改用固定字寬
        def horizontalAdvance(self, text: str) -> int:  # noqa: N802
            return 10 * len(text)

        def elidedText(self, text: str, *_args) -> str:  # noqa: N802
            return text

    line, rest = wrap_two_lines(title, Metrics(), 10 * len(room))
    assert line == first and rest


def test_keyboard_moves_the_course(win) -> None:
    win.show_course_in_drawer(_id(win, "課2"))
    win.board.focus_list()
    ctrl = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(win.board.lanes[1].list, Qt.Key.Key_Right, ctrl)
    assert _status(win, "課2") == D.PENDING_UPLOAD.value and win.board.lanes[2].list.hasFocus()
    for lane in (2, 1, 0):  # 到最左邊就停住
        QTest.keyClick(win.board.lanes[lane].list, Qt.Key.Key_Left, ctrl)
    assert _status(win, "課2") == D.NOT_DOWNLOADED.value


def test_check_a_whole_lane(qapp, win) -> None:
    win.course_model.set_checked(_id(win, "課4"), True)
    context = menu(win)
    win._add_lane_actions(context, 0)
    check, uncheck = context.actions()
    assert check.isEnabled() and not uncheck.isEnabled()
    check.trigger()
    assert win.course_model.checked_ids == {_id(win, t) for t in ("課0", "課1", "課4")}
    context = menu(win)
    win._add_lane_actions(context, 0)
    check, uncheck = context.actions()
    assert not check.isEnabled()
    uncheck.trigger()
    assert win.course_model.checked_ids == {_id(win, "課4")}


def _settle(qapp) -> None:
    for _ in range(20):
        qapp.processEvents()


@pytest.mark.parametrize("width, collapsed, docked", [(1300, False, False), (1440, False, False), (1800, False, True), (1500, True, False)])
def test_all_lanes_fit_and_panel_docks_only_when_there_is_room(qapp, win, width, collapsed, docked) -> None:
    win.set_sidebar_collapsed(collapsed)
    win.resize(width, 800)
    _settle(qapp)
    assert win.board.scroll.horizontalScrollBar().maximum() == 0
    assert win._docked is docked
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win._docked


def test_card_size_on_the_board(qapp, win) -> None:
    def card(lane: int = 2):
        view = win.board.lanes[lane].list
        view.executeDelayedItemsLayout()
        return view.visualRect(view.model().index(0, 0))

    cards_before = win._settings.card_size
    normal = card()
    cover = win.board_delegate.thumb_rect(normal)
    assert cover.width() > normal.width() - 30 and abs(cover.width() * 9 / 16 - cover.height()) <= 1  # 封面佔滿整張卡片
    win.card_slider.setValue(BOARD_SCALE_MIN)
    _settle(qapp)
    assert card().height() < normal.height()
    win.card_slider.setValue(BOARD_SCALE_MAX)
    _settle(qapp)
    assert card().width() > normal.width() and win.board.scroll.horizontalScrollBar().maximum() > 0
    assert win._settings.card_size == cards_before  # 不影響卡片檢視的大小
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win.card_slider.value() == cards_before
    win.sidebar.set_quick_view(QUICK_VIEW_BOARD)
    assert win.card_slider.value() == BOARD_SCALE_MAX
    win.reset_card_size()
    _settle(qapp)
    assert card().size() == normal.size()


def test_card_height_follows_the_upload_state(qapp, win) -> None:
    """開始上傳會多一行膠囊，結束後變回來；記住的高度不可以留在舊的。"""
    view = win.board.lanes[2].list
    index = view.model().index(0, 0)
    before = view.visualRect(index).height()
    win.board.set_uploads({int(view.model().course_at(index).id): 10})
    _settle(qapp)
    assert view.visualRect(index).height() > before
    win.board.set_uploads({})
    _settle(qapp)
    assert view.visualRect(index).height() == before


@pytest.mark.parametrize("width", [800, 1500])
def test_cards_follow_the_slider_smoothly(qapp, win, width) -> None:
    """拉桿每動一段，封面都要跟著變大，而且不可以突然跳很多。"""
    win.resize(width, 860)
    _settle(qapp)
    view = win.board.lanes[2].list
    covers = []
    for scale in range(BOARD_SCALE_MIN, BOARD_SCALE_MAX + 1, 5):
        win.card_slider.setValue(scale)
        _settle(qapp)
        covers.append(win.board_delegate.thumb_rect(view.visualRect(view.model().index(0, 0))).height())
    steps = [b - a for a, b in zip(covers, covers[1:])]
    assert min(steps) > 0 and max(steps) <= 16, covers


@pytest.mark.parametrize("scale", [BOARD_SCALE_MIN, 100, BOARD_SCALE_MAX])
@pytest.mark.parametrize("title", ["Ink", "A very long course title that never fits on a single line of any card"])
def test_text_stays_inside_the_card(win, monkeypatch, scale, title) -> None:
    """記下畫了哪些文字，每一行都要在卡片裡，而且不可以疊在一起。"""
    delegate = win.board_delegate
    delegate.set_scale(scale)
    course = win.db.get_course(_id(win, "課1"))
    course.title, course.instructor = title, "Lee"
    monkeypatch.setattr(delegate, "_paint_rounded_cover", lambda *_a, **_k: None)
    drawn, pills = [], []
    monkeypatch.setattr(course_delegate, "paint_chip", lambda _p, rect, *_a: pills.append(rect.toRect()))
    monkeypatch.setattr(delegate, "_piece", lambda p, rect, _key, draw, _back=None: draw(p, rect))  # 不貼小圖，直接畫

    class Painter:
        def __getattr__(self, _name):
            return lambda *_a: None

        def drawText(self, rect, _flags, text) -> None:  # noqa: N802
            if text:
                drawn.append(rect.toRect())

    for width in (170, 240):
        drawn.clear()
        pills.clear()
        height = delegate._content_height(width, delegate._title_fm.horizontalAdvance(title)) + 2 * (delegate.CARD_MARGIN + delegate.CARD_PAD)
        outer = QRect(0, 0, width, height + 7 + delegate._pill_height())
        delegate._paint_grid_card(Painter(), outer, course, "", (False, False, False), None, None)
        boxes = drawn + pills
        assert len(pills) == 1 and len(drawn) >= 2
        assert all(outer.contains(box) for box in boxes)
        assert not any(a.intersects(b) for n, a in enumerate(boxes) for b in boxes[n + 1:]), boxes


def test_late_color_results_are_ignored_after_closing(win) -> None:
    win._stop_library()
    win.db.close()
    win._on_cover_colors({"a.jpg": "x"})


def test_stage_bar_follows_the_counts(qapp, win) -> None:
    bar = win.board.stage_bar
    _settle(qapp)
    boxes = bar.segments()
    assert len(boxes) == len(LANES) == len(bar.colors.stages)
    assert boxes[0].left() == bar.LEFT and abs(boxes[-1].right() - (bar.width() - bar.RIGHT)) < 1
    bar.set_stages([("待下載", 42), ("待解壓", 11), ("待上傳", 0), ("已上雲", 96), ("已歸檔", 301)])
    widths = [box.width() for box in bar.segments()]
    assert widths[4] > widths[3] > widths[0] and min(widths) >= 30  # 沒有課程的階段仍看得到名稱
    assert "96" in bar.tip(3) and "21%" in bar.tip(3)
    bar.set_stages([(name, 0) for name in lane_names()])
    assert max(b.width() for b in bar.segments()) - min(b.width() for b in bar.segments()) < 1
    bar.resize(120, bar.height())  # 很窄也不可以超出範圍
    assert bar.segments()[-1].right() <= 120


def test_cards_grow_only_when_there_is_something_to_say(qapp, win) -> None:
    def height(lane: int) -> int:
        view = win.board.lanes[lane].list
        view.executeDelayedItemsLayout()
        return view.visualRect(view.model().index(0, 0)).height()

    plain = height(2)
    win.board.set_uploads({_id(win, "課3"): 40})
    assert height(2) > plain
    win.board.set_uploads({})
    assert height(2) == plain
    course = win.db.get_course(_id(win, "課3"))
    for wide, scale in ((126, 50), (150, 50), (240, 50), (150, 100), (190, 100), (300, 180)):  # 按鈕不會超出卡片
        win.board_delegate.set_scale(scale)
        rect = QRect(0, 0, wide, 240)
        rects = win.board_delegate.hover_action_rects(rect, course)
        assert rects and all(rect.contains(r) for _a, r in rects) and rects[0][0] == ACTION_NEXT_STEP
        box = win.board_delegate.checkbox_hit_rect(rect)
        assert not any(box.intersects(r.adjusted(-2, -2, 2, 2)) for _a, r in rects)


def test_next_step_button_and_real_drag(qapp, win, monkeypatch) -> None:
    view = win.board.lanes[1].list
    rect = view.visualRect(view.model().index(0, 0))
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    sent = []
    monkeypatch.setattr(library_actions, "start_course_drag", lambda _v, ids, *_a: sent.append(ids))
    start = rect.center() - QPoint(0, 20)
    QTest.mousePress(view.viewport(), left, none, start)
    for step in (4, 14, 30):
        QTest.mouseMove(view.viewport(), start + QPoint(step, 0))
    QTest.mouseRelease(view.viewport(), left, none, start)
    assert sent == [[_id(win, "課2")]]

    rects = dict(win.board_delegate.hover_action_rects(rect, win.get_selected_course()))
    QTest.mouseClick(view.viewport(), left, none, rects[ACTION_NEXT_STEP].center())
    assert _status(win, "課2") == D.PENDING_UPLOAD.value
    last = win.db.get_course(_id(win, "課6"))
    assert ACTION_NEXT_STEP not in win.board_delegate.actions_for(last)


def test_board_is_a_quick_view(win) -> None:
    assert win.act_view_board.isChecked() and win.view_switch.isHidden() and win.card_slider.isVisible()
    assert win.lbl_view_title.text() == S.nav_board
    win.clear_all_filters()  # 清除篩選時留在看板
    assert win.shows_board() and win.btn_reset_quick_filters.isHidden()
    for view in (QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST, QUICK_VIEW_ALL):
        win.sidebar.set_quick_view(view)
        assert not win.shows_board() and win.content_stack.currentWidget() is not win.board
    assert win.view_switch.isVisible() and win.act_view_grid.isChecked()
    win.act_view_board.trigger()
    assert win.content_stack.currentWidget() is win.board
    win.act_view_list.trigger()  # 從選單選清單：離開看板
    assert win.sidebar.current_quick_view() == QUICK_VIEW_ALL and win.act_view_list.isChecked()
    assert win.content_stack.currentWidget() is win.course_view


def test_sidebar_can_be_collapsed(qapp, win, temp_paths) -> None:
    _settle(qapp)
    before = win.shelf.width()
    width = win.sidebar.width()
    win.sidebar.btn_collapse.click()
    _settle(qapp)
    assert win.sidebar.is_compact() and win.act_collapse_sidebar.isChecked()
    assert win.shelf.width() > before + 100 and win.sidebar.rail_expand.isVisible()
    row = win.sidebar.rail_list.row_of(QUICK_VIEW_ALL)
    win.sidebar.rail_list.set_selected(row)
    assert not win.shows_board()
    win.resize(800, 700)  # 視窗太窄時不能展開
    _settle(qapp)
    assert win.sidebar.rail_expand.isHidden() and not win.act_collapse_sidebar.isEnabled()
    win.resize(1500, 860)
    _settle(qapp)
    win.sidebar.rail_expand.click()
    _settle(qapp)
    assert not win.sidebar.is_compact() and abs(win.sidebar.width() - width) <= 2
    win.act_collapse_sidebar.trigger()
    win.close()
    assert SettingsStore(temp_paths.settings_path).load().sidebar_collapsed


def test_opens_with_the_sidebar_and_card_size_used_last(qapp, make_window, add, temp_paths) -> None:
    add("課")
    store = SettingsStore(temp_paths.settings_path)
    settings = store.load()
    settings.sidebar_collapsed, settings.board_scale = True, BOARD_SCALE_MIN
    store.save(settings)
    win = make_window()
    assert win.sidebar.is_compact()
    win.act_view_board.trigger()
    assert win.card_slider.value() == BOARD_SCALE_MIN


@pytest.mark.parametrize("family", list(ColorFamily))
@pytest.mark.parametrize("theme", [Theme.Light, Theme.Dark, Theme.HighContrast])
def test_stage_colors_stand_out(theme, family) -> None:
    colors = theme_colors(theme, family)
    assert len(set(colors.stages)) == len(LANES)
    for color in colors.stages:
        for back in (colors.bg_surface, colors.bg_window):
            light, dark = sorted((_luminance(color), _luminance(back)), reverse=True)
            assert (light + 0.05) / (dark + 0.05) >= 2.6, (color, back)  # 旁邊都有文字，這裡只求看得清楚


def _luminance(color: str) -> float:
    c = QColor(color)
    parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def test_checked_courses_show_and_filters_apply(win) -> None:
    win.course_model.set_checked(_id(win, "課4"), True)
    assert win.batch_bar.isVisible()
    win.search_edit.setText("課4")
    win.flush_search()
    assert _titles(win) == [[], [], [], ["課4"], []]
    assert win.board.lanes[0].empty.isVisible() and not win.board.lanes[3].empty.isVisible()


def test_cards_touch_each_other_when_the_board_first_appears(make_window, add, qapp):
    """第一次顯示時捲軸才剛出現，欄位變窄後要重新排版，否則卡片之間會多出空隙。"""
    for n in range(12):
        add(f"課{n}")
    window = make_window()
    window.sidebar.set_quick_view(QUICK_VIEW_BOARD)
    for _ in range(3):
        qapp.processEvents()
    lane = window.board.lanes[0].list
    rects = [lane.visualRect(lane.model().index(n, 0)) for n in range(12)]
    assert lane.verticalScrollBar().maximum() > 0
    assert [r.top() for r in rects[1:]] == [r.bottom() + 1 for r in rects[:-1]]
