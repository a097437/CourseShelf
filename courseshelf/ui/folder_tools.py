"""本機資料夾工具介面：背景掃描、找回搬移過的資料夾、目錄樹檢視、範本重新命名與外部程式解壓縮。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

from PySide6.QtCore import QProcess, QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget

from courseshelf.db import CourseDatabase
from courseshelf.extractors import (
    ExtractOutcome,
    Extractor,
    build_extract_args,
    classify_result,
    parse_progress,
)
from courseshelf.folder_scan import (
    ScanCancelled,
    archive_base_name,
    archive_volume_set,
    find_archives,
    scan_folder,
)
from courseshelf.hanzi import fold
from courseshelf.i18n import S
from courseshelf.models import Course, DownloadStatus, FolderScanResult, format_size_bytes
from courseshelf.naming import DEFAULT_FOLDER_TEMPLATE, RenamePlan, RenameStatus, apply_rename, plan_renames
from courseshelf.ui import motion
from courseshelf.ui.fluent import (
    ButtonStyle,
    Grid,
    MonoText,
    Notice,
    ProgressBar,
    ProgressLine,
    RadioButton,
    Role,
    button,
    check,
    combo,
    label,
    line_edit,
)
from courseshelf.ui.form_widgets import FormCard, hbox, vbox
from courseshelf.ui.messages import inform
from courseshelf.ui.theme import Tone, current_colors
from courseshelf.ui.work_dialog import WorkDialog
from courseshelf.volumes import LocateStatus, VolumeInfo, describe_folder_volume, list_volumes, locate_folder


# ----------------------------------------------------------------------
# 背景掃描
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class FolderJob:
    course_id: int
    title: str
    local_folder: str
    volume_serial: str
    relative_path: str
    volume_label: str

    @classmethod
    def from_course(cls, course: Course) -> "FolderJob":
        return cls(
            int(course.id or 0),
            course.title,
            course.local_folder,
            course.local_volume_serial,
            course.local_relative_path,
            course.local_volume_label,
        )


class FolderScanWorker(QThread):
    """逐一處理課程資料夾：找不到時依硬碟序號找回新位置，再掃描內容並記錄所在硬碟。

    只讀檔案系統、不碰資料庫；結果以訊號交回主執行緒寫入。
    """

    progress = Signal(int, int, str)  # done, total, title
    relocated = Signal(int, str, str)  # course_id, new_path, volume_label
    scanned = Signal(int, str, object, object)  # course_id, path, FolderScanResult | None, (serial, label, rel) | None
    failed = Signal(int, str, str)  # course_id, LocateStatus, volume_label

    def __init__(self, jobs: list[FolderJob], *, locate_only: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._jobs = list(jobs)
        self._locate_only = locate_only
        self._cancel = False
        self._volumes: list[VolumeInfo] | None = None
        self.cancelled = False

    def cancel(self) -> None:
        self._cancel = True

    def _get_volumes(self) -> list[VolumeInfo]:
        if self._volumes is None:
            self._volumes = list_volumes()
        return self._volumes

    def run(self) -> None:
        total = len(self._jobs)
        for i, job in enumerate(self._jobs):
            if self._cancel:
                self.cancelled = True
                return
            self.progress.emit(i, total, job.title)
            folder = job.local_folder.strip()
            if not Path(folder).is_dir():
                found = locate_folder(
                    folder,
                    job.volume_serial,
                    job.relative_path,
                    volume_label=job.volume_label,
                    volumes=self._get_volumes() if job.volume_serial else [],
                )
                if found.status != LocateStatus.RELOCATED:
                    self.failed.emit(job.course_id, found.status.value, found.volume_label)
                    continue
                folder = found.path
                self.relocated.emit(job.course_id, folder, found.volume_label)
            volume = describe_folder_volume(folder)
            if self._locate_only:
                self.scanned.emit(job.course_id, folder, None, volume)
                continue
            try:
                result = scan_folder(folder, cancel_requested=lambda: self._cancel)
            except ScanCancelled:
                self.cancelled = True
                return
            except OSError:
                self.failed.emit(job.course_id, LocateStatus.MISSING.value, job.volume_label)
                continue
            self.scanned.emit(job.course_id, folder, result, volume)
        self.progress.emit(total, total, "")


class ScanProgressWidget(motion.Appears, QWidget):
    """狀態列上的掃描進度與取消按鈕。"""

    cancel_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.label = label("", self, secondary=True)
        self.bar = ProgressBar(self)
        self.bar.setFixedWidth(140)
        self.btn_cancel = button(S.scan_btn_cancel, self, small=True, on_click=self.cancel_requested.emit)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addWidget(self.btn_cancel)
        self.hide()

    def set_progress(self, done: int, total: int, title: str) -> None:
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(done)
        short = title if len(title) <= 24 else title[:23] + "…"
        self.label.setText(S.scan_progress.format(done=min(done + 1, total), total=total, title=short) if title else "")


def drive_offline_message(path: str, label: str) -> str:
    return S.folder_drive_offline_msg.format(label=label or S.folder_unknown_drive, path=path)


def pick_course_folder(parent: QWidget, db: CourseDatabase, course: Course, title: str) -> str:
    """請使用者選課程的資料夾，記下位置與所在的硬碟；取消時回傳空字串。"""
    folder = course.local_folder.strip()
    near = Path(folder).parent if folder else None
    picked = QFileDialog.getExistingDirectory(parent, title, str(near) if near and near.is_dir() else "")
    if not picked:
        return ""
    folder = str(Path(picked))
    serial, name, relative = describe_folder_volume(folder) or ("", "", "")
    db.set_folder_location(
        int(course.id), folder, volume_serial=serial, volume_label=name, relative_path=relative
    )
    return folder


# ----------------------------------------------------------------------
# 目錄樹
# ----------------------------------------------------------------------


def filter_tree_text(tree_text: str, needle: str) -> str:
    """只留下符合的行，以及它們所在的上層資料夾。"""
    needle = fold(needle.strip())
    lines = tree_text.splitlines()
    if not needle:
        return "\n".join(lines)
    keep: set[int] = set()
    stack: list[tuple[int, int]] = []  # (depth, line index)
    for i, line in enumerate(lines):
        depth = (len(line) - len(line.lstrip(" "))) // 2
        while stack and stack[-1][0] >= depth:
            stack.pop()
        if needle in fold(line.strip()):
            keep.add(i)
            keep.update(idx for _, idx in stack)
        if line.rstrip().endswith("/"):
            stack.append((depth, i))
    if lines:
        keep.add(0)
    return "\n".join(lines[i] for i in sorted(keep))


class FolderTreeDialog(WorkDialog):
    """離線檢視資料夾目錄樹（硬碟沒接上也能看），可篩選與複製。"""

    help_topic = "files"

    def __init__(self, course: Course, tree_text: str, parent=None) -> None:
        super().__init__(S.tree_title.format(title=course.title), parent)
        from courseshelf.ui.detail_drawer import format_iso_to_local

        self._tree = tree_text
        self.setMinimumSize(480, 400)
        self.fit_to_screen(QSize(720, 720))
        if course.folder_scanned_at:
            summary = S.tree_summary.format(
                size=format_size_bytes(course.folder_size_bytes),
                videos=course.folder_video_count or 0,
                date=format_iso_to_local(course.folder_scanned_at)[:10],
            )
            self.body.addWidget(label(summary, self, secondary=True, wrap=True))
        self.filter_edit = line_edit(self, placeholder=S.tree_filter_placeholder, clear=True)
        self.filter_edit.setAccessibleName(S.tree_filter_placeholder)
        self.body.addWidget(self.filter_edit)
        self.text = MonoText(self, read_only=True)
        self.text.setAccessibleName(S.drawer_btn_tree)
        self.text.setPlainText(tree_text if tree_text.strip() else S.tree_empty)
        self.body.addWidget(self.text, 1)

        self.btn_copy = button(S.tree_btn_copy, self, icon="copy", on_click=self._copy)
        self.btn_copy.setEnabled(bool(tree_text.strip()))
        self.add_side_action(self.btn_copy)
        self.add_action(button(S.tree_btn_close, self, on_click=self.accept), default=True)
        self.filter_edit.textChanged.connect(self._apply_filter)

    def _apply_filter(self, text: str) -> None:
        if self._tree.strip():
            self.text.setPlainText(filter_tree_text(self._tree, text))

    def _copy(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self.text.toPlainText())


# ----------------------------------------------------------------------
# 依範本重新命名
# ----------------------------------------------------------------------

_RENAME_STATUS_TEXT = {
    RenameStatus.UNCHANGED: lambda: S.rename_status_unchanged,
    RenameStatus.MISSING: lambda: S.rename_status_missing,
    RenameStatus.CONFLICT: lambda: S.rename_status_conflict,
    RenameStatus.NO_FOLDER: lambda: S.rename_status_no_folder,
}


class RenameDialog(WorkDialog):
    """預覽並套用資料夾重新命名；套用後 renamed 存放 [(course_id, 新路徑)]。"""

    help_topic = "files"

    def __init__(self, courses: list[Course], template: str = "", parent=None) -> None:
        super().__init__(S.rename_title, parent)
        self._courses = list(courses)
        self.plans: list[RenamePlan] = []
        self.renamed: list[tuple[int, str]] = []
        self.failures: list[tuple[str, str]] = []
        self.setMinimumSize(640, 420)
        self.fit_to_screen(QSize(900, 620))

        card = FormCard(self)
        self.template_edit = line_edit(card, template.strip() or DEFAULT_FOLDER_TEMPLATE)
        self.template_edit.setAccessibleName(S.rename_template_label.rstrip("：: "))
        hint = label(S.rename_fields_hint, card, Role.Caption, secondary=True, wrap=True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        card.row(S.rename_template_label, vbox(self.template_edit, hint))
        self.body.addWidget(card)

        self.table = Grid(self, [S.rename_col_course, S.rename_col_old, S.rename_col_new], stretch=(1, 2))
        self.table.setAccessibleName(S.rename_title)
        self.table.setColumnWidth(0, 220)
        self.body.addWidget(self.table, 1)

        self.lbl_summary = label("", self, secondary=True)
        self.add_side_action(self.lbl_summary)
        self.btn_apply = button(S.rename_btn_apply, self, style=ButtonStyle.Accent, on_click=self.apply)
        self.add_action(button(S.rename_btn_cancel, self, on_click=self.reject))
        self.add_action(self.btn_apply, default=True)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh_preview)
        self.template_edit.textChanged.connect(lambda _t: self._timer.start())
        self.refresh_preview()

    @property
    def template(self) -> str:
        return self.template_edit.text().strip() or DEFAULT_FOLDER_TEMPLATE

    def refresh_preview(self) -> None:
        self.plans = plan_renames(self._courses, self.template)
        self.table.setRowCount(len(self.plans))
        count = 0
        for r, (course, plan) in enumerate(zip(self._courses, self.plans)):
            self.table.set_text(r, 0, course.title, course.title)
            self.table.set_text(r, 1, Path(plan.source).name if plan.source else "", plan.source)
            if plan.status == RenameStatus.READY:
                new_text = Path(plan.target).name
            elif plan.status == RenameStatus.CONFLICT:
                new_text = S.fmt_paren.format(text=Path(plan.target).name, note=S.rename_status_conflict)
            else:
                new_text = _RENAME_STATUS_TEXT[plan.status]()
            item = self.table.set_text(r, 2, new_text, new_text)
            colors = current_colors()
            item.setForeground(QColor(colors.text_primary if plan.will_rename else colors.text_muted))
            count += int(plan.will_rename)
        self.lbl_summary.setText(S.rename_summary.format(count=count))
        self.btn_apply.setEnabled(count > 0)

    def apply(self) -> None:
        self._timer.stop()
        self.refresh_preview()  # 以最新的磁碟狀態重新規劃
        self.renamed.clear()
        self.failures.clear()
        for plan in self.plans:
            if not plan.will_rename:
                continue
            try:
                self.renamed.append((plan.course_id, apply_rename(plan)))
            except OSError as exc:
                self.failures.append((plan.source, str(exc)))
        if self.failures:
            inform(self, S.rename_title, S.rename_failed.format(items="\n".join(src for src, _ in self.failures)))
        self.accept()


# ----------------------------------------------------------------------
# 解壓縮
# ----------------------------------------------------------------------


def move_to_trash(path: Path) -> bool:
    """移到資源回收筒（測試會替換這個函式，避免動到真的資源回收筒）。"""
    from PySide6.QtCore import QFile

    result = QFile.moveToTrash(str(path))
    return bool(result[0] if isinstance(result, tuple) else result)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("mbcs" if sys.platform == "win32" else "latin-1", errors="replace")


class ExtractDialog(WorkDialog):
    """用 7-Zip／Bandizip 依序解壓資料夾內的壓縮檔，顯示進度，密碼錯誤時停下來。"""

    help_topic = "files"

    def __init__(
        self,
        course: Course,
        folder: str,
        extractors: list[Extractor],
        *,
        trash_after: bool = False,
        parent=None,
    ) -> None:
        super().__init__(S.extract_title.format(title=course.title), parent)
        self._course = course
        self._folder = Path(folder)
        self._extractors = extractors
        self._process: QProcess | None = None
        self._queue: list[Path] = []
        self._index = 0
        self._output = ""
        self._stopping = False
        self.succeeded: list[Path] = []
        self.failed: list[Path] = []
        self.trashed_count = 0
        self.ran = False

        self.setMinimumSize(560, 480)
        self.fit_to_screen(QSize(700, 760))
        self.body.addWidget(label(str(self._folder), self, secondary=True, wrap=True, selectable=True))

        card = FormCard(self)
        self.tool_combo = combo(card, [(f"{ext.display_name}  ({ext.exe})", ext) for ext in extractors])
        card.row(S.extract_tool_label, self.tool_combo)
        self.password_edit = line_edit(card, course.archive_password.strip())
        card.row(S.extract_password_label, self.password_edit)
        self.radio_here = RadioButton(S.extract_dest_here, card)
        self.radio_subfolder = RadioButton(S.extract_dest_subfolder, card)
        self.radio_here.setChecked(True)
        card.row(S.extract_dest_label, vbox(self.radio_here, self.radio_subfolder, spacing=2))
        self.body.addWidget(card)

        self.chk_recursive = check(S.extract_recursive, self)
        self.chk_recursive.toggled.connect(self.reload_archives)
        files_row = hbox((label(S.extract_files_label, self, Role.BodyStrong), 1), self.chk_recursive)
        self.body.addLayout(files_row)
        self.file_list = Grid(self, [S.extract_files_label.rstrip("：: ")], empty=S.extract_no_archives)
        self.file_list.horizontalHeader().hide()
        self.file_list.setAccessibleName(S.extract_files_label.rstrip("：: "))
        self.body.addWidget(self.file_list, 1)

        from courseshelf.ui.detail_drawer import download_status_label

        self.chk_trash = check(S.extract_trash_after, self, checked=trash_after)
        next_status = download_status_label(DownloadStatus.PENDING_UPLOAD.value)
        self.chk_advance = check(S.extract_advance_status.format(status=next_status), self)
        self._can_advance = course.download_status in (
            DownloadStatus.PENDING_EXTRACT.value,
            DownloadStatus.DOWNLOADING.value,
        )
        self.chk_advance.setChecked(self._can_advance)
        self.chk_advance.setVisible(self._can_advance)
        self.body.addLayout(vbox(self.chk_trash, self.chk_advance, spacing=2))

        self.progress = ProgressLine(self)
        self.progress.hide()  # 開始解壓後才顯示
        self.body.addWidget(self.progress)
        self.lbl_status = Notice(self)
        self.body.addWidget(self.lbl_status)

        self.btn_start = button(S.extract_btn_start, self, style=ButtonStyle.Accent, on_click=self.start)
        self.btn_stop = button(S.extract_btn_stop, self, on_click=self.stop)
        self.btn_stop.setEnabled(False)
        self.btn_close = button(S.extract_btn_close, self, on_click=self.accept)
        self.add_side_action(self.btn_stop)
        self.add_action(self.btn_close)
        self.add_action(self.btn_start, default=True)

        if not extractors:
            self._set_status(S.extract_no_tool, warn=True)
        self.reload_archives()

    # ------------------------------------------------------------------
    @property
    def all_ok(self) -> bool:
        return bool(self.succeeded) and not self.failed and not self._queue_remaining()

    @property
    def advance_status_requested(self) -> bool:
        return self._can_advance and self.chk_advance.isChecked() and self.all_ok

    def _queue_remaining(self) -> bool:
        return self._index < len(self._queue)

    def _set_status(self, text: str, *, warn: bool = False) -> None:
        self.lbl_status.set_message(text, Tone.CAUTION if warn else Tone.ACCENT)

    def reload_archives(self) -> None:
        self.file_list.setRowCount(0)
        archives = find_archives(self._folder, recursive=self.chk_recursive.isChecked())
        for row, path in enumerate(archives):
            try:
                shown = str(path.relative_to(self._folder))
            except ValueError:
                shown = path.name
            item = self.file_list.set_text(row, 0, shown, str(path))
            item.setCheckable(True)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(str(path), Qt.ItemDataRole.UserRole)
        has = bool(archives)
        self.btn_start.setEnabled(has and bool(self._extractors))

    def checked_archives(self) -> list[Path]:
        out: list[Path] = []
        for row in range(self.file_list.rowCount()):
            item = self.file_list.item(row, 0)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        return out

    def _dest_for(self, archive: Path) -> Path:
        if self.radio_subfolder.isChecked():
            return archive.parent / archive_base_name(archive)
        return archive.parent

    # ------------------------------------------------------------------
    def start(self) -> None:
        extractor = self.tool_combo.currentData()
        if extractor is None:
            return
        done = {str(p) for p in self.succeeded}
        self._queue = [p for p in self.checked_archives() if str(p) not in done]
        self.failed = []
        self._index = 0
        self._stopping = False
        if not self._queue:
            return
        self.ran = True
        for w in (self.btn_start, self.btn_close, self.password_edit, self.tool_combo, self.file_list, self.chk_recursive):
            w.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress.show()
        self._run_next()

    def stop(self) -> None:
        self._stopping = True
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()

    def _run_next(self) -> None:
        if self._stopping or self._index >= len(self._queue):
            self._finish()
            return
        archive = self._queue[self._index]
        extractor: Extractor = self.tool_combo.currentData()
        dest = self._dest_for(archive)
        dest.mkdir(parents=True, exist_ok=True)
        self._output = ""
        self.progress.setValue(0)
        self._set_status(S.extract_running.format(index=self._index + 1, total=len(self._queue), name=archive.name))
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._process = proc
        proc.start(extractor.exe, build_extract_args(extractor, archive, dest, self.password_edit.text()))
        proc.closeWriteChannel()

    def _on_output(self) -> None:
        if self._process is None:
            return
        chunk = _decode(bytes(self._process.readAllStandardOutput()))
        self._output += chunk
        value = parse_progress(chunk)
        if value is not None:
            self.progress.setValue(value)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._complete_current(ExtractOutcome.FAILED)

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._on_output()
        if self._stopping:
            self._complete_current(ExtractOutcome.CANCELLED)
            return
        extractor: Extractor = self.tool_combo.currentData()
        outcome = (
            ExtractOutcome.FAILED
            if exit_status != QProcess.ExitStatus.NormalExit
            else classify_result(extractor, exit_code, self._output)
        )
        self._complete_current(outcome)

    def _complete_current(self, outcome: ExtractOutcome) -> None:
        if self._process is None:
            return
        proc, self._process = self._process, None
        proc.deleteLater()
        archive = self._queue[self._index]
        self._index += 1
        if outcome == ExtractOutcome.OK:
            self.succeeded.append(archive)
            self.progress.setValue(100)
        elif outcome == ExtractOutcome.WRONG_PASSWORD:
            self.failed.append(archive)
            self._stopping = True
            self._finish(message=S.extract_wrong_password.format(name=archive.name))
            return
        elif outcome == ExtractOutcome.CANCELLED:
            self._finish(message=S.extract_stopped)
            return
        else:
            self.failed.append(archive)
        QTimer.singleShot(0, self, self._run_next)

    def _finish(self, *, message: str = "") -> None:
        for w in (self.btn_start, self.btn_close, self.password_edit, self.tool_combo, self.file_list, self.chk_recursive):
            w.setEnabled(True)
        self.btn_stop.setEnabled(False)
        if message:
            self._set_status(message, warn=True)
            return
        if self._stopping:
            self._set_status(S.extract_stopped, warn=True)
            return
        if self.failed:
            self._set_status(
                S.extract_partial.format(ok=len(self.succeeded), failed=len(self.failed))
                + "\n"
                + "\n".join(S.extract_failed.format(name=p.name) for p in self.failed),
                warn=True,
            )
            return
        text = S.extract_all_done.format(count=len(self.succeeded))
        if self.chk_trash.isChecked():
            for archive in self.succeeded:
                for part in archive_volume_set(archive):
                    if part.exists() and move_to_trash(part):
                        self.trashed_count += 1
            if self.trashed_count:
                text += "\n" + S.extract_trashed.format(count=self.trashed_count)
            self.reload_archives()
        self._set_status(text)
