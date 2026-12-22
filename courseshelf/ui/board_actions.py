"""主視窗的看板操作：切換顯示、同步選取、移動課程與復原。"""

from __future__ import annotations

from collections import defaultdict

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QMenu

from courseshelf.db import QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST
from courseshelf.i18n import S
from courseshelf.models import Course, ViewMode
from courseshelf.ui.board_view import ARCHIVE_LANE, lane_names, lane_of, status_for_lane
from courseshelf.ui.error_dialog import run_safely
from courseshelf.ui.fluent import menu


class BoardActions:
    """`MainWindow` 的一部分（mixin）。"""

    _board_undo: dict[int, tuple[str, str]] | None = None  # 課程編號 →（原本的狀態, 移動後的狀態）

    # ---- 顯示 ----
    def shows_board(self) -> bool:
        """願望清單與回收桶沒有保存流程，仍用卡片顯示。"""
        return (
            self._settings.get_view_mode() == ViewMode.BOARD
            and self.sidebar.current_quick_view() not in (QUICK_VIEW_TRASH, QUICK_VIEW_WISHLIST)
        )

    def _show_course_page(self) -> None:
        on_board = self.shows_board()
        if on_board:
            self.board.reload()
        self.content_stack.setCurrentWidget(self.board if on_board else self.course_view)
        # 看板的卡片大小固定
        self.view_row.allow_optional(not on_board)
        for act in self.card_size_actions:
            act.setEnabled(not on_board)
        self._apply_breakpoints()

    def repaint_courses(self) -> None:
        self.course_view.viewport().update()
        self.board.repaint_cards()

    def _on_selection_changed(self) -> None:
        self._sync_board_selection()
        self._sync_drawer()

    def _sync_board_selection(self) -> None:
        if self.shows_board():
            course = self.get_selected_course()
            self.board.select(int(course.id) if course is not None else None)

    def _select_in_model(self, course_id: int | None) -> None:
        """在看板點了課程：主清單跟著選取，詳細面板與各種指令都以它為準。"""
        row = self.course_model.find_row_by_id(course_id) if course_id is not None else -1
        if row >= 0:
            self.course_view.setCurrentIndex(self.course_model.index(row, 0))
        else:
            self.course_view.clearSelection()

    def _add_lane_actions(self, context: QMenu, n: int) -> None:
        """勾選或取消整欄，之後就能用批次操作列一起處理。"""
        ids = set(self.board.lane_ids(n))
        checked = self.course_model.checked_ids
        act = context.addAction(S.board_check_lane.format(count=len(ids)))
        act.setEnabled(not ids <= checked)
        act.triggered.connect(lambda: self.course_model.set_checked_ids(checked | ids))
        act = context.addAction(S.board_uncheck_lane)
        act.setEnabled(bool(ids & checked))
        act.triggered.connect(lambda: self.course_model.set_checked_ids(checked - ids))

    def _popup_lane_menu(self, n: int, where: QPoint) -> None:
        context = menu(self)
        context.aboutToHide.connect(lambda: QTimer.singleShot(0, context, context.deleteLater))
        self._add_lane_actions(context, n)
        context.popup(where)

    # ---- 移動 ----
    def move_to_lane(self, course_ids: list[int], lane: int) -> int:
        """把課程移到指定的一欄；願望清單、回收桶與已經在那一欄的課程不變。回傳移動了幾門。"""
        changes: dict[int, tuple[str, str]] = {}
        title = ""
        for course_id in course_ids:
            course = self.db.get_course(course_id)
            if course is None or course.is_wishlist or course.is_trashed:
                continue
            status = status_for_lane(lane, course.download_status)
            if status != course.download_status:
                changes[course_id] = (course.download_status, status)
                title = course.title
        if not changes:
            return 0

        def _do() -> None:
            self._write_statuses({i: after for i, (_before, after) in changes.items()})
            self.board.reveal(next(iter(changes)))
            self._set_board_undo(changes)
            name = lane_names()[lane]
            self.board.show_moved(
                S.board_moved_one.format(title=title, lane=name) if len(changes) == 1
                else S.board_moved_many.format(count=len(changes), lane=name)
            )

        run_safely(self, self.paths.log_path, _do)
        return len(changes)

    def move_to_next_lane(self, course: Course) -> None:
        lane = lane_of(course)
        if lane < ARCHIVE_LANE:
            self.move_to_lane([int(course.id)], lane + 1)

    def undo_board_move(self) -> None:
        """復原上一次移動；之後又被改過狀態的課程不動。"""
        changes, self._board_undo = self._board_undo or {}, None
        back: dict[int, str] = {}
        for course_id, (before, after) in changes.items():
            course = self.db.get_course(course_id)
            if course is not None and course.download_status == after:
                back[course_id] = before
        self._set_board_undo(None)
        if back:
            run_safely(self, self.paths.log_path, lambda: self._write_statuses(back))
            self.board.reveal(next(iter(back)))
            self.statusBar().showMessage(S.board_undone, 3000)

    def _set_board_undo(self, changes: dict[int, tuple[str, str]] | None) -> None:
        self._board_undo = changes
        self.act_undo_move.setEnabled(changes is not None)
        if changes is None:
            self.board.hide_moved()

    def _write_statuses(self, statuses: dict[int, str]) -> None:
        groups: dict[str, list[int]] = defaultdict(list)
        for course_id, status in statuses.items():
            groups[status].append(course_id)
        for status, ids in groups.items():
            self.db.batch_update(ids, download_status=status)
        self.refresh_all()
