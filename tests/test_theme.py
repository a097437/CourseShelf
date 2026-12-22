"""主題模式、主題色系，以及一般 Qt 元件與 FluentQt 的配色同步。"""

from __future__ import annotations

import json
from pathlib import Path

import fluentqt
from fluentqt import Theme
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor, QImage, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QApplication
import pytest

from courseshelf.image_store import PLACEHOLDER_PALETTE
from courseshelf.i18n import S
from courseshelf.models import ColorFamily, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import theme as theme_module
from courseshelf.ui.cover import cover_color
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import HIGH_CONTRAST_COLORS, ThemeColors, ThemeManager, Tone, theme_colors

MORANDI = [family for family in ColorFamily if family != ColorFamily.DEFAULT]
ALL_THEMES = [(theme, family) for theme in (Theme.Light, Theme.Dark) for family in ColorFamily]
ALL_THEMES.append((Theme.HighContrast, ColorFamily.DEFAULT))


@pytest.fixture
def make_manager(qapp: QApplication):
    """建立 ThemeManager；測試結束後刪除，避免留下來的舊物件繼續回應系統主題變更。"""
    managers: list[ThemeManager] = []

    def make(mode: ThemeMode = ThemeMode.LIGHT, family: ColorFamily = ColorFamily.DEFAULT) -> ThemeManager:
        managers.append(ThemeManager(qapp, mode, family))
        return managers[-1]

    yield make
    make()  # 還原全域的 FluentQt 色票與調色盤
    for manager in managers:
        manager.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _over(top: str, base: str) -> tuple[float, ...]:
    """把可能半透明的顏色疊在底色上，回傳 0～1 的 RGB。"""
    t, b = QColor(top), QColor(base)
    return tuple(x * t.alphaF() + y * (1 - t.alphaF()) for x, y in zip(t.getRgbF()[:3], b.getRgbF()[:3]))


def _contrast(fg: str, bg: tuple[float, ...]) -> float:
    def luminance(rgb):
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    low, high = sorted((luminance(QColor(fg).getRgbF()[:3]), luminance(bg)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme, family", ALL_THEMES)
def test_text_contrast(theme: Theme, family: ColorFamily) -> None:
    c = theme_colors(theme, family)
    cards = (c.bg_card, c.bg_card_hover, c.bg_card_selected)
    pairs: list[tuple[str, str, str]] = []
    for base in (c.bg_window, c.bg_surface, c.bg_elevated, *cards):
        pairs += [(fg, base, base) for fg in (c.text_primary, c.text_secondary, c.text_muted, c.text_accent, c.warn_fg, c.danger)]
    for tone in Tone:
        bg, fg = c.tone(tone)
        pairs += [(fg, bg, base) for base in cards]
        bg, fg = c.solid_tone(tone)
        pairs.append((fg, bg, bg))
    pairs += [(c.accent_fg, bg, bg) for bg in (c.accent, c.accent_hover, c.accent_pressed)]
    pairs += [(c.danger_bg, bg, bg) for bg in (c.danger,)]
    pairs += [(c.text_primary, bg, bg) for bg in (c.control_bg, c.control_hover)]
    pairs += [(c.text_muted, c.control_bg, c.control_bg), (c.text_secondary, c.control_pressed, c.control_pressed)]
    pairs += [(c.selection_fg, c.selection_bg, c.selection_bg), (c.text_secondary, c.subtle_hover, c.bg_window)]
    for fg, bg, base in pairs:
        assert _contrast(fg, _over(bg, base)) >= 4.5, (fg, bg, base)
    # 選取框、輸入框底線這類圖形要有 3:1
    for line, base in ((c.accent, c.bg_card), (c.accent, c.bg_window), (c.border_strong, c.control_bg)):
        assert _contrast(line, _over(base, base)) >= 3, (line, base)


@pytest.mark.parametrize(
    "mode, theme",
    [(ThemeMode.LIGHT, Theme.Light), (ThemeMode.DARK, Theme.Dark), (ThemeMode.HIGH_CONTRAST, Theme.HighContrast)],
)
def test_mode_sets_fluentqt_theme_and_whole_palette(qapp: QApplication, make_manager, mode, theme) -> None:
    colors = make_manager(mode).colors
    assert colors.theme == fluentqt.current_theme() == theme
    palette = qapp.palette()
    assert palette.color(QPalette.ColorRole.Window) == QColor(colors.bg_window)
    # 沒指定的角色會沿用 Windows 的配色，淺色主題就會出現深色與系統強調色
    skipped = (QPalette.ColorRole.NoRole, QPalette.ColorRole.NColorRoles)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        assert [r.name for r in QPalette.ColorRole if r not in skipped and not palette.isBrushSet(group, r)] == []


def test_system_mode_follows_windows_high_contrast(make_manager, monkeypatch) -> None:
    monkeypatch.setattr(theme_module, "windows_high_contrast_on", lambda: True)
    following, fixed = make_manager(ThemeMode.SYSTEM), make_manager(ThemeMode.LIGHT)
    assert following.colors == HIGH_CONTRAST_COLORS
    assert fixed.colors.theme == Theme.Light  # 使用者明確選了淺色，就不跟著系統改

    seen: list[ThemeColors] = []
    following.theme_changed.connect(seen.append)
    monkeypatch.setattr(theme_module, "windows_high_contrast_on", lambda: False)
    following._on_system_scheme_changed()
    following._on_system_scheme_changed()  # 主題沒變時不重複套用
    assert [c.is_high_contrast for c in seen] == [False]


@pytest.mark.parametrize("family", MORANDI)
def test_family_recolors_fluentqt_and_restores(make_manager, family) -> None:
    def token(theme: str, name: str) -> str:
        return QColor.fromRgbF(*fluentqt.export_dtcg_tokens()["color"][theme][name]["$value"]["components"]).name()

    manager = make_manager()
    original = fluentqt.export_dtcg_tokens()
    manager.set_color_family(family)
    for name, theme in (("light", Theme.Light), ("dark", Theme.Dark)):
        c = theme_colors(theme, family)
        assert (token(name, "bgCanvas"), token(name, "bgLayer")) == (c.bg_window, c.bg_card)
        assert (token(name, "accentDefault"), token(name, "textOnAccent")) == (c.accent, c.accent_fg)
        assert c.accent != theme_colors(theme).accent
    manager.set_color_family(ColorFamily.DEFAULT)
    assert fluentqt.export_dtcg_tokens() == original


def test_covers_are_muted_only_in_morandi(make_manager) -> None:
    manager = make_manager(ThemeMode.LIGHT, ColorFamily.MORANDI_SAGE)
    for color in PLACEHOLDER_PALETTE:
        muted = cover_color(color)
        assert muted.hslSaturationF() < QColor(color).hslSaturationF()
        assert _contrast("#FFFFFF", muted.getRgbF()[:3]) >= 4.5
    manager.set_theme_mode(ThemeMode.HIGH_CONTRAST)
    assert manager.colors == HIGH_CONTRAST_COLORS  # 高對比不套用色系
    assert cover_color(PLACEHOLDER_PALETTE[0]) == QColor(PLACEHOLDER_PALETTE[0])
    manager.set_theme_mode(ThemeMode.DARK)
    manager.set_color_family(ColorFamily.DEFAULT)
    assert cover_color(PLACEHOLDER_PALETTE[0]) == QColor(PLACEHOLDER_PALETTE[0])


def _fluent_samples() -> list:
    def with_rows(view):
        model = QStandardItemModel(view)
        for row in range(30):
            model.appendRow([QStandardItem(f"{row}"), QStandardItem("x")])
        view.setModel(model)
        view.setCurrentIndex(model.index(1, 0))
        return view

    combo, edit, progress, check = fluentqt.ComboBox(), fluentqt.LineEdit(), fluentqt.ProgressBar(), fluentqt.CheckBox("x")
    combo.addItems(["a", "b"])
    edit.setText("x")
    progress.setValue(40)
    check.setChecked(True)
    return [
        fluentqt.Button("x"), fluentqt.HyperlinkButton("x"), combo, edit, fluentqt.TextEdit(), progress, check,
        fluentqt.RadioButton("x"), fluentqt.CalendarView(), fluentqt.FluentMenuBar(),
        with_rows(fluentqt.ListView()), with_rows(fluentqt.TreeView()), with_rows(fluentqt.DataGrid()),
    ]


@pytest.mark.parametrize("mode", [ThemeMode.LIGHT, ThemeMode.DARK, ThemeMode.HIGH_CONTRAST])
def test_app_stylesheet_leaves_fluentqt_widgets_alone(qapp: QApplication, make_manager, mode) -> None:
    """樣式表只能影響一般 Qt 元件；選擇器寫成 `QPushButton` 這種會連 FluentQt 元件一起改掉。"""

    def render() -> dict[str, QImage]:
        images = {}
        for widget in _fluent_samples():
            widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            widget.resize(240, 160)
            widget.show()
            qapp.processEvents()
            images[type(widget).__name__] = widget.grab().toImage()
            widget.deleteLater()
        return images

    make_manager(mode)
    styled = render()
    qapp.setStyleSheet("")
    plain = render()
    assert [name for name in styled if styled[name] != plain[name]] == []


def test_settings_dialog_switches_mode_and_family(make_manager, tmp_path: Path) -> None:
    manager = make_manager()
    dialog = SettingsDialog(tmp_path, manager)
    families = [dialog.family_combo.itemData(i) for i in range(dialog.family_combo.count())]
    assert families == [family.value for family in ColorFamily]
    assert not any(dialog.family_combo.itemIcon(i).isNull() for i in range(dialog.family_combo.count()))

    dialog.family_combo.setCurrentIndex(families.index(ColorFamily.MORANDI_OAT.value))
    assert manager.colors == theme_colors(Theme.Light, ColorFamily.MORANDI_OAT)
    assert dialog.family_combo.isEnabled() and dialog.card_family.description() == ""

    dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData(ThemeMode.HIGH_CONTRAST.value))
    assert manager.colors == HIGH_CONTRAST_COLORS
    assert not dialog.family_combo.isEnabled()
    assert dialog.card_family.description() == S.settings_family_high_contrast_note

    dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData(ThemeMode.DARK.value))
    assert manager.colors == theme_colors(Theme.Dark, ColorFamily.MORANDI_OAT)  # 選過的色系還在


def test_family_is_saved_and_old_settings_still_load(temp_paths, db, image_store, make_manager) -> None:
    store = SettingsStore(temp_paths.settings_path)
    temp_paths.settings_path.write_text(json.dumps({"theme_mode": "dark"}), encoding="utf-8")
    assert store.load().get_color_family() == ColorFamily.DEFAULT
    temp_paths.settings_path.write_text(json.dumps({"color_family": "unknown"}), encoding="utf-8")
    assert store.load().get_color_family() == ColorFamily.DEFAULT

    manager = make_manager(ThemeMode.HIGH_CONTRAST, ColorFamily.MORANDI_BLUE)
    window = MainWindow(temp_paths, db, image_store, store, manager)
    window.close()
    saved = store.load()
    assert (saved.get_theme_mode(), saved.get_color_family()) == (ThemeMode.HIGH_CONTRAST, ColorFamily.MORANDI_BLUE)
