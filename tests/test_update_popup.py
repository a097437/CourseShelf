"""發現新版本時跳出的視窗：版本號、更新內容、略過與更新，以及跳出的時機。"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from courseshelf import __version__
from courseshelf.db import CourseDatabase
from courseshelf.i18n import LANG_EN, LANG_ZH_CN, LANG_ZH_TW, S, set_language
from courseshelf.image_store import ImageStore
from courseshelf.models import ThemeMode, UpdateCheckResult
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import fluent as ui_fluent
from courseshelf.ui.dialogs_misc import UpdateDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.updater import SIMPLIFIED_NOTES_HEADING, notes_for_language

NOTES = "### 新增\n- **資料庫健檢**：找出遺失的資料夾\n\n" + "\n".join(f"- 第 {i} 項" for i in range(60))


def _update(version: str = "9.9.0", **changes) -> UpdateCheckResult:
    values = dict(
        current_version="1.7.0", latest_version=version, has_update=True, release_notes=NOTES,
        installer_url="https://github.com/a097437/CourseShelf/releases/download/v9.9.0/CourseShelf-Setup-9.9.0.exe",
    )
    return UpdateCheckResult(**{**values, **changes})


@pytest.fixture
def win(qapp, tmp_path: Path):
    paths = DataPaths.create(tmp_path / "data")
    window = MainWindow(
        paths=paths,
        db=CourseDatabase(paths.db_path),
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
        update_check_fn=_update,
    )
    window.UPDATE_PROMPT_RETRY_MS = 20
    window.show()
    qapp.processEvents()
    yield window
    window._pending_update = None
    window.close()


@pytest.fixture
def popups(monkeypatch):
    """記下跳出的視窗並立刻做出選擇，不會真的停在 exec()。"""
    seen: list[UpdateDialog] = []

    def _exec(dlg: UpdateDialog):
        seen.append(dlg)
        dlg.show()
        getattr(dlg, _exec.press).click()
        return dlg.result()

    _exec.press = "btn_later"
    monkeypatch.setattr(UpdateDialog, "exec", _exec)
    return seen, _exec


def test_startup_check_pops_up_with_version_and_formatted_notes(win, popups):
    seen, _choice = popups
    win._on_update_check_finished(_update(), False)
    (dlg,) = seen
    assert dlg.lbl_latest.text() == S.update_dialog_header.format(latest="9.9.0")
    text = dlg.notes_view.plainText()
    assert "資料庫健檢" in text and "#" not in text and "**" not in text
    assert win._settings.skipped_update_version == ""

    # 稍後再說：下次啟動還會再問
    win._on_update_check_finished(_update(), False)
    assert len(seen) == 2


def test_skip_is_remembered_until_a_newer_version(win, popups):
    seen, choice = popups
    choice.press = "btn_skip"
    win._on_update_check_finished(_update(), False)
    assert SettingsStore(win.paths.settings_path).load().skipped_update_version == "9.9.0"
    assert "9.9.0" in win.statusBar().currentMessage()

    win._on_update_check_finished(_update(), False)
    assert len(seen) == 1
    win._on_update_check_finished(_update(), True)  # 自己按「檢查最新版本」還是看得到
    assert len(seen) == 2
    win._on_update_check_finished(_update("9.9.1"), False)
    assert len(seen) == 3


def test_popup_waits_for_open_dialog_and_minimized_window(qapp, win, popups):
    seen, _choice = popups
    form = QDialog(win)
    form.setModal(True)
    form.show()
    win._on_update_check_finished(_update(), False)
    QTest.qWait(80)
    assert not seen
    form.close()
    win.showMinimized()
    QTest.qWait(80)
    assert not seen
    win.showNormal()
    QTest.qWait(80)
    assert len(seen) == 1
    QTest.qWait(80)
    assert len(seen) == 1


def test_enter_does_not_start_update_and_arrow_keys_scroll_notes(qapp):
    dlg = UpdateDialog(_update(), download_fn=lambda *_a, **_k: pytest.fail("不該開始下載"))
    dlg.show()
    dlg.activateWindow()
    qapp.processEvents()
    assert dlg.focusWidget() is dlg.notes_view
    QTest.keyClick(dlg.notes_view, Qt.Key.Key_Return)
    QTest.keyClick(dlg.notes_view, Qt.Key.Key_Space)
    assert dlg._download_thread is None and dlg.isVisible()

    bar = dlg.notes_view.scroll_bar()
    assert bar.maximum() > 0
    QTest.keyClick(dlg.notes_view, Qt.Key.Key_PageDown)
    QTest.qWait(300)
    assert bar.value() > 0
    QTest.keyClick(dlg.notes_view, Qt.Key.Key_Home)
    QTest.qWait(300)
    assert bar.value() == 0
    dlg.close()


def test_cannot_leave_while_downloading(qapp):
    release = threading.Event()

    def _download(_info, progress_callback):
        progress_callback(1, 2)
        release.wait(5)
        return Path("setup.exe")

    dlg = UpdateDialog(_update(), download_fn=_download)
    dlg.show()
    dlg.btn_install_now.click()
    try:
        assert not any(b.isEnabled() for b in (dlg.btn_skip, dlg.btn_later, dlg.btn_install_now))
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
        dlg.close()
        assert dlg.isVisible()
    finally:
        release.set()
    for _ in range(100):
        if not dlg.isVisible():
            break
        QTest.qWait(20)
    assert dlg.result() == QDialog.DialogCode.Accepted and not dlg.skipped
    assert dlg._download_thread.wait(2000)


def test_failed_download_gives_choices_back(qapp, monkeypatch):
    monkeypatch.setattr("courseshelf.ui.dialogs_misc.confirm", lambda *_a, **_k: False)

    def _download(*_a, **_k):
        raise OSError("斷線")

    dlg = UpdateDialog(_update(), download_fn=_download)
    dlg.show()
    dlg.btn_install_now.click()
    assert dlg._download_thread.wait(2000)
    QTest.qWait(50)
    assert all(b.isEnabled() for b in (dlg.btn_skip, dlg.btn_later, dlg.btn_install_now))
    dlg.close()


def test_notes_only_open_https_links(qapp, monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(ui_fluent.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    dlg = UpdateDialog(_update())
    for link in ("https://github.com/x", "file:///C:/Windows/notepad.exe", "ms-settings:about", "docs/a.md"):
        dlg.notes_view.linkActivated.emit(QUrl(link))
    assert opened == ["https://github.com/x"]
    dlg.close()


def test_release_notes_come_from_changelog():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("release_notes", root / "scripts" / "release_notes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    notes = module.release_notes(f"v{__version__}", (root / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert notes.strip() and "## [" not in notes
    sample = "# 更新紀錄\n\n## [1.1.0] - 2026-01-02\n\n### 新增\n- 甲\n\n## [1.0.0]\n- 乙\n"
    assert module.release_notes("v1.1.0", sample) == "### 新增\n- 甲\n"
    assert module.release_notes("1.0.0", sample) == "- 乙\n"
    with pytest.raises(ValueError):
        module.release_notes("v1.1", sample)

    # 發布說明有繁體與簡體，更新視窗只顯示符合介面語言的那一段
    both = module.bilingual_notes(f"v{__version__}")
    assert module.SIMPLIFIED_HEADING == SIMPLIFIED_NOTES_HEADING
    simplified = module.release_notes(f"v{__version__}", (root / "CHANGELOG.zh-CN.md").read_text(encoding="utf-8"))
    try:
        for language, expected in ((LANG_ZH_TW, notes), (LANG_EN, notes), (LANG_ZH_CN, simplified)):
            set_language(language)
            assert notes_for_language(both) == expected.strip()
            assert notes_for_language("只有繁體\n") == "只有繁體"
    finally:
        set_language(LANG_ZH_TW)
