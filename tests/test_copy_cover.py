"""複製封面圖片：右鍵、詳細面板、快捷鍵與編輯視窗都能把圖片放進剪貼簿。"""

from __future__ import annotations

import io

from PIL import Image
import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf.i18n import S
from courseshelf.models import CourseInput, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.image_drop import copy_image_to_clipboard
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _picture(size=(1200, 640), fmt="PNG", **options) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "#336699").save(out, fmt, **options)
    return out.getvalue()


@pytest.fixture
def clipboard(qapp):
    """離屏模式的剪貼簿只在這個程式裡，不會動到系統的剪貼簿。"""
    assert QGuiApplication.platformName() == "offscreen"
    board = QGuiApplication.clipboard()
    board.setText("原本的內容")
    yield board
    board.clear()


@pytest.fixture
def win(qapp, temp_paths, db, image_store):
    window = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT)
    )
    window.resize(1400, 860)
    window.show()
    yield window
    window.close()


def _show(qapp, win, **values):
    course = win.db.add_course(CourseInput(title="課", **values))
    win.refresh_all()
    qapp.processEvents()
    win.course_view.setCurrentIndex(win.course_model.index(0, 0))
    win.show_course_in_drawer(course.id)
    qapp.processEvents()
    return course


def _copied_size(clipboard) -> tuple[int, int]:
    return clipboard.image().size().toTuple()


def _trigger_in_popup(win, text: str) -> list[bool]:
    """選單打開後按下指定項目；回傳它能不能按。"""
    enabled: list[bool] = []

    def pick() -> None:
        popup = QApplication.activePopupWidget()
        action = next(a for a in popup.actions() if a.text() == text)
        enabled.append(action.isEnabled())
        action.trigger()
        popup.close()

    QTimer.singleShot(50, win, pick)
    return enabled


def test_context_menu_copies_full_size_image(qapp, win, image_store, clipboard) -> None:
    _show(qapp, win, image_filename=image_store.save_image_from_bytes(_picture()))
    enabled = _trigger_in_popup(win, S.action_copy_cover)
    win._on_course_context_menu(win.course_view.visualRect(win.course_model.index(0, 0)).center())
    assert enabled == [True]
    assert _copied_size(clipboard) == (1200, 640)
    assert win.statusBar().currentMessage() == S.status_copied_cover


def test_drawer_cover_and_more_menu(qapp, win, image_store, clipboard) -> None:
    _show(qapp, win, image_filename=image_store.save_image_from_bytes(_picture()))
    drawer = win.drawer
    assert drawer.act_copy_cover in drawer.more_menu.actions() and drawer.act_copy_cover.isEnabled()
    drawer.cover.customContextMenuRequested.emit(QPoint(20, 20))
    assert drawer.cover_menu.isVisible()
    drawer.cover_menu.close()
    drawer.act_copy_cover.trigger()
    assert _copied_size(clipboard) == (1200, 640)


def test_shortcut_copies_selected_course(qapp, win, image_store, clipboard) -> None:
    _show(qapp, win, image_filename=image_store.save_image_from_bytes(_picture()))
    win.activateWindow()
    win.course_view.setFocus()
    QTest.keyClick(
        win.course_view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    )
    assert _copied_size(clipboard) == (1200, 640)


@pytest.mark.parametrize("image_filename", ["", "0123456789abcdef0123456789abcdef.png"])
def test_without_cover_the_clipboard_is_kept(qapp, win, clipboard, image_filename) -> None:
    _show(qapp, win, image_filename=image_filename)
    assert not win.drawer.act_copy_cover.isEnabled()
    win.act_copy_cover.trigger()
    assert clipboard.text() == "原本的內容"
    assert win.statusBar().currentMessage() == S.status_no_cover


def test_edit_dialog_copies_unsaved_image(qapp, db, image_store, clipboard) -> None:
    form = CourseFormDialog(db, image_store, auto_fetch_web=False)
    picker = form.image_picker
    assert not picker.act_copy.isEnabled()
    picker.load_from_bytes(_picture((900, 500)))
    picker.act_copy.trigger()
    assert _copied_size(clipboard) == (900, 500)
    assert picker.status_label.text() == S.status_copied_cover
    form.done(0)


def test_damaged_image_and_rotated_photo(clipboard) -> None:
    assert not copy_image_to_clipboard(None) and not copy_image_to_clipboard("不是圖片".encode())
    assert clipboard.text() == "原本的內容"
    exif = Image.Exif()
    exif[0x0112] = 6  # 手機直拍
    assert copy_image_to_clipboard(_picture((800, 600), "JPEG", exif=exif))
    assert _copied_size(clipboard) == (600, 800)
    assert copy_image_to_clipboard(_picture((300, 200), "WEBP"))
    assert _copied_size(clipboard) == (300, 200)
