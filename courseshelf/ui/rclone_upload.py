"""上傳介面：Rclone 上傳前確認、背景佇列（Rclone 與 Google 雲端硬碟共用）、狀態列進度與日誌視窗。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from PySide6.QtCore import QElapsedTimer, QEvent, QObject, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

from courseshelf import rclone as rclone_mod
from courseshelf.gdrive import DriveApi, UploadProgress, UploadResult, folder_link
from courseshelf.i18n import S
from courseshelf.models import Course, format_size_bytes
from courseshelf.rclone import (
    RCLONE_DOWNLOAD_URL,
    RcloneStats,
    UploadOutcome,
    build_copy_args,
    classify_exit,
    exit_code_key,
    format_command_line,
    is_valid_remote,
    parse_stats_line,
    remote_target_for,
    split_extra_args,
)
from courseshelf.ui.cloud_drive import DriveUploadTask, drive_error_text
from courseshelf.ui import motion
from courseshelf.ui.fluent import (
    ButtonStyle,
    Grid,
    MonoText,
    Notice,
    ProgressBar,
    ProgressLine,
    button,
    check,
    label,
    line_edit,
)
from courseshelf.ui.form_widgets import FormCard, hbox, vbox
from courseshelf.ui.messages import PRIMARY, SECONDARY, choose
from courseshelf.ui.theme import Tone
from courseshelf.ui.work_dialog import WorkDialog
from courseshelf.url_parser import is_safe_https_url

JOB_QUEUED = "queued"
JOB_RUNNING = "running"
LOG_MAX_LINES = 5000


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


@dataclass
class UploadJob:
    course_id: int
    title: str
    source: str
    dest: str
    exe: str = ""
    extra_args: list[str] = field(default_factory=list)
    dry_run: bool = False
    backfill: bool = True
    update_status: bool = True
    state: str = JOB_QUEUED  # queued / running / UploadOutcome 值
    percent: int = 0
    stats: RcloneStats | None = None
    exit_code: int | None = None
    message: str = ""
    # 有值代表傳到 Google 雲端硬碟，沒有就是交給 rclone
    drive: DriveApi | None = None
    drive_folder: str = ""  # 目的資料夾編號
    known_folders: frozenset[str] = frozenset()  # 這門課之前傳到哪些雲端資料夾
    link: str = ""  # 傳完後，課程資料夾在雲端的網址

    @property
    def args(self) -> list[str]:
        return build_copy_args(self.source, self.dest, self.extra_args, dry_run=self.dry_run)

    @property
    def finished(self) -> bool:
        return self.state not in (JOB_QUEUED, JOB_RUNNING)

    def state_label(self) -> str:
        if self.state == JOB_QUEUED:
            return S.upload_state_queued
        if self.state == JOB_RUNNING:
            return S.upload_state_running.format(percent=self.percent)
        if self.state == UploadOutcome.OK.value:
            return S.upload_state_dry_ok if self.dry_run else S.upload_state_ok
        if self.state == UploadOutcome.CANCELLED.value:
            return S.upload_state_cancelled
        return S.upload_state_failed


def exit_code_message(code: int) -> str:
    key = exit_code_key(code)
    if not key:
        return ""
    return getattr(S, key).format(code=code)


def drive_stats(progress: UploadProgress) -> RcloneStats:
    """換成和 rclone 相同的格式，狀態列與日誌視窗不必分兩種。"""
    seconds = progress.eta_seconds
    eta = ""
    if seconds is not None:
        hours, rest = divmod(seconds, 3600)
        minutes, seconds = divmod(rest, 60)
        eta = f"{hours}h{minutes}m" if hours else f"{minutes}m{seconds}s" if minutes else f"{seconds}s"
    return RcloneStats(
        percent=progress.percent,
        transferred=format_size_bytes(progress.done) or "0 B",
        total=format_size_bytes(progress.total) or "0 B",
        speed=f"{format_size_bytes(int(progress.speed))}/s" if progress.speed >= 1 else "",
        eta=eta,
    )


def stats_detail(stats: RcloneStats | None, *, compact: bool = False) -> str:
    """「34% · 1.2 GiB / 3.5 GiB · 12 MiB/s · 剩 3m10s」這樣的一行摘要；compact 省略容量（狀態列用）。"""
    if stats is None:
        return ""
    bits: list[str] = []
    if stats.percent is not None:
        bits.append(f"{stats.percent}%")
    if stats.transferred and stats.total and not compact:
        bits.append(f"{stats.transferred} / {stats.total}")
    if stats.speed:
        bits.append(stats.speed)
    if stats.eta:
        bits.append(S.upload_eta.format(eta=stats.eta))
    return " · ".join(bits)


# ----------------------------------------------------------------------
# 背景佇列
# ----------------------------------------------------------------------


class UploadManager(QObject):
    """依序上傳，一次一門課。rclone 用 QProcess 執行，Google 雲端硬碟用背景執行緒，介面都不會卡住。"""

    queue_changed = Signal()
    job_started = Signal(object)
    job_progress = Signal(object)
    job_finished = Signal(object)
    log_line = Signal(str)
    idle = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.jobs: list[UploadJob] = []
        self.log_lines: deque[str] = deque(maxlen=LOG_MAX_LINES)
        self._batch: list[UploadJob] = []
        self._process: QProcess | None = None
        self._drive_task: DriveUploadTask | None = None
        self._current: UploadJob | None = None
        self._buffer = ""
        self._stopping = False

    # ------------------------------------------------------------------
    @property
    def current(self) -> UploadJob | None:
        return self._current

    @property
    def batch_jobs(self) -> list[UploadJob]:
        """最近一批加入的項目（佇列清空後再加入時重新計算）。"""
        return list(self._batch)

    def is_busy(self) -> bool:
        return self._current is not None or any(j.state == JOB_QUEUED for j in self.jobs)

    def is_queued_or_running(self, course_id: int) -> bool:
        return any(j.course_id == course_id and not j.finished for j in self.jobs)

    def batch_position(self) -> tuple[int, int]:
        """目前這一批的（第幾個, 共幾個），從 1 開始。"""
        total = len(self._batch)
        if self._current is not None and self._current in self._batch:
            return self._batch.index(self._current) + 1, total
        return sum(1 for j in self._batch if j.finished), total

    def enqueue(self, jobs: list[UploadJob]) -> int:
        """加入佇列；同一門課已在佇列或上傳中就略過。回傳實際加入的數量。"""
        if not self.is_busy():
            self._batch = []
        added = 0
        for job in jobs:
            if self.is_queued_or_running(job.course_id):
                continue
            job.state = JOB_QUEUED
            self.jobs.append(job)
            self._batch.append(job)
            added += 1
        if added:
            self.queue_changed.emit()
            if self._current is None:
                self._start_next()
        return added

    def stop_all(self) -> None:
        """取消還沒開始的項目，並中斷目前的上傳（rclone copy 下次再執行會略過已傳完的檔案）。"""
        for job in self.jobs:
            if job.state == JOB_QUEUED:
                job.state = UploadOutcome.CANCELLED.value
        self._stopping = True
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
        elif self._drive_task is not None:
            self._drive_task.cancel()
        elif self._current is None:
            self._stopping = False
        self.queue_changed.emit()

    def clear_finished(self) -> None:
        self.jobs = [j for j in self.jobs if not j.finished]
        self._batch = [j for j in self._batch if not j.finished or j is self._current]
        self.queue_changed.emit()

    def kill_now(self, timeout_ms: int = 3000) -> None:
        """結束程式前呼叫：中斷並等上傳真的結束。"""
        self.stop_all()
        if self._process is not None:
            self._process.waitForFinished(timeout_ms)
        if self._drive_task is not None:
            self._drive_task.wait(timeout_ms)
            # 剛好在這時傳完的那門要記錄下來；之後就不再處理背景的訊號
            QApplication.sendPostedEvents(self, QEvent.Type.MetaCall)
            if self._drive_task is not None:
                self._drive_task.blockSignals(True)

    def wait_idle(self, timeout_ms: int = 15000) -> bool:
        """等佇列跑完（測試用）。"""
        timer = QElapsedTimer()
        timer.start()
        while self.is_busy() and timer.elapsed() < timeout_ms:
            QApplication.processEvents()
            if self._process is not None:
                self._process.waitForReadyRead(50)
            elif self._drive_task is not None:
                self._drive_task.wait(10)
        QApplication.processEvents()
        return not self.is_busy()

    def _log(self, text: str) -> None:
        self.log_lines.append(text)
        self.log_line.emit(text)

    # ------------------------------------------------------------------
    def _start_next(self) -> None:
        job = next((j for j in self.jobs if j.state == JOB_QUEUED), None)
        if job is None:
            self._current = None
            self._stopping = False
            self.idle.emit()
            return
        self._current = job
        self._buffer = ""
        job.state = JOB_RUNNING
        job.percent = 0
        job.stats = None
        self._log(S.upload_log_start.format(title=job.title, dest=job.dest) + (S.upload_log_dry_suffix if job.dry_run else ""))
        if job.drive is not None:
            self._start_drive(job)
            return
        program, prefix = rclone_mod.rclone_invocation(job.exe)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        self._process = proc
        self.job_started.emit(job)
        self.queue_changed.emit()
        proc.start(program, [*prefix, *job.args])
        proc.closeWriteChannel()

    def _start_drive(self, job: UploadJob) -> None:
        assert job.drive is not None
        task = DriveUploadTask(job.drive, job.source, job.drive_folder, job.known_folders)
        task.progressed.connect(self._on_drive_progress)
        task.log.connect(self._log)
        task.done.connect(self._on_drive_done)
        self._drive_task = task
        self.job_started.emit(job)
        self.queue_changed.emit()
        task.start()

    def _on_drive_progress(self, progress: UploadProgress) -> None:
        job = self._current
        if job is None or job.drive is None:
            return
        job.stats = drive_stats(progress)
        job.percent = progress.percent
        self.job_progress.emit(job)

    def _on_drive_done(self, result: UploadResult | None, kind: str) -> None:
        self._drive_task = None
        job = self._current
        if job is None:
            return
        if result is not None:
            job.link = folder_link(result.folder_id)
            if result.failed:
                self._complete(UploadOutcome.FAILED, 1, S.cloud_err_files.format(count=len(result.failed)))
            else:
                self._complete(UploadOutcome.OK, 0, "")
        elif kind:
            self._complete(UploadOutcome.FAILED, 1, drive_error_text(kind))
        else:
            self._complete(UploadOutcome.CANCELLED, 1, "")

    def _handle_line(self, line: str) -> None:
        job = self._current
        line = line.rstrip()
        if job is None or not line.strip():
            return
        stats = parse_stats_line(line)
        if stats is not None:
            job.stats = stats
            if stats.percent is not None:
                job.percent = stats.percent
            self.job_progress.emit(job)
            return
        self._log(line)

    def _on_output(self) -> None:
        if self._process is None:
            return
        self._buffer += _decode(bytes(self._process.readAllStandardOutput()))
        self._buffer = self._buffer.replace("\r\n", "\n").replace("\r", "\n")
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            self._handle_line(line)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._complete_process(UploadOutcome.FAILED, -1, S.upload_failed_start)

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._on_output()
        if self._buffer:
            self._handle_line(self._buffer)
            self._buffer = ""
        crashed = exit_status != QProcess.ExitStatus.NormalExit
        outcome = classify_exit(exit_code, crashed=crashed and not self._stopping, cancelled=self._stopping)
        message = ""
        if outcome == UploadOutcome.FAILED:
            message = S.upload_failed_crash if crashed else exit_code_message(exit_code)
        self._complete_process(outcome, exit_code, message)

    def _complete_process(self, outcome: UploadOutcome, exit_code: int, message: str) -> None:
        if self._process is None or self._current is None:
            return
        proc, self._process = self._process, None
        proc.deleteLater()
        self._complete(outcome, exit_code, message)

    def _complete(self, outcome: UploadOutcome, exit_code: int, message: str) -> None:
        if self._current is None:
            return
        job, self._current = self._current, None
        job.state = outcome.value
        job.exit_code = exit_code
        job.message = message
        if outcome == UploadOutcome.OK:
            job.percent = 100
            self._log(S.upload_log_ok.format(title=job.title))
        elif outcome == UploadOutcome.CANCELLED:
            self._log(S.upload_log_cancelled.format(title=job.title))
        else:
            self._log(S.upload_log_failed.format(title=job.title, message=message))
        self.job_finished.emit(job)
        self.queue_changed.emit()
        self._stopping = False
        # 指定 self 為綁定物件：佇列物件被刪除時 Qt 會自動取消這次排程（PySide6 6.9 不會自動判斷）。
        QTimer.singleShot(0, self, self._start_next)


# ----------------------------------------------------------------------
# 狀態列
# ----------------------------------------------------------------------


class UploadStatusWidget(motion.Appears, QWidget):
    """狀態列右側：目前上傳的課程與進度，「日誌」「停止」按鈕。沒有上傳時隱藏。"""

    show_log_requested = Signal()

    def __init__(self, manager: UploadManager, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.label = label("", self, secondary=True)
        self.detail = label("", self, secondary=True)
        self.bar = ProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setFixedWidth(120)
        self.btn_log = button(S.upload_btn_log, self, small=True, on_click=self.show_log_requested.emit)
        self.btn_stop = button(S.upload_btn_stop, self, small=True, on_click=manager.stop_all)
        for w in (self.label, self.detail, self.bar, self.btn_log, self.btn_stop):
            lay.addWidget(w)
        manager.queue_changed.connect(self.refresh)
        manager.job_progress.connect(lambda _job: self.refresh())
        self.hide()

    def refresh(self) -> None:
        job = self._manager.current
        if job is None:
            self.hide()
            return
        index, total = self._manager.batch_position()
        text = S.upload_status_running.format(index=index, total=total, title=job.title)
        metrics = self.label.fontMetrics()
        self.label.setText(metrics.elidedText(text, Qt.TextElideMode.ElideRight, 260))
        self.detail.setText(stats_detail(job.stats, compact=True))
        self.label.setToolTip(f"{job.title}\n{job.source}\n→ {job.dest}")
        self.bar.setValue(job.percent)
        self.show()


# ----------------------------------------------------------------------
# 上傳前確認
# ----------------------------------------------------------------------


class UploadPlanDialog(WorkDialog):
    """列出每門課「本機資料夾 → 遠端目標」，可改遠端、試跑、預覽與複製指令，按「開始上傳」後交給背景佇列。"""

    help_topic = "cloud"

    def __init__(
        self,
        targets: list[tuple[Course, str]],
        *,
        exe: str,
        remote: str,
        extra_args: str = "",
        backfill: bool = True,
        parent=None,
    ) -> None:
        super().__init__(S.upload_title, parent)
        self._targets = targets
        self._exe = exe
        self._extra_args = extra_args
        self.setMinimumSize(640, 520)
        self.fit_to_screen(QSize(880, 780))

        card = FormCard(self)
        card.row(S.upload_exe_label, label(exe, card, secondary=True, wrap=True, selectable=True))
        self.remote_edit = line_edit(card, remote, S.settings_rclone_remote_placeholder)
        self.remote_edit.setAccessibleName(S.upload_remote_label.rstrip("：: "))
        self.remote_edit.textChanged.connect(self._schedule_refresh)
        self.lbl_remote_warn = Notice(card, Tone.CAUTION, S.upload_remote_invalid)
        card.row(S.upload_remote_label, vbox(self.remote_edit, self.lbl_remote_warn))
        if extra_args.strip():
            card.row(
                S.upload_extra_label, label(extra_args.strip(), card, secondary=True, wrap=True, selectable=True)
            )
        self.body.addWidget(card)

        self.table = Grid(self, [S.upload_col_course, S.upload_col_folder, S.upload_col_dest], stretch=(2,))
        self.table.setAccessibleName(S.upload_title)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setColumnWidth(0, 200)
        self.table.setColumnWidth(1, 280)
        for row, (course, folder) in enumerate(targets):
            self.table.set_text(row, 0, course.title, course.title)
            self.table.set_text(row, 1, folder, folder)
            self.table.set_text(row, 2, "")
        self.body.addWidget(self.table, 2)

        self.chk_dry_run = check(S.upload_dry_run, self)
        self.chk_dry_run.toggled.connect(self._schedule_refresh)
        self.chk_status = check(S.upload_update_status, self, checked=True)
        self.chk_backfill = check(S.upload_backfill, self, checked=backfill, tip=S.upload_backfill_tip)
        self.body.addLayout(vbox(self.chk_dry_run, self.chk_status, self.chk_backfill, spacing=2))

        self.btn_copy = button(S.upload_btn_copy_command, self, icon="copy", on_click=self.copy_commands)
        self.btn_copy.setAutoDefault(False)
        self.body.addLayout(hbox((label(S.upload_command_label, self), 1), self.btn_copy))
        self.command_view = MonoText(self, read_only=True)
        self.command_view.setAccessibleName(S.upload_command_label.rstrip("：: "))
        self.command_view.setMinimumHeight(72)
        self.command_view.setMaximumHeight(110)
        self.body.addWidget(self.command_view, 1)

        self.btn_start = button(S.upload_btn_start, self, style=ButtonStyle.Accent, on_click=self.accept)
        self.add_action(button(S.upload_btn_cancel, self, on_click=self.reject))
        self.add_action(self.btn_start, default=True)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(200)
        self._refresh_timer.timeout.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------
    @property
    def remote(self) -> str:
        return self.remote_edit.text().strip()

    @property
    def dry_run(self) -> bool:
        return self.chk_dry_run.isChecked()

    @property
    def update_status(self) -> bool:
        return self.chk_status.isChecked()

    @property
    def backfill(self) -> bool:
        return self.chk_backfill.isChecked()

    def _schedule_refresh(self, *_args) -> None:
        self._refresh_timer.start()

    def refresh(self) -> None:
        valid = is_valid_remote(self.remote)
        self.lbl_remote_warn.setVisible(not valid)
        lines: list[str] = []
        for row, (_course, folder) in enumerate(self._targets):
            dest = remote_target_for(self.remote, folder) if valid else ""
            self.table.set_text(row, 2, dest, dest)
            if valid:
                args = build_copy_args(folder, dest, self._extra_args, dry_run=self.dry_run, interactive=True)
                lines.append(format_command_line(self._exe, args))
        self.command_view.setPlainText("\n".join(lines))
        self.btn_start.setEnabled(valid and bool(self._targets))
        self.btn_copy.setEnabled(valid and bool(self._targets))
        self.btn_start.setText(S.upload_btn_dry_run if self.dry_run else S.upload_btn_start)

    def copy_commands(self) -> str:
        text = self.command_view.toPlainText()
        cb = QGuiApplication.clipboard()
        if cb is not None and text:
            cb.setText(text)
            self.btn_copy.setText(S.drawer_copied)
            QTimer.singleShot(1300, self.btn_copy, lambda: self.btn_copy.setText(S.upload_btn_copy_command))
        return text

    def build_jobs(self) -> list[UploadJob]:
        if not is_valid_remote(self.remote):
            return []
        extra = split_extra_args(self._extra_args)
        jobs: list[UploadJob] = []
        for course, folder in self._targets:
            # 已有 https 分享連結的不覆蓋：那通常是使用者自己貼的公開連結，比遠端路徑更有用
            backfill = self.backfill and not is_safe_https_url(course.archive_url.strip())
            jobs.append(
                UploadJob(
                    course_id=int(course.id or 0),
                    title=course.title,
                    source=folder,
                    dest=remote_target_for(self.remote, folder),
                    exe=self._exe,
                    extra_args=extra,
                    dry_run=self.dry_run,
                    backfill=backfill,
                    update_status=self.update_status,
                )
            )
        return jobs


# ----------------------------------------------------------------------
# 日誌視窗
# ----------------------------------------------------------------------


class UploadLogDialog(WorkDialog):
    """非強制回應的視窗：佇列狀態、目前進度與 rclone 輸出。關掉只是隱藏，上傳繼續在背景進行。"""

    help_topic = "cloud"

    def __init__(self, manager: UploadManager, parent=None) -> None:
        super().__init__(S.upload_log_title, parent)
        self._manager = manager
        self.setModal(False)
        self.setMinimumSize(600, 440)
        self.fit_to_screen(QSize(880, 700))

        self.table = Grid(
            self, [S.upload_col_course, S.upload_col_dest, S.upload_col_state], stretch=(1,), empty=S.upload_idle
        )
        self.table.setAccessibleName(S.upload_log_title)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setColumnWidth(0, 240)
        self.table.setColumnWidth(2, 130)
        self.table.setMinimumHeight(150)
        self.body.addWidget(self.table, 2)

        self.lbl_current = label("", self, secondary=True, wrap=True)
        self.body.addWidget(self.lbl_current)
        self.progress = ProgressLine(self)
        self.body.addWidget(self.progress)

        self.log_view = MonoText(self, read_only=True, max_lines=LOG_MAX_LINES)
        self.log_view.setAccessibleName(S.upload_btn_log)
        self.log_view.setPlainText("\n".join(manager.log_lines))
        self.body.addWidget(self.log_view, 3)

        self.btn_stop = button(S.upload_btn_stop_all, self, on_click=manager.stop_all)
        self.btn_clear = button(S.upload_btn_clear_finished, self, on_click=manager.clear_finished)
        self.btn_copy_log = button(S.upload_btn_copy_log, self, icon="copy", on_click=self._copy_log)
        self.add_side_action(self.btn_stop)
        self.add_side_action(self.btn_clear)
        self.add_action(self.btn_copy_log)
        self.add_action(button(S.upload_btn_close, self, on_click=self.hide))

        manager.queue_changed.connect(self.refresh)
        manager.job_progress.connect(self._on_progress)
        manager.log_line.connect(self.log_view.appendPlainText)
        self.refresh()

    def refresh(self) -> None:
        jobs = self._manager.jobs
        self.table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            self.table.set_text(row, 0, job.title, job.title)
            self.table.set_text(row, 1, job.dest, job.dest)
            self.table.set_text(row, 2, job.state_label(), job.message)
        self.btn_stop.setEnabled(self._manager.is_busy())
        self.btn_clear.setEnabled(any(j.finished for j in jobs))
        self._update_current()

    def _on_progress(self, job: UploadJob) -> None:
        if job in self._manager.jobs:
            row = self._manager.jobs.index(job)
            item = self.table.item(row, 2)
            if item is not None:
                item.setText(job.state_label())
        self._update_current()

    def _update_current(self) -> None:
        job = self._manager.current
        self.lbl_current.setVisible(job is not None)
        self.progress.setVisible(job is not None)
        if job is None:
            return
        detail = stats_detail(job.stats)
        self.lbl_current.setText(f"{job.title}\n{job.source}  →  {job.dest}" + (f"\n{detail}" if detail else ""))
        self.progress.setValue(job.percent)

    def _copy_log(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self.log_view.toPlainText())


# ----------------------------------------------------------------------
# 沒裝 rclone
# ----------------------------------------------------------------------

RCLONE_MISSING_OPEN_SETTINGS = "settings"
RCLONE_MISSING_OPEN_DOWNLOAD = "download"


def show_rclone_missing(parent: QWidget | None) -> str:
    """友善提示沒找到 rclone；回傳使用者選的後續動作（開設定／開下載頁／空字串）。"""
    choice = choose(
        parent,
        S.rclone_missing_title,
        S.rclone_missing_msg,
        S.rclone_missing_open_download,
        S.rclone_missing_open_settings,
    )
    if choice == PRIMARY:
        QDesktopServices.openUrl(QUrl(RCLONE_DOWNLOAD_URL))
        return RCLONE_MISSING_OPEN_DOWNLOAD
    if choice == SECONDARY:
        return RCLONE_MISSING_OPEN_SETTINGS
    return ""
