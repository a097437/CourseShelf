"""主視窗的收藏整理功能：排序方向、手動排序、資料夾、評分、回收桶、封面主色、統計與重新載入。

只是把 `MainWindow` 拆成兩個檔案，方法都在同一個物件上執行。
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING, Callable, Iterable

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from courseshelf import __version__
from courseshelf.backup import create_auto_safety_backup
from courseshelf.cover_colors import Palette, parse_palette
from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_TRASH
from courseshelf.i18n import S
from courseshelf.logging_setup import get_logger
from courseshelf.models import (
    BOARD_SCALE_DEFAULT,
    BOARD_SCALE_MAX,
    BOARD_SCALE_MIN,
    CARD_SIZE_DEFAULT,
    CARD_SIZE_MAX,
    CARD_SIZE_MIN,
    DESCENDING_SORTS,
    MAX_RATING,
    UNDIRECTED_SORTS,
    Course,
    CourseSnapshot,
    SortOrder,
)
from courseshelf.ui import motion
from courseshelf.ui.background import CoverColorTask
from courseshelf.ui.course_drag import start_course_drag
from courseshelf.ui.error_dialog import run_safely
from courseshelf.ui.filter_picker import rating_text
from courseshelf.ui.fluent import ICON_PROPERTY, submenu, tint_icons
from courseshelf.ui.messages import ask_text, confirm, inform
from courseshelf.ui.stats_dialog import StatsDialog

if TYPE_CHECKING:
    from courseshelf.ui.main_window import MainWindow as _Base
else:
    _Base = object


CARD_SIZE_STEP = 20
BOARD_SCALE_STEP = 10


class LibraryActions(_Base):
    COLOR_DELAY_MS = 1200

    def _init_library(self) -> None:
        self._sort_descending: bool | None = self._settings.sort_descending
        self._shuffle_seed = random.getrandbits(32)
        self._color_task: CoverColorTask | None = None
        self._library_stopped = False
        self._palettes: dict[str, str] = {}
        self._color_timer = QTimer(self)
        self._color_timer.setSingleShot(True)
        self._color_timer.setInterval(self.COLOR_DELAY_MS)
        self._color_timer.timeout.connect(self._analyze_covers)

    # ------------------------------------------------------------------
    # 排序
    # ------------------------------------------------------------------
    def is_sort_descending(self) -> bool:
        if self._sort_descending is not None:
            return self._sort_descending
        return self.get_current_sort_order() in DESCENDING_SORTS

    def sort_args(self) -> dict[str, object]:
        """目前的排序方式，直接展開給 `db.list_courses`。"""
        order = self.get_current_sort_order()
        return {"sort_order": order, "descending": self.is_sort_descending(), "random_seed": self._shuffle_seed}

    def _on_sort_changed(self) -> None:
        order = self.get_current_sort_order()
        self._sort_descending = None  # 換了排序就回到它的預設方向
        if order == SortOrder.RANDOM:
            self._shuffle_seed = random.getrandbits(32)
        self._save_sort()
        self._sync_sort_direction()
        self.refresh_courses()
        if order == SortOrder.MANUAL:
            self.statusBar().showMessage(S.sort_manual_hint, 6000)

    def _on_sort_direction_clicked(self) -> None:
        if self.get_current_sort_order() == SortOrder.RANDOM:
            self._shuffle_seed = random.getrandbits(32)
        else:
            self._sort_descending = not self.is_sort_descending()
            self._save_sort()
            self._sync_sort_direction()
        self.refresh_courses()

    def _save_sort(self) -> None:
        self._settings.sort_order = self.get_current_sort_order().value
        self._settings.sort_descending = self._sort_descending

    def _sync_sort_direction(self) -> None:
        order = self.get_current_sort_order()
        btn = self.btn_sort_direction
        btn.setVisible(order not in UNDIRECTED_SORTS or order == SortOrder.RANDOM)
        if order == SortOrder.RANDOM:
            icon, tip = "shuffle", S.sort_shuffle_again
        elif self.is_sort_descending():
            icon, tip = "descending", S.sort_is_descending
        else:
            icon, tip = "ascending", S.sort_is_ascending
        btn.setProperty(ICON_PROPERTY, icon)
        btn.setToolTip(tip)
        btn.setAccessibleName(S.sort_shuffle_again if order == SortOrder.RANDOM else S.sort_direction_name)
        btn.setAccessibleDescription(tip)
        tint_icons(btn, self.theme_manager.colors)

    # ------------------------------------------------------------------
    # 標題與卡片大小
    # ------------------------------------------------------------------
    def _save_settings(self) -> None:
        try:
            self.settings_store.save(self._settings)
        except OSError:
            get_logger().warning("Failed to save settings", exc_info=True)

    def _on_title_renamed(self, name: str) -> None:
        """標題改的是目前檢視的名稱：資料夾直接改名，快速檢視另外記下來；清空就恢復預設。"""
        folder_id = self.sidebar.current_folder()
        if folder_id is not None:
            if name:
                self.action_rename_folder(folder_id, name=name)
            return
        view = self.sidebar.current_quick_view()
        names = {k: v for k, v in self._settings.view_names.items() if k != view}
        self._settings.view_names = {**names, view: name} if name else names
        self.sidebar.set_quick_names(self._settings.view_names)
        self._sync_heading(view, self.sidebar.current_media_label())
        self._save_settings()

    def _sync_card_slider(self) -> None:
        """拉桿的範圍與位置：看板用百分比，卡片與清單用卡片寬度。"""
        board = self.shows_board()
        low, high = (BOARD_SCALE_MIN, BOARD_SCALE_MAX) if board else (CARD_SIZE_MIN, CARD_SIZE_MAX)
        slider = self.card_slider
        slider.blockSignals(True)
        slider.setRange(low, high)
        slider.setValue(self._settings.board_scale if board else self._settings.card_size)
        slider.blockSignals(False)

    def set_card_size(self, size: int) -> None:
        if self.shows_board():
            self.set_board_scale(size)
            return
        size = max(CARD_SIZE_MIN, min(CARD_SIZE_MAX, size))
        self._settings.card_size = size
        self._sync_card_slider()
        view = self.course_view
        first = view.indexAt(QPoint(view.viewport().width() // 4, 12)) if view.verticalScrollBar().value() else None
        self.course_delegate.set_card_size(size)
        view.doItemsLayout()
        if first is not None and first.isValid():  # 原本在最上面的課程留在最上面
            view.scrollTo(first, view.ScrollHint.PositionAtTop)

    def _on_card_slider_moved(self, size: int) -> None:
        motion.stop(self, "card size")
        self.set_card_size(size)

    def step_card_size(self, steps: int) -> None:
        self._glide_card_size(steps * (BOARD_SCALE_STEP if self.shows_board() else CARD_SIZE_STEP))

    def reset_card_size(self) -> None:
        self._size_goal = BOARD_SCALE_DEFAULT if self.shows_board() else CARD_SIZE_DEFAULT
        self._glide_card_size(0, from_goal=True)

    def _glide_card_size(self, change: int, *, from_goal: bool = False) -> None:
        """平順地變到新的大小；還在變的時候又按一次，會接著原本的目標往下加。"""
        start = self.card_slider.value()
        goal = (self._size_goal if from_goal or motion.is_running(self, "card size") else start) + change
        self._size_goal = goal = max(self.card_slider.minimum(), min(self.card_slider.maximum(), goal))
        motion.tween(
            self, "card size", motion.SWAP, lambda t: self.set_card_size(round(start + (goal - start) * motion.ease(t)))
        )

    # ---- 拖曳與手動排序 ----
    def is_in_trash(self) -> bool:
        return self.sidebar.current_quick_view() == QUICK_VIEW_TRASH

    def _can_reorder(self) -> bool:
        return self.get_current_sort_order() == SortOrder.MANUAL and not self.is_in_trash()

    def _acting_ids(self, course: Course) -> list[int]:
        """對這門課的動作要套用到哪些課程：它有勾選時，連同其他已勾選的一起。"""
        checked = self.course_model.checked_ids
        if course.id not in checked:
            return [int(course.id)]
        return [int(c.id) for c in self._collect_checked_courses()]

    def _start_course_drag(self, course: Course) -> None:
        ids = self._acting_ids(course)
        text = course.title if len(ids) == 1 else S.drag_courses.format(count=len(ids))
        self.sidebar.set_dragging(True)
        self._dim_dragged(ids)
        try:
            start_course_drag(
                self.content_stack.currentWidget(), ids, text,
                lambda painter, rect: self.course_delegate.paint_cover(painter, rect, course, font_pt=8),
            )
        finally:
            self._dim_dragged([])
            self.sidebar.set_dragging(False)

    def _dim_dragged(self, ids: list[int]) -> None:
        motion.changing(self.content_stack)
        for delegate in (self.course_delegate, self.board_delegate):
            delegate.set_dragged(ids)
        self.repaint_courses()

    def reorder_courses(self, ids: list[int], row: int) -> None:
        """手動排序：把課程放到目前畫面第 row 個位置之前（等於總數時是最後面）。"""
        moving = set(ids)
        shown = [int(c.id) for c in self.course_model.courses]
        before = next((i for i in shown[row:] if i not in moving), None)
        after = next((i for i in reversed(shown[:row]) if i not in moving), None)
        # 以前一門課為準：有篩選時，放在最後面不會跳到沒顯示的課程後面
        ordered = [i for i in shown if i in moving]

        def _do() -> None:
            if after is not None:
                self.db.move_in_manual_order(ordered, after_id=after)
            else:
                self.db.move_in_manual_order(ordered, before)
            self.refresh_courses(preserve_course_id=ordered[0])

        if ordered and (before is not None or after is not None):
            run_safely(self, self.paths.log_path, _do)

    def _add_reorder_menu(self, context: QMenu, course: Course) -> None:
        row, total = self.course_model.find_row_by_id(int(course.id)), self.course_model.rowCount()
        moves = submenu(context, S.manual_move)
        for text, target, enabled in (
            (S.manual_first, 0, row > 0),
            (S.manual_earlier, row - 1, row > 0),
            (S.manual_later, row + 2, row < total - 1),
            (S.manual_last, total, row < total - 1),
        ):
            act = moves.addAction(text)
            act.setEnabled(enabled)
            act.triggered.connect(lambda _c=False, t=target: self.reorder_courses([int(course.id)], t))

    # ------------------------------------------------------------------
    # 我的資料夾
    # ------------------------------------------------------------------
    def _folder_name_of(self, folder_id: int) -> str:
        return next((f.name for f in self.db.list_folders() if f.id == folder_id), "")

    def _course_folder_names(self, course_id: int) -> list[str]:
        names = {f.id: f.name for f in self.db.list_folders()}
        return [names[i] for i in self.db.folder_membership().get(course_id, []) if i in names]

    def _edit_folder(self, action: Callable[[], object]) -> bool:
        """新增或改名；名稱空白或重複時說明原因。"""
        try:
            action()
        except ValueError as exc:
            inform(self, S.folder_error_title, str(exc))
            return False
        self.refresh_all()
        return True

    def action_add_folder(self, course_ids: Iterable[int] = (), *, name: str | None = None) -> int | None:
        """新增資料夾；有指定課程時順便放進去。"""
        if name is None:
            name = ask_text(self, S.folder_new_title, S.folder_name_prompt, S.folder_new_action)
        if name is None:
            return None
        created: list[int] = []
        if not self._edit_folder(lambda: created.append(self.db.add_folder(name).id)):
            return None
        if ids := list(course_ids):
            self.put_in_folder(created[0], ids)
        return created[0]

    def action_rename_folder(self, folder_id: int, *, name: str | None = None) -> None:
        if name is None:
            current = self._folder_name_of(folder_id)
            name = ask_text(self, S.folder_rename_title, S.folder_name_prompt, S.folder_rename_action, current)
        if name is not None:
            self._edit_folder(lambda: self.db.rename_folder(folder_id, name))

    def action_delete_folder(self, folder_id: int) -> None:
        folder = next((f for f in self.db.list_folders() if f.id == folder_id), None)
        if folder is None:
            return
        text = S.folder_delete_msg.format(name=folder.name, count=folder.count)
        if confirm(self, S.folder_delete_action, text, S.folder_delete_action):
            self._edit_folder(lambda: self.db.delete_folder(folder_id))

    def action_move_folder(self, folder_id: int, offset: int) -> None:
        self._edit_folder(lambda: self.db.move_folder(folder_id, offset))

    def put_in_folder(self, folder_id: int, course_ids: list[int]) -> None:
        def _do() -> None:
            count = self.db.add_to_folder(folder_id, course_ids)
            self.refresh_all()
            self.statusBar().showMessage(
                S.status_foldered.format(count=count, name=self._folder_name_of(folder_id)), 3500
            )

        run_safely(self, self.paths.log_path, _do)

    def take_out_of_folder(self, folder_id: int, course_ids: list[int]) -> None:
        def _do() -> None:
            count = self.db.remove_from_folder(folder_id, course_ids)
            self.refresh_all()
            self.statusBar().showMessage(
                S.status_unfoldered.format(count=count, name=self._folder_name_of(folder_id)), 3500
            )

        run_safely(self, self.paths.log_path, _do)

    def fill_folder_menu(self, target: QMenu, course_ids: list[int]) -> None:
        """資料夾清單：全部都在裡面的打勾，再點一次就移出。"""
        membership = self.db.folder_membership()
        for folder in self.db.list_folders():
            act = target.addAction(folder.name.replace("&", "&&"))
            act.setCheckable(True)
            inside = bool(course_ids) and all(folder.id in membership.get(i, []) for i in course_ids)
            act.setChecked(inside)
            run = self.take_out_of_folder if inside else self.put_in_folder
            act.triggered.connect(lambda _c=False, fid=folder.id, go=run: go(fid, course_ids))
        if target.actions():
            target.addSeparator()
        target.addAction(S.folder_new).triggered.connect(lambda: self.action_add_folder(course_ids))

    def _refill_batch_folder_menu(self) -> None:
        self.batch_bar.folders_menu.clear()
        self.fill_folder_menu(self.batch_bar.folders_menu, self._checked_id_list())

    # ------------------------------------------------------------------
    # 評分
    # ------------------------------------------------------------------
    def rate_courses(self, course_ids: list[int], rating: int) -> None:
        def _do() -> None:
            self.db.batch_update(course_ids, rating=rating)
            self.refresh_courses()
            self.statusBar().showMessage(S.status_rated, 2500)

        run_safely(self, self.paths.log_path, _do)

    def _add_rating_menu(self, context: QMenu, course: Course) -> None:
        ratings = submenu(context, S.rating_name)
        for value in (*range(MAX_RATING, 0, -1), 0):
            act: QAction = ratings.addAction(rating_text(value))
            act.setCheckable(True)
            act.setChecked(course.rating == value)
            act.triggered.connect(lambda _c=False, v=value: self.rate_courses([int(course.id)], v))

    # ------------------------------------------------------------------
    # 回收桶
    # ------------------------------------------------------------------
    def move_to_trash(self, course_ids: list[int]) -> int:
        """移到回收桶；可以還原，所以不另外詢問。"""
        def _do() -> int:
            first = self.db.get_course(course_ids[0]) if len(course_ids) == 1 else None
            count = self.db.trash_courses(course_ids)
            self.refresh_all()
            text = S.status_deleted.format(title=first.title) if first else S.status_batch_deleted.format(count=count)
            self.statusBar().showMessage(text, 6000)
            return count

        return (run_safely(self, self.paths.log_path, _do) or 0) if course_ids else 0

    def restore_courses(self, course_ids: list[int]) -> int:
        def _do() -> int:
            count = self.db.restore_courses(course_ids)
            self.refresh_all()
            self.statusBar().showMessage(S.status_restored.format(count=count), 4000)
            return count

        return (run_safely(self, self.paths.log_path, _do) or 0) if course_ids else 0

    def delete_forever(self, course_ids: list[int], *, ask_first: bool = True) -> int:
        """永久刪除回收桶裡的課程；刪除前先留一份自動備份。"""
        courses = [c for c in (self.db.get_course(i) for i in course_ids) if c is not None and c.is_trashed]
        if not courses:
            return 0
        text = (
            S.confirm_delete_msg.format(title=courses[0].title)
            if len(courses) == 1
            else S.trash_delete_many.format(count=len(courses))
        )
        if ask_first and not confirm(self, S.confirm_delete_title, text, S.trash_delete_action):
            return 0

        def _do() -> int:
            create_auto_safety_backup(
                self.db, self.image_store, self.paths.backups_dir, reason="before-delete", version_tag=__version__
            )
            for course in courses:
                self.db.delete_course(int(course.id))
                self._discard_cover(course.image_filename)
            self.refresh_all()
            self.statusBar().showMessage(S.status_deleted_forever.format(count=len(courses)), 4000)
            return len(courses)

        return run_safely(self, self.paths.log_path, _do) or 0

    def action_empty_trash(self) -> int:
        return self.delete_forever([int(c.id) for c in self.db.list_courses(quick_view=QUICK_VIEW_TRASH)])

    def _show_trash_menu(self, context: QMenu, course: Course) -> None:
        ids = self._acting_ids(course)
        context.addAction(S.trash_restore).triggered.connect(lambda: self.restore_courses(ids))
        context.addAction(S.context_open_detail).triggered.connect(lambda: self.show_course_in_drawer(int(course.id)))
        context.addSeparator()
        context.addAction(S.trash_delete_forever).triggered.connect(lambda: self.delete_forever(ids))

    # ------------------------------------------------------------------
    # 封面主色
    # ------------------------------------------------------------------
    def _analyze_covers(self) -> None:
        if self._color_task is not None:
            return
        missing = self.db.missing_cover_colors()
        if not missing:
            return
        self._color_task = CoverColorTask(self.image_store, missing)
        self._color_task.done.connect(self._on_cover_colors)
        self._color_task.finished.connect(self._on_color_task_finished)
        self._color_task.start()

    def _stop_library(self) -> None:
        """關閉視窗時呼叫；之後資料庫也會關閉，背景結果不能再寫入。"""
        self._library_stopped = True
        self._color_timer.stop()
        self.drawer.load_folders = lambda _course_id: []
        self.drawer.load_snapshot = lambda _course_id: CourseSnapshot()
        if self._color_task is not None:
            self._color_task.cancel()
            self._color_task.done.disconnect(self._on_cover_colors)
            self._color_task = None

    def _on_cover_colors(self, palettes: dict[str, str]) -> None:
        if self._library_stopped:  # 關閉視窗前就送出的結果，這時資料庫已經關了
            return
        self.db.save_cover_colors(palettes)
        self._sync_palettes()
        self.drawer.refresh_colors()
        if self.color_filter.is_filtering():
            self.refresh_courses()

    def _sync_palettes(self) -> None:
        self._palettes = self.db.cover_palettes()
        self.course_delegate.set_palettes(self._palettes)
        motion.changing(self.course_view, area=self.course_view.viewport())
        self.course_view.viewport().update()

    def _palette_of(self, filename: str) -> Palette:
        return parse_palette(self._palettes.get(filename, ""))

    def _on_color_task_finished(self) -> None:
        self._color_task = None

    # ------------------------------------------------------------------
    # 統計與重新載入
    # ------------------------------------------------------------------
    def action_show_stats(self, *, exec_dialog: bool = True) -> StatsDialog:
        dlg = StatsDialog(self.db, self.paths, self)
        if exec_dialog:
            dlg.exec()
            dlg.deleteLater()
        return dlg

    def action_reload(self) -> None:
        """重新讀取資料庫與封面；選取的課程、篩選與勾選都保留。"""
        def _do() -> None:
            self.thumb_loader.clear()
            self.drawer.invalidate_cover()
            self.refresh_all()
            self._color_timer.start()
            self.statusBar().showMessage(S.status_reloaded.format(count=self.db.count_courses()), 3500)

        run_safely(self, self.paths.log_path, _do)

    def leave_trash(self) -> None:
        if self.is_in_trash():
            self.sidebar.set_quick_view(QUICK_VIEW_ALL)
