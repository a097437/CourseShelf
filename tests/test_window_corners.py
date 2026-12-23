"""主視窗的大圓角：沒有最大化時才有，玻璃材質靠後面的底板，而且圓弧邊緣仍可拖曳改變大小。"""

import ctypes
from ctypes import wintypes

from fluentqt import Theme
from fluentqt.windowing import BackdropEffect
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QGuiApplication, QImage, QRegion
from PySide6.QtWidgets import QWidget

from courseshelf.models import ColorFamily, CourseInput, ThemeMode, WindowMaterial
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import main_window, theme, window_corners
from courseshelf.ui.glass_plate import make_plate
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager, glass_supported, theme_colors
from courseshelf.ui.window_corners import GRIP, RADIUS, SYSTEM_BACKDROP, RoundCorners, WindowPos, corner_at


@pytest.fixture
def win(qapp, temp_paths, db, image_store, monkeypatch):
    monkeypatch.setattr(window_corners, "corners_supported", lambda: True)
    monkeypatch.setattr(RoundCorners, "_apply_frame", lambda self: None)  # 測試不更動真正的視窗外框
    db.add_course(CourseInput(title="課程"))
    window = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path),
                        ThemeManager(qapp, ThemeMode.LIGHT), enable_startup_update_check=False)
    window.show()
    window.resize(1000, 700)
    _settle(qapp)
    yield window
    window.close()


def _settle(app) -> None:
    for _ in range(5):
        app.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        app.processEvents()


def _alphas(window) -> list[int]:
    """四個角最外側的不透明度。"""
    image = QImage(window.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    window.render(image, QPoint(), QRegion())
    w, h = window.width() - 1, window.height() - 1
    assert image.pixelColor(w // 2, h).alpha() == image.pixelColor(0, h // 2).alpha() == 255
    return [image.pixelColor(x, y).alpha() for x, y in ((2, 2), (w - 2, 2), (2, h - 2), (w - 2, h - 2))]


def test_corners_are_cut_only_when_not_maximized(qapp, win) -> None:
    assert win.corners.is_round() and _alphas(win) == [0, 0, 0, 0]
    win.resize(1200, 760)
    _settle(qapp)
    assert _alphas(win) == [0, 0, 0, 0]
    win.showMaximized()
    _settle(qapp)
    assert not win.corners.is_round() and _alphas(win) == [255] * 4
    win.showNormal()
    _settle(qapp)
    assert _alphas(win) == [0, 0, 0, 0]


class _FakePlate:
    """只記下被呼叫的內容，不建立真正的視窗。"""

    def __init__(self) -> None:
        self.looks, self.alive = [], True

    def set_look(self, _tint, *, wallpaper: bool) -> None:
        self.looks.append(wallpaper)

    def follow(self) -> None:
        pass

    def destroy(self) -> None:
        self.alive = False


@pytest.fixture
def plates(monkeypatch):
    """`transparency` 是 Windows 有沒有透明效果，`working` 是底板做不做得出來。"""
    state = {"transparency": True, "working": True, "made": []}

    def make(*_args):
        state["made"].append(_FakePlate() if state["working"] else None)
        return state["made"][-1]

    monkeypatch.setattr(theme, "glass_supported", lambda: True)
    monkeypatch.setattr(theme, "transparency_enabled", lambda: state["transparency"])
    monkeypatch.setattr(window_corners, "make_plate", make)
    return state


@pytest.fixture
def glass_win(win, plates, monkeypatch):
    def apply_frame(corners) -> None:
        corners._sync_plate()
        corners._watch(True)

    monkeypatch.setattr(RoundCorners, "_apply_frame", apply_frame)
    return win


def _look(material: WindowMaterial):
    return theme_colors(Theme.Light, ColorFamily.DEFAULT, material, 60)


def test_glass_is_round_with_a_plate_behind(glass_win, plates) -> None:
    corners = glass_win.corners
    corners.set_look(_look(WindowMaterial.ACRYLIC))
    corners.set_look(_look(WindowMaterial.MICA))
    [plate] = plates["made"]
    assert corners.has_plate() and corners.is_round() and _alphas(glass_win) == [0, 0, 0, 0]
    assert plate.looks == [False, True]  # 柔和玻璃只透出桌布
    corners.set_look(_look(WindowMaterial.SOLID))
    assert not plate.alive and not corners.has_plate() and corners.is_round()


def test_plate_goes_away_when_the_window_closes(qapp, glass_win, plates) -> None:
    glass_win.corners.set_look(_look(WindowMaterial.ACRYLIC))
    glass_win.close()
    assert not plates["made"][0].alive


@pytest.mark.parametrize("material", [WindowMaterial.MICA, WindowMaterial.ACRYLIC])
def test_no_transparency_in_windows_looks_like_solid(qapp, glass_win, plates, material) -> None:
    """Windows 的「透明效果」關閉時，玻璃是一片不透明的灰色和小圓角，所以用實色與大圓角；打開後會自己換回來。"""
    corners, themes = glass_win.corners, glass_win.theme_manager
    solid, effect = themes.colors, main_window._BACKDROPS[material]

    def windows_says(message: int, transparency: bool) -> None:
        plates["transparency"] = transparency
        corners.hwnd = 1234
        msg = wintypes.MSG(hWnd=corners.hwnd, message=message)
        corners._filter.nativeEventFilter(b"", ctypes.addressof(msg))
        _settle(qapp)

    plates["transparency"] = False
    themes.set_material(material)
    assert themes.material == material and themes.colors == solid  # 使用者選的還記著
    assert plates["made"] == [] and glass_win.backdropEffect() == BackdropEffect.Solid
    assert corners.is_round() and _alphas(glass_win) == [0, 0, 0, 0]

    windows_says(0x001A, True)  # 使用者打開「透明效果」
    assert corners.has_plate() and corners.is_round() and glass_win.backdropEffect() == effect
    assert themes.colors.material == material and glass_win._glass_tint is not None

    windows_says(0x0218, False)  # 進入省電模式
    assert not plates["made"][0].alive and not corners.has_plate() and corners.is_round()
    assert themes.colors == solid and glass_win.backdropEffect() == BackdropEffect.Solid
    themes.set_material(WindowMaterial.SOLID)


def test_unrelated_windows_settings_do_not_recolor(qapp, glass_win, plates) -> None:
    """Windows 常常發出設定改變的通知；玻璃沒有變時，不可重新上色整個程式。"""
    themes, recolored = glass_win.theme_manager, []
    themes.set_material(WindowMaterial.ACRYLIC)
    for mode in (ThemeMode.LIGHT, ThemeMode.HIGH_CONTRAST):  # 高對比固定用實色
        themes.set_theme_mode(mode)
        themes.theme_changed.connect(recolored.append)
        themes.recheck_material()
        themes.theme_changed.disconnect(recolored.append)
    assert recolored == []
    themes.set_theme_mode(ThemeMode.LIGHT)
    themes.set_material(WindowMaterial.SOLID)


def test_system_glass_is_hidden_again_when_the_frame_changes(glass_win, monkeypatch) -> None:
    """FluentQt 重新打開系統的玻璃後，會要求 Windows 重算外框；那時要再關一次。"""
    hidden = []
    monkeypatch.setattr(RoundCorners, "hide_system_glass", lambda self: hidden.append(self.has_plate()))
    corners = glass_win.corners
    corners.set_look(_look(WindowMaterial.ACRYLIC))
    corners.hwnd = 1234

    def position_changed(flags: int) -> None:
        pos = WindowPos(flags=flags)
        message = wintypes.MSG(hWnd=corners.hwnd, message=0x0047, lParam=ctypes.addressof(pos))
        corners._filter.nativeEventFilter(b"", ctypes.addressof(message))

    position_changed(0x0003)  # 只是換了前後順序
    assert hidden == []
    position_changed(0x0023)
    assert hidden == [True]


def test_broken_plate_is_not_retried(glass_win, plates) -> None:
    plates["working"] = False
    glass_win.corners.set_look(_look(WindowMaterial.ACRYLIC))
    glass_win.corners.set_look(_look(WindowMaterial.MICA))
    assert plates["made"] == [None]
    assert not glass_win.corners.is_round() and _alphas(glass_win) == [255] * 4


def test_real_plate_stays_right_behind_its_window(qapp) -> None:
    """離屏模式沒有真正的視窗；用 QT_QPA_PLATFORM=windows 執行時才會檢查。"""
    if QGuiApplication.platformName() != "windows":
        pytest.skip("需要真正的 Windows 視窗")
    owner = QWidget()
    owner.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    owner.setGeometry(200, 200, 300, 200)
    owner.show()
    plate = make_plate(int(owner.winId()), RADIUS)
    assert plate is not None
    plate.set_look((255, 255, 255, 0.5), wallpaper=False)
    user32 = ctypes.windll.user32

    def rect(hwnd) -> tuple:
        box = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(box))
        return box.left, box.top, box.right, box.bottom

    for size in ((300, 200), (420, 260)):
        owner.resize(*size)
        owner.move(owner.x() + 20, owner.y() + 10)
        _settle(qapp)
        plate.follow()
        assert user32.IsWindowVisible(wintypes.HWND(plate.hwnd)) and rect(plate.hwnd) == rect(int(owner.winId()))
    owner.hide()
    plate.follow()
    assert not user32.IsWindowVisible(wintypes.HWND(plate.hwnd))
    hwnd = plate.hwnd
    plate.destroy()
    assert not user32.IsWindow(wintypes.HWND(hwnd))


def test_first_open_leaves_no_square_glass(qapp, temp_paths, db, image_store, monkeypatch) -> None:
    """系統的玻璃會填滿方形，有底板時一直都要關著；離屏模式沒有玻璃，用 QT_QPA_PLATFORM=windows 執行時才會檢查。"""
    if not glass_supported():
        pytest.skip("需要真正的 Windows 視窗")
    monkeypatch.setattr(theme, "transparency_enabled", lambda: True)  # 測試用的電腦可能關掉了「透明效果」
    themes = ThemeManager(qapp, ThemeMode.DARK, initial_material=WindowMaterial.ACRYLIC)
    window = MainWindow(temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), themes,
                        enable_startup_update_check=False)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)

    def system_glass() -> int:
        _settle(qapp)
        value = wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(int(window.winId())), SYSTEM_BACKDROP, ctypes.byref(value), ctypes.sizeof(value)
        )
        return value.value

    off = 1
    window.show()
    assert window.corners.has_plate() and system_glass() == off
    themes.set_material(WindowMaterial.MICA)
    themes.set_theme_mode(ThemeMode.LIGHT)
    assert system_glass() == off
    themes.set_material(WindowMaterial.ACRYLIC)
    qapp.sendEvent(window, QEvent(QEvent.Type.DevicePixelRatioChange))  # 換到縮放比例不同的螢幕
    assert system_glass() == off
    monkeypatch.setattr(theme, "transparency_enabled", lambda: False)
    themes.recheck_material()
    assert not window.corners.has_plate() and window.corners.is_round() and system_glass() == off
    monkeypatch.setattr(theme, "transparency_enabled", lambda: True)
    themes.recheck_material()
    assert window.corners.has_plate() and system_glass() == off
    window.close()


def test_drawer_does_not_cover_the_corners(qapp, win) -> None:
    win.course_view.setCurrentIndex(win.course_model.index(0, 0))
    win._open_overlay()
    _settle(qapp)
    win.drawer_view.raise_()
    _settle(qapp)
    assert win.is_drawer_visible() and _alphas(win) == [0, 0, 0, 0]


def test_corner_edge_can_be_dragged() -> None:
    size = (1000, 700, RADIUS, GRIP)
    near = RADIUS * 0.3  # 圓弧中間那一點，離兩邊都是半徑的 0.29 倍
    assert corner_at(near, near, *size) == (False, False)
    assert corner_at(1000 - near, near, *size) == (True, False)
    assert corner_at(near, 700 - near, *size) == (False, True)
    assert corner_at(1000 - near, 700 - near, *size) == (True, True)
    for x, y in ((RADIUS, RADIUS), (500, 3), (3, 350), (500, 350), (1000 - 27, 24)):  # 最後一個是關閉按鈕
        assert corner_at(x, y, *size) is None
