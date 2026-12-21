"""以實際 Qt 版面及主題色票檢查介面健檢的回歸問題。"""

from itertools import combinations
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QScrollArea, QStyle, QStyleOptionComboBox, QWidget

from courseshelf.i18n import current_language, set_language
from courseshelf.models import CourseInput, ThemeMode, ViewMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.command_bar import CommandBar, FilterCombo
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import DARK_COLORS, LIGHT_COLORS, ThemeManager


def _settle(app: QApplication) -> None:
    # 指令列切換方向後，外層版面會再收到 LayoutRequest。
    for _ in range(3):
        app.processEvents()


@pytest.fixture
def desktop_font(qapp):
    # Windows 離屏模式可能以等寬方框代替所有字元。
    original = qapp.font()
    ids = []
    try:
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for filename in ("msjh.ttc", "msjhbd.ttc", "segoeui.ttf", "segoeuib.ttf"):
            if (fonts / filename).is_file():
                ids.append(QFontDatabase.addApplicationFont(str(fonts / filename)))
        font = QFont("Microsoft JhengHei UI", 9) if (fonts / "msjh.ttc").is_file() else QFont(original)
        font.setPointSize(9)
        qapp.setFont(font)
        yield
    finally:
        qapp.setFont(original)
        for font_id in ids:
            QFontDatabase.removeApplicationFont(font_id)


@pytest.mark.parametrize("language", ["zh-TW", "en"])
def test_command_bars_reflow(qapp, temp_paths, db, image_store, desktop_font, language):
    original = current_language()
    set_language(language)
    try:
        db.add_course(CourseInput(title="Studio", tags=["Art"], purchase_channel="Studio" * 20))
        win = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                         ThemeManager(qapp, ThemeMode.LIGHT))
        win.show()
        for width, checked in [(920, False), (920, True), (1650, True), (920, False)]:
            win.resize(width, 600)
            if checked:
                win.action_check_all_visible()
                win.tag_list.item(0).setSelected(True)
                win.channel_filter_combo.setCurrentIndex(1)
                win.theme_manager.set_theme_mode(ThemeMode.DARK)
            else:
                win.action_clear_checked()
                win.clear_all_filters()
            _settle(qapp)
            assert win.width() == width
            assert win.batch_bar.isVisible() == checked
            assert win.channel_filter_combo.toolTip() == win.channel_filter_combo.currentText()
            assert win.sidebar.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
            for bar in win.findChildren(CommandBar):
                controls = [
                    w for w in bar.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                    if w.isVisible() and not w.isWindow()
                ]
                for control in controls:
                    assert bar.rect().contains(control.geometry()), (control, control.geometry())
                    assert control.width() >= min(control.sizeHint().width(), control.maximumWidth())
                    if isinstance(control, FilterCombo) and control.width() < control.maximumWidth():
                        option = QStyleOptionComboBox()
                        control.initStyleOption(option)
                        field = control.style().subControlRect(
                            QStyle.ComplexControl.CC_ComboBox, option,
                            QStyle.SubControl.SC_ComboBoxEditField, control,
                        )
                        assert field.width() >= control.fontMetrics().horizontalAdvance(control.currentText())
                for a, b in combinations(controls, 2):
                    assert not a.geometry().intersects(b.geometry()), (a, b)
        win.close()
    finally:
        set_language(original)


def test_grid_fills_resized_view(qapp, temp_paths, db, image_store, desktop_font):
    for i in range(18):
        db.add_course(CourseInput(title=f"Course {i}"))
    win = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                     ThemeManager(qapp, ThemeMode.LIGHT))
    win.show()
    win.set_view_mode(ViewMode.GRID)
    view = win.course_view
    win.show_course_in_drawer(win.course_model.courses[0].id)
    for width, columns in [(1180, 2), (920, 1), (1400, 3), (1650, 4), (1180, 2)]:
        win.resize(width, 760)
        _settle(qapp)
        rects = [view.visualRect(view.model().index(i, 0)) for i in range(columns + 1)]
        assert all(r.y() == rects[0].y() for r in rects[:-1])
        assert rects[-1].top() > rects[0].bottom()
        assert rects[-2].right() < view.viewport().width()
        assert view.indexAt(rects[0].center()).row() == 0
    win.close()


def test_small_screen_keeps_actions_visible(qapp, temp_paths, db, image_store):
    win = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                     ThemeManager(qapp, ThemeMode.LIGHT))
    form = CourseFormDialog(db, image_store, parent=win)
    form.show()
    _settle(qapp)
    for widget in (win, form):
        assert widget.height() <= max(widget.minimumHeight(), widget.screen().availableGeometry().height() - 48)
    assert form.rect().contains(form.btn_save.geometry())
    assert form.rect().contains(form.btn_cancel.geometry())
    form.reject()
    win.close()


def test_200_percent_work_area(qapp, temp_paths, db, image_store, desktop_font, monkeypatch):
    class SmallScreen:
        def availableGeometry(self):
            return QRect(0, 0, 960, 540)

    monkeypatch.setattr(MainWindow, "screen", lambda self: SmallScreen())
    monkeypatch.setattr(CourseFormDialog, "screen", lambda self: SmallScreen())
    win = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                     ThemeManager(qapp, ThemeMode.DARK))
    win.show()
    form = CourseFormDialog(db, image_store, parent=win)
    form.show()
    _settle(qapp)
    for widget in (win, form):
        assert widget.height() <= 540 - 48
        assert widget.width() <= 960 - 16
    assert form.btn_save.isVisible() and form.btn_cancel.isVisible()
    assert form.rect().contains(form.btn_save.geometry())
    form.reject()
    win.close()


@pytest.mark.parametrize("colors", [LIGHT_COLORS, DARK_COLORS])
def test_text_contrast(colors):
    def luminance(color):
        rgb = QColor(color).getRgbF()[:3]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    for fg, bg in (
        (colors.accent_fg, colors.accent),
        (colors.accent_fg, colors.accent_hover),
        (colors.text_muted, colors.bg_card),
        (colors.text_muted, colors.bg_window),
        (colors.text_muted, colors.bg_card_selected),
    ):
        low, high = sorted((luminance(fg), luminance(bg)))
        assert (high + 0.05) / (low + 0.05) >= 4.5, (fg, bg)
