"""Pytest 共用 Fixture 設定。"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import sys

import pytest

# 原生 Windows 桌面會限制頂層視窗的寬度，讓寬版測試受執行機解析度影響。
# 在建立 QApplication 前預設使用離屏平台，並隔離測試用的剪貼簿。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 避免一般介面測試在背景發送真實網路請求或啟動無頭瀏覽器
os.environ.setdefault("COURSESHELF_DISABLE_AUTO_WEB_FETCH", "1")
# 測試不可用到真正的 Google 登入代碼；需要時由測試自己換成模擬的
os.environ["COURSESHELF_GOOGLE_CLIENT"] = str(Path(__file__).with_name("no-google-client.json"))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import fluentqt
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from courseshelf import autostart
from courseshelf.db import CourseDatabase
from courseshelf.image_store import ImageStore
from courseshelf.models import AnimationMode
from courseshelf.paths import DataPaths
from courseshelf.ui import browser_view, glass_plate, motion
from fake_browser import FakeWeb
from film import Film


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app  # type: ignore[misc]
    # offscreen 平台在結束時若剪貼簿仍持有 QMimeData 會崩潰（真正的 Windows 剪貼簿不會），
    # 測試結束前先清空
    clipboard = app.clipboard()
    if clipboard is not None:
        clipboard.clear()


@pytest.fixture()
def temp_paths(tmp_path: Path) -> DataPaths:
    return DataPaths.create(tmp_path / "CourseShelfData")


@pytest.fixture()
def db(temp_paths: DataPaths) -> CourseDatabase:
    database = CourseDatabase(temp_paths.db_path)
    yield database
    database.close()


@pytest.fixture()
def image_store(temp_paths: DataPaths) -> ImageStore:
    return ImageStore(temp_paths.images_dir)


@pytest.fixture(autouse=True)
def _own_windows_settings(monkeypatch: pytest.MonkeyPatch):
    """不可動到使用者真正的開機啟動清單與「透明效果」：測試改用自己的位置，結束後刪除。"""
    root = rf"Software\CourseShelf-Tests-{os.getpid()}"
    keys = [rf"{root}\Run", rf"{root}\StartupApproved", rf"{root}\Personalize"]
    monkeypatch.setattr(autostart, "RUN_KEY", keys[0])
    monkeypatch.setattr(autostart, "APPROVED_KEY", keys[1])
    monkeypatch.setattr(glass_plate, "PERSONALIZE_KEY", keys[2])
    monkeypatch.setattr(glass_plate, "_announce_colors", lambda: None)
    yield
    if sys.platform == "win32":
        import winreg

        for key in [*keys, root]:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


@pytest.fixture(autouse=True)
def _no_real_web_pages(monkeypatch: pytest.MonkeyPatch):
    """「找課程」一律換成假的瀏覽器，不可連到真正的網站。"""
    FakeWeb.made, FakeWeb.missing = [], False
    monkeypatch.setattr(browser_view, "WebView", FakeWeb)


@pytest.fixture(autouse=True)
def _destroy_leftover_windows():
    """每個測試結束後銷毀還留著的視窗。

    測試建立的主視窗與對話框若一直不釋放，整套測試在同一個行程跑完（CI 就是這樣跑）時，
    累積上百個頂層視窗會讓 Qt 直接中止程式。只用 hide()＋deleteLater()，不呼叫 close()，
    以免觸發「上傳中確定要關閉嗎」之類的詢問視窗。
    """
    yield
    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        widget.hide()
        # 有上層的視窗與下拉清單由擁有者一起銷毀。先刪掉自動完成的清單，
        # QCompleter 解構時會再刪一次，Qt 就直接中止
        if widget.parent() is None and widget.windowType() != Qt.WindowType.Popup:
            widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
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


@pytest.fixture
def moving(qapp):
    """打開過場動畫。一般測試裡是關的，畫面才會馬上變成最後的樣子。"""
    policy = fluentqt.motion_policy()
    before, effects = policy.mode(), qapp.isEffectEnabled(Qt.UIEffect.UI_General)
    motion.apply(AnimationMode.ON)
    yield motion
    qapp.focusChanged.disconnect(motion._on_focus_changed)
    if motion._tips is not None:
        qapp.removeNativeEventFilter(motion._tips)
        motion._tips = None
    motion._tweens.clear()
    motion._goals.clear()
    motion._veils.clear()
    motion._on = motion._applied = False
    motion._mode = AnimationMode.OFF
    policy.setMode(before)
    qapp.setEffectEnabled(Qt.UIEffect.UI_General, effects)


@pytest.fixture
def film(qapp, moving, monkeypatch) -> Film:
    """一格一格播放過場動畫。"""
    film = Film(qapp)
    monkeypatch.setattr(motion, "time", film)
    return film
