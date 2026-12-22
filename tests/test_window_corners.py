"""主視窗的大圓角：只用在實色、沒有最大化的視窗，而且圓弧邊緣仍可拖曳改變大小。"""

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QImage, QRegion

from courseshelf.models import CourseInput, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import window_corners
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.ui.window_corners import GRIP, RADIUS, RoundCorners, corner_at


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


def test_glass_keeps_the_system_corners(qapp, win) -> None:
    win.corners.set_enabled(False)
    assert not win.corners.is_round() and _alphas(win) == [255] * 4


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
