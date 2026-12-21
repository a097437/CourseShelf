"""備份匯入模式選擇對話框、設定對話框與版本更新升級對話框。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QProcess, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from courseshelf import __version__
from courseshelf.extractors import detect_extractors
from courseshelf.i18n import DEFAULT_LANGUAGE, LANGUAGE_CHOICES, S, normalize_language
from courseshelf.naming import DEFAULT_FOLDER_TEMPLATE
from courseshelf import rclone as rclone_mod
from courseshelf.rclone import detect_rclone, is_valid_remote, parse_listremotes, remote_name
from courseshelf.models import ThemeMode, UpdateCheckResult
from courseshelf.ui.theme import ThemeManager
from courseshelf.updater import GITHUB_RELEASES_PAGE_URL, download_update_installer


class BackupImportModeDialog(QDialog):
    """詢問使用者要以「合併」還是「全部取代」方式匯入備份檔。"""

    def __init__(self, zip_filename: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(S.import_mode_title)
        self.setMinimumWidth(460)
        self._selected_mode = "merge"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        prompt = QLabel(S.import_mode_prompt.format(filename=zip_filename), self)
        prompt.setWordWrap(True)
        layout.addWidget(prompt)

        self.radio_merge = QRadioButton(S.import_mode_merge_label, self)
        self.radio_merge.setChecked(True)
        merge_desc = QLabel(S.import_mode_merge_desc, self)
        merge_desc.setObjectName("SecondaryLabel")
        merge_desc.setWordWrap(True)
        merge_desc.setContentsMargins(24, 0, 0, 6)

        self.radio_replace = QRadioButton(S.import_mode_replace_label, self)
        replace_desc = QLabel(S.import_mode_replace_desc, self)
        replace_desc.setObjectName("SecondaryLabel")
        replace_desc.setWordWrap(True)
        replace_desc.setContentsMargins(24, 0, 0, 6)

        layout.addWidget(self.radio_merge)
        layout.addWidget(merge_desc)
        layout.addWidget(self.radio_replace)
        layout.addWidget(replace_desc)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_cancel = QPushButton(S.import_btn_cancel, self)
        btn_ok = QPushButton(S.import_btn_confirm, self)
        btn_ok.setObjectName("PrimaryButton")
        btn_ok.setDefault(True)

        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_confirm)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    @property
    def selected_mode(self) -> str:
        return self._selected_mode

    def _on_confirm(self) -> None:
        self._selected_mode = "replace" if self.radio_replace.isChecked() else "merge"
        self.accept()


class SettingsDialog(QDialog):
    """設定對話框：顯示資料存放與備份位置、切換外觀主題與管理自動檢查新版本。"""

    def __init__(
        self,
        data_dir: Path,
        theme_manager: ThemeManager,
        *,
        auto_check_updates: bool = True,
        on_check_update_callback: Callable[[], None] | None = None,
        folder_name_template: str = "",
        extractor_path: str = "",
        rclone_path: str = "",
        rclone_remote: str = "",
        rclone_extra_args: str = "",
        language: str = DEFAULT_LANGUAGE,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._data_dir = Path(data_dir)
        self._rclone_probe: QProcess | None = None
        self._backups_dir = self._data_dir / "backups"
        self._theme_manager = theme_manager
        self._on_check_update_callback = on_check_update_callback

        self.setWindowTitle(S.settings_title)
        self.setMinimumWidth(560)

        # 設定項目放在可捲動區域：螢幕較矮的筆電也看得到底部的按鈕
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 16)
        outer.setSpacing(10)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(self.scroll)
        content.setObjectName("SettingsContent")
        root = QVBoxLayout(content)
        root.setContentsMargins(20, 18, 20, 4)
        root.setSpacing(14)

        # 1. 資料存放位置與更新保護
        data_group = QGroupBox(S.settings_data_group, self)
        data_layout = QVBoxLayout(data_group)
        data_layout.setSpacing(8)

        desc = QLabel(S.settings_data_desc, data_group)
        desc.setObjectName("SecondaryLabel")
        desc.setWordWrap(True)
        data_layout.addWidget(desc)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.path_edit = QLineEdit(str(self._data_dir), data_group)
        self.path_edit.setReadOnly(True)
        self.btn_open_dir = QPushButton(S.settings_btn_open_folder, data_group)
        self.btn_open_dir.clicked.connect(self._open_data_folder)
        self.btn_open_backups = QPushButton(S.settings_btn_open_backups, data_group)
        self.btn_open_backups.clicked.connect(self._open_backups_folder)
        path_row.addWidget(self.path_edit, stretch=1)
        path_row.addWidget(self.btn_open_dir)
        path_row.addWidget(self.btn_open_backups)
        data_layout.addLayout(path_row)

        root.addWidget(data_group)

        # 2. 外觀主題
        appearance_group = QGroupBox(S.settings_appearance_group, self)
        app_form = QFormLayout(appearance_group)
        app_form.setContentsMargins(14, 14, 14, 14)

        self.theme_combo = QComboBox(appearance_group)
        self.theme_combo.addItem(S.settings_theme_system, ThemeMode.SYSTEM.value)
        self.theme_combo.addItem(S.settings_theme_light, ThemeMode.LIGHT.value)
        self.theme_combo.addItem(S.settings_theme_dark, ThemeMode.DARK.value)

        current_idx = self.theme_combo.findData(self._theme_manager.mode.value)
        if current_idx >= 0:
            self.theme_combo.setCurrentIndex(current_idx)

        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        app_form.addRow(S.settings_theme_label, self.theme_combo)

        self.language_combo = QComboBox(appearance_group)
        for code, name in LANGUAGE_CHOICES:
            self.language_combo.addItem(name, code)
        lang_idx = self.language_combo.findData(normalize_language(language))
        self.language_combo.setCurrentIndex(max(lang_idx, 0))
        self._initial_language = self.language
        self.lbl_language_note = QLabel(S.settings_language_restart, appearance_group)
        self.lbl_language_note.setObjectName("SecondaryLabel")
        self.lbl_language_note.setWordWrap(True)
        app_form.addRow(S.settings_language_label, self.language_combo)
        app_form.addRow("", self.lbl_language_note)

        root.addWidget(appearance_group)

        # 3. 版本與自動更新檢查
        update_group = QGroupBox(S.settings_update_group, self)
        upd_layout = QVBoxLayout(update_group)
        upd_layout.setContentsMargins(14, 12, 14, 12)
        upd_layout.setSpacing(8)

        ver_row = QHBoxLayout()
        lbl_ver = QLabel(S.settings_current_version_label.format(version=__version__), update_group)
        ver_row.addWidget(lbl_ver)
        ver_row.addStretch(1)

        self.btn_check_update_now = QPushButton(S.settings_btn_check_now, update_group)
        self.btn_check_update_now.clicked.connect(self._on_check_now_clicked)
        ver_row.addWidget(self.btn_check_update_now)
        upd_layout.addLayout(ver_row)

        self.chk_auto_update = QCheckBox(S.settings_auto_check_checkbox, update_group)
        self.chk_auto_update.setChecked(auto_check_updates)
        upd_layout.addWidget(self.chk_auto_update)

        root.addWidget(update_group)

        # 4. 本機資料夾工具
        folder_group = QGroupBox(S.settings_folder_group, self)
        folder_form = QFormLayout(folder_group)
        folder_form.setContentsMargins(14, 14, 14, 14)
        self.template_edit = QLineEdit(folder_name_template, folder_group)
        self.template_edit.setPlaceholderText(DEFAULT_FOLDER_TEMPLATE)
        folder_form.addRow(S.settings_template_label, self.template_edit)
        tool_row = QHBoxLayout()
        self.extractor_edit = QLineEdit(extractor_path, folder_group)
        self.extractor_edit.setPlaceholderText(S.settings_extractor_auto)
        self.extractor_edit.setClearButtonEnabled(True)
        btn_browse = QPushButton(S.settings_extractor_browse, folder_group)
        btn_browse.clicked.connect(self._browse_extractor)
        tool_row.addWidget(self.extractor_edit, stretch=1)
        tool_row.addWidget(btn_browse)
        folder_form.addRow(S.settings_extractor_label, tool_row)
        self.lbl_extractor = QLabel(folder_group)
        self.lbl_extractor.setObjectName("SecondaryLabel")
        self.lbl_extractor.setWordWrap(True)
        folder_form.addRow("", self.lbl_extractor)
        self.extractor_edit.editingFinished.connect(self._refresh_extractor_label)
        self._refresh_extractor_label()
        root.addWidget(folder_group)

        # 5. Rclone 雲端上傳
        rclone_group = QGroupBox(S.settings_rclone_group, self)
        rclone_form = QFormLayout(rclone_group)
        rclone_form.setContentsMargins(14, 14, 14, 14)
        rclone_row = QHBoxLayout()
        self.rclone_edit = QLineEdit(rclone_path, rclone_group)
        self.rclone_edit.setPlaceholderText(S.settings_rclone_auto)
        self.rclone_edit.setClearButtonEnabled(True)
        btn_rclone_browse = QPushButton(S.settings_extractor_browse, rclone_group)
        btn_rclone_browse.clicked.connect(self._browse_rclone)
        rclone_row.addWidget(self.rclone_edit, stretch=1)
        rclone_row.addWidget(btn_rclone_browse)
        rclone_form.addRow(S.settings_rclone_path_label, rclone_row)
        self.lbl_rclone = QLabel(rclone_group)
        self.lbl_rclone.setObjectName("SecondaryLabel")
        self.lbl_rclone.setWordWrap(True)
        rclone_form.addRow("", self.lbl_rclone)
        remote_row = QHBoxLayout()
        self.remote_edit = QLineEdit(rclone_remote, rclone_group)
        self.remote_edit.setPlaceholderText(S.settings_rclone_remote_placeholder)
        self.btn_rclone_test = QPushButton(S.settings_rclone_test, rclone_group)
        self.btn_rclone_test.clicked.connect(self.check_rclone_remotes)
        remote_row.addWidget(self.remote_edit, stretch=1)
        remote_row.addWidget(self.btn_rclone_test)
        rclone_form.addRow(S.settings_rclone_remote_label, remote_row)
        self.rclone_args_edit = QLineEdit(rclone_extra_args, rclone_group)
        self.rclone_args_edit.setPlaceholderText(S.settings_rclone_args_placeholder)
        rclone_form.addRow(S.settings_rclone_args_label, self.rclone_args_edit)
        self.lbl_rclone_check = QLabel(S.settings_rclone_hint, rclone_group)
        self.lbl_rclone_check.setObjectName("SecondaryLabel")
        self.lbl_rclone_check.setWordWrap(True)
        rclone_form.addRow("", self.lbl_rclone_check)
        self.rclone_edit.editingFinished.connect(self._refresh_rclone_label)
        self.remote_edit.editingFinished.connect(self._validate_remote)
        self._refresh_rclone_label()
        root.addWidget(rclone_group)

        # 關閉按鈕
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_close = QPushButton(S.settings_btn_close, self)
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        btn_row.setContentsMargins(20, 0, 20, 0)
        root.addStretch(1)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, stretch=1)
        outer.addLayout(btn_row)
        self._fit_to_screen(content)

    def _fit_to_screen(self, content: QWidget) -> None:
        hint = content.sizeHint()
        screen = self.screen() or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().height() if screen is not None else 900
        height = min(hint.height() + 70, int(avail * 0.88))
        self.resize(max(self.minimumWidth(), hint.width() + 24), height)

    @property
    def auto_check_updates(self) -> bool:
        return self.chk_auto_update.isChecked()

    @property
    def folder_name_template(self) -> str:
        text = self.template_edit.text().strip()
        return "" if text == DEFAULT_FOLDER_TEMPLATE else text

    @property
    def extractor_path(self) -> str:
        return self.extractor_edit.text().strip()

    @property
    def language(self) -> str:
        return normalize_language(self.language_combo.currentData())

    @property
    def language_changed(self) -> bool:
        return self.language != self._initial_language

    @property
    def rclone_path(self) -> str:
        return self.rclone_edit.text().strip().strip('"')

    @property
    def rclone_remote(self) -> str:
        return self.remote_edit.text().strip()

    @property
    def rclone_extra_args(self) -> str:
        return self.rclone_args_edit.text().strip()

    def _browse_rclone(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, S.settings_rclone_path_label, "", S.settings_rclone_filter)
        if path:
            self.rclone_edit.setText(str(Path(path)))
            self._refresh_rclone_label()

    def _refresh_rclone_label(self) -> str:
        exe = detect_rclone(self.rclone_path)
        self.lbl_rclone.setText(S.settings_rclone_found.format(path=exe) if exe else S.settings_rclone_missing)
        self.btn_rclone_test.setEnabled(bool(exe))
        return exe

    def _set_rclone_check(self, text: str, *, warn: bool = False) -> None:
        self.lbl_rclone_check.setText(text)
        self.lbl_rclone_check.setObjectName("DrawerWarn" if warn else "SecondaryLabel")
        self.lbl_rclone_check.style().unpolish(self.lbl_rclone_check)
        self.lbl_rclone_check.style().polish(self.lbl_rclone_check)

    def _validate_remote(self) -> bool:
        remote = self.rclone_remote
        if remote and not is_valid_remote(remote):
            self._set_rclone_check(S.settings_rclone_remote_invalid, warn=True)
            return False
        self._set_rclone_check(S.settings_rclone_hint)
        return True

    def check_rclone_remotes(self) -> None:
        """在背景執行 rclone listremotes，列出已設定的遠端，並檢查填的遠端名稱存不存在。"""
        exe = self._refresh_rclone_label()
        if not exe or self._rclone_probe is not None:
            return
        program, prefix = rclone_mod.rclone_invocation(exe)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.finished.connect(lambda code, status: self._on_rclone_probe_finished(proc, code, status))
        proc.errorOccurred.connect(lambda err: self._on_rclone_probe_error(proc, err))
        self._rclone_probe = proc
        self.btn_rclone_test.setEnabled(False)
        self._set_rclone_check(S.settings_rclone_testing)
        # --ask-password=false：設定檔有加密時直接失敗，不會卡著等輸入
        proc.start(program, [*prefix, "listremotes", "--ask-password=false"])
        proc.closeWriteChannel()
        QTimer.singleShot(15000, proc, lambda: proc.kill() if self._rclone_probe is proc else None)

    def _on_rclone_probe_error(self, proc: QProcess, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and self._rclone_probe is proc:
            self._rclone_probe = None
            self.btn_rclone_test.setEnabled(True)
            self._set_rclone_check(S.settings_rclone_test_failed.format(error=proc.errorString()), warn=True)
            proc.deleteLater()

    def _on_rclone_probe_finished(self, proc: QProcess, code: int, status: QProcess.ExitStatus) -> None:
        if self._rclone_probe is not proc:
            return
        self._rclone_probe = None
        self.btn_rclone_test.setEnabled(True)
        out = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        err = bytes(proc.readAllStandardError()).decode("utf-8", errors="replace").strip()
        proc.deleteLater()
        if status != QProcess.ExitStatus.NormalExit or code != 0:
            detail = err.splitlines()[-1] if err else f"exit {code}"
            self._set_rclone_check(S.settings_rclone_test_failed.format(error=detail), warn=True)
            return
        names = parse_listremotes(out)
        if not names:
            self._set_rclone_check(S.settings_rclone_no_remotes, warn=True)
            return
        text = S.settings_rclone_remotes.format(names="、".join(names))
        wanted = remote_name(self.rclone_remote)
        if self.rclone_remote and not is_valid_remote(self.rclone_remote):
            self._set_rclone_check(text + "\n" + S.settings_rclone_remote_invalid, warn=True)
        elif wanted and wanted not in names:
            self._set_rclone_check(text + "\n" + S.settings_rclone_remote_not_found.format(name=wanted), warn=True)
        else:
            self._set_rclone_check(text)

    def done(self, result: int) -> None:  # noqa: D401
        if self._rclone_probe is not None:
            probe, self._rclone_probe = self._rclone_probe, None
            probe.kill()
            probe.waitForFinished(1000)
        super().done(result)

    def _browse_extractor(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, S.settings_extractor_label, "", S.settings_extractor_filter)
        if path:
            self.extractor_edit.setText(str(Path(path)))
            self._refresh_extractor_label()

    def _refresh_extractor_label(self) -> None:
        found = detect_extractors(custom_path=self.extractor_path)
        if found:
            self.lbl_extractor.setText(S.settings_extractor_found.format(name=found[0].display_name, path=found[0].exe))
        else:
            self.lbl_extractor.setText(S.settings_extractor_missing)

    def _open_data_folder(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_dir)))

    def _open_backups_folder(self) -> None:
        self._backups_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._backups_dir)))

    def _on_theme_changed(self) -> None:
        raw_val = self.theme_combo.currentData()
        try:
            mode = ThemeMode(raw_val)
        except ValueError:
            mode = ThemeMode.SYSTEM
        self._theme_manager.set_theme_mode(mode)

    def _on_check_now_clicked(self) -> None:
        if self._on_check_update_callback is not None:
            self.accept()
            self._on_check_update_callback()


class _UpdateDownloadThread(QThread):
    """在背景執行緒下載並校驗新版安裝程式，即時回報進度。"""

    progress_changed = Signal(int, int)
    download_finished = Signal(str, str)  # (installer_path, error_message)

    def __init__(
        self,
        update_info: UpdateCheckResult,
        download_fn: Callable[..., Path],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._update_info = update_info
        self._download_fn = download_fn

    def run(self) -> None:
        try:
            saved_path = self._download_fn(
                self._update_info,
                progress_callback=lambda done, total: self.progress_changed.emit(done, total),
            )
            self.download_finished.emit(str(saved_path), "")
        except Exception as exc:
            self.download_finished.emit("", str(exc))


class UpdateDialog(QDialog):
    """顯示最新版本資訊、更新日誌、資料安全保護說明與一鍵下載安裝流程。"""

    def __init__(
        self,
        update_info: UpdateCheckResult,
        *,
        pre_update_backup_fn: Callable[[], Path | None] | None = None,
        download_fn: Callable[..., Path] = download_update_installer,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.update_info = update_info
        self._pre_update_backup_fn = pre_update_backup_fn
        self._download_fn = download_fn
        self._download_thread: _UpdateDownloadThread | None = None
        self.downloaded_installer_path: Path | None = None
        self.created_backup_path: Path | None = None

        self.setWindowTitle(S.update_dialog_title.format(latest=update_info.latest_version))
        self.setMinimumWidth(560)
        self.setMinimumHeight(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        header = QLabel(S.update_dialog_header, self)
        h_font = QFont(header.font())
        h_font.setPointSize(13)
        h_font.setBold(True)
        header.setFont(h_font)
        root.addWidget(header)

        versions_lbl = QLabel(
            S.update_dialog_versions.format(
                current=update_info.current_version,
                latest=update_info.latest_version,
            ),
            self,
        )
        versions_lbl.setObjectName("SecondaryLabel")
        root.addWidget(versions_lbl)

        # 資料安全保護提示框
        safety_box = QFrame(self)
        safety_box.setObjectName("SafetyNoteBox")
        safety_layout = QVBoxLayout(safety_box)
        safety_layout.setContentsMargins(12, 10, 12, 10)
        safety_lbl = QLabel(S.update_dialog_safety_note, safety_box)
        safety_lbl.setObjectName("UpdateBannerText")
        safety_lbl.setWordWrap(True)
        safety_layout.addWidget(safety_lbl)
        root.addWidget(safety_box)

        notes_lbl = QLabel(S.update_dialog_notes_label, self)
        root.addWidget(notes_lbl)

        self.notes_view = QPlainTextEdit(self)
        self.notes_view.setReadOnly(True)
        self.notes_view.setPlainText(
            update_info.release_notes.strip() or S.update_dialog_notes_empty
        )
        root.addWidget(self.notes_view, stretch=1)

        # 下載進度區（點擊一鍵更新後顯示）
        self.progress_label = QLabel("", self)
        self.progress_label.setObjectName("SecondaryLabel")
        self.progress_label.setVisible(False)
        root.addWidget(self.progress_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        root.addWidget(self.progress_bar)

        # 下方按鈕列
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_open_release = QPushButton(S.update_btn_open_release, self)
        self.btn_open_release.clicked.connect(self._open_release_page)
        btn_row.addWidget(self.btn_open_release)

        btn_row.addStretch(1)

        self.btn_later = QPushButton(S.update_btn_later, self)
        self.btn_later.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_later)

        self.btn_install_now = QPushButton(S.update_btn_install_now, self)
        self.btn_install_now.setObjectName("PrimaryButton")
        self.btn_install_now.setDefault(True)
        self.btn_install_now.setEnabled(bool(update_info.installer_url.strip()))
        self.btn_install_now.clicked.connect(self.start_download_and_install)
        btn_row.addWidget(self.btn_install_now)

        root.addLayout(btn_row)

    def _open_release_page(self) -> None:
        url = self.update_info.release_url.strip() or GITHUB_RELEASES_PAGE_URL
        QDesktopServices.openUrl(QUrl(url))

    def start_download_and_install(self) -> None:
        if self._download_thread is not None and self._download_thread.isRunning():
            return

        self.btn_install_now.setEnabled(False)
        self.btn_later.setEnabled(False)
        self.progress_label.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setText(S.update_progress_backup)

        # 1. 先在主執行緒對開啟中的資料庫與圖片目錄建立完整保險備份
        if self._pre_update_backup_fn is not None:
            try:
                self.created_backup_path = self._pre_update_backup_fn()
            except Exception:
                self.created_backup_path = None

        # 2. 啟動背景下載與安全雜湊校驗
        self.progress_label.setText(
            S.update_progress_downloading_unknown.format(downloaded_mb=0.0)
        )
        thread = _UpdateDownloadThread(
            self.update_info,
            self._download_fn,
            parent=self,
        )
        thread.progress_changed.connect(self._on_download_progress)
        thread.download_finished.connect(self._on_download_finished)
        self._download_thread = thread
        thread.start()

    def _on_download_progress(self, downloaded_bytes: int, total_bytes: int) -> None:
        dl_mb = downloaded_bytes / (1024 * 1024)
        if total_bytes > 0:
            total_mb = total_bytes / (1024 * 1024)
            pct = min(100, max(0, int(downloaded_bytes * 100 / total_bytes)))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.progress_label.setText(
                S.update_progress_downloading.format(
                    percent=pct,
                    downloaded_mb=dl_mb,
                    total_mb=total_mb,
                )
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_label.setText(
                S.update_progress_downloading_unknown.format(downloaded_mb=dl_mb)
            )

    def _on_download_finished(self, installer_path_str: str, error_msg: str) -> None:
        if installer_path_str and not error_msg:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100)
            self.progress_label.setText(S.update_progress_launching)
            self.downloaded_installer_path = Path(installer_path_str)
            self.accept()
            return

        self.btn_install_now.setEnabled(bool(self.update_info.installer_url.strip()))
        self.btn_later.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        reply = QMessageBox.warning(
            self,
            S.update_download_failed_title,
            S.update_download_failed_msg.format(error=error_msg or "Unknown error"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._open_release_page()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._download_thread is not None and self._download_thread.isRunning():
            event.ignore()
            return
        super().closeEvent(event)
