"""一鍵複製附上封面圖片、單一執行個體保護、搜尋萬用字元與取代匯入前備份的測試。"""

from __future__ import annotations

import base64
import io
from pathlib import Path
import re

from PIL import Image
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf.clipboard_export import (
    EMBED_MAX_WIDTH,
    build_clipboard_payload,
    safe_filename,
)
from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import CopyImageMode, CopyListMode, CourseInput, ThemeMode
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.single_instance import SingleInstanceGuard, server_name_for
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _png_bytes(width: int, height: int, color=(200, 40, 40), mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _seed(db: CourseDatabase, store: ImageStore) -> dict[str, int]:
    big = store.save_image_from_bytes(_png_bytes(1200, 600))
    alpha = store.save_image_from_bytes(_png_bytes(300, 300, (0, 0, 255, 128), "RGBA"))
    ids = {}
    ids["hou"] = db.add_course(
        CourseInput(
            title="光影與色彩少女插畫",
            instructor="Houkiboshi",
            url="https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
            cloud_url="https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9",
            cloud_passcode="h7k9",
            image_filename=big,
        )
    ).id
    ids["kim"] = db.add_course(
        CourseInput(title="概念設計背景課", instructor="Kim", url="https://example.com/kim")
    ).id
    ids["lee"] = db.add_course(
        CourseInput(
            title='厚塗: 光影/基礎?',
            instructor="Lee",
            url="https://example.com/lee?a=1&b=<2>",
            image_filename=alpha,
        )
    ).id
    return ids


def test_payload_none_is_plain_text(temp_paths: DataPaths, db, image_store) -> None:
    _seed(db, image_store)
    courses = db.list_courses()
    payload = build_clipboard_payload(
        courses, CopyListMode.URL_AND_TITLE, CopyImageMode.NONE, image_store
    )
    assert payload.mime.text() == payload.text
    assert not payload.mime.hasHtml()
    assert not payload.mime.hasUrls()
    assert payload.image_count == 0


def test_payload_embed_html(temp_paths: DataPaths, db, image_store) -> None:
    _seed(db, image_store)
    courses = db.list_courses()
    payload = build_clipboard_payload(
        courses, CopyListMode.CLOUD_AND_TITLE, CopyImageMode.EMBED, image_store
    )
    assert payload.image_count == 2
    assert payload.missing_image_count == 1
    # 純文字仍保留，貼到記事本不受影響
    assert payload.mime.text() == payload.text
    assert "提取碼：h7k9" in payload.text

    html_text = payload.mime.html()
    assert html_text.count("<img ") == 2
    assert "data:image/jpeg;base64," in html_text  # 無透明度用 JPEG
    assert "data:image/png;base64," in html_text  # 有透明度保留 PNG
    assert '<a href="https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9">' in html_text
    assert "Lee｜厚塗: 光影/基礎?" in html_text

    # 網址中的特殊字元有跳脫，不會弄壞 HTML
    url_html = build_clipboard_payload(
        courses, CopyListMode.URL_AND_TITLE, CopyImageMode.EMBED, image_store
    ).mime.html()
    assert "b=&lt;2&gt;" in url_html
    assert "<2>" not in url_html

    # 大圖會縮到 EMBED_MAX_WIDTH 以內，控制剪貼簿大小
    jpeg_b64 = re.search(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", html_text).group(1)
    with Image.open(io.BytesIO(base64.b64decode(jpeg_b64))) as img:
        assert img.width == EMBED_MAX_WIDTH
        assert img.height == EMBED_MAX_WIDTH // 2


def test_payload_files_named_and_ordered(tmp_path: Path, db, image_store) -> None:
    _seed(db, image_store)
    courses = db.list_courses()
    payload = build_clipboard_payload(
        courses,
        CopyListMode.URL_AND_TITLE,
        CopyImageMode.FILES,
        image_store,
        temp_root=tmp_path / "clip",
    )
    assert payload.image_count == 2
    assert payload.mime.text() == payload.text
    files = [Path(u.toLocalFile()) for u in payload.mime.urls()]
    assert len(files) == 2
    assert all(f.is_file() for f in files)
    names = [f.name for f in files]
    # 依清單順序編號，檔名改成「繪師｜課名」且去掉 Windows 不允許的字元
    by_order = [c for c in courses if c.image_filename]
    for i, (name, course) in enumerate(zip(names, by_order), start=1):
        assert name.startswith(f"{i:02d} {course.instructor}｜")
        assert not set(name) & set('<>:"/\\|?*')
    # 多張圖時不放點陣圖（避免聊天軟體只貼出一張）
    assert not payload.mime.hasImage()


def test_payload_files_single_image_also_bitmap(tmp_path: Path, db, image_store) -> None:
    ids = _seed(db, image_store)
    course = db.get_course(ids["hou"])
    payload = build_clipboard_payload(
        [course],
        CopyListMode.URL_AND_TITLE,
        CopyImageMode.FILES,
        image_store,
        temp_root=tmp_path / "clip",
    )
    assert payload.image_count == 1
    assert payload.mime.hasImage()


def test_safe_filename() -> None:
    assert safe_filename('Lee｜厚塗: 光影/基礎?') == "Lee｜厚塗 光影 基礎"
    assert safe_filename("a" * 200) == "a" * 80
    assert safe_filename("trailing dots...") == "trailing dots"


def _make_window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    paths = DataPaths.create(tmp_path / "copy_images")
    db = CourseDatabase(paths.db_path)
    store = ImageStore(paths.images_dir)
    _seed(db, store)
    win = MainWindow(
        paths=paths,
        db=db,
        image_store=store,
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    win.resize(1200, 800)
    win.show()
    qapp.processEvents()
    return win


def test_toolbar_image_mode_persists_and_copies(qapp: QApplication, tmp_path: Path) -> None:
    win = _make_window(qapp, tmp_path)
    clipboard = QGuiApplication.clipboard()
    try:
        assert win.get_copy_image_mode() == CopyImageMode.NONE
        assert win.toolbar_act_copy_url.text() == S.action_copy_all_url

        win.copy_image_mode_actions[CopyImageMode.EMBED].trigger()
        assert win.get_copy_image_mode() == CopyImageMode.EMBED
        assert win.toolbar_act_copy_url.text() == S.action_copy_all_url + S.copy_with_images_suffix
        # 選擇會寫入設定檔
        assert SettingsStore(win.paths.settings_path).load().copy_image_mode == "embed"

        win.toolbar_act_copy_url.trigger()
        mime = clipboard.mimeData()
        assert "Kim｜概念設計背景課" in mime.text()
        assert mime.hasHtml() and mime.html().count("<img ") == 2
        assert S.status_copied_images_part.format(count=2) in win.statusBar().currentMessage()

        # 切回不含圖片：只有純文字
        win.copy_image_mode_actions[CopyImageMode.NONE].trigger()
        win.toolbar_act_copy_url.trigger()
        assert "Kim｜概念設計背景課" in clipboard.text()
        assert win.toolbar_act_copy_url.text() == S.action_copy_all_url
    finally:
        win.close()


def test_picker_image_options(qapp: QApplication, tmp_path: Path) -> None:
    win = _make_window(qapp, tmp_path)
    clipboard = QGuiApplication.clipboard()
    try:
        win.set_copy_image_mode(CopyImageMode.EMBED)
        dialog = win.action_open_copy_select_dialog(exec_dialog=False)
        # 挑課視窗帶入目前的圖片設定
        assert dialog.chosen_image_mode == CopyImageMode.EMBED

        dialog.check_only_with_image()
        assert {c.instructor for c in dialog.checked_courses()} == {"Houkiboshi", "Lee"}
        assert dialog.lbl_image_info.text() == S.picker_image_info.format(with_image=2)

        # 在挑課視窗改成附上圖片檔，複製後主畫面設定也跟著改
        dialog.set_image_mode(CopyImageMode.FILES)
        dialog.btn_copy_url.click()
        win.apply_copy_select_result(dialog)
        assert win.get_copy_image_mode() == CopyImageMode.FILES
        mime = clipboard.mimeData()
        assert len(mime.urls()) == 2
        assert "Kim｜" not in mime.text()
    finally:
        win.close()


def test_single_instance_guard(qapp: QApplication, tmp_path: Path) -> None:
    name = server_name_for(tmp_path / "guard") + "-test"
    first = SingleInstanceGuard(name)
    second = SingleInstanceGuard(name)
    activated: list[bool] = []
    first.activation_requested.connect(lambda: activated.append(True))
    try:
        assert first.try_acquire() is True
        assert second.try_acquire() is False
        for _ in range(40):
            QTest.qWait(25)
            if activated:
                break
        assert activated, "第二次啟動應喚醒第一個視窗"
    finally:
        first.release()
        second.release()
    # 第一個結束後，可以重新取得
    third = SingleInstanceGuard(name)
    try:
        assert third.try_acquire() is True
    finally:
        third.release()


def test_search_treats_percent_and_underscore_literally(db) -> None:
    db.add_course(CourseInput(title="打折 100% 課程"))
    db.add_course(CourseInput(title="1000 張練習"))
    db.add_course(CourseInput(title="file_name 教學"))
    db.add_course(CourseInput(title="filexname 教學"))
    assert [c.title for c in db.list_courses(search="100%")] == ["打折 100% 課程"]
    assert [c.title for c in db.list_courses(search="file_name")] == ["file_name 教學"]


def test_replace_import_makes_safety_backup_first(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from courseshelf.backup import export_backup_zip
    from courseshelf.ui import main_window as mw

    win = _make_window(qapp, tmp_path)
    try:
        backup_zip = tmp_path / "other.zip"
        other_paths = DataPaths.create(tmp_path / "other")
        other_db = CourseDatabase(other_paths.db_path)
        other_db.add_course(CourseInput(title="只有一門的備份"))
        export_backup_zip(other_db, ImageStore(other_paths.images_dir), backup_zip)
        other_db.close()

        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(backup_zip), ""))
        )

        class _ReplaceMode:
            DialogCode = mw.BackupImportModeDialog.DialogCode

            def __init__(self, *a, **k):
                self.selected_mode = "replace"

            def exec(self):
                return self.DialogCode.Accepted

        monkeypatch.setattr(mw, "BackupImportModeDialog", _ReplaceMode)
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        )
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        assert not list(win.paths.backups_dir.glob("auto-before-replace-import-*.zip"))
        win.action_import_backup()
        safety = list(win.paths.backups_dir.glob("auto-before-replace-import-*.zip"))
        assert len(safety) == 1
        assert [c.title for c in win.db.list_courses()] == ["只有一門的備份"]

        # 保險備份裡是取代前的 3 門課，可以完整還原
        restore_db = CourseDatabase(tmp_path / "restore.db")
        from courseshelf.backup import import_backup_zip

        import_backup_zip(restore_db, ImageStore(tmp_path / "restore_img"), safety[0], mode="replace")
        assert restore_db.count_courses() == 3
        restore_db.close()
    finally:
        win.close()
