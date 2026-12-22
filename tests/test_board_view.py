"""保存流程看板：分欄、拖曳改狀態、復原，以及和主視窗的選取同步。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST
from courseshelf.i18n import S
from courseshelf.models import CourseInput, DownloadStatus as D, Ownership, ViewMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import library_actions
from courseshelf.ui.board_view import LANES, lane_names, status_for_lane
from courseshelf.ui.course_delegate import ACTION_NEXT_STEP, wrap_two_lines
from courseshelf.ui.course_drag import course_mime
from courseshelf.ui.fluent import menu
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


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
    window.set_view_mode(ViewMode.BOARD)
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
    # 願望清單不在流程裡，按提示可以切過去看
    assert win.board.btn_wishlist.text() == S.board_wishlist.format(count=1)
    win.board.btn_wishlist.click()
    assert win.sidebar.current_quick_view() == QUICK_VIEW_WISHLIST
    assert win.content_stack.currentWidget() is win.course_view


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


@pytest.mark.parametrize("width", [1100, 1300, 1440, 1700])
def test_all_lanes_fit_and_panel_docks_only_when_there_is_room(qapp, win, width) -> None:
    win.resize(width, 800)
    for _ in range(20):
        qapp.processEvents()
    assert win.board.scroll.horizontalScrollBar().maximum() == 0
    assert win._docked is (width >= win.BOARD_DOCK_MIN_WIDTH)
    win.set_view_mode(ViewMode.GRID)
    assert win._docked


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
    for wide in (126, 150, 240):  # 按鈕不會超出卡片
        rect = QRect(0, 0, wide, 120)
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


def test_trash_uses_cards_and_mode_is_saved(win, temp_paths) -> None:
    win.move_to_trash([_id(win, "課0")])
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)
    assert win.content_stack.currentWidget() is win.course_view and win.card_slider.isVisible()
    win.sidebar.set_quick_view(QUICK_VIEW_ALL)
    assert win.content_stack.currentWidget() is win.board and win.card_slider.isHidden()
    win.close()
    assert SettingsStore(temp_paths.settings_path).load().get_view_mode() == ViewMode.BOARD


def test_opens_on_the_board_when_it_was_used_last(make_window, add, temp_paths) -> None:
    add("課", D.PENDING_EXTRACT)
    store = SettingsStore(temp_paths.settings_path)
    settings = store.load()
    settings.view_mode = ViewMode.BOARD.value
    store.save(settings)
    win = make_window()
    assert win.view_selector.selectedIndex() == 2 and win.act_view_board.isChecked()
    assert win.content_stack.currentWidget() is win.board and _titles(win)[1] == ["課"]


def test_checked_courses_show_and_filters_apply(win) -> None:
    win.course_model.set_checked(_id(win, "課4"), True)
    assert win.batch_bar.isVisible()
    win.search_edit.setText("課4")
    win.flush_search()
    assert _titles(win) == [[], [], [], ["課4"], []]
    assert win.board.lanes[0].empty.isVisible() and not win.board.lanes[3].empty.isVisible()
