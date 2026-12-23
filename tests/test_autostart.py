"""開機時自動啟動：寫進 Windows 的啟動清單、讀回實際的狀態，以及設定視窗裡的開關。"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from courseshelf import autostart
from courseshelf.autostart import APPROVED_KEY, NAME, RUN_KEY  # 真正的位置；測試時 conftest 會換成別的
from courseshelf.i18n import S
from courseshelf.models import ThemeMode
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.theme import ThemeManager

winreg = pytest.importorskip("winreg", reason="只有 Windows 有啟動清單")
PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def exe(monkeypatch, tmp_path: Path) -> str:
    """假裝是裝在有空白與中文的資料夾裡的安裝版。"""
    path = str(tmp_path / "我的 程式" / "CourseShelf.exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", path)
    return path


@pytest.fixture
def open_settings(qapp, tmp_path: Path):
    opened = []

    def build() -> SettingsDialog:
        dialog = SettingsDialog(tmp_path, ThemeManager(qapp, ThemeMode.LIGHT))
        dialog.show()
        qapp.processEvents()
        opened.append(dialog)
        return dialog

    yield build
    for dialog in opened:
        dialog.close()


def write(key: str, value: object, kind: int) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
        winreg.SetValueEx(handle, NAME, 0, kind, value)


def mark(first: int) -> None:
    """Windows 記錄啟用或停用的格式：12 個位元組，後面是停用的時間。"""
    write(autostart.APPROVED_KEY, bytes([first] + [0] * 11), winreg.REG_BINARY)


def click(dialog: SettingsDialog) -> None:
    QTest.mouseClick(dialog.switch_autostart, Qt.MouseButton.LeftButton)


def test_tests_never_touch_the_real_startup_list() -> None:
    assert RUN_KEY.endswith(r"CurrentVersion\Run") and APPROVED_KEY.endswith(r"StartupApproved\Run")
    assert "CourseShelf-Tests" in autostart.RUN_KEY and "CourseShelf-Tests" in autostart.APPROVED_KEY


def test_off_until_the_user_turns_it_on(exe: str) -> None:
    assert not autostart.is_enabled()
    autostart.set_enabled(False)  # 本來就沒有時，關閉也不會出錯
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY) as key:
        command, kind = winreg.QueryValueEx(key, NAME)
    assert kind == winreg.REG_SZ
    autostart.set_enabled(False)
    assert not autostart.is_enabled() and autostart._read(autostart.RUN_KEY) is None

    # Windows 讀到的要是一個完整的路徑，不會在空白的地方斷開
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes, split.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)
    count = ctypes.c_int()
    parts = split(command, ctypes.byref(count))
    assert [parts[i] for i in range(count.value)] == [exe]


def test_follows_what_the_user_did_in_task_manager(exe: str) -> None:
    autostart.set_enabled(True)
    mark(3)
    assert not autostart.is_enabled()
    mark(2)
    assert autostart.is_enabled()
    mark(3)
    autostart.set_enabled(True)  # 在程式裡重新打開，要真的有效
    assert autostart.is_enabled()


def test_entry_of_another_folder_does_not_count(exe: str) -> None:
    write(autostart.RUN_KEY, r'"D:\舊的位置\CourseShelf.exe"', winreg.REG_SZ)
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart._read(autostart.RUN_KEY) == f'"{exe}"'


def test_switch_shows_and_changes_the_real_state(exe: str, open_settings) -> None:
    dialog = open_settings()
    assert dialog.switch_autostart.isEnabled() and not dialog.switch_autostart.isOn()
    assert dialog.card_autostart.description() == S.settings_autostart_desc
    click(dialog)
    assert dialog.switch_autostart.isOn() and autostart.is_enabled()
    assert open_settings().switch_autostart.isOn()
    click(dialog)
    assert not dialog.switch_autostart.isOn() and not autostart.is_enabled()


@pytest.mark.parametrize("was_on", [False, True])
def test_says_why_when_windows_refuses(exe: str, open_settings, monkeypatch, was_on: bool) -> None:
    autostart.set_enabled(was_on)
    dialog = open_settings()

    def refuse(on: bool) -> None:
        raise PermissionError(13, "存取被拒")

    with monkeypatch.context() as patch:
        patch.setattr(autostart, "set_enabled", refuse)
        click(dialog)
    assert dialog.switch_autostart.isOn() is was_on  # 撥回實際的狀態
    assert dialog.card_autostart.description() == S.settings_autostart_failed.format(error="存取被拒")
    assert dialog.switch_autostart.accessibleDescription() == dialog.card_autostart.description()
    click(dialog)  # 再按一次成功後，說明恢復原樣
    assert dialog.switch_autostart.isOn() is not was_on and autostart.is_enabled() is not was_on
    assert dialog.card_autostart.description() == S.settings_autostart_desc


def test_running_from_source_explains_why_it_is_off(open_settings) -> None:
    dialog = open_settings()
    assert not autostart.available() and not dialog.switch_autostart.isEnabled()
    assert dialog.card_autostart.description() == S.settings_autostart_unavailable
    click(dialog)
    assert not dialog.switch_autostart.isOn() and autostart._read(autostart.RUN_KEY) is None


def test_uninstaller_removes_the_same_entries() -> None:
    script = (PROJECT / "installer" / "CourseShelf.iss").read_text(encoding="utf-8-sig")
    for key in (RUN_KEY, APPROVED_KEY):
        assert f"RegDeleteValue(HKEY_CURRENT_USER, '{key}', '{NAME}');" in script
