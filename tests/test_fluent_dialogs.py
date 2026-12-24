"""各個工作視窗與訊息視窗：文字、按鈕、鍵盤焦點、主題切換與共用元件。"""

from datetime import date
from pathlib import Path
import re

import fluentqt
import pytest
from PySide6.QtCore import QDate, QEvent, QPoint, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLineEdit, QMessageBox, QStyle, QWidget

from courseshelf.extractors import Extractor
from courseshelf.i18n import S, current_language, set_language
from courseshelf.models import ColorFamily, CopyImageMode, CourseInput, ThemeMode, UpdateCheckResult
from courseshelf.ui import messages
from courseshelf.ui.batch_check_dialog import BatchCheckDialog
from courseshelf.ui.copy_select_dialog import CopySelectDialog
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.dialogs_misc import BackupImportModeDialog, SettingsDialog, UpdateDialog
from courseshelf.ui.filter_picker import ColorDialog
from courseshelf.ui.fluent import Notice, button
from courseshelf.ui.folder_tools import ExtractDialog, FolderTreeDialog, RenameDialog
from courseshelf.ui.form_widgets import OptionalDateField
from courseshelf.ui.health_dialog import HealthDialog
from courseshelf.ui.help_dialog import HelpDialog
from courseshelf.ui.messages import PRIMARY, SECONDARY, MessageDialog, ask_text, choose, confirm, inform
from courseshelf.ui.purchase_dialog import PurchaseDialog
from courseshelf.ui.rclone_upload import UploadLogDialog, UploadManager, UploadPlanDialog
from courseshelf.ui.stats_dialog import StatsDialog
from courseshelf.ui.theme import ThemeManager, Tone, current_colors
from courseshelf.ui.work_dialog import WorkDialog
from film import without_motion

DIALOGS = (
    "form", "purchase", "settings", "import", "update", "batch", "picker", "tree", "rename", "extract",
    "upload_plan", "upload_log", "health", "color", "stats", "help",
)


@pytest.fixture
def host(qapp):
    widget = QWidget()
    yield widget
    widget.deleteLater()


@pytest.fixture
def theme(qapp):
    manager = ThemeManager(qapp, ThemeMode.LIGHT)
    yield manager
    manager.set_theme_mode(ThemeMode.LIGHT)


@pytest.fixture
def make_dialog(host, theme, db, image_store, temp_paths, tmp_path: Path):
    folder = tmp_path / "Course A"
    folder.mkdir()
    (folder / "a.zip").write_bytes(b"x")
    for title in ("Alpha", "Beta", "Gamma"):
        db.add_course(CourseInput(title=title, instructor="Kim", local_folder=str(folder)))
    courses = db.list_courses()
    update = UpdateCheckResult(
        has_update=True, current_version="1.0.0", latest_version="9.9.9", release_notes="-",
        installer_url="https://example.com/a.exe", release_url="https://example.com",
    )
    targets = [(c, c.local_folder) for c in courses]
    factories = {
        "form": lambda: CourseFormDialog(db, image_store, course=courses[0], parent=host),
        "purchase": lambda: PurchaseDialog(courses[0], channels=["A"], parent=host),
        "settings": lambda: SettingsDialog(tmp_path, theme, language=current_language(), parent=host),
        "import": lambda: BackupImportModeDialog("a.zip", parent=host),
        "update": lambda: UpdateDialog(update, parent=host),
        "batch": lambda: BatchCheckDialog(lambda: courses, host),
        "picker": lambda: CopySelectDialog(courses, set(), host, image_mode=CopyImageMode.EMBED),
        "tree": lambda: FolderTreeDialog(courses[0], "a/", host),
        "rename": lambda: RenameDialog(courses, "", host),
        "extract": lambda: ExtractDialog(courses[0], str(folder), [Extractor("7z", "7z.exe")], parent=host),
        "upload_plan": lambda: UploadPlanDialog(targets, exe="rclone.exe", remote="r:x", parent=host),
        "upload_log": lambda: UploadLogDialog(UploadManager(host), host),
        "health": lambda: _checked_health(db, image_store, host),
        "color": lambda: ColorDialog(host),
        "stats": lambda: StatsDialog(db, temp_paths, host),
        "help": lambda: HelpDialog(host, shortcuts=[("A", [("B", "Ctrl+B")])], show_me=lambda _section: None),
    }
    return lambda name: factories[name]()


def _checked_health(db, image_store, host) -> HealthDialog:
    """資料夾、重複課程與孤兒圖片都有內容，三頁的元件才會都出現。"""
    for title in ("甲", "乙") if current_language() != "en" else ("Same", "Copy"):
        db.add_course(CourseInput(title=title, url="https://a.co/x", local_folder="C:\\Missing"))
    (image_store.images_dir / "mine.png").write_bytes(b"x")
    dlg = HealthDialog(db, image_store, host, edit_course=lambda _c: None, delete_course=lambda _c: None)
    dlg.start_check()
    assert dlg.wait_done()
    return dlg


def _show(app: QApplication, widget: QWidget) -> None:
    widget.show()
    for _ in range(4):
        app.processEvents()


# ---------------------------------------------------------------- 所有視窗共通


def test_every_dialog_is_in_the_list(make_dialog):
    """新增工作視窗時要加進 DIALOGS，下面的檢查才不會漏掉它。"""
    def all_kinds(kind: type) -> set[type]:
        return {found for child in kind.__subclasses__() for found in {child} | all_kinds(child)}

    ours = {kind for kind in all_kinds(WorkDialog) if kind.__module__.startswith("courseshelf.")}
    assert ours == {type(make_dialog(name)) for name in DIALOGS}


@pytest.mark.parametrize("name", DIALOGS)
def test_every_control_in_a_dialog_has_motion(qapp, moving, make_dialog, name):
    dlg = make_dialog(name)
    _show(qapp, dlg)
    assert without_motion(dlg) == []


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en"])
@pytest.mark.parametrize("name", DIALOGS)
def test_dialog_texts_names_and_layout(qapp, make_dialog, name, language):
    """每個視窗：沒有另一種語言的內建文字、按鈕都有名稱且沒被壓縮、內容不會橫向捲動。"""
    original = current_language()
    set_language(language)
    try:
        dlg = make_dialog(name)
        assert isinstance(dlg, WorkDialog) and dlg.windowTitle()
        if name == "form":
            dlg.resize(940, 660)  # 離屏模式的螢幕只有 800 像素寬，視窗會被縮小
        _show(qapp, dlg)
        wrong = re.compile(r"[A-Za-z]{4,}") if language != "en" else re.compile(r"[\u4e00-\u9fff]")
        allowed = {
            "CourseShelf", "Rclone", "rclone", "GitHub", "Google", "Windows", "gdrive", "Language", "English", "Courses",
            "copy", "Word", "OneNote", "Gmail", "Notion", "Zip", "backups", "courses", "images", "transfers", "bwlimit",
            "https", "instructor", "title", "platform", "channel", "purchase_date", "year", "media", "purchase", "date",
        }
        found, unnamed, squeezed = [], [], []
        widgets, areas = [], []
        for page in range(dlg.pages.count() if name in ("health", "settings", "form", "help") else 1):  # 分頁的視窗每頁都要看
            if name == "health":
                dlg.tabs.setSelectedIndex(page)
                _show(qapp, dlg)
            elif name in ("settings", "form", "help") and page < dlg.nav.count():
                dlg.nav.set_selected(page)
                _show(qapp, dlg)
                assert dlg.pages.currentIndex() == page
            widgets += [w for w in dlg.findChildren(QWidget) if w.isVisible()]
            areas += [
                a.horizontalScrollBar().maximum() for a in dlg.findChildren(fluentqt.ScrollView) if a.isVisible()
            ]
        for w in widgets:
            texts = [w.accessibleName()]
            if isinstance(w, QAbstractButton):
                texts += [w.text(), w.toolTip()]
                if not any(texts):
                    unnamed.append((type(w).__name__, type(w.parent()).__name__))
                if w.text() and w.width() < w.minimumSizeHint().width():
                    squeezed.append(w.text())
            for text in texts:
                if language == "en" and text == S.settings_language_label:
                    continue  # 語言欄位刻意中英並列
                if any(h not in allowed for h in wrong.findall(re.sub(r"[A-Za-z]:\\\S*|\S+\.exe\S*", "", text))):
                    found.append((type(w).__name__, text))
        assert (found, unnamed, squeezed) == ([], [], [])
        assert not any(areas)
    finally:
        set_language(original)


@pytest.mark.parametrize("name", DIALOGS)
def test_dialog_follows_theme_while_open(qapp, theme, make_dialog, name):
    """視窗開著時切換主題，底色要跟著換；一般 Qt 底色不可留在舊主題。"""
    dlg = make_dialog(name)
    _show(qapp, dlg)
    theme.set_theme_mode(ThemeMode.DARK)
    for _ in range(4):
        qapp.processEvents()
    assert current_colors() is theme.colors
    corner = dlg.grab().toImage().pixelColor(3, 3)
    assert corner.name().lower() == theme.colors.bg_window.lower()


def test_only_one_accent_button_per_dialog(qapp, make_dialog):
    """設計規則：強調色按鈕只留給主要動作。"""
    for name in DIALOGS:
        dlg = make_dialog(name)
        accents = [
            b.text() for b in dlg.findChildren(fluentqt.Button) if b.fluentStyle() == fluentqt.Button.ButtonStyle.Accent
        ]
        assert len(accents) <= 1, (name, accents)


# ---------------------------------------------------------------- 訊息視窗


def _during(app: QApplication, action) -> None:
    """訊息視窗出現後執行 action（視窗會卡住呼叫端，所以用計時器）。"""

    def run() -> None:
        dlg = app.activeModalWidget()
        try:
            assert isinstance(dlg, MessageDialog) and dlg.isVisible()
            action(dlg)
        except BaseException:
            dlg.close()  # 不關掉的話測試會一直卡在 exec()
            raise

    QTimer.singleShot(80, app, run)


def _click(dlg: MessageDialog, text: str) -> None:
    next(b for b in dlg.findChildren(QAbstractButton) if b.isVisible() and b.text() == text).click()


def test_confirm_returns_choice_and_focuses_cancel(qapp, host):
    seen: list[list[str]] = []
    focused: list[str] = []

    def look(dlg: MessageDialog) -> None:
        seen.append([b.text() for b in dlg.findChildren(QAbstractButton) if b.isVisible() and b.text()])
        focused.append(dlg.focusWidget().text())

    _during(qapp, lambda d: (look(d), _click(d, "刪除")))
    assert confirm(host, "刪除課程", "確定嗎？", "刪除") is True
    _during(qapp, lambda d: (look(d), _click(d, S.form_btn_cancel)))
    assert confirm(host, "下載", "要下載嗎？", "下載", safe=True) is False
    assert [sorted(t) for t in seen] == [sorted(["刪除", S.form_btn_cancel]), sorted(["下載", S.form_btn_cancel])]
    assert focused == [S.form_btn_cancel, "下載"]  # 會損失資料時預設停在取消


@pytest.mark.parametrize("visible", [True, False])
def test_message_is_separate_modal_window(qapp, host, visible):
    """訊息不可畫在上層視窗裡：上層太小會被切掉，上層關掉或沒顯示時會一直卡住。"""
    host.setGeometry(100, 100, 200, 120)
    host.setVisible(visible)

    def look(dlg: MessageDialog) -> None:
        assert dlg.isWindow() and dlg.windowModality() == Qt.WindowModality.ApplicationModal
        if visible:
            assert (dlg.geometry().center() - host.frameGeometry().center()).manhattanLength() < 200
            assert dlg.windowHandle().transientParent() is host.windowHandle()
        _click(dlg, "好")

    _during(qapp, look)
    assert choose(host, "標題", "內容", "好") == PRIMARY


def test_message_blocks_other_windows(qapp, host):
    """還沒回答前，其他視窗（例如查重、上傳日誌）不可操作，和以前的訊息視窗一樣。"""
    clicked: list[str] = []
    other = QWidget()
    btn = button("別的", other, on_click=lambda: clicked.append("別的"))
    btn.resize(80, 32)
    _show(qapp, other)
    center = btn.rect().center()
    QTest.mouseClick(other.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    assert clicked == ["別的"]  # 平常按得到

    def try_click(dlg: MessageDialog) -> None:
        QTest.mouseClick(other.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        qapp.processEvents()
        _click(dlg, S.msg_btn_ok)

    _during(qapp, try_click)
    inform(host, "標題", "內容")
    assert clicked == ["別的"]


def test_escape_cancels_message(qapp, host):
    _during(qapp, lambda d: QTest.keyClick(d, Qt.Key.Key_Escape))
    assert confirm(host, "刪除", "確定嗎？", "刪除") is False


def test_choose_and_inform(qapp, host):
    _during(qapp, lambda d: _click(d, "二"))
    assert choose(host, "標題", "內容", "一", "二") == SECONDARY
    _during(qapp, lambda d: _click(d, "一"))
    assert choose(host, "標題", "內容", "一", "二") == PRIMARY
    _during(qapp, lambda d: _click(d, S.msg_btn_ok))
    assert inform(host, "標題", "內容") is None


def test_ask_text(qapp, host):
    def type_and_accept(dlg) -> None:
        edit = dlg.findChild(QLineEdit)
        assert edit.hasFocus() or dlg.focusWidget() is edit
        edit.setText("插畫, 光影")
        _click(dlg, "加上")

    _during(qapp, type_and_accept)
    assert ask_text(host, "標籤", "要加的標籤：", "加上") == "插畫, 光影"
    _during(qapp, lambda d: _click(d, S.form_btn_cancel))
    assert ask_text(host, "標籤", "要加的標籤：", "加上", "舊值") is None


def test_long_message_scrolls_instead_of_growing(qapp, host):
    text = "\n".join(f"E:\\課程\\資料夾 {i}" for i in range(200))
    dlg = MessageDialog(host, "標題", text, close="好")
    _show(qapp, dlg)
    assert dlg.height() < 640
    assert dlg.findChild(fluentqt.TextEdit).toPlainText() == text


def test_app_does_not_use_plain_qt_message_boxes():
    """Qt 內建的訊息視窗沒有 Fluent 外觀，按鈕也只有「是／否」。"""
    root = Path(messages.__file__).parent
    names = (QMessageBox.__name__, "QInputDialog", "QDialogButtonBox")
    used = [p.name for p in root.glob("*.py") if any(n in p.read_text(encoding="utf-8") for n in names)]
    assert used == []


# ---------------------------------------------------------------- 共用元件


def test_notice_hides_when_empty_and_changes_tone(qapp, host):
    notice = Notice(host, Tone.CAUTION)
    assert notice.isHidden()
    notice.set_message("快到期了", Tone.CRITICAL)
    assert not notice.isHidden() and notice.text() == "快到期了"
    assert notice.heightForWidth(120) > 0
    notice.setText("")
    assert notice.isHidden()


def test_optional_date_field(qapp, host):
    field = OptionalDateField(host)
    assert field.iso() == "" and not field.btn_clear.isEnabled()
    field.date_edit.setDate(QDate(2026, 12, 5))
    assert field.iso() == "2026-12-05" and field.btn_clear.isEnabled()
    field.btn_clear.click()
    assert field.iso() == "" and not field.btn_clear.isEnabled()
    field.set_iso(date.today().isoformat())
    assert field.iso() == date.today().isoformat()
    field.set_iso("亂寫")
    assert field.iso() == ""


def test_picker_row_and_checkbox_clicks_toggle_once(qapp, make_dialog):
    """點文字與點勾選框都只切換一次；空白鍵也可以勾選。"""
    dlg = make_dialog("picker")
    _show(qapp, dlg)
    table = dlg.table
    index = table.cells.index(0, 0)
    rect = table.visualRect(index)
    box = QPoint(rect.left() + 4 + table.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth) // 2, rect.center().y())
    course_id = dlg._courses[0].id
    for expected, pos in enumerate((rect.center(), rect.center(), box, box)):
        QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        assert (course_id in dlg.checked_ids) is (expected % 2 == 0), expected
    table.setCurrentIndex(index)
    QTest.keyClick(table, Qt.Key.Key_Space)
    assert dlg.checked_ids == [course_id]
    assert dlg.btn_copy_url.isEnabled()


def test_work_dialog_actions_and_defaults(qapp):
    dlg = WorkDialog("標題")
    main, cancel, side = button("儲存", dlg), button("取消", dlg), button("刪除", dlg)
    dlg.add_action(cancel)
    dlg.add_action(main, default=True)
    dlg.add_side_action(side)
    _show(qapp, dlg)
    assert side.x() < cancel.x() < main.x()
    assert main.isDefault() and not cancel.isDefault() and not cancel.autoDefault() and not side.autoDefault()
    main.clicked.connect(dlg.accept)
    QTest.keyClick(dlg, Qt.Key.Key_Return)
    assert dlg.result() == 1


def test_settings_cards_grow_with_wrapped_text(qapp, make_dialog):
    """說明換行時卡片要跟著變高，否則文字會被切掉。"""
    dlg = make_dialog("settings")
    _show(qapp, dlg)
    dlg.resize(dlg.minimumWidth(), dlg.height())
    for page in range(dlg.pages.count()):
        dlg.nav.set_selected(page)
        for _ in range(4):
            qapp.processEvents()
        for card in dlg.pages.currentWidget().findChildren(fluentqt.SettingCard):
            assert card.height() >= card.heightForWidth(card.width()), card.title()


def test_settings_family_switch_updates_open_dialog(qapp, theme, make_dialog):
    dlg = make_dialog("settings")
    _show(qapp, dlg)
    dlg.family_combo.setCurrentIndex(dlg.family_combo.findData(ColorFamily.MORANDI_SAGE.value))
    qapp.sendPostedEvents(None, QEvent.Type.PolishRequest)
    assert theme.family == ColorFamily.MORANDI_SAGE and current_colors() is theme.colors
    dlg.family_combo.setCurrentIndex(dlg.family_combo.findData(ColorFamily.DEFAULT.value))
