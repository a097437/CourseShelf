"""設定視窗的分類：每項設定都在、可以切換、從其他地方打開時直接到對應的分類。"""

from __future__ import annotations

from pathlib import Path

import fluentqt
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf import __version__
from courseshelf.i18n import S
from courseshelf.models import CourseInput, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import main_window as mw
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.messages import PRIMARY
from courseshelf.ui.theme import ThemeManager, current_colors


@pytest.fixture
def dialog(qapp, tmp_path: Path):
    dlg = SettingsDialog(tmp_path, ThemeManager(qapp, ThemeMode.LIGHT))
    dlg.show()
    qapp.processEvents()
    yield dlg
    dlg.close()


def test_every_setting_is_in_its_category(dialog) -> None:
    names = [dialog.nav.text(row) for row in range(dialog.nav.count())]
    assert names == [
        S.settings_general_group, S.settings_appearance_group, S.settings_folder_group, S.settings_rclone_group,
        S.settings_update_group,
    ]
    cards = [
        [card.title() for card in dialog.pages.widget(i).findChildren(fluentqt.SettingCard)]
        for i in range(dialog.pages.count())
    ]
    assert cards == [
        [S.settings_language_label, S.settings_autostart_label, S.settings_data_title],
        [
            S.settings_theme_label, S.settings_family_label, S.settings_material_label,
            S.settings_windows_transparency_label, S.settings_transparency_label, S.settings_motion_label,
        ],
        [S.settings_template_label, S.settings_extractor_label],
        [S.settings_rclone_path_label, S.settings_rclone_remote_label, S.settings_rclone_args_label],
        [
            S.settings_current_version_label.format(version=__version__), S.settings_auto_check_checkbox,
            S.settings_privacy_title,
        ],
    ]


def test_switching_with_keyboard_and_mouse(qapp: QApplication, dialog) -> None:
    assert dialog.pages.currentIndex() == 0 and dialog.nav.is_selected(0)
    dialog.nav.setFocus()
    QTest.keyClick(dialog.nav, Qt.Key.Key_Down)
    assert dialog.pages.currentIndex() == 1 and dialog.theme_combo.isVisible() and not dialog.path_edit.isVisible()

    center = dialog.nav.visualRect(dialog.nav.model().index(3, 0)).center()
    QTest.mouseClick(dialog.nav.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    assert dialog.pages.currentIndex() == 3 and dialog.rclone_edit.isVisible()
    assert not dialog.notice_rclone.isVisible()  # 有檢查結果才出現

    QTest.mouseClick(dialog.nav.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, center)
    QTest.qWait(20)
    assert dialog.pages.currentIndex() == 3 and dialog.nav.is_selected(3)  # 不會變成沒有選取


def test_no_page_needs_scrolling_at_default_size(qapp: QApplication, dialog) -> None:
    dialog.resize(880, 620)
    for row in range(dialog.nav.count()):
        dialog.nav.set_selected(row)
        for _ in range(4):
            qapp.processEvents()
        area = dialog.pages.currentWidget()
        assert area.verticalScrollBar().maximum() == 0, dialog.nav.text(row)
        assert area.horizontalScrollBar().maximum() == 0, dialog.nav.text(row)
        for card in area.findChildren(fluentqt.SettingCard):  # 多的高度要留在頁面下方，不可把卡片拉高
            assert card.height() <= max(card.sizeHint().height(), card.heightForWidth(card.width())), card.title()


def test_titles_and_icons_follow_theme_switch(qapp: QApplication, dialog) -> None:
    """設定視窗開著時換主題，標題與卡片圖示要跟著換色。"""
    for mode in (ThemeMode.DARK, ThemeMode.LIGHT, ThemeMode.HIGH_CONTRAST):
        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData(mode.value))
        qapp.processEvents()
        wanted = QColor(current_colors().text_primary)
        dark_text = wanted.lightness() < 128
        for row in range(dialog.pages.count()):
            page = dialog.pages.widget(row)
            title = page.findChild(fluentqt.Label)
            assert (title.palette().color(QPalette.ColorRole.WindowText).lightness() < 128) == dark_text, title.text()
            for card in page.findChildren(fluentqt.SettingCard):
                assert card.findChild(fluentqt.FontIcon).color() == wanted, card.title()


def test_missing_rclone_opens_the_cloud_page(temp_paths, db, image_store, qapp, monkeypatch) -> None:
    store = SettingsStore(temp_paths.settings_path)
    win = mw.MainWindow(
        temp_paths, db, image_store, store, ThemeManager(qapp, ThemeMode.LIGHT), enable_startup_update_check=False
    )
    opened = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda self: opened.append(self.pages.currentIndex()))
    monkeypatch.setattr(mw, "choose", lambda *_a, **_k: PRIMARY)
    course = db.add_course(CourseInput(title="課", local_folder=str(temp_paths.base_dir)))
    win.action_copy_rclone_commands([course])
    win.act_settings.trigger()
    assert opened == [3, 0]
    win.close()
