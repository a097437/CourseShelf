"""備份匯入模式選擇對話框、設定對話框與版本更新升級對話框。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import fluentqt as fluent
from PySide6.QtCore import QEvent, QProcess, QSignalBlocker, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from courseshelf import __version__, autostart
from courseshelf.extractors import detect_extractors
from courseshelf.i18n import DEFAULT_LANGUAGE, LANGUAGE_CHOICES, S, normalize_language
from courseshelf.naming import DEFAULT_FOLDER_TEMPLATE
from courseshelf import rclone as rclone_mod
from courseshelf.rclone import detect_rclone, is_valid_remote, parse_listremotes, remote_name
from courseshelf.models import (
    AnimationMode, ColorFamily, ThemeMode, UpdateCheckResult, WindowMaterial, format_size_bytes,
)
from courseshelf.ui import motion
from courseshelf.ui.category_pages import CategoryPages
from courseshelf.ui.fluent import (
    ButtonStyle,
    MarkdownText,
    Notice,
    ProgressLine,
    RadioButton,
    Role,
    ToggleSwitch,
    button,
    combo,
    label,
    line_edit,
)
from courseshelf.ui.form_widgets import hbox
from courseshelf.ui.glass_plate import switch_transparency, transparency_paused, transparency_switched_on
from courseshelf.ui.icons import make_icon
from courseshelf.ui.messages import confirm
from courseshelf.ui.theme import ThemeColors, ThemeManager, Tone, family_accent, glass_supported
from courseshelf.ui.work_dialog import WorkDialog
from courseshelf.ui.cloud_drive import DriveController
from courseshelf.updater import GITHUB_RELEASES_PAGE_URL, download_update_installer, notes_for_language


class BackupImportModeDialog(WorkDialog):
    """詢問使用者要以「合併」還是「全部取代」方式匯入備份檔。"""

    help_topic = "safe"

    def __init__(self, zip_filename: str, parent=None) -> None:
        super().__init__(S.import_mode_title, parent)
        self.setMinimumWidth(500)
        self._selected_mode = "merge"

        self.body.addWidget(label(S.import_mode_prompt.format(filename=zip_filename), self, wrap=True))
        self.radio_merge = self._option(S.import_mode_merge_label, S.import_mode_merge_desc)
        self.radio_replace = self._option(S.import_mode_replace_label, S.import_mode_replace_desc)
        # 兩個選項在不同的卡片裡，要放進同一組才會互斥
        self._group = QButtonGroup(self)
        self._group.addButton(self.radio_merge)
        self._group.addButton(self.radio_replace)
        self.radio_merge.setChecked(True)
        self.body.addStretch(1)

        self.add_action(button(S.import_btn_cancel, self, on_click=self.reject))
        self.add_action(
            button(S.import_btn_confirm, self, style=ButtonStyle.Accent, on_click=self._on_confirm), default=True
        )

    def _option(self, title: str, description: str) -> fluent.RadioButton:
        card = fluent.Card(self)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(4)
        radio = RadioButton(title, card)
        radio.setAccessibleDescription(description)
        lay.addWidget(radio)
        note = label(description, card, Role.Caption, secondary=True, wrap=True)
        note.setContentsMargins(32, 0, 0, 0)
        lay.addWidget(note)
        self.body.addWidget(card)
        return radio

    @property
    def selected_mode(self) -> str:
        return self._selected_mode

    def _on_confirm(self) -> None:
        self._selected_mode = "replace" if self.radio_replace.isChecked() else "merge"
        self.accept()


class _Card(fluent.SettingCard):
    """設定卡片；換說明文字時漸漸變化。"""

    def setDescription(self, text: str) -> None:  # noqa: N802
        if text != self.description():
            motion.changing(self)
        super().setDescription(text)


class _WideRow(QWidget):
    """設定卡片的操作區只給到建議寬度，回報一個很大的寬度才會撐滿整張卡片。"""

    def __init__(self, *items: QWidget | tuple[QWidget, int]) -> None:
        super().__init__()
        self.setLayout(hbox(*items))

    def sizeHint(self) -> QSize:
        return QSize(4000, super().sizeHint().height())


class SettingsDialog(WorkDialog):
    """設定對話框：左邊選分類，右邊顯示該分類的設定。`page` 是一開始顯示的分類。"""

    PAGE_GENERAL = "general"
    PAGE_APPEARANCE = "appearance"
    PAGE_FOLDER = "folder"
    PAGE_CLOUD = "cloud"
    PAGE_ABOUT = "about"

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
        drive: DriveController | None = None,
        animation_mode: AnimationMode = AnimationMode.ON,
        page: str = PAGE_GENERAL,
        parent=None,
    ) -> None:
        super().__init__(S.settings_title, parent)
        self._animation_mode = animation_mode
        self._data_dir = Path(data_dir)
        self._rclone_probe: QProcess | None = None
        self._backups_dir = self._data_dir / "backups"
        self._theme_manager = theme_manager
        self._on_check_update_callback = on_check_update_callback
        self._drive = drive if drive is not None and drive.available else None
        self.setMinimumWidth(720)

        self.pages = CategoryPages(self, S.settings_nav_name)
        self.nav = self.pages.nav
        self.nav.setFixedWidth(190)
        self._build_general_page(language)
        self._build_appearance_page()
        self._build_folder_page(folder_name_template, extractor_path)
        self._build_rclone_page(rclone_path, rclone_remote, rclone_extra_args)
        self._build_about_page(auto_check_updates)
        for i in range(self.pages.count()):
            self.pages.widget(i).widget().layout().addStretch(1)  # 多的高度留在下面，不要把卡片拉高
        self.pages.show_page(page)

        columns = QHBoxLayout()
        columns.setSpacing(4)
        columns.addWidget(self.nav, 0, Qt.AlignmentFlag.AlignTop)
        columns.addWidget(self.pages, 1)
        self.body.setContentsMargins(12, 12, 0, 0)
        self.body.addLayout(columns)

        self.add_action(
            button(S.settings_btn_close, self, style=ButtonStyle.Accent, on_click=self.accept), default=True
        )
        self.fit_to_screen(QSize(880, 620))

    @property
    def help_topic(self) -> str:
        """說明翻到和目前這一頁有關的主題。"""
        page = self.nav.key(self.pages.currentIndex())
        return {self.PAGE_FOLDER: "files", self.PAGE_CLOUD: "cloud"}.get(page, "look")

    # ---- 各頁設定 ----
    def _card(
        self, page: QWidget, icon: str, title: str, description: str, action: QWidget, *, wide: bool = False
    ) -> fluent.SettingCard:
        """`wide=True` 把操作區放在說明下方並撐滿寬度，給路徑這類要較長空間的欄位。"""
        card = _Card(icon, title, description, page)
        mode = fluent.SettingCard.LayoutMode
        card.setLayoutMode(mode.Stacked if wide else mode.Inline)
        card.setActionWidget(action)
        field = action.findChild(QLineEdit) if isinstance(action, _WideRow) else action
        if field is not None and not isinstance(field, fluent.Button):
            field.setAccessibleName(title)
            field.setAccessibleDescription(description)
        # 預設固定成單行說明的高度，說明換行時會被切掉；改成依實際寬度決定高度
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        card.setSizePolicy(policy)
        page.layout().addWidget(card)
        return card

    def _build_general_page(self, language: str) -> None:
        page = self.pages.add_page(self.PAGE_GENERAL, S.settings_general_group, "options")
        self.language_combo = combo(page, [(name, code) for code, name in LANGUAGE_CHOICES])
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(normalize_language(language))))
        self._initial_language = self.language
        self._card(
            page, fluent.Icons.World, S.settings_language_label, S.settings_language_restart, self.language_combo
        )
        self.language_combo.setMinimumWidth(220)

        can_autostart = autostart.available()
        self.switch_autostart = ToggleSwitch(page)
        self.switch_autostart.setIsOn(can_autostart and autostart.is_enabled())
        self.switch_autostart.setEnabled(can_autostart)
        self.switch_autostart.toggled.connect(self._set_autostart)
        note = S.settings_autostart_desc if can_autostart else S.settings_autostart_unavailable
        self.card_autostart = self._card(
            page, fluent.Icons.Power, S.settings_autostart_label, note, self.switch_autostart
        )

        self.path_edit = line_edit(page, str(self._data_dir))
        self.path_edit.setReadOnly(True)
        self.path_edit.setCursorPosition(0)
        self.btn_open_dir = button(S.settings_btn_open_folder, page, on_click=self._open_data_folder)
        self.btn_open_backups = button(S.settings_btn_open_backups, page, on_click=self._open_backups_folder)
        row = _WideRow((self.path_edit, 1), self.btn_open_dir, self.btn_open_backups)
        self._card(page, fluent.Icons.Folder, S.settings_data_title, S.settings_data_desc, row, wide=True)

    def _build_appearance_page(self) -> None:
        page = self.pages.add_page(self.PAGE_APPEARANCE, S.settings_appearance_group, "color")
        self.theme_combo = combo(
            page,
            [
                (S.settings_theme_system, ThemeMode.SYSTEM.value),
                (S.settings_theme_light, ThemeMode.LIGHT.value),
                (S.settings_theme_dark, ThemeMode.DARK.value),
                (S.settings_theme_high_contrast, ThemeMode.HIGH_CONTRAST.value),
            ],
        )
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self._theme_manager.mode.value)))
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self._card(page, fluent.Icons.Brightness, S.settings_theme_label, "", self.theme_combo)

        self.family_combo = combo(page)
        for family, name in (
            (ColorFamily.DEFAULT, S.settings_family_default),
            (ColorFamily.MORANDI_BLUE, S.settings_family_morandi_blue),
            (ColorFamily.MORANDI_SAGE, S.settings_family_morandi_sage),
            (ColorFamily.MORANDI_ROSE, S.settings_family_morandi_rose),
            (ColorFamily.MORANDI_MAUVE, S.settings_family_morandi_mauve),
            (ColorFamily.MORANDI_OAT, S.settings_family_morandi_oat),
        ):
            self.family_combo.addItem(make_icon("swatch", family_accent(family)), name, family.value)
        self.family_combo.setCurrentIndex(self.family_combo.findData(self._theme_manager.family.value))
        self.family_combo.currentIndexChanged.connect(self._on_family_changed)
        self.card_family = self._card(page, fluent.Icons.Color, S.settings_family_label, "", self.family_combo)

        self.material_combo = combo(
            page,
            [
                (S.settings_material_solid, WindowMaterial.SOLID.value),
                (S.settings_material_mica, WindowMaterial.MICA.value),
                (S.settings_material_acrylic, WindowMaterial.ACRYLIC.value),
            ],
        )
        self.material_combo.setCurrentIndex(self.material_combo.findData(self._theme_manager.material.value))
        self.material_combo.currentIndexChanged.connect(
            lambda _i: self._theme_manager.set_material(WindowMaterial(self.material_combo.currentData()))
        )
        self.card_material = self._card(page, fluent.Icons.Desktop, S.settings_material_label, "", self.material_combo)

        self.switch_transparency = ToggleSwitch(page)
        self.switch_transparency.setIsOn(transparency_switched_on())
        self.switch_transparency.toggled.connect(self._set_windows_transparency)
        self.card_windows_transparency = self._card(
            page, fluent.Icons.Grid, S.settings_windows_transparency_label, S.settings_windows_transparency_desc,
            self.switch_transparency,
        )

        self.transparency_slider = fluent.Slider(Qt.Orientation.Horizontal, page)
        self.transparency_slider.setRange(0, 100)
        self.transparency_slider.setSingleStep(5)
        self.transparency_slider.setPageStep(20)
        self.transparency_slider.setValue(self._theme_manager.transparency)
        self.transparency_slider.valueChanged.connect(self._theme_manager.set_transparency)
        self.card_transparency = self._card(
            page, fluent.Icons.View, S.settings_transparency_label, "", self.transparency_slider
        )

        self.motion_combo = combo(
            page,
            [
                (S.settings_motion_on, AnimationMode.ON.value),
                (S.settings_motion_system, AnimationMode.SYSTEM.value),
                (S.settings_motion_off, AnimationMode.OFF.value),
            ],
        )
        self.motion_combo.setCurrentIndex(self.motion_combo.findData(self._animation_mode.value))
        self.motion_combo.currentIndexChanged.connect(self._on_motion_changed)
        self.card_motion = self._card(page, fluent.Icons.Play, S.settings_motion_label, "", self.motion_combo)
        self._refresh_motion_row()
        for signal in (self._theme_manager.theme_changed, self._theme_manager.glass_changed):
            signal.connect(self._refresh_appearance_rows)
        self._refresh_appearance_rows(self._theme_manager.colors)

        for box in (
            self.theme_combo, self.family_combo, self.material_combo, self.transparency_slider, self.motion_combo
        ):
            box.setMinimumWidth(220)

    def _build_about_page(self, auto_check: bool) -> None:
        page = self.pages.add_page(self.PAGE_ABOUT, S.settings_update_group, "info")
        self.btn_check_update_now = button(S.settings_btn_check_now, page, on_click=self._on_check_now_clicked)
        version = S.settings_current_version_label.format(version=__version__)
        self._card(page, fluent.Icons.Info, version, "", self.btn_check_update_now)
        self.switch_auto_update = ToggleSwitch(page)
        self.switch_auto_update.setIsOn(auto_check)
        self._card(page, fluent.Icons.Sync, S.settings_auto_check_checkbox, "", self.switch_auto_update)
        self.btn_privacy = button(S.cloud_open_folder, page, on_click=self._open_privacy_policy)
        self.btn_privacy.setAccessibleName(S.settings_privacy_title)
        self._card(page, fluent.Icons.Shield, S.settings_privacy_title, S.settings_privacy_desc, self.btn_privacy)

    def _open_privacy_policy(self) -> None:
        QDesktopServices.openUrl(QUrl(S.settings_privacy_url))

    def _build_folder_page(self, template: str, extractor: str) -> None:
        page = self.pages.add_page(self.PAGE_FOLDER, S.settings_folder_group, "folder")
        self.template_edit = line_edit(page, template, DEFAULT_FOLDER_TEMPLATE)
        self._card(
            page,
            fluent.Icons.Edit,
            S.settings_template_label,
            S.rename_fields_hint,
            _WideRow((self.template_edit, 1)),
            wide=True,
        )
        self.extractor_edit = line_edit(page, extractor, S.settings_extractor_auto, clear=True)
        browse = button(S.settings_extractor_browse, page, on_click=self._browse_extractor)
        self.card_extractor = self._card(
            page, fluent.Icons.File, S.settings_extractor_label, "", _WideRow((self.extractor_edit, 1), browse), wide=True
        )
        self.extractor_edit.editingFinished.connect(self._refresh_extractor_label)
        self._refresh_extractor_label()

    def _build_rclone_page(self, path: str, remote: str, extra_args: str) -> None:
        page = self.pages.add_page(self.PAGE_CLOUD, S.settings_rclone_group, "upload")
        if self._drive is not None:
            self.btn_drive = button(S.cloud_sign_in, page, on_click=self._on_drive_clicked)
            self.card_drive = self._card(page, fluent.Icons.Cloud, S.nav_section_cloud, "", self.btn_drive)
            self._drive.changed.connect(self._sync_drive)
            self._sync_drive()
            page.layout().addSpacing(8)
            page.layout().addWidget(label(S.settings_rclone_section, page, secondary=True, wrap=True))
        self.rclone_edit = line_edit(page, path, S.settings_rclone_auto, clear=True)
        browse = button(S.settings_extractor_browse, page, on_click=self._browse_rclone)
        self.card_rclone = self._card(
            page, fluent.Icons.Upload, S.settings_rclone_path_label, "", _WideRow((self.rclone_edit, 1), browse), wide=True
        )
        self.remote_edit = line_edit(page, remote, S.settings_rclone_remote_placeholder)
        self.btn_rclone_test = button(S.settings_rclone_test, page, on_click=self.check_rclone_remotes)
        self._card(
            page,
            fluent.Icons.Cloud,
            S.settings_rclone_remote_label,
            S.settings_rclone_hint,
            _WideRow((self.remote_edit, 1), self.btn_rclone_test),
            wide=True,
        )
        self.notice_rclone = Notice(page)
        page.layout().addWidget(self.notice_rclone)
        self.rclone_args_edit = line_edit(page, extra_args, S.settings_rclone_args_placeholder)
        self._card(
            page,
            fluent.Icons.Settings,
            S.settings_rclone_args_label,
            "",
            _WideRow((self.rclone_args_edit, 1)),
            wide=True,
        )
        self.rclone_edit.editingFinished.connect(self._refresh_rclone_label)
        self.remote_edit.editingFinished.connect(self._validate_remote)
        self._refresh_rclone_label()

    def _on_drive_clicked(self) -> None:
        assert self._drive is not None
        if self._drive.signing_in:
            self._drive.cancel_sign_in()
        elif self._drive.signed_in:
            self._drive.sign_out()
        else:
            self._drive.sign_in()

    def _sync_drive(self) -> None:
        assert self._drive is not None
        session = self._drive.session
        if self._drive.signing_in:
            text, action = S.cloud_signing_in, S.form_btn_cancel
        elif session is None:
            text, action = self._drive.hint() or S.settings_cloud_desc_out, S.cloud_sign_in
        else:
            template = S.settings_cloud_desc_in if session.limit else S.settings_cloud_desc_in_unlimited
            used, total = format_size_bytes(session.used), format_size_bytes(session.limit)
            text, action = template.format(email=session.email, used=used, total=total), S.cloud_sign_out
        self.card_drive.setDescription(text)
        self.btn_drive.setText(action)

    @property
    def auto_check_updates(self) -> bool:
        return self.switch_auto_update.isOn()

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
    def animation_mode(self) -> AnimationMode:
        return self._animation_mode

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
        self.card_rclone.setDescription(
            S.settings_rclone_found.format(path=exe) if exe else S.settings_rclone_missing
        )
        self.btn_rclone_test.setEnabled(bool(exe))
        return exe

    def _set_rclone_check(self, text: str, *, warn: bool = False) -> None:
        self.notice_rclone.set_message(text, Tone.CAUTION if warn else Tone.ACCENT)

    def _validate_remote(self) -> bool:
        remote = self.rclone_remote
        if remote and not is_valid_remote(remote):
            self._set_rclone_check(S.settings_rclone_remote_invalid, warn=True)
            return False
        self._set_rclone_check("")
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
            text = S.settings_extractor_found.format(name=found[0].display_name, path=found[0].exe)
        else:
            text = S.settings_extractor_missing
        self.card_extractor.setDescription(text)

    def _set_autostart(self, on: bool) -> None:
        """按下就馬上設定；沒有成功時把開關撥回實際的狀態，並在旁邊寫出原因。"""
        note = S.settings_autostart_desc
        try:
            autostart.set_enabled(on)
        except OSError as exc:
            note = S.settings_autostart_failed.format(error=exc.strerror or exc)
            with QSignalBlocker(self.switch_autostart):
                self.switch_autostart.setIsOn(autostart.is_enabled())
        self.card_autostart.setDescription(note)
        self.switch_autostart.setAccessibleDescription(note)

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

    def _on_family_changed(self) -> None:
        self._theme_manager.set_color_family(ColorFamily(self.family_combo.currentData()))

    def _on_motion_changed(self) -> None:
        self._animation_mode = AnimationMode(self.motion_combo.currentData())
        motion.apply(self._animation_mode)
        self._refresh_motion_row()

    def _refresh_motion_row(self) -> None:
        off = self._animation_mode == AnimationMode.SYSTEM and not motion.windows_animates()
        self.card_motion.setDescription(S.settings_motion_system_off if off else S.settings_motion_desc)

    def _refresh_appearance_rows(self, colors: ThemeColors) -> None:
        """高對比使用固定配色與實色底，玻璃材質還要看 Windows 的版本與「透明效果」。"""
        self.family_combo.setEnabled(not colors.is_high_contrast)
        self.card_family.setDescription(S.settings_family_high_contrast_note if colors.is_high_contrast else "")

        supported = glass_supported()
        self.material_combo.setEnabled(supported and not colors.is_high_contrast)
        if not supported:
            material_note = S.settings_material_unsupported
        elif colors.is_high_contrast:
            material_note = S.settings_material_high_contrast_note
        elif not colors.is_glass and self._theme_manager.material != WindowMaterial.SOLID:
            material_note = S.settings_material_paused if transparency_paused() else S.settings_material_windows_off
        else:
            material_note = S.settings_material_desc
        self.card_material.setDescription(material_note)

        self.transparency_slider.setEnabled(colors.is_glass)
        self.card_transparency.setDescription(
            S.settings_transparency_desc.format(percent=self._theme_manager.transparency)
            if colors.is_glass
            else S.settings_transparency_off
        )
        self._sync_windows_transparency()

    def _set_windows_transparency(self, on: bool) -> None:
        """按下就馬上改 Windows 的「透明效果」，主視窗也跟著在玻璃與實色之間切換；沒有成功時寫出原因。"""
        note = S.settings_windows_transparency_desc
        try:
            switch_transparency(on)
        except OSError as exc:
            note = S.settings_autostart_failed.format(error=exc.strerror or exc)
        self.card_windows_transparency.setDescription(note)
        self.switch_transparency.setAccessibleDescription(note)
        self._theme_manager.recheck_material()
        self._sync_windows_transparency()

    def _sync_windows_transparency(self) -> None:
        """開關一律顯示 Windows 現在的狀態。"""
        with QSignalBlocker(self.switch_transparency):
            self.switch_transparency.setIsOn(transparency_switched_on())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._sync_windows_transparency()  # 可能剛從 Windows 的設定回來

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


class UpdateDialog(WorkDialog):
    """發現新版本時跳出：版本號、更新內容，以及立即更新、稍後再說、略過此版。"""

    def __init__(
        self,
        update_info: UpdateCheckResult,
        *,
        pre_update_backup_fn: Callable[[], Path | None] | None = None,
        download_fn: Callable[..., Path] = download_update_installer,
        parent=None,
    ) -> None:
        super().__init__(S.update_dialog_title, parent)
        self.update_info = update_info
        self._pre_update_backup_fn = pre_update_backup_fn
        self._download_fn = download_fn
        self._download_thread: _UpdateDownloadThread | None = None
        self.downloaded_installer_path: Path | None = None
        self.created_backup_path: Path | None = None
        self.skipped = False

        self.setMinimumSize(560, 420)
        self.fit_to_screen(QSize(620, 560))

        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.lbl_latest = label(
            S.update_dialog_header.format(latest=update_info.latest_version), self, Role.Subtitle, wrap=True
        )
        titles.addWidget(self.lbl_latest)
        titles.addWidget(label(S.update_dialog_current.format(current=update_info.current_version), self, secondary=True))
        self.body.addLayout(titles)

        self.btn_open_release = button(
            S.update_btn_open_release, self, icon="open", style=ButtonStyle.Subtle, small=True,
            on_click=self._open_release_page,
        )
        notes_label = label(S.update_dialog_notes_label, self, Role.BodyStrong)
        self.body.addLayout(hbox((notes_label, 1), self.btn_open_release))
        notes = notes_for_language(update_info.release_notes) or S.update_dialog_notes_empty
        self.notes_view = MarkdownText(self, notes, S.update_dialog_notes_label)
        self.body.addWidget(self.notes_view, 1)
        self.body.addWidget(Notice(self, Tone.ACCENT, S.update_dialog_safety_note))

        # 下載進度區（點擊一鍵更新後顯示）
        self.progress_label = label("", self, Role.Caption, secondary=True, wrap=True)
        self.progress_label.hide()
        self.body.addWidget(self.progress_label)
        self.progress_bar = ProgressLine(self)
        self.progress_bar.hide()
        self.body.addWidget(self.progress_bar)

        self.btn_skip = button(S.update_btn_skip, self, tip=S.update_btn_skip_tip, on_click=self._on_skip)
        self.add_side_action(self.btn_skip)
        self.btn_later = button(S.update_btn_later, self, on_click=self.reject)
        self.btn_install_now = button(
            S.update_btn_install_now, self, style=ButtonStyle.Accent, on_click=self.start_download_and_install
        )
        self.btn_install_now.setEnabled(bool(update_info.installer_url.strip()))
        self.add_action(self.btn_later)
        # 不設成預設按鈕：視窗會自己跳出來，使用者可能正在打字，按到 Enter 不該就開始更新
        self.add_action(self.btn_install_now)
        self.notes_view.setFocus()

    def _on_skip(self) -> None:
        self.skipped = True
        self.reject()

    def _open_release_page(self) -> None:
        url = self.update_info.release_url.strip() or GITHUB_RELEASES_PAGE_URL
        QDesktopServices.openUrl(QUrl(url))

    def start_download_and_install(self) -> None:
        if self._is_downloading():
            return

        self._set_choices_enabled(False)
        self.progress_label.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setIsIndeterminate(True)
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

    def _is_downloading(self) -> bool:
        return self._download_thread is not None and self._download_thread.isRunning()

    def _set_choices_enabled(self, enabled: bool) -> None:
        self.btn_install_now.setEnabled(enabled and bool(self.update_info.installer_url.strip()))
        self.btn_later.setEnabled(enabled)
        self.btn_skip.setEnabled(enabled)

    def _on_download_progress(self, downloaded_bytes: int, total_bytes: int) -> None:
        dl_mb = downloaded_bytes / (1024 * 1024)
        if total_bytes > 0:
            total_mb = total_bytes / (1024 * 1024)
            pct = min(100, max(0, int(downloaded_bytes * 100 / total_bytes)))
            self.progress_bar.setIsIndeterminate(False)
            self.progress_bar.setValue(pct)
            self.progress_label.setText(
                S.update_progress_downloading.format(
                    percent=pct,
                    downloaded_mb=dl_mb,
                    total_mb=total_mb,
                )
            )
        else:
            self.progress_bar.setIsIndeterminate(True)
            self.progress_label.setText(
                S.update_progress_downloading_unknown.format(downloaded_mb=dl_mb)
            )

    def _on_download_finished(self, installer_path_str: str, error_msg: str) -> None:
        if installer_path_str and not error_msg:
            self.progress_bar.setIsIndeterminate(False)
            self.progress_bar.setValue(100)
            self.progress_label.setText(S.update_progress_launching)
            self.downloaded_installer_path = Path(installer_path_str)
            self.accept()
            return

        self._set_choices_enabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        text = S.update_download_failed_msg.format(error=error_msg or "Unknown error")
        if confirm(self, S.update_download_failed_title, text, S.update_btn_open_release, safe=True):
            self._open_release_page()

    def reject(self) -> None:
        # 按 Esc 不會經過 closeEvent，下載到一半也不能關
        if not self._is_downloading():
            super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._is_downloading():
            event.ignore()
            return
        super().closeEvent(event)
