"""簡體中文介面：每段文字都有翻譯、用詞是大陸習慣，畫面上沒有殘留繁體字。"""

from __future__ import annotations

import ctypes
import re
import string
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QLocale, QTranslator
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QMenu, QMessageBox, QWidget

from courseshelf.db import CourseDatabase
from courseshelf.i18n import (
    LANG_EN,
    LANG_ZH_CN,
    LANG_ZH_TW,
    SIMPLIFIED,
    S,
    Strings,
    current_language,
    install_qt_translation,
    language_display_name,
    normalize_language,
    set_language,
)
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, Ownership, SubtitleType, ThemeMode
from courseshelf.paths import DataPaths
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.fluent import MonoText, apply_language_font
from courseshelf.ui.form_widgets import _calendar_locale
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager

ROOT = Path(__file__).resolve().parents[1]
TRADITIONAL = {name: getattr(Strings(), name) for name in SIMPLIFIED}
# 只換字形、沒換成大陸說法的詞
TAIWAN_TERMS = re.compile(
    "软体|档案|资料夹|资料库|程式|网路|伺服器|预设|连结|连线|汇出|汇入|贴上|剪贴簿|储存|搜寻|设定|检视|视窗|"
    "资讯|讯息|硬碟|磁碟|云端(?!硬盘)|压缩档|资源回收筒|终端机|指令|日志档|绘师|影片|拖曳|支援|登入|帐号|范本|伫列|侦测|"
    "辨识|远端|萤幕|开启|套用|介面|略过|复原|目前清单|代号|愿望清单"
)


def to_simplified(text: str) -> str:
    """用 Windows 內建的字元轉換；結果和原文不同，就表示還有繁體字。"""
    if not text:
        return text
    convert = ctypes.windll.kernel32.LCMapStringEx
    size = convert("zh-CN", 0x02000000, text, len(text), None, 0, None, None, 0)
    out = ctypes.create_unicode_buffer(size + 1)
    convert("zh-CN", 0x02000000, text, len(text), out, size, None, None, 0)
    return out.value[:size]


@pytest.fixture
def simplified():
    set_language(LANG_ZH_CN)
    try:
        yield
    finally:
        set_language(LANG_ZH_TW)


def test_every_string_is_translated_with_same_structure() -> None:
    assert list(SIMPLIFIED) == list(Strings.__dataclass_fields__)

    def shape(text: str) -> tuple:
        fields = sorted(f + (spec or "") for _, f, spec, _ in string.Formatter().parse(text) if f)
        return fields, re.findall(r"&(\w)", text), text.count("\n"), re.findall(r"\*\.\w+", text)

    assert [n for n, text in SIMPLIFIED.items() if not text.strip() or shape(text) != shape(TRADITIONAL[n])] == []


def test_wording_is_mainland_style() -> None:
    assert {n: t for n, t in SIMPLIFIED.items() if TAIWAN_TERMS.search(t) or re.search("[「」後於]", t)} == {}


@pytest.mark.skipif(sys.platform != "win32", reason="用到 Windows 的字元轉換")
def test_no_traditional_characters_left() -> None:
    assert to_simplified("資料夾") == "资料夹"
    assert {n: t for n, t in SIMPLIFIED.items() if to_simplified(t) != t} == {}


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("zh_CN", LANG_ZH_CN), ("zh-CN", LANG_ZH_CN), ("zh-Hans", LANG_ZH_CN), ("zh_SG", LANG_ZH_CN),
        ("zh_TW", LANG_ZH_TW), ("zh-Hant-HK", LANG_ZH_TW), ("zh", LANG_ZH_TW), ("", LANG_ZH_TW), ("en-GB", LANG_EN),
    ],
)
def test_language_codes(code: str, expected: str) -> None:
    assert normalize_language(code) == expected


def test_switching_saving_and_calendar(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(language=LANG_ZH_CN))
    assert store.load().language == LANG_ZH_CN and language_display_name("zh-CN") == "简体中文"
    try:
        assert set_language(LANG_ZH_CN) == current_language() == LANG_ZH_CN
        assert S.menu_file == "文件(&F)"
        assert _calendar_locale().script() == QLocale.Script.SimplifiedHanScript
        assert set_language(LANG_EN) and S.menu_file == "&File"
    finally:
        set_language(LANG_ZH_TW)
    assert S.menu_file == "檔案(&F)"
    assert _calendar_locale().script() == QLocale.Script.TraditionalHanScript


@pytest.mark.skipif(sys.platform != "win32", reason="用到 Windows 的字元轉換")
def test_main_window_and_qt_texts_have_no_traditional(qapp: QApplication, tmp_path: Path, simplified) -> None:
    assert install_qt_translation(qapp)
    paths = DataPaths.create(tmp_path / "data")
    win = MainWindow(
        paths=paths, db=CourseDatabase(paths.db_path), image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    try:
        win.resize(1400, 860)
        course = win.db.add_course(CourseInput(
            title="角色设计", instructor="Alex", url="https://coloso.global/products/kim01",
            cloud_url="https://pan.baidu.com/s/1abcdEFG", cloud_passcode="ab12", tags=["插画"],
            subtitle_type=SubtitleType.ZH_CN.value, purchase_channel="团购", price_amount=500,
        ))
        win.db.add_course(CourseInput(title="心愿课程", ownership=Ownership.WISHLIST.value))
        win.refresh_all()
        win.show()
        win.drawer.set_course(course)
        qapp.processEvents()
        settings = SettingsDialog(tmp_path, win.theme_manager, language=LANG_ZH_CN, parent=win)
        buttons = QMessageBox.StandardButton
        box = QMessageBox(QMessageBox.Icon.Question, "", "", buttons.Yes | buttons.No | buttons.Close, win)
        edit = QLineEdit(win)
        texts = [a.text() for a in edit.createStandardContextMenu().actions()] + [win.windowTitle()]
        for w in (*win.findChildren(QWidget), box, settings):
            texts += [w.toolTip(), w.accessibleName(), w.accessibleDescription(), w.windowTitle()]
            texts += [a.text() for a in w.actions()]
            if isinstance(w, (QLabel, QAbstractButton)):
                texts.append(w.text())
            elif isinstance(w, QLineEdit):
                texts.append(w.placeholderText())
            elif isinstance(w, QMenu):
                texts.append(w.title())
            elif isinstance(w, QComboBox) and w is not settings.language_combo:
                texts += [w.itemText(i) for i in range(w.count())]
        # 路徑裡的使用者名稱不算介面文字
        shown = {re.sub(r"[A-Za-z]:\\[^\s（）]*", "", t) for t in texts} - {"繁體中文"}
        left = {t for t in shown if to_simplified(t) != t}
        assert len(texts) > 300 and left == set()
        assert any("复制" in t for t in texts)
    finally:
        win.close()
        for translator in qapp.findChildren(QTranslator):
            qapp.removeTranslator(translator)
            translator.deleteLater()


def test_font_follows_language(qapp: QApplication, simplified) -> None:
    names = ("FluentQt UI Text", "FluentQt UI Heading", "FluentQt UI Display")
    before = {n: QFont.substitutes(n) for n in names}
    app_font = QFont(qapp.font())
    try:
        for name in names:
            QFont.removeSubstitutions(name)
        set_language(LANG_ZH_TW)
        apply_language_font(qapp)
        assert not QFont.substitutes(names[0]) and qapp.font().families() == app_font.families()
        assert "Microsoft JhengHei UI" in MonoText().font().families()
        set_language(LANG_ZH_CN)
        apply_language_font(qapp)
        assert all(QFont.substitutes(n)[0] == "microsoft yahei ui" for n in names)
        assert qapp.font().families() == ["Microsoft YaHei UI"] and qapp.font().pointSize() == app_font.pointSize()
        assert "Microsoft YaHei UI" in MonoText().font().families()
    finally:
        for name, families in before.items():
            QFont.removeSubstitutions(name)
            if families:
                QFont.insertSubstitutions(name, families)
        qapp.setFont(app_font)


@pytest.mark.skipif(sys.platform != "win32", reason="用到 Windows 的字元轉換")
@pytest.mark.parametrize("name", ["README.zh-CN.md", "CHANGELOG.zh-CN.md"])
def test_github_pages_are_simplified(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8").replace("繁體中文", "")  # 語言名稱用該語言自己的寫法
    assert [line for line in text.splitlines() if to_simplified(line) != line] == []
    assert TAIWAN_TERMS.findall(text) == [] and re.findall("[「」]", text) == []


def test_readmes_have_the_same_sections_and_valid_links() -> None:
    pages = {n: (ROOT / n).read_text(encoding="utf-8") for n in ("README.md", "README.zh-CN.md", "README.en.md")}
    levels = {n: re.findall(r"^#{2,3}(?= )", re.sub(r"```.*?```", "", t, flags=re.S), re.M) for n, t in pages.items()}
    assert levels["README.md"] == levels["README.zh-CN.md"]
    for name, text in pages.items():
        assert all(f"({other})" in text for other in pages), name
        links = [u for u in re.findall(r"\]\(([^)#]+)\)", text) if not u.startswith("http")]
        assert [u for u in links if not (ROOT / u).exists()] == [], name
