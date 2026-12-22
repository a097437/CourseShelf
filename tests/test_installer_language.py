"""安裝精靈的語言選項，以及第一次啟動時沿用安裝語言。"""

from __future__ import annotations

from pathlib import Path
import re
import sys

import pytest

from courseshelf.i18n import DEFAULT_LANGUAGE, LANGUAGE_CHOICES, SIMPLIFIED, S
from courseshelf.settings_store import AppSettings, SettingsStore

ISS = (Path(__file__).resolve().parents[1] / "installer" / "CourseShelf.iss").read_text(encoding="utf-8-sig")


def _messages() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for language, key, text in re.findall(r"^(\w+)\.(\w+)=(.*)$", ISS, re.M):
        found.setdefault(language, {})[key] = text
    return found


def test_installer_offers_every_interface_language():
    languages = re.findall(r'^Name: "(\w+)"; MessagesFile:', ISS, re.M)
    messages = _messages()
    assert set(languages) == set(messages)
    assert {m["AppLanguage"] for m in messages.values()} == {code for code, _name in LANGUAGE_CHOICES}


def test_installer_texts_are_complete_and_match_the_program():
    messages = _messages()
    assert len({frozenset(m) for m in messages.values()}) == 1
    assert all(m["KeepData"].count("%1") == 1 for m in messages.values())
    assert messages["chinesetraditional"]["AppDisplayName"] == S.app_title
    assert messages["chinesesimplified"]["AppDisplayName"] == SIMPLIFIED["app_title"]
    # 換語言升級時要刪掉的捷徑，名稱必須和實際建立的相同
    for m in messages.values():
        for name in (m["AppDisplayName"], m["UninstallShortcut"]):
            assert f'Name: "{{group}}\\{name}.lnk"' in ISS


@pytest.fixture()
def installed(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "CourseShelf.exe"))
    return tmp_path / "install.ini"


@pytest.mark.parametrize("content, expected", [
    ("[Setup]\r\nLanguage=zh_CN\r\n", "zh_CN"),
    ("[Setup]\r\nLanguage=en\r\n", "en"),
    ("[Setup]\r\nLanguage=zh_TW\r\n", "zh_TW"),
    ("壞掉的內容", DEFAULT_LANGUAGE),
    (None, DEFAULT_LANGUAGE),
])
def test_first_start_uses_the_installer_language(installed, temp_paths, content, expected):
    if content is not None:
        installed.write_text(content, encoding="utf-8")
    assert SettingsStore(temp_paths.settings_path).load().language == expected


def test_saved_language_wins_over_the_installer(installed, temp_paths):
    installed.write_text("[Setup]\nLanguage=zh_CN\n", encoding="utf-8")
    store = SettingsStore(temp_paths.settings_path)
    store.save(AppSettings(language="en"))
    assert store.load().language == "en"


def test_running_from_source_ignores_the_installer(tmp_path, temp_paths, monkeypatch):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    (tmp_path / "install.ini").write_text("[Setup]\nLanguage=en\n", encoding="utf-8")
    assert SettingsStore(temp_paths.settings_path).load().language == DEFAULT_LANGUAGE
