"""玻璃材質：文字清楚、系統不支援時維持實色，以及設定的套用與保存。"""

from __future__ import annotations

import json
import winreg

from fluentqt import Theme
from fluentqt.windowing import BackdropEffect
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import ColorFamily, ThemeMode, WindowMaterial
from courseshelf.paths import DataPaths
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui import dialogs_misc, glass_plate, theme
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.fluent import Surface
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.sidebar import NavList
from courseshelf.ui.theme import ThemeManager, theme_colors

# Windows 11 的清透玻璃實際顏色：視窗後面依序墊黑、白、灰、紅、綠、藍、黃、青、洋紅，
# 最後一個是視窗沒在使用時的實色（2026-12-22 在 Windows 11 組建 26300 量測）
ACRYLIC_OVER = {
    Theme.Light: "#898989 #e2e2e2 #b5b5b5 #ff7b7b #5fff5f #8383ff #f3f300 #46fffe #fb77ff #d3d3d3".split(),
    Theme.Dark: "#383838 #919191 #646464 #ff0707 #00b700 #2828ff #989800 #01a9a7 #db03e2 #545454".split(),
}

# 主視窗的玻璃底板（ui/glass_plate.py）在黑、白、灰、紅、綠、藍、黃、青、洋紅上的實際顏色（2026-12-23 量測）
PLATE_OVER = {
    Theme.Light: "#8a8a8a #ffffff #c5c5c5 #ff8a8a #8aff8a #8a8aff #ffff8a #8affff #ff8aff".split(),
    Theme.Dark: "#090909 #909090 #4d4d4d #900909 #099009 #090990 #909009 #099090 #900990".split(),
}


def _over(top: str, base: str) -> str:
    return theme._over(top, base)


def _contrast(a: str, b: str) -> float:
    def luminance(color: str) -> float:
        c = QColor(color)
        parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


@pytest.fixture
def glass_available(monkeypatch):
    for module in (theme, dialogs_misc):
        monkeypatch.setattr(module, "glass_supported", lambda: True)
    monkeypatch.setattr(theme, "transparency_enabled", lambda: True)  # 測試用的電腦可能關掉了「透明效果」


@pytest.fixture
def make_window(qapp, tmp_path):
    windows = []

    def make(**theme_options) -> MainWindow:
        paths = DataPaths.create(tmp_path / f"data{len(windows)}")
        manager = ThemeManager(qapp, ThemeMode.LIGHT, **theme_options)
        win = MainWindow(paths, CourseDatabase(paths.db_path), ImageStore(paths.images_dir),
                         SettingsStore(paths.settings_path), manager, enable_startup_update_check=False)
        win.show()
        qapp.processEvents()
        windows.append(win)
        return win

    yield make
    for win in windows:
        win.close()
        win.theme_manager.set_material(WindowMaterial.SOLID)
        win.theme_manager.deleteLater()


@pytest.mark.parametrize("family", list(ColorFamily))
@pytest.mark.parametrize("mode", [Theme.Light, Theme.Dark])
def test_text_stays_readable_at_maximum_transparency(qapp, mode, family) -> None:
    c = theme_colors(mode, family, WindowMaterial.ACRYLIC, 100)
    for behind in ACRYLIC_OVER[mode] + PLATE_OVER[mode]:
        window = _over(c.glass_window, behind)
        row = _over(c.subtle_hover, window)
        surface = _over(c.glass_surface, window)  # 右側詳細面板；中間的課程清單直接放在視窗底色上
        pairs = {
            "導覽": (c.text_primary, row),
            "導覽數量": (c.text_secondary, row),
            "內容次要文字": (c.text_secondary, window),
            "頂部按鈕": (c.text_primary, _over(c.control_hover, window)),
            "面板次要文字": (c.text_secondary, surface),
            "面板強調文字": (c.text_accent, surface),
            "標籤": (c.pill_fg, _over(c.pill_bg, surface)),
            "強調膠囊": (c.text_accent, c.accent_subtle),
        }
        low = {name: round(_contrast(*pair), 2) for name, pair in pairs.items() if _contrast(*pair) < 4.5}
        assert low == {}, f"{mode.name} {family.value} 背景 {behind}"


@pytest.mark.parametrize("family", list(ColorFamily))
@pytest.mark.parametrize("mode", [Theme.Light, Theme.Dark])
def test_wallpaper_glass_stays_readable(qapp, mode, family) -> None:
    """柔和玻璃的底板：桌布最暗與最亮時，文字仍然清楚。"""
    c = theme_colors(mode, family, WindowMaterial.MICA, 100)
    red, green, blue, opacity = c.plate_tint
    plate = QColor(red, green, blue, round(opacity * 255)).name(QColor.NameFormat.HexArgb)
    for wallpaper in ("#000000", "#ffffff"):
        window = _over(c.glass_window, _over(plate, wallpaper))
        surface = _over(c.glass_surface, window)
        row = _over(c.subtle_hover, window)
        pairs = ((c.text_primary, row), (c.text_secondary, row), (c.text_secondary, window),
                 (c.text_secondary, surface), (c.text_accent, surface))
        assert [round(_contrast(*pair), 2) for pair in pairs if _contrast(*pair) < 4.5] == [], wallpaper


@pytest.mark.parametrize("material", [WindowMaterial.MICA, WindowMaterial.ACRYLIC])
def test_transparency_slider_goes_from_nearly_solid_to_clear(qapp, material) -> None:
    alphas = [
        QColor(theme_colors(Theme.Dark, ColorFamily.DEFAULT, material, percent).glass_window).alpha()
        for percent in (0, 50, 100)
    ]
    assert alphas[0] > 225
    assert alphas[0] > alphas[1] > alphas[2]


def test_solid_and_high_contrast_have_no_glass(qapp) -> None:
    assert theme_colors(Theme.Light) == theme_colors(Theme.Light, transparency=100)
    contrast = theme_colors(Theme.HighContrast, ColorFamily.DEFAULT, WindowMaterial.ACRYLIC, 100)
    assert contrast == theme_colors(Theme.HighContrast)


def test_unsupported_windows_stays_solid_and_says_why(make_window) -> None:
    """離屏模式沒有系統材質，和舊版 Windows 的情況相同。"""
    win = make_window(initial_material=WindowMaterial.ACRYLIC, initial_transparency=60)
    assert win.backdropEffect() == BackdropEffect.Solid
    assert win._glass_tint is None
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, parent=win)
    assert not dlg.material_combo.isEnabled() and not dlg.transparency_slider.isEnabled()
    assert dlg.card_material.description() == S.settings_material_unsupported
    # 換到支援的電腦時，仍會沿用原本的選擇
    win._save_current_state()
    assert win.settings_store.load().get_window_material() == WindowMaterial.ACRYLIC


@pytest.fixture
def windows_switch(monkeypatch):
    """用測試專用的位置代替 Windows 的「透明效果」，一開始是關閉的；回傳的函式模擬在 Windows 裡開關。"""
    monkeypatch.setattr(theme, "transparency_enabled", glass_plate.transparency_enabled)
    monkeypatch.setattr(glass_plate, "transparency_paused", lambda: False)

    def switch(on: bool) -> None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, glass_plate.PERSONALIZE_KEY) as key:
            winreg.SetValueEx(key, "EnableTransparency", 0, winreg.REG_DWORD, int(on))

    switch(False)
    return switch


def test_settings_can_switch_transparency_in_windows(qapp, glass_available, make_window, windows_switch) -> None:
    """設定裡的開關就是 Windows 的「透明效果」：打開變成玻璃，關掉換回實色。"""
    win = make_window(initial_transparency=60)
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, page=SettingsDialog.PAGE_APPEARANCE, parent=win)
    dlg.show()
    assert dlg.switch_transparency.isEnabled() and not dlg.switch_transparency.isOn()
    assert dlg.card_material.description() == S.settings_material_desc

    dlg.material_combo.setCurrentIndex(dlg.material_combo.findData(WindowMaterial.ACRYLIC.value))
    assert win.backdropEffect() == BackdropEffect.Solid
    assert dlg.card_material.description() == S.settings_material_windows_off
    assert dlg.card_transparency.description() == S.settings_transparency_off
    assert dlg.material_combo.isEnabled() and not dlg.transparency_slider.isEnabled()
    win._save_current_state()
    assert win.settings_store.load().get_window_material() == WindowMaterial.ACRYLIC
    assert not glass_plate.transparency_switched_on()  # 選了玻璃也不可以自己改 Windows 的設定

    dlg.switch_transparency.setIsOn(True)
    assert glass_plate.transparency_switched_on() and win.backdropEffect() == BackdropEffect.Acrylic
    assert dlg.transparency_slider.isEnabled() and dlg.card_material.description() == S.settings_material_desc

    dlg.switch_transparency.setIsOn(False)
    assert not glass_plate.transparency_switched_on() and win.backdropEffect() == BackdropEffect.Solid
    assert not dlg.transparency_slider.isEnabled()
    assert dlg.card_material.description() == S.settings_material_windows_off
    assert win.theme_manager.material == WindowMaterial.ACRYLIC  # 選好的材質仍會記著


def test_switch_follows_changes_made_in_windows(qapp, glass_available, make_window, windows_switch) -> None:
    win = make_window()
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, page=SettingsDialog.PAGE_APPEARANCE, parent=win)
    dlg.show()
    windows_switch(True)
    win.activateWindow()
    qapp.processEvents()
    dlg.activateWindow()  # 從 Windows 的設定切回來
    qapp.processEvents()
    assert dlg.switch_transparency.isOn() and glass_plate.transparency_switched_on()

    dlg.material_combo.setCurrentIndex(dlg.material_combo.findData(WindowMaterial.ACRYLIC.value))
    windows_switch(False)
    win.theme_manager.recheck_material()  # Windows 通知設定改了
    assert not dlg.switch_transparency.isOn() and win.backdropEffect() == BackdropEffect.Solid


def test_power_saver_is_explained_instead(qapp, glass_available, make_window, windows_switch, monkeypatch) -> None:
    """省電模式與遠端桌面時，「透明效果」開著也不會變成玻璃，要說明原因。"""
    monkeypatch.setattr(glass_plate, "transparency_paused", lambda: True)
    monkeypatch.setattr(dialogs_misc, "transparency_paused", lambda: True)
    windows_switch(True)
    win = make_window(initial_material=WindowMaterial.ACRYLIC)
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, page=SettingsDialog.PAGE_APPEARANCE, parent=win)
    assert dlg.switch_transparency.isOn() and not dlg.transparency_slider.isEnabled()
    assert dlg.card_material.description() == S.settings_material_paused
    assert dlg.card_transparency.description() == S.settings_transparency_off

    win.theme_manager.set_theme_mode(ThemeMode.HIGH_CONTRAST)
    assert dlg.card_material.description() == S.settings_material_high_contrast_note


def test_says_so_when_windows_refuses(qapp, glass_available, make_window, windows_switch, monkeypatch) -> None:
    def refuse(_on: bool) -> None:
        raise PermissionError(13, "存取被拒")

    monkeypatch.setattr(dialogs_misc, "switch_transparency", refuse)
    win = make_window(initial_material=WindowMaterial.ACRYLIC)
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, page=SettingsDialog.PAGE_APPEARANCE, parent=win)
    dlg.switch_transparency.setIsOn(True)
    assert dlg.card_windows_transparency.description() == S.settings_autostart_failed.format(error="存取被拒")
    assert not dlg.switch_transparency.isOn() and win.backdropEffect() == BackdropEffect.Solid


def test_settings_apply_immediately_and_are_saved(qapp, glass_available, make_window) -> None:
    win = make_window(initial_transparency=60)
    dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, parent=win)
    assert not dlg.transparency_slider.isEnabled()

    dlg.material_combo.setCurrentIndex(dlg.material_combo.findData(WindowMaterial.ACRYLIC.value))
    assert win.backdropEffect() == BackdropEffect.Acrylic
    assert dlg.transparency_slider.isEnabled()

    recolored = []
    win.theme_manager.theme_changed.connect(recolored.append)
    before = win._glass_tint.alpha()
    dlg.transparency_slider.setValue(100)
    assert win._glass_tint.alpha() < before
    assert "100%" in dlg.card_transparency.description()
    assert recolored == []  # 拖動滑桿不必重新上色整個程式

    dlg.accept()
    win._save_current_state()
    saved = win.settings_store.load()
    assert (saved.get_window_material(), saved.glass_transparency) == (WindowMaterial.ACRYLIC, 100)


def test_high_contrast_turns_glass_off_and_back_on(glass_available, make_window) -> None:
    win = make_window(initial_material=WindowMaterial.MICA, initial_transparency=60)
    assert win.backdropEffect() == BackdropEffect.Mica
    win.theme_manager.set_theme_mode(ThemeMode.HIGH_CONTRAST)
    assert win.backdropEffect() == BackdropEffect.Solid and win._glass_tint is None
    win.theme_manager.set_theme_mode(ThemeMode.DARK)
    assert win.backdropEffect() == BackdropEffect.Mica and win._glass_tint is not None


def _alpha_of(widget: QWidget) -> int:
    """元件自己畫出來的不透明度，不含上層視窗的底色。"""
    pixmap = QPixmap(widget.size())
    pixmap.fill(Qt.GlobalColor.transparent)
    widget.render(pixmap, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return pixmap.toImage().pixelColor(widget.width() // 2, widget.height() // 2).alpha()


def test_surfaces_let_the_backdrop_through(qapp) -> None:
    colors = theme_colors(Theme.Light, ColorFamily.DEFAULT, WindowMaterial.ACRYLIC, 100)
    host = QWidget()
    surface = Surface(host)
    surface.resize(80, 60)
    nav = NavList(host, name="nav")
    nav.resize(80, 60)
    assert _alpha_of(surface) == 255
    surface.set_glass(colors)
    assert _alpha_of(surface) == pytest.approx(QColor(colors.glass_surface).alpha(), abs=2)
    nav.set_glass(colors)
    assert _alpha_of(nav) == pytest.approx(QColor(colors.glass_window).alpha(), abs=2)


def test_title_bar_gets_the_window_tint_back(qapp, make_window, glass_available) -> None:
    """FluentQt 的標題列會把自己擦成全透明；沒補底色時，頂部會變成另一條顏色。"""
    win = make_window(initial_material=WindowMaterial.ACRYLIC, initial_transparency=60)
    under = win.title_underlay
    assert under.geometry() == win.titleBar().rect() and under.isVisible()
    assert _alpha_of(under) == pytest.approx(QColor(win.theme_manager.colors.glass_window).alpha(), abs=2)
    win.resize(win.width() + 60, win.height())
    qapp.processEvents()
    assert under.geometry() == win.titleBar().rect()
    win.theme_manager.set_material(WindowMaterial.SOLID)
    assert not under.isVisible()


@pytest.mark.parametrize(("raw", "expected"), [(250, 100), (-5, 0), ("abc", 60), (None, 60), (35, 35)])
def test_bad_transparency_in_settings_does_not_reset_everything(tmp_path, raw, expected) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"glass_transparency": raw, "window_material": "??", "sort_order": "title"}), "utf-8")
    settings = SettingsStore(path).load()
    assert settings.glass_transparency == expected
    assert settings.get_window_material() == WindowMaterial.SOLID
    assert settings.sort_order == "title"


def test_default_look_is_unchanged() -> None:
    assert AppSettings().get_window_material() == WindowMaterial.SOLID
