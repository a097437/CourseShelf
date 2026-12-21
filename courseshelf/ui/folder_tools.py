"""本機資料夾工具介面：背景掃描、找回搬移過的資料夾、目錄樹檢視、範本重新命名與外部程式解壓縮。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

from PySide6.QtCore import QProcess, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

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
from courseshelf.i18n import S
from courseshelf.models import Course, DownloadStatus, FolderScanResult, format_size_bytes
from courseshelf.naming import DEFAULT_FOLDER_TEMPLATE, RenamePlan, RenameStatus, apply_rename, plan_renames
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


class ScanProgressWidget(QWidget):
    """狀態列上的掃描進度與取消按鈕。"""

    cancel_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.label = QLabel(self)
        self.label.setObjectName("SecondaryLabel")
        self.bar = QProgressBar(self)
        self.bar.setFixedWidth(140)
        self.bar.setTextVisible(False)
        self.btn_cancel = QPushButton(S.scan_btn_cancel, self)
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)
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


# ----------------------------------------------------------------------
# 目錄樹
# ----------------------------------------------------------------------


def filter_tree_text(tree_text: str, needle: str) -> str:
    """只留下符合的行，以及它們所在的上層資料夾。"""
    needle = needle.strip().casefold()
    lines = tree_text.splitlines()
    if not needle:
        return "\n".join(lines)
    keep: set[int] = set()
    stack: list[tuple[int, int]] = []  # (depth, line index)
    for i, line in enumerate(lines):
        depth = (len(line) - len(line.lstrip(" "))) // 2
        while stack and stack[-1][0] >= depth:
            stack.pop()
        if needle in line.strip().casefold():
            keep.add(i)
            keep.update(idx for _, idx in stack)
        if line.rstrip().endswith("/"):
            stack.append((depth, i))
    if lines:
        keep.add(0)
    return "\n".join(lines[i] for i in sorted(keep))


class FolderTreeDialog(QDialog):
    """離線檢視資料夾目錄樹（硬碟沒接上也能看），可篩選與複製。"""

    def __init__(self, course: Course, tree_text: str, parent=None) -> None:
        super().__init__(parent)
        from courseshelf.ui.detail_drawer import format_iso_to_local

        self._tree = tree_text
        self.setWindowTitle(S.tree_title.format(title=course.title))
        self.resize(640, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)
        if course.folder_scanned_at:
            summary = QLabel(
                S.tree_summary.format(
                    size=format_size_bytes(course.folder_size_bytes),
                    videos=course.folder_video_count or 0,
                    date=format_iso_to_local(course.folder_scanned_at)[:10],
                ),
                self,
            )
            summary.setObjectName("SecondaryLabel")
            summary.setWordWrap(True)
            root.addWidget(summary)
        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText(S.tree_filter_placeholder)
        self.filter_edit.setClearButtonEnabled(True)
        root.addWidget(self.filter_edit)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setPlainText(tree_text if tree_text.strip() else S.tree_empty)
        root.addWidget(self.text, stretch=1)
        row = QHBoxLayout()
        self.btn_copy = QPushButton(S.tree_btn_copy, self)
        self.btn_copy.setEnabled(bool(tree_text.strip()))
        self.btn_copy.clicked.connect(self._copy)
        btn_close = QPushButton(S.tree_btn_close, self)
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        row.addWidget(self.btn_copy)
        row.addStretch(1)
        row.addWidget(btn_close)
        root.addLayout(row)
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


class RenameDialog(QDialog):
    """預覽並套用資料夾重新命名；套用後 renamed 存放 [(course_id, 新路徑)]。"""

    def __init__(self, courses: list[Course], template: str = "", parent=None) -> None:
        super().__init__(parent)
        self._courses = list(courses)
        self.plans: list[RenamePlan] = []
        self.renamed: list[tuple[int, str]] = []
        self.failures: list[tuple[str, str]] = []
        self.setWindowTitle(S.rename_title)
        self.resize(820, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(8)
        form = QFormLayout()
        self.template_edit = QLineEdit(template.strip() or DEFAULT_FOLDER_TEMPLATE, self)
        form.addRow(S.rename_template_label, self.template_edit)
        root.addLayout(form)
        hint = QLabel(S.rename_fields_hint, self)
        hint.setObjectName("SecondaryLabel")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(hint)

        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels([S.rename_col_course, S.rename_col_old, S.rename_col_new])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 200)
        root.addWidget(self.table, stretch=1)

        row = QHBoxLayout()
        self.lbl_summary = QLabel(self)
        self.lbl_summary.setObjectName("SecondaryLabel")
        self.btn_apply = QPushButton(S.rename_btn_apply, self)
        self.btn_apply.setObjectName("PrimaryButton")
        self.btn_apply.clicked.connect(self.apply)
        btn_cancel = QPushButton(S.rename_btn_cancel, self)
        btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.lbl_summary)
        row.addStretch(1)
        row.addWidget(btn_cancel)
        row.addWidget(self.btn_apply)
        root.addLayout(row)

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
            self.table.setItem(r, 0, QTableWidgetItem(course.title))
            self.table.setItem(r, 1, QTableWidgetItem(Path(plan.source).name if plan.source else ""))
            if plan.status == RenameStatus.READY:
                new_text = Path(plan.target).name
            elif plan.status == RenameStatus.CONFLICT:
                new_text = S.fmt_paren.format(text=Path(plan.target).name, note=S.rename_status_conflict)
            else:
                new_text = _RENAME_STATUS_TEXT[plan.status]()
            item = QTableWidgetItem(new_text)
            if not plan.will_rename:
                item.setForeground(self.palette().placeholderText())
            self.table.setItem(r, 2, item)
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
            QMessageBox.warning(
                self,
                S.rename_title,
                S.rename_failed.format(items="\n".join(src for src, _ in self.failures)),
            )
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


class ExtractDialog(QDialog):
    """用 7-Zip／Bandizip 依序解壓資料夾內的壓縮檔，顯示進度，密碼錯誤時停下來。"""

    def __init__(
        self,
        course: Course,
        folder: str,
        extractors: list[Extractor],
        *,
        trash_after: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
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

        self.setWindowTitle(S.extract_title.format(title=course.title))
        self.resize(620, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(8)

        path_label = QLabel(str(self._folder), self)
        path_label.setObjectName("SecondaryLabel")
        path_label.setWordWrap(True)
        root.addWidget(path_label)

        form = QFormLayout()
        self.tool_combo = QComboBox(self)
        for ext in extractors:
            self.tool_combo.addItem(f"{ext.display_name}  ({ext.exe})", ext)
        form.addRow(S.extract_tool_label, self.tool_combo)
        self.password_edit = QLineEdit(course.archive_password.strip(), self)
        form.addRow(S.extract_password_label, self.password_edit)
        dest_box = QWidget(self)
        dest_layout = QHBoxLayout(dest_box)
        dest_layout.setContentsMargins(0, 0, 0, 0)
        self.radio_here = QRadioButton(S.extract_dest_here, dest_box)
        self.radio_subfolder = QRadioButton(S.extract_dest_subfolder, dest_box)
        self.radio_here.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.radio_here)
        group.addButton(self.radio_subfolder)
        dest_layout.addWidget(self.radio_here)
        dest_layout.addWidget(self.radio_subfolder)
        dest_layout.addStretch(1)
        form.addRow(S.extract_dest_label, dest_box)
        root.addLayout(form)

        self.chk_recursive = QCheckBox(S.extract_recursive, self)
        self.chk_recursive.toggled.connect(self.reload_archives)
        root.addWidget(self.chk_recursive)

        files_label = QLabel(S.extract_files_label, self)
        root.addWidget(files_label)
        self.file_list = QListWidget(self)
        root.addWidget(self.file_list, stretch=1)

        self.chk_trash = QCheckBox(S.extract_trash_after, self)
        self.chk_trash.setChecked(trash_after)
        root.addWidget(self.chk_trash)
        self.chk_advance = QCheckBox(self)
        from courseshelf.ui.detail_drawer import download_status_label

        self.chk_advance.setText(S.extract_advance_status.format(status=download_status_label(DownloadStatus.PENDING_UPLOAD.value)))
        self._can_advance = course.download_status in (DownloadStatus.PENDING_EXTRACT.value, DownloadStatus.DOWNLOADING.value)
        self.chk_advance.setChecked(self._can_advance)
        self.chk_advance.setVisible(self._can_advance)
        root.addWidget(self.chk_advance)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.lbl_status = QLabel(self)
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

        row = QHBoxLayout()
        self.btn_start = QPushButton(S.extract_btn_start, self)
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.clicked.connect(self.start)
        self.btn_stop = QPushButton(S.extract_btn_stop, self)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        self.btn_close = QPushButton(S.extract_btn_close, self)
        self.btn_close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(self.btn_stop)
        row.addWidget(self.btn_close)
        row.addWidget(self.btn_start)
        root.addLayout(row)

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
        self.lbl_status.setText(text)
        self.lbl_status.setObjectName("DrawerWarn" if warn else "SecondaryLabel")
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)

    def reload_archives(self) -> None:
        self.file_list.clear()
        archives = find_archives(self._folder, recursive=self.chk_recursive.isChecked())
        for path in archives:
            try:
                shown = str(path.relative_to(self._folder))
            except ValueError:
                shown = path.name
            item = QListWidgetItem(shown, self.file_list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
        has = bool(archives)
        if not has:
            self._set_status(S.extract_no_archives)
        self.btn_start.setEnabled(has and bool(self._extractors))

    def checked_archives(self) -> list[Path]:
        out: list[Path] = []
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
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
