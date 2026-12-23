"""主視窗的 Google 雲端硬碟功能：左側欄的雲端資料夾、拖曳上傳與相關選單。

和 `LibraryActions` 一樣，只是把 `MainWindow` 拆成幾個檔案，方法都在同一個物件上執行。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMenu

from courseshelf.gdrive import folder_id_of, folder_link, load_client
from courseshelf.i18n import S
from courseshelf.models import Course, format_size_bytes
from courseshelf.ui import cloud_drive
from courseshelf.ui.cloud_drive import DriveController
from courseshelf.ui.error_dialog import run_safely
from courseshelf.ui.fluent import menu
from courseshelf.ui.folder_tools import pick_course_folder
from courseshelf.ui.messages import ask_text, confirm
from courseshelf.ui.rclone_upload import UploadJob
from courseshelf.ui.sidebar import (
    CLOUD_NEW,
    CLOUD_OPEN,
    CLOUD_PICK,
    CLOUD_READY,
    CLOUD_REFRESH,
    CLOUD_RENAME,
    CLOUD_SIGN_OUT,
    CLOUD_SIGNED_OUT,
    CLOUD_SIGNING_IN,
    CLOUD_UPLOAD_CHECKED,
    indented,
)
from courseshelf.volumes import LocateStatus, locate_folder

if TYPE_CHECKING:
    from courseshelf.ui.main_window import MainWindow as _Base
else:
    _Base = object


class CloudActions(_Base):
    CLOUD_START_DELAY_MS = 1500

    def _init_cloud(self) -> None:
        self.drive = DriveController(self.paths.base_dir / "google_drive.bin", load_client(), parent=self)
        self._cloud_links: dict[str, set[int]] = {}
        self._was_signed_in = self.drive.signed_in

    def _connect_cloud(self) -> None:
        self.drive.changed.connect(self._on_drive_changed)
        self.drive.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        side = self.sidebar
        side.checked_count = lambda: len(self._checked_id_list())
        side.cloud_sign_in_requested.connect(lambda: self.drive.sign_in())
        side.cloud_cancel_requested.connect(self.drive.cancel_sign_in)
        side.cloud_folder_changed.connect(self._on_side_filter_changed)
        side.cloud_action_requested.connect(self._on_cloud_action)
        side.courses_to_cloud.connect(self._on_dropped_to_cloud)
        QTimer.singleShot(self.CLOUD_START_DELAY_MS, self, self.drive.refresh)

    # ---- 左側欄 ----
    def _cloud_state(self) -> str:
        drive = self.drive
        if drive.signing_in:
            return CLOUD_SIGNING_IN
        return CLOUD_READY if drive.signed_in else CLOUD_SIGNED_OUT

    def _on_drive_changed(self) -> None:
        before = self.sidebar.current_cloud_folder()
        self._refresh_cloud()
        if before:
            self.refresh_courses()
        if self.drive.signed_in and not self._was_signed_in:
            self.sidebar.show_cloud()
            QApplication.alert(self)  # 使用者這時在看瀏覽器，讓工作列閃一下
        self._was_signed_in = self.drive.signed_in

    def _refresh_cloud(self) -> None:
        if not self.drive.available:
            return
        self._cloud_links = self.db.courses_by_drive_folder()
        rows = [(row, len(self._courses_in_cloud(row.folder.id))) for row in self.drive.rows]
        self.sidebar.update_cloud(self._cloud_state(), rows, self.drive.hint())

    def _courses_in_cloud(self, folder_id: str) -> set[int]:
        """這個雲端資料夾（含子資料夾）裡有哪些課程。"""
        row = self.drive.row(folder_id)
        if row is None:
            return set()
        return set().union(*(self._cloud_links.get(i, set()) for i in (folder_id, *row.course_folders)))

    def cloud_filter_ids(self) -> set[int] | None:
        folder_id = self.sidebar.current_cloud_folder()
        return self._courses_in_cloud(folder_id) if folder_id else None

    def cloud_folder_name(self) -> str:
        row = self.drive.row(self.sidebar.current_cloud_folder())
        return row.folder.name if row is not None else ""

    # ---- 資料夾的操作 ----
    def _on_cloud_action(self, action: str, folder_id: str) -> None:
        row = self.drive.row(folder_id)
        if action == CLOUD_NEW:
            name = ask_text(self, S.cloud_new_title, S.folder_name_prompt, S.folder_new_action)
            if name and name.strip():
                self.drive.create_folder(name.strip(), folder_id)
        elif action == CLOUD_PICK:
            if confirm(self, S.cloud_pick_title, S.cloud_pick_msg, S.cloud_pick_action, safe=True):
                self.drive.sign_in(pick_folders=True)
        elif action == CLOUD_RENAME and row is not None:
            name = ask_text(self, S.cloud_rename_title, S.folder_name_prompt, S.folder_rename_action, row.folder.name)
            if name and name.strip() and name.strip() != row.folder.name:
                self.drive.rename_folder(folder_id, name.strip())
        elif action == CLOUD_OPEN:
            cloud_drive.open_in_browser(folder_link(folder_id))
        elif action == CLOUD_REFRESH:
            self.drive.refresh()
        elif action == CLOUD_SIGN_OUT:
            self.drive.sign_out()
        elif action == CLOUD_UPLOAD_CHECKED:
            self.upload_to_cloud(folder_id, self._checked_id_list())

    # ---- 上傳 ----
    def upload_to_cloud(self, folder_id: str, course_ids: Iterable[int], *, ask_first: bool = True) -> int:
        """確認後，把課程的本機資料夾加入上傳佇列。回傳加入的課程數。"""
        row, api, session = self.drive.row(folder_id), self.drive.api, self.drive.session
        if row is None or api is None or session is None:
            return 0
        wanted = [c for c in (self.db.get_course(i) for i in course_ids) if c is not None and not c.is_trashed]
        idle = [c for c in wanted if not self.upload_manager.is_queued_or_running(int(c.id))]
        if not idle:
            if wanted:
                self.statusBar().showMessage(S.upload_already_queued, 4000)
            return 0
        located = ((course, self.resolve_course_folder(course, warn=False)) for course in idle)
        targets = [(course, path) for course, path in located if path] or self._pick_folders(row.folder.name, idle)
        if not targets:
            return 0
        if ask_first and not self._confirm_cloud_upload(row.folder.name, [c for c, _p in targets], len(wanted)):
            return 0
        place = f"{S.nav_section_cloud} / {row.path}"
        return self.enqueue_uploads([
            UploadJob(
                course_id=int(course.id), title=course.title, source=path, dest=place,
                drive=api, drive_folder=folder_id, known_folders=self._cloud_folders_of(course),
            )
            for course, path in targets
        ])

    def _pick_folders(self, name: str, courses: list[Course]) -> list[tuple[Course, str]]:
        """這些課程都沒有可用的本機資料夾：請使用者當場選，記到課程裡再接著上傳。

        只是外接硬碟沒接上的課程不讓使用者改選，免得蓋掉原本記下的位置。
        """
        lost = [c for c in courses if not self._is_drive_offline(c)]
        if not lost:
            self.resolve_course_folder(courses[0])  # 說明要接上哪一顆硬碟
            return []
        first = lost[0]
        if len(lost) > 1:
            text = S.cloud_folder_unset_many.format(count=len(lost))
        elif first.local_folder.strip():
            text = S.cloud_folder_lost.format(title=first.title, path=first.local_folder.strip())
        else:
            text = S.cloud_folder_unset.format(title=first.title)
        text += "\n\n" + S.cloud_folder_pick_note.format(name=name)
        if not confirm(self, S.cloud_no_folder_title, text, S.cloud_folder_pick, safe=True):
            return []
        picked: list[tuple[Course, str]] = []
        for course in lost:
            path = pick_course_folder(self, self.db, course, S.cloud_folder_pick_title.format(title=course.title))
            if not path:
                break  # 取消後不再繼續問，已經選好的照樣上傳
            fresh = self.db.get_course(int(course.id))
            if fresh is not None:
                picked.append((fresh, path))
        if picked:
            self.refresh_courses()
            self.start_folder_scan([course for course, _path in picked], quiet=True)
        return picked

    @staticmethod
    def _is_drive_offline(course: Course) -> bool:
        found = locate_folder(course.local_folder, course.local_volume_serial, course.local_relative_path)
        return bool(course.local_folder.strip()) and found.status == LocateStatus.DRIVE_OFFLINE

    @staticmethod
    def _cloud_folders_of(course: Course) -> frozenset[str]:
        links = (course.archive_url, *(resource.url for resource in course.resources))
        return frozenset(filter(None, map(folder_id_of, links)))

    def _on_dropped_to_cloud(self, folder_id: str, course_ids: list[int]) -> None:
        # 等拖曳動作真正結束再跳出確認視窗，不然滑鼠會停在拖曳狀態
        QTimer.singleShot(0, self, lambda: self.upload_to_cloud(folder_id, course_ids))

    def _confirm_cloud_upload(self, name: str, courses: list[Course], wanted: int) -> bool:
        sizes = [c.folder_size_bytes for c in courses if c.folder_size_bytes is not None]
        size, unknown = format_size_bytes(sum(sizes)), len(courses) - len(sizes)
        if not sizes:
            lines = [S.cloud_confirm_count_only.format(count=unknown)]
        elif unknown:
            lines = [S.cloud_confirm_count_partial.format(count=len(courses), size=size, unknown=unknown)]
        else:
            lines = [S.cloud_confirm_count.format(count=len(courses), size=size)]
        if wanted > len(courses):
            lines.append(S.cloud_confirm_skipped.format(count=wanted - len(courses)))
        free = self.drive.session.free if self.drive.session is not None else None
        if free is not None:
            lines.append(S.cloud_confirm_free.format(size=format_size_bytes(free)))
        text = "\n".join(lines) + "\n\n" + S.cloud_confirm_note
        return confirm(self, S.cloud_confirm_title.format(name=name), text, S.upload_btn_start, safe=True)

    def _on_cloud_job_finished(self, job: UploadJob) -> None:
        def _do() -> None:
            self.db.record_drive_copy(job.course_id, job.link, S.cloud_resource_label)
            self.refresh_all()
            self.drive.refresh()

        run_safely(self, self.paths.log_path, _do)

    # ---- 選單 ----
    def fill_cloud_menu(self, target: QMenu, course_ids: list[int]) -> None:
        """可以上傳的雲端資料夾；還沒登入時只有登入。"""
        for row in self.drive.rows:
            act = target.addAction(indented(row.folder.name, row.depth).replace("&", "&&"))
            act.setToolTip(row.path)
            act.setEnabled(row.folder.can_add)
            act.triggered.connect(lambda _c=False, fid=row.folder.id: self.upload_to_cloud(fid, course_ids))
        if not self.drive.signed_in:
            act = target.addAction(S.cloud_signing_in if self.drive.signing_in else S.cloud_sign_in)
            act.setEnabled(not self.drive.signing_in)
            act.triggered.connect(lambda: self.drive.sign_in())

    def _refill_cloud_menu(self, target: QMenu) -> None:
        target.clear()
        self.fill_cloud_menu(target, self._target_course_ids())

    def _target_course_ids(self) -> list[int]:
        return [int(c.id) for c in self._target_courses(None)]

    def _popup_upload_menu(self, course: Course) -> None:
        """詳細面板的「上傳雲端」：先列出 Google 的資料夾，最後才是 Rclone。"""
        popup = menu(self)
        self.fill_cloud_menu(popup, [int(course.id)])
        popup.addSeparator()
        popup.addAction(S.action_upload_rclone).triggered.connect(lambda: self.action_upload_courses([course]))
        popup.aboutToHide.connect(popup.deleteLater)
        anchor = self.drawer.btn_upload
        popup.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))
