"""資料庫健檢與清理視窗：背景檢查 → 分三頁列出資料夾、重複課程與孤兒圖片 → 逐項處理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import threading
from typing import Callable

import fluentqt as fluent
from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from courseshelf.db import CourseDatabase
from courseshelf.health_check import (
    CleanResult,
    DuplicateGroup,
    FolderIssue,
    FolderIssueKind,
    HealthCancelled,
    HealthReport,
    HealthStage,
    OrphanFile,
    OrphanStatus,
    clean_orphan_images,
    find_orphan_images,
    image_references,
    run_health_check,
)
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.logging_setup import get_logger
from courseshelf.models import Course, format_iso_to_local, format_price, format_size_bytes
from courseshelf.ui.detail_drawer import download_status_label
from courseshelf.ui.fluent import ButtonStyle, ClearScroll, Grid, ProgressLine, Role, button, label, tint_icons
from courseshelf.ui.form_widgets import FormCard, hbox
from courseshelf.ui.messages import confirm, inform
from courseshelf.ui.theme import current_colors
from courseshelf.ui.work_dialog import WorkDialog
from courseshelf.url_parser import detect_cloud_provider_label
from courseshelf.volumes import describe_folder_volume

MAX_COMPARED = 12  # 一組最多並排幾門，其餘只顯示數量
MAX_LISTED_FILES = 500  # 檔案清單只列前面這些，數量與大小仍以全部計算；全列出來畫面會停頓
CARD_WIDTH = 300


class _Worker(QObject):
    """背景工作。網路磁碟沒有回應時，讀取可能卡住數十秒、無法取消；

    用 daemon 執行緒，程式仍能正常結束（QThread 還沒跑完就結束程式，Qt 會直接中止）。
    """

    finished = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self._cancel = False
        self._thread = threading.Thread(target=self._run, name=type(self).__name__, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self._cancel = True

    def wait(self, timeout_ms: int) -> bool:
        self._thread.join(timeout_ms / 1000)
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            self.work()
        except HealthCancelled:
            pass
        except Exception:
            get_logger().exception("%s failed", type(self).__name__)
        self.finished.emit()

    def work(self) -> None:
        raise NotImplementedError


class HealthWorker(_Worker):
    """背景檢查。課程與忽略名單由主執行緒先讀好，這裡不碰資料庫。"""

    progress = Signal(object, int, int)  # HealthStage, 已完成, 總數
    done = Signal(object)  # HealthReport

    def __init__(self, courses: list[Course], ignored: set[tuple[int, int]], image_store: ImageStore) -> None:
        super().__init__()
        self._args = (courses, ignored, image_store)
        self._last: tuple[HealthStage | None, int] = (None, 0)

    def _on_progress(self, stage: HealthStage, done: int, total: int) -> None:
        last_stage, last_done = self._last
        if stage is last_stage and done != total and done - last_done < max(1, total // 50):
            return
        self._last = (stage, done)
        self.progress.emit(stage, done, total)

    def work(self) -> None:
        self.done.emit(
            run_health_check(*self._args, progress=self._on_progress, cancel_requested=lambda: self._cancel)
        )


class CleanWorker(_Worker):
    """背景刪除孤兒圖片，再重新掃描一次，讓畫面顯示實際剩下的檔案。"""

    done = Signal(object, object)  # CleanResult, list[OrphanFile]

    def __init__(self, image_store: ImageStore, files: list[OrphanFile], referenced: frozenset[str]) -> None:
        super().__init__()
        self._args = (image_store, files, referenced)

    def work(self) -> None:
        store, _files, referenced = self._args
        result = clean_orphan_images(*self._args, cancel_requested=lambda: self._cancel)
        self.done.emit(result, find_orphan_images(store, referenced))


def _course_name(course: Course) -> str:
    teacher = course.instructor.strip()
    return f"{teacher}{S.fmt_name_separator}{course.title}" if teacher else course.title


def _select_rows(grid: Grid, mode: QAbstractItemView.SelectionMode) -> None:
    QAbstractItemView.setSelectionMode(grid, mode)
    QAbstractItemView.setSelectionBehavior(grid, QAbstractItemView.SelectionBehavior.SelectRows)


def _selected_rows(grid: Grid) -> list[int]:
    return sorted({index.row() for index in grid.selectionModel().selectedIndexes()})


class _Page(QWidget):
    def __init__(self, parent: QWidget, hint: str) -> None:
        super().__init__(parent)
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 8, 0, 0)
        self.rows.setSpacing(10)
        self.rows.addWidget(label(hint, self, secondary=True, wrap=True))


class HealthDialog(WorkDialog):
    """非強制回應視窗，可以一邊處理、一邊在主視窗查看課程。

    編輯與刪除交給主視窗做（要一併更新封面快取與畫面），所以由外面傳入。
    """

    courses_changed = Signal()
    folder_bound = Signal(int)  # 換了新資料夾，主視窗要重新掃描內容

    def __init__(
        self,
        db: CourseDatabase,
        image_store: ImageStore,
        parent: QWidget | None = None,
        *,
        edit_course: Callable[[Course], object],
        delete_course: Callable[[Course], object],
    ) -> None:
        super().__init__(S.health_title, parent)
        self.setModal(False)
        self.setMinimumSize(720, 520)
        self.fit_to_screen(QSize(1000, 760))
        self._db = db
        self._image_store = image_store
        self._edit_course = edit_course
        self._delete_course = delete_course
        self._worker: HealthWorker | CleanWorker | None = None
        self._restart = False
        self.report: HealthReport | None = None

        self.lbl_summary = label("", self, Role.Subtitle, wrap=True)
        self.lbl_detail = label("", self, secondary=True, wrap=True)
        self.progress = ProgressLine(self)
        self.progress.hide()
        self.body.addWidget(self.lbl_summary)
        self.body.addWidget(self.lbl_detail)
        self.body.addWidget(self.progress)

        self.tabs = fluent.SelectorBar(self)
        self.tabs.setAccessibleName(S.health_tabs_name)
        self.tabs.setBackgroundVisible(False)
        self.pages = QStackedWidget(self)
        for text, page in (
            (S.health_tab_folders, self._build_folder_page()),
            (S.health_tab_duplicates, self._build_duplicate_page()),
            (S.health_tab_images, self._build_image_page()),
        ):
            self.tabs.addItem(text)
            self.pages.addWidget(page)
        self.tabs.setSelectedIndex(0)
        self.tabs.selectedIndexChanged.connect(self.pages.setCurrentIndex)
        self.body.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(self.pages, 1)

        self.btn_run = button(S.health_btn_rerun, self, on_click=self._on_run_clicked)
        self.btn_close = button(S.health_btn_close, self, on_click=self.close)
        self.add_action(self.btn_run)
        self.add_action(self.btn_close)
        self._checked_at = datetime.now()
        self._show_report()

    # ------------------------------------------------------------------
    # 版面
    # ------------------------------------------------------------------
    def _build_folder_page(self) -> QWidget:
        page = _Page(self.pages, S.health_folder_hint)
        headers = [S.health_col_course, S.health_col_state, S.health_col_path]
        self.folder_grid = Grid(page, headers, stretch=(0, 2), empty=S.health_folder_none)
        self.folder_grid.setAccessibleName(S.health_tab_folders)
        self.folder_grid.setColumnWidth(1, 170)
        _select_rows(self.folder_grid, QAbstractItemView.SelectionMode.ExtendedSelection)
        self.folder_grid.selectionModel().selectionChanged.connect(lambda *_: self._sync_folder_buttons())
        self.folder_grid.doubleClicked.connect(lambda _index: self.edit_selected_folder_course())
        page.rows.addWidget(self.folder_grid, 1)

        self.btn_rebind = button(S.health_btn_rebind, page, icon="folder", on_click=self.rebind_selected)
        self.btn_use_new = button(S.health_btn_use_new, page, on_click=self.use_new_location)
        self.btn_clear_path = button(S.health_btn_clear_path, page, on_click=self.clear_selected_paths)
        self.btn_edit_folder = button(S.health_btn_edit, page, icon="edit", on_click=self.edit_selected_folder_course)
        page.rows.addLayout(hbox(self.btn_rebind, self.btn_use_new, self.btn_clear_path, self.btn_edit_folder))
        return page

    def _build_duplicate_page(self) -> QWidget:
        page = _Page(self.pages, S.health_dup_hint)
        splitter = QSplitter(Qt.Orientation.Vertical, page)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(12)
        headers = [S.health_col_course, S.health_col_count, S.health_col_reason]
        self.group_grid = Grid(splitter, headers, empty=S.health_dup_none)
        self.group_grid.setAccessibleName(S.health_tab_duplicates)
        self.group_grid.setColumnWidth(1, 90)
        self.group_grid.setColumnWidth(2, 230)
        _select_rows(self.group_grid, QAbstractItemView.SelectionMode.SingleSelection)
        self.group_grid.selectionModel().selectionChanged.connect(lambda *_: self._show_group())
        self.compare = ClearScroll(splitter)
        self.compare.setWidgetResizable(True)
        self.compare.setAccessibleName(S.health_compare_name)
        splitter.addWidget(self.group_grid)
        splitter.addWidget(self.compare)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        page.rows.addWidget(splitter, 1)

        self.btn_ignore = button(S.health_btn_ignore, page, icon="check", on_click=self.ignore_selected_group)
        self.btn_restore = button("", page, style=ButtonStyle.Subtle, on_click=self.restore_ignored)
        page.rows.addLayout(hbox(self.btn_ignore, self.btn_restore))
        return page

    def _build_image_page(self) -> QWidget:
        page = _Page(self.pages, S.health_image_hint)
        headers = [S.health_col_file, S.health_col_kind, S.health_col_size, S.health_col_state]
        self.image_grid = Grid(page, headers, empty=S.health_image_none)
        self.image_grid.setAccessibleName(S.health_tab_images)
        for col, width in ((1, 110), (2, 110), (3, 250)):
            self.image_grid.setColumnWidth(col, width)
        page.rows.addWidget(self.image_grid, 1)
        self.btn_clean = button(S.health_btn_clean, page, icon="trash", on_click=self.clean_orphans)
        self.lbl_images = label("", page, secondary=True)
        page.rows.addLayout(hbox(self.btn_clean, self.lbl_images))
        return page

    # ------------------------------------------------------------------
    # 背景工作
    # ------------------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._worker is not None

    def _start(self, worker: HealthWorker | CleanWorker, status: str) -> None:
        self._worker = worker
        worker.finished.connect(self._on_worker_finished)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.show()
        if self.report is None:
            self.lbl_summary.setText(S.health_checking)
        self.lbl_detail.setText(status)
        self.btn_run.setText(S.health_btn_stop)
        self.btn_clean.setEnabled(False)
        worker.start()

    def start_check(self) -> None:
        """重新檢查；正在檢查時先停下目前這次，結束後用最新的資料再跑一次。"""
        if self._worker is not None:
            self._restart = True
            self._worker.cancel()
            return
        worker = HealthWorker(self._db.list_courses(), self._db.list_ignored_duplicates(), self._image_store)
        worker.progress.connect(self._on_progress)
        worker.done.connect(self._on_checked)
        self._start(worker, S.health_running)

    def _on_run_clicked(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            return
        self.start_check()

    def _on_progress(self, stage: HealthStage, done: int, total: int) -> None:
        text = S.health_stage_folders if stage is HealthStage.FOLDERS else S.health_stage_duplicates
        self.lbl_detail.setText(text.format(done=done, total=total))
        self.progress.setValue(round(done * 100 / max(1, total)))

    def _on_checked(self, report: HealthReport) -> None:
        if not self._restart:
            self.report = report
            self._checked_at = datetime.now()

    def _on_worker_finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        if self._restart:
            self._restart = False
            self.start_check()
            return
        self.progress.hide()
        self.btn_run.setText(S.health_btn_rerun)
        self._show_report()

    def wait_done(self, timeout_ms: int = 10000) -> bool:
        """測試用：等背景工作結束並處理結果。"""
        for _ in range(5):
            if self._worker is None:
                return True
            self._worker.wait(timeout_ms)
            QGuiApplication.processEvents()
            QGuiApplication.processEvents()
        return self._worker is None

    # ------------------------------------------------------------------
    # 顯示結果
    # ------------------------------------------------------------------
    def _show_report(self) -> None:
        report = self.report or HealthReport()
        if self.report is None:
            self.lbl_summary.setText(S.health_not_checked)
            self.lbl_detail.setText(S.health_stopped)
        else:
            size = format_size_bytes(report.reclaimable_bytes)
            count = report.problem_count
            self.lbl_summary.setText(
                S.health_summary.format(count=count, size=size) if count else S.health_all_good
            )
            offline = len(report.folders) - report.folder_problems
            parts = [S.health_checked_at.format(time=self._checked_at.strftime("%H:%M"))]
            if offline:
                parts.append(S.health_offline_note.format(count=offline))
            self.lbl_detail.setText(S.fmt_status_separator.join(parts))
        counts = (report.folder_problems, len(report.duplicates), len(report.removable))
        names = (S.health_tab_folders, S.health_tab_duplicates, S.health_tab_images)
        for i, (name, count) in enumerate(zip(names, counts)):
            text = S.fmt_paren.format(text=name, note=count) if count else name
            self.tabs.setItemText(i, text)
            self.tabs.setItemAccessibleName(i, text)
        self._fit_tabs()
        self._fill_folders(report.folders)
        self._fill_groups(report.duplicates)
        self._fill_images(report)

    def _fit_tabs(self) -> None:
        # SelectorBar 預設要求 520 像素寬，改成剛好放得下全部項目
        self.tabs.setMinimumWidth(0)
        self.tabs.setMaximumWidth(16777215)
        self.tabs.resize(QSize(900, self.tabs.sizeHint().height()))
        self.tabs.setFixedWidth(self.tabs.itemGeometry(self.tabs.itemCount() - 1).right() + 9)

    def _fill_folders(self, issues: list[FolderIssue]) -> None:
        states = {
            FolderIssueKind.MISSING: S.health_state_missing,
            FolderIssueKind.RELOCATED: S.health_state_relocated,
            FolderIssueKind.OFFLINE: S.health_state_offline,
        }
        tips = {
            FolderIssueKind.MISSING: S.health_state_missing_tip,
            FolderIssueKind.RELOCATED: S.health_state_relocated_tip,
            FolderIssueKind.OFFLINE: S.health_state_offline_tip,
        }
        self.folder_grid.clearSelection()
        self.folder_grid.setRowCount(len(issues))
        for row, issue in enumerate(issues):
            name, path = _course_name(issue.course), issue.course.local_folder
            if issue.new_path:
                path = S.health_new_path.format(old=path, new=issue.new_path)
            elif issue.volume_label:
                path = S.fmt_paren.format(text=path, note=issue.volume_label)
            self.folder_grid.set_text(row, 0, name, name)
            self.folder_grid.set_text(row, 1, states[issue.kind], tips[issue.kind])
            self.folder_grid.set_text(row, 2, path, path)
        if issues:
            self.folder_grid.selectRow(0)
        self._sync_folder_buttons()

    def _fill_groups(self, groups: list[DuplicateGroup]) -> None:
        self.group_grid.clearSelection()
        self.group_grid.setRowCount(len(groups))
        for row, group in enumerate(groups):
            name = _course_name(group.courses[0])
            reason = S.health_reason_exact if group.exact else S.health_reason_similar.format(
                percent=round(group.score * 100)
            )
            self.group_grid.set_text(row, 0, name, name)
            self.group_grid.set_text(row, 1, S.health_group_size.format(count=len(group.courses)))
            self.group_grid.set_text(row, 2, reason, reason)
        if groups:
            self.group_grid.selectRow(0)
        self._show_group()
        ignored = len(self._db.list_ignored_duplicates())
        self.btn_restore.setText(S.health_btn_restore.format(count=ignored))
        self.btn_restore.setVisible(ignored > 0)

    def _fill_images(self, report: HealthReport) -> None:
        states = {
            OrphanStatus.REMOVABLE: S.health_file_removable,
            OrphanStatus.RECENT: S.health_file_recent,
            OrphanStatus.UNKNOWN: S.health_file_unknown,
        }
        listed = report.orphans[:MAX_LISTED_FILES]
        self.image_grid.setRowCount(len(listed))
        for row, item in enumerate(listed):
            self.image_grid.set_text(row, 0, item.path.name, str(item.path))
            self.image_grid.set_text(row, 1, S.health_kind_thumb if item.is_thumb else S.health_kind_cover)
            self.image_grid.set_text(row, 2, format_size_bytes(item.size))
            self.image_grid.set_text(row, 3, states[item.status])
        count = len(report.removable)
        self.btn_clean.setEnabled(count > 0)
        notes = []
        if count:
            notes.append(S.health_image_total.format(count=count, size=format_size_bytes(report.reclaimable_bytes)))
        if len(report.orphans) > len(listed):
            notes.append(S.health_image_listed.format(count=len(listed)))
        self.lbl_images.setText(S.fmt_status_separator.join(notes))

    # ------------------------------------------------------------------
    # 資料夾
    # ------------------------------------------------------------------
    def _selected_issues(self) -> list[FolderIssue]:
        issues = self.report.folders if self.report else []
        return [issues[row] for row in _selected_rows(self.folder_grid) if row < len(issues)]

    def _sync_folder_buttons(self) -> None:
        chosen = self._selected_issues()
        self.btn_rebind.setEnabled(len(chosen) == 1)
        self.btn_edit_folder.setEnabled(len(chosen) == 1)
        self.btn_clear_path.setEnabled(bool(chosen))
        self.btn_use_new.setVisible(any(i.new_path for i in (self.report.folders if self.report else [])))
        self.btn_use_new.setEnabled(any(i.new_path for i in chosen))

    def _folders_fixed(self, course_ids: set[int]) -> None:
        if self.report is not None:
            self.report = self.report.without_folders(course_ids)
        self._refresh_after_action()
        self.courses_changed.emit()

    def _refresh_after_action(self) -> None:
        """處理完一項就先從清單拿掉；正在檢查時畫面還是舊的，等檢查完再更新。"""
        if self._worker is None:
            self._show_report()
        else:
            self.start_check()

    def _current(self, course: Course) -> Course | None:
        """視窗不強制回應，課程可能已經在主視窗被改掉或刪除，動手前要重新讀取。"""
        fresh = self._db.get_course(course.id)
        if fresh is None or fresh.local_folder != course.local_folder:
            inform(self, S.health_changed_title, S.health_changed_msg)
            self.start_check()
            return None
        return fresh

    def rebind_selected(self) -> None:
        chosen = self._selected_issues()
        if len(chosen) != 1 or (course := self._current(chosen[0].course)) is None:
            return
        parent = Path(course.local_folder).parent
        picked = QFileDialog.getExistingDirectory(self, S.health_pick_folder, str(parent) if parent.is_dir() else "")
        if not picked:
            return
        folder = str(Path(picked))
        serial, name, relative = describe_folder_volume(folder) or ("", "", "")
        self._db.set_folder_location(
            course.id, folder, volume_serial=serial, volume_label=name, relative_path=relative
        )
        self._folders_fixed({course.id})
        self.folder_bound.emit(course.id)

    def use_new_location(self) -> None:
        moved = [i for i in self._selected_issues() if i.new_path]
        for issue in moved:
            fresh = self._db.get_course(issue.course.id)
            if fresh is not None and fresh.local_folder == issue.course.local_folder:
                self._db.set_folder_location(fresh.id, issue.new_path, volume_label=issue.volume_label or None)
        self._folders_fixed({i.course.id for i in moved})

    def clear_selected_paths(self) -> None:
        chosen = self._selected_issues()
        if not chosen:
            return
        text = S.health_clear_msg.format(count=len(chosen))
        offline = sum(i.kind is FolderIssueKind.OFFLINE for i in chosen)
        if offline:
            text += "\n\n" + S.health_clear_offline.format(count=offline)
        if not confirm(self, S.health_clear_title, text, S.health_btn_clear_path):
            return
        for issue in chosen:
            fresh = self._db.get_course(issue.course.id)
            if fresh is not None and fresh.local_folder == issue.course.local_folder:
                self._db.set_folder_location(fresh.id, "", volume_serial="", volume_label="", relative_path="")
        self._folders_fixed({i.course.id for i in chosen})

    def edit_selected_folder_course(self) -> None:
        chosen = self._selected_issues()
        if len(chosen) == 1:
            self.edit_course(chosen[0].course)

    def edit_course(self, course: Course) -> None:
        self._edit_course(course)
        self.start_check()  # 改了什麼都有可能，重新檢查最準

    # ------------------------------------------------------------------
    # 重複課程
    # ------------------------------------------------------------------
    def selected_group(self) -> DuplicateGroup | None:
        rows = _selected_rows(self.group_grid)
        groups = self.report.duplicates if self.report else []
        return groups[rows[0]] if rows and rows[0] < len(groups) else None

    def _show_group(self) -> None:
        group = self.selected_group()
        self.btn_ignore.setEnabled(group is not None)
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 12, 12)
        row.setSpacing(12)
        if group is not None:
            for course in group.courses[:MAX_COMPARED]:
                row.addWidget(self._course_card(host, course), 0, Qt.AlignmentFlag.AlignTop)
            hidden = len(group.courses) - MAX_COMPARED
            if hidden > 0:
                row.addWidget(label(S.health_more_courses.format(count=hidden), host, secondary=True))
        row.addStretch(1)
        tint_icons(host, current_colors())  # 視窗只在顯示與換主題時上色，後來建立的按鈕要自己補
        self.compare.setWidget(host)
        self.compare.clear_fill()
        self.compare.setVisible(group is not None)

    def _course_card(self, parent: QWidget, course: Course) -> FormCard:
        card = FormCard(parent)
        card.setFixedWidth(CARD_WIDTH)
        title = label(course.title, card, Role.BodyStrong, wrap=True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        card.layout().insertWidget(0, title)

        def row(name: str, text: str, tip: str = "") -> None:
            value = label("", card)
            value.setTextFormat(Qt.TextFormat.PlainText)
            shown = text or S.health_empty_value
            value.setText(value.fontMetrics().elidedText(shown, Qt.TextElideMode.ElideMiddle, CARD_WIDTH - 120))
            value.setToolTip(tip or text)
            card.row(name, value)
            value.setAccessibleName(shown)

        row(S.health_field_instructor, course.instructor.strip())
        row(S.drawer_price, format_price(course.price_amount, course.price_currency))
        status = S.ownership_wishlist if course.is_wishlist else download_status_label(course.download_status)
        row(S.health_field_status, status)
        links = course.all_source_urls()
        names = list(dict.fromkeys(detect_cloud_provider_label(url) for url in links))
        row(S.health_field_cloud, S.fmt_list_separator.join(names), "\n".join(links))
        row(S.health_field_url, course.url.strip().removeprefix("https://"), course.url)
        row(S.drawer_added_label, format_iso_to_local(course.created_at)[:10])
        edit = button(S.health_btn_edit, card, icon="edit", small=True, on_click=lambda: self.edit_course(course))
        delete = button(S.health_btn_delete, card, icon="trash", small=True, on_click=lambda: self.delete_course(course))
        edit.setToolTip(course.title)
        delete.setToolTip(course.title)
        card.layout().addLayout(hbox(edit, delete))
        return card

    def delete_course(self, course: Course) -> None:
        text = S.health_delete_msg.format(title=course.title)
        if not confirm(self, S.confirm_delete_title, text, S.health_btn_delete):
            return
        self._delete_course(course)
        if self._db.get_course(course.id) is not None:
            return  # 刪除失敗，主視窗已經顯示原因
        if self.report is not None:
            self.report = self.report.without_course(course.id)
        self._refresh_after_action()

    def ignore_selected_group(self) -> None:
        group = self.selected_group()
        if group is None or self.report is None:
            return
        self._db.ignore_duplicates([c.id for c in group.courses])
        self.report = self.report.without_group(group)
        self._refresh_after_action()

    def restore_ignored(self) -> None:
        self._db.clear_ignored_duplicates()
        self.start_check()

    # ------------------------------------------------------------------
    # 孤兒圖片
    # ------------------------------------------------------------------
    def clean_orphans(self) -> None:
        if self.report is None or self._worker is not None:
            return
        files = self.report.removable
        size = format_size_bytes(self.report.reclaimable_bytes)
        text = S.health_clean_msg.format(count=len(files), size=size)
        if not files or not confirm(self, S.health_clean_title, text, S.health_clean_action):
            return
        if self._worker is not None:  # 詢問期間開始了新的檢查
            return
        # 重新讀取參照：檢查之後才用到的圖片不可刪
        worker = CleanWorker(self._image_store, files, image_references(self._db.list_courses()))
        worker.done.connect(self._on_cleaned)
        self._start(worker, S.health_cleaning)
        self.progress.setRange(0, 0)

    def _on_cleaned(self, result: CleanResult, left: list[OrphanFile]) -> None:
        if self.report is not None:
            self.report = self.report.with_orphans(left)
        text = S.health_clean_done.format(count=result.removed, size=format_size_bytes(result.freed_bytes))
        if result.failed:
            names = "\n".join(path.name for path in result.failed)
            text += "\n\n" + S.health_clean_failed.format(count=len(result.failed)) + "\n" + names
        inform(self, S.health_clean_title, text)

    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802
        self._restart = False
        if self._worker is not None:
            self._worker.cancel()
            self._worker.wait(3000)
        super().closeEvent(event)
