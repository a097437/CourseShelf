"""v1.4 階段 6：介面語言設定（繁體中文／English）。"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re

import fluentqt
from PySide6.QtCore import Qt, QTranslator
import pytest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QWidget,
)

from courseshelf.db import CourseDatabase
from courseshelf.i18n import (
    LANG_EN,
    LANG_ZH_TW,
    S,
    Strings,
    current_language,
    install_qt_translation,
    language_display_name,
    normalize_language,
    set_language,
)
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, Ownership, SubtitleType, ThemeMode, format_price
from courseshelf.paths import DataPaths
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui.batch_check_dialog import BatchCheckDialog
from courseshelf.ui.course_delegate import attr_badges_for
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.url_parser import detect_cloud_provider_label, parse_course_url

CJK = re.compile(r"[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]")
# 使用者名稱可能是中文，路徑（例如資料夾、7-Zip 位置）不算介面文字
WIN_PATH = re.compile(r"[A-Za-z]:\\[^\s()]*")


@pytest.fixture()
def english():
    set_language(LANG_EN)
    try:
        yield
    finally:
        set_language(LANG_ZH_TW)


def test_set_language_switches_and_restores() -> None:
    assert current_language() == LANG_ZH_TW
    zh_title = Strings().app_title
    try:
        assert set_language("en-US") == LANG_EN
        assert S.app_title == "CourseShelf"
        assert format_price(0) == "Free"
        assert detect_cloud_provider_label("https://pan.baidu.com/s/1abc") == "Baidu Netdisk"
        assert current_language() == LANG_EN
    finally:
        set_language(LANG_ZH_TW)
    assert S.app_title == zh_title
    assert format_price(0) == "免費"
    assert detect_cloud_provider_label("https://pan.baidu.com/s/1abc") == "百度網盤"
    assert normalize_language("") == LANG_ZH_TW
    assert normalize_language("fr") == LANG_ZH_TW
    assert language_display_name("en") == "English"


def test_language_setting_roundtrip_and_old_files(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    # v1.3 的設定檔沒有 language 欄位 → 維持繁體中文
    path.write_text(json.dumps({"theme_mode": "dark"}), encoding="utf-8")
    store = SettingsStore(path)
    assert store.load().language == LANG_ZH_TW
    settings = AppSettings(language=LANG_EN)
    store.save(settings)
    assert store.load().language == LANG_EN
    path.write_text(json.dumps({"language": "klingon"}), encoding="utf-8")
    assert store.load().language == LANG_ZH_TW


def _visible_texts(root: QWidget, skip: tuple[QWidget, ...] = ()) -> list[str]:
    """收集視窗內使用者看得到的介面文字（略過使用者自己輸入的資料欄位）。"""
    texts: list[str] = [root.windowTitle()]
    for w in [root, *root.findChildren(QWidget)]:
        if any(w is s or s.isAncestorOf(w) for s in skip):
            continue
        texts += [w.toolTip(), w.accessibleName()]
        if isinstance(w, QLabel):
            texts.append(w.text())
        elif isinstance(w, QAbstractButton):
            texts.append(w.text())
        elif isinstance(w, (fluentqt.SettingCard, fluentqt.SettingGroup)):
            texts += [w.title(), w.description()]
        elif isinstance(w, (QLineEdit, QPlainTextEdit, fluentqt.TextEdit, fluentqt.DataGrid)):
            texts.append(w.placeholderText())
        elif isinstance(w, QComboBox):
            texts.extend(w.itemText(i) for i in range(w.count()))
        elif isinstance(w, QHeaderView) and w.model() is not None and w.orientation() == Qt.Orientation.Horizontal:
            texts.extend(str(w.model().headerData(c, w.orientation()) or "") for c in range(w.count()))
        # 選單本身也是子元件，上面的迴圈已逐一讀到它們的項目，不必再呼叫 act.menu()。
        # PySide6 6.9 對 Qt 內部建立的選單（例如選單列的「更多」按鈕）呼叫 menu() 後，
        # 暫時物件被回收時會連帶刪掉真正的選單。
        texts.extend(act.text() for act in w.actions())
    return [t for t in texts if t and CJK.search(WIN_PATH.sub("", t))]


def _window(qapp: QApplication, base: Path) -> MainWindow:
    paths = DataPaths.create(base)
    win = MainWindow(
        paths=paths,
        db=CourseDatabase(paths.db_path),
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    win.resize(1400, 860)
    return win


def test_english_ui_has_no_chinese_text(qapp: QApplication, tmp_path: Path, english) -> None:
    win = _window(qapp, tmp_path / "data")
    try:
        cid = win.db.add_course(
            CourseInput(
                title="Character Lighting",
                instructor="Alex",
                url="https://www.udemy.com/course/lighting/",
                cloud_url="https://pan.baidu.com/s/1abcdEFG",
                cloud_passcode="ab12",
                subtitle_type=SubtitleType.ZH_TW.value,
                tags=["Painting"],
                price_amount=500,
                purchase_channel="Group buy",
            )
        ).id
        win.db.add_course(CourseInput(title="Wishlist Course", ownership=Ownership.WISHLIST.value))
        win.refresh_tags()
        win.refresh_courses()
        win.show()
        qapp.processEvents()
        win.drawer.set_course(win.db.get_course(cid))
        qapp.processEvents()

        assert win.windowTitle().startswith("CourseShelf")
        leftovers = _visible_texts(win)
        assert leftovers == []
        assert win.status_count_label.text().count(" | ") >= 1
        badges = [text for text, _ in attr_badges_for(win.db.get_course(cid))]
        assert "Baidu" in badges and "Trad. CN subs" in badges

        dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, language=LANG_EN, parent=win)
        # 語言欄位刻意中英並列，選單項目用各語言自己的名稱
        assert set(_visible_texts(dlg, skip=(dlg.language_combo,))) == {S.settings_language_label}
        dlg.deleteLater()

        check = BatchCheckDialog(lambda: win.db.list_courses(), win)
        assert _visible_texts(check) == []
        check.deleteLater()

        form = CourseFormDialog(win.db, win.image_store, parent=win)
        assert _visible_texts(form) == []
        form.deleteLater()
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_qt_standard_texts_follow_language(qapp: QApplication) -> None:
    """確認視窗的按鈕與輸入框右鍵選單是 Qt 內建文字，不在 i18n.py 裡。"""

    def texts() -> list[str]:
        buttons = QMessageBox.StandardButton
        box = QMessageBox(QMessageBox.Icon.Question, "", "", buttons.Yes | buttons.No | buttons.Close | buttons.Ok)
        edit = QLineEdit()
        menu = edit.createStandardContextMenu()
        return [b.text() for b in box.buttons()] + [a.text() for a in menu.actions() if a.text()]

    try:
        set_language(LANG_EN)
        assert not install_qt_translation(qapp)
        assert not any(CJK.search(t) for t in texts())
        set_language(LANG_ZH_TW)
        assert install_qt_translation(qapp)
        assert all(CJK.search(t) for t in texts())
    finally:
        set_language(LANG_ZH_TW)
        for translator in qapp.findChildren(QTranslator):
            qapp.removeTranslator(translator)
            translator.deleteLater()


def test_coloso_site_name_follows_language(english) -> None:
    assert parse_course_url("https://coloso.global/products/kim01").site_label == "Global"
    set_language(LANG_ZH_TW)
    assert parse_course_url("https://coloso.global/products/kim01").site_label == "國際站"


def test_no_text_is_read_while_modules_load() -> None:
    """在函式外讀 S.欄位，文字會固定成載入當下的語言，之後切換也不會變。"""

    def reads(node: ast.AST) -> list[int]:
        lines = []
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                defaults = [d for d in (*child.args.defaults, *child.args.kw_defaults) if d is not None]
                lines += [line for d in defaults for line in reads(ast.Expression(d))]
                continue
            if isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id == "S":
                lines.append(child.lineno)
            lines += reads(child)
        return lines

    root = Path(__file__).resolve().parents[1] / "courseshelf"
    found = {p.name: reads(ast.parse(p.read_text(encoding="utf-8"))) for p in root.rglob("*.py")}
    assert {name: lines for name, lines in found.items() if lines} == {}


def test_settings_dialog_saves_language(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "data")
    try:
        dlg = SettingsDialog(win.paths.base_dir, win.theme_manager, language=LANG_ZH_TW, parent=win)
        assert dlg.language == LANG_ZH_TW and not dlg.language_changed
        dlg.language_combo.setCurrentIndex(dlg.language_combo.findData(LANG_EN))
        assert dlg.language == LANG_EN and dlg.language_changed
        dlg.deleteLater()

        # 走主視窗流程：關閉設定後寫入 settings.json，介面本身要等重新啟動才換語言
        import courseshelf.ui.main_window as mw

        class FakeDialog(SettingsDialog):
            def exec(self) -> int:  # noqa: D401 - 測試替身
                self.language_combo.setCurrentIndex(self.language_combo.findData(LANG_EN))
                return 0

        original = mw.SettingsDialog
        mw.SettingsDialog = FakeDialog
        try:
            win.action_open_settings()
        finally:
            mw.SettingsDialog = original
        assert SettingsStore(win.paths.settings_path).load().language == LANG_EN
        assert current_language() == LANG_ZH_TW
        assert "English" in win.statusBar().currentMessage()
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()
