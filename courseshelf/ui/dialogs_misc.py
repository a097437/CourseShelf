"""備份匯入模式選擇對話框（合併 vs 全部取代）與設定對話框。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from courseshelf.i18n import S
from courseshelf.models import ThemeMode
from courseshelf.ui.theme import ThemeManager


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
    """設定對話框：顯示資料存放位置（附開啟資料夾按鈕）與切換淺色／深色／跟隨系統主題。"""

    def __init__(
        self,
        data_dir: Path,
        theme_manager: ThemeManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._data_dir = Path(data_dir)
        self._theme_manager = theme_manager

        self.setWindowTitle(S.settings_title)
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # 1. 資料存放位置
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
        path_row.addWidget(self.path_edit, stretch=1)
        path_row.addWidget(self.btn_open_dir)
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

        root.addWidget(appearance_group)

        # 關閉按鈕
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_close = QPushButton(S.settings_btn_close, self)
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _open_data_folder(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_dir)))

    def _on_theme_changed(self) -> None:
        raw_val = self.theme_combo.currentData()
        try:
            mode = ThemeMode(raw_val)
        except ValueError:
            mode = ThemeMode.SYSTEM
        self._theme_manager.set_theme_mode(mode)
