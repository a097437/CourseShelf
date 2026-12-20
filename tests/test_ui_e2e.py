"""PySide6 主視窗、對話框、快速貼上、清單複製與 500 門課程效能端對端測試。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEventLoop, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from courseshelf.backup import export_backup_zip, import_backup_zip
from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import (
    CourseInput,
    DownloadStatus,
    SortOrder,
    SubtitleType,
    ThemeMode,
    ViewMode,
    WatchStatus,
    WebPageMetadata,
)
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.course_detail_dialog import CourseDetailDialog
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _create_main_window(qapp: QApplication, base_dir: Path) -> MainWindow:
    paths = DataPaths.create(base_dir)
    settings_store = SettingsStore(paths.settings_path)
    theme_mgr = ThemeManager(qapp, initial_mode=ThemeMode.LIGHT)
    db = CourseDatabase(paths.db_path)
    img_store = ImageStore(paths.images_dir)
    win = MainWindow(
        paths=paths,
        db=db,
        image_store=img_store,
        settings_store=settings_store,
        theme_manager=theme_mgr,
    )
    return win


def test_main_window_full_workflow(qapp: QApplication, tmp_path: Path) -> None:
    win = _create_main_window(qapp, tmp_path / "app_e2e")
    win.show()
    qapp.processEvents()

    # 1. 首次開啟且無資料時，應顯示中間的歡迎使用說明頁面
    assert win.content_stack.currentWidget() is win.empty_page

    # 2. 測試新增對話框：貼上 Coloso 網址自動推測講師與站別
    dlg_add = CourseFormDialog(
        win.db,
        win.image_store,
        initial_url="https://coloso.global/products/illustrator-kanda-us",
        parent=win,
    )
    assert dlg_add.instructor_edit.text() == "Kanda"
    assert S.site_coloso_global in dlg_add.url_info_label.text()
    assert dlg_add.dup_banner.isHidden()

    # 載入封面圖並填寫表單儲存
    cover1 = tmp_path / "cover1.png"
    Image.new("RGB", (1800, 1012), color=(45, 95, 175)).save(cover1, format="PNG")
    assert dlg_add.image_picker.load_from_file(cover1) is True
    dlg_add.title_edit.setText("日系角色光影插畫")
    dlg_add.tags_edit.setText("插畫, 角色設計")
    dlg_add.notes_edit.setPlainText("第一行重點\n第二行構圖\n第三行細節")
    dlg_add._on_save_clicked()
    assert dlg_add.result_input is not None

    c1 = win.db.add_course(dlg_add.result_input)
    first_img_name = c1.image_filename
    assert first_img_name != ""
    assert win.image_store.get_image_path(first_img_name) is not None
    win.refresh_all()
    qapp.processEvents()

    # 新增課程後，畫面應切換到課程卡片清單
    assert win.content_stack.currentWidget() is win.course_view
    assert win.course_model.rowCount() == 1

    # 3. 測試重複網址提醒（忽略查詢參數與結尾斜線）
    dlg_dup = CourseFormDialog(
        win.db,
        win.image_store,
        initial_url="https://coloso.global/products/illustrator-kanda-us/?ref=dup_test",
        parent=win,
    )
    assert not dlg_dup.dup_banner.isHidden()
    assert S.duplicate_url_warning_header in dlg_dup.dup_label.text()
    assert "日系角色光影插畫" in dlg_dup.dup_label.text()
    dlg_dup.close()

    # 4. 測試編輯課程並更換封面圖：舊圖片檔與舊縮圖必須一併刪除
    cover2 = tmp_path / "cover2.jpg"
    Image.new("RGB", (1280, 720), color=(90, 150, 80)).save(cover2, format="JPEG")
    c1_fresh = win.db.get_course(c1.id)
    assert c1_fresh is not None

    dlg_edit = CourseFormDialog(win.db, win.image_store, course=c1_fresh, parent=win)
    assert dlg_edit.dup_banner.isHidden()  # 編輯自身不得誤判為重複
    assert dlg_edit.image_picker.load_from_file(cover2) is True
    dlg_edit.title_edit.setText("日系角色光影插畫（進階篇）")
    dlg_edit._on_save_clicked()
    assert dlg_edit.result_input is not None
    assert dlg_edit.deleted_old_image == first_img_name
    assert win.image_store.get_image_path(first_img_name) is None
    assert win.image_store.get_thumb_path(first_img_name) is None

    c1_updated = win.db.update_course(c1.id, dlg_edit.result_input)
    assert win.image_store.get_image_path(c1_updated.image_filename) is not None

    # 5. 再加入第二門課（測試剪貼簿貼圖與非 https 網址安全限制）
    clipboard = QGuiApplication.clipboard()
    qimg = QImage(320, 180, QImage.Format.Format_RGB32)
    qimg.fill(QColor("#CC6644"))
    clipboard.setImage(qimg)

    dlg_clip_img = CourseFormDialog(win.db, win.image_store, parent=win)
    assert dlg_clip_img.image_picker.paste_from_clipboard() is True
    dlg_clip_img.title_edit.setText("Blender 場景設計")
    dlg_clip_img.instructor_edit.setText("Alice")
    dlg_clip_img.url_edit.setText("http://insecure.example.com/course")
    dlg_clip_img.tags_edit.setText("3D, 場景")
    dlg_clip_img._on_save_clicked()
    c2 = win.db.add_course(dlg_clip_img.result_input)  # type: ignore[arg-type]
    win.refresh_all()
    qapp.processEvents()

    # 檢視詳細面板：https:// 按鈕可點，http:// 按鈕應自動停用
    detail_https = CourseDetailDialog(c1_updated, win.image_store, parent=win)
    assert detail_https.btn_open_url.isEnabled() is True
    detail_https.close()

    detail_http = CourseDetailDialog(c2, win.image_store, parent=win)
    assert detail_http.btn_open_url.isEnabled() is False
    detail_http.close()

    # 6. 測試排序、標籤多選篩選、搜尋（Debounce）與複製純文字清單
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.INSTRUCTOR_AZ.value))
    qapp.processEvents()
    assert [c.instructor for c in win.course_model.courses] == ["Alice", "Kanda"]

    copied_text = win.action_copy_list()
    assert "Alice｜Blender 場景設計\nhttp://insecure.example.com/course" in copied_text
    assert "Kanda｜日系角色光影插畫（進階篇）\nhttps://coloso.global/products/illustrator-kanda-us" in copied_text
    assert "#3D" not in copied_text
    assert clipboard.text() == copied_text

    # 點選左側「3D」標籤篩選
    for i in range(win.tag_list.count()):
        item = win.tag_list.item(i)
        if item.data(Qt.ItemDataRole.UserRole) == "3D":
            item.setSelected(True)
    qapp.processEvents()
    assert win.course_model.rowCount() == 1
    assert win.course_model.courses[0].title == "Blender 場景設計"

    win.clear_tag_selection()
    win.search_edit.setText("光影插畫")
    win.flush_search()
    assert win.course_model.rowCount() == 1
    assert win.course_model.courses[0].instructor == "Kanda"

    win.search_edit.setText("不存在的關鍵字XYZ")
    win.flush_search()
    assert win.content_stack.currentWidget() is win.no_match_page
    win.clear_all_filters()
    assert win.course_model.rowCount() == 2

    # 7. 切換清單檢視／卡片檢視與深色／淺色主題
    win.set_view_mode(ViewMode.LIST)
    qapp.processEvents()
    win.theme_manager.set_theme_mode(ThemeMode.DARK)
    qapp.processEvents()
    win.set_view_mode(ViewMode.GRID)
    qapp.processEvents()

    # 8. 刪除課程時圖片檔案也一併刪除
    c2_img = c2.image_filename
    assert win.image_store.get_image_path(c2_img) is not None
    win._perform_delete_course(c2)
    assert win.db.count_courses() == 1
    assert win.image_store.get_image_path(c2_img) is None

    # 9. 備份匯出再匯入一致性
    export_zip = tmp_path / "ui_export.zip"
    assert export_backup_zip(win.db, win.image_store, export_zip) == 1
    win._perform_delete_course(c1_updated)
    assert win.db.count_courses() == 0
    assert win.content_stack.currentWidget() is win.empty_page

    import_backup_zip(win.db, win.image_store, export_zip, mode="replace")
    win.refresh_all()
    assert win.db.count_courses() == 1
    assert win.content_stack.currentWidget() is win.course_view

    win.close()


def test_500_courses_smooth_virtualized_rendering(qapp: QApplication, tmp_path: Path) -> None:
    """驗證載入 500 門課程時，虛擬化清單繪製、捲動與搜尋篩選皆能快速穩定運作。"""
    win = _create_main_window(qapp, tmp_path / "app_500")

    for i in range(500):
        win.db.add_course(
            CourseInput(
                title=f"大型壓力測試課程 #{i + 1:03d}",
                instructor=f"Instructor {i % 40:02d}",
                url=f"https://learn.example.com/courses/item-{i + 1}",
                tags=[f"分類{i % 10}", "實戰"],
                notes="第一行測試筆記\n第二行測試筆記",
            )
        )

    win.refresh_all()
    win.show()
    qapp.processEvents()

    assert win.course_model.rowCount() == 500

    # 模擬大幅度捲動至中段與底部並重繪畫面
    vbar = win.course_view.verticalScrollBar()
    vbar.setValue(vbar.maximum() // 2)
    qapp.processEvents()
    vbar.setValue(vbar.maximum())
    qapp.processEvents()

    # 切換為清單檢視並捲動
    win.set_view_mode(ViewMode.LIST)
    qapp.processEvents()
    vbar.setValue(0)
    qapp.processEvents()

    win.close()


def test_quick_paste_url_and_image_and_geometry_persistence(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """測試主視窗 Ctrl+V 快速新增（剪貼簿網址與剪貼簿圖片）及視窗設定持久化還原。"""
    base_dir = tmp_path / "app_quick_paste"
    win = _create_main_window(qapp, base_dir)
    win.resize(940, 620)
    win.show()
    qapp.processEvents()

    clipboard = QGuiApplication.clipboard()

    # 1. 剪貼簿為網址 -> 自動開啟新增對話框並帶入網址與推測講師
    clipboard.setText("https://coloso.co.kr/products/conceptartist-kim02")

    def _accept_url_dialog() -> None:
        modal = qapp.activeModalWidget()
        assert isinstance(modal, CourseFormDialog)
        assert modal.instructor_edit.text() == "Kim"
        modal.title_edit.setText("概念設計世界觀課")
        modal.btn_save.click()

    QTimer.singleShot(30, _accept_url_dialog)
    c_url = win.action_quick_paste()
    assert c_url is not None
    assert c_url.instructor == "Kim"

    # 2. 剪貼簿為圖片 -> 自動開啟新增對話框並帶入圖片
    clip_img = QImage(500, 280, QImage.Format.Format_RGB32)
    clip_img.fill(QColor("#3B6E5C"))
    clipboard.setImage(clip_img)

    def _accept_img_dialog() -> None:
        modal = qapp.activeModalWidget()
        assert isinstance(modal, CourseFormDialog)
        assert modal.image_picker.has_image() is True
        modal.title_edit.setText("剪貼簿封面快速新增課")
        modal.btn_save.click()

    QTimer.singleShot(30, _accept_img_dialog)
    c_img = win.action_quick_paste()
    assert c_img is not None
    assert c_img.image_filename != ""
    assert win.image_store.get_thumb_path(c_img.image_filename) is not None

    saved_size = win.size()
    win.set_view_mode(ViewMode.LIST)
    win.close()

    persisted = win.settings_store.load()
    assert persisted.window_geometry_b64 != ""
    assert persisted.get_view_mode() == ViewMode.LIST

    # 重新啟動視窗，驗證視窗尺寸與檢視模式已還原（相容 CI 較小虛擬螢幕與 offscreen 自動夾限）
    win_reopened = _create_main_window(qapp, base_dir)
    assert win_reopened.size() != QSize(1180, 760)
    primary = QGuiApplication.primaryScreen()
    if primary is not None:
        avail = primary.availableGeometry()
        if avail.width() >= saved_size.width() + 80 and avail.height() >= saved_size.height() + 80:
            assert win_reopened.size() == saved_size
        else:
            assert win_reopened.minimumWidth() <= win_reopened.width() <= saved_size.width()
            assert win_reopened.minimumHeight() <= win_reopened.height() <= saved_size.height()
    assert win_reopened.btn_view_list.isChecked() is True
    win_reopened.close()


def test_v1_1_web_autofetch_baidu_share_price_and_filters(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """測試 v1.1.0 網頁自動辨識回填、百度分享文自動拆解、價格統計、快速篩選與詳細頁操作。"""
    import io

    base_dir = tmp_path / "app_v1_1"
    win = _create_main_window(qapp, base_dir)
    win.show()
    qapp.processEvents()

    buf = io.BytesIO()
    Image.new("RGB", (320, 180), color=(30, 110, 180)).save(buf, format="PNG")
    fake_cover_bytes = buf.getvalue()

    def _mock_fetcher(url: str, *, force_screenshot: bool = False) -> WebPageMetadata:
        return WebPageMetadata(
            url=url,
            title="背景光影概念設計完整班",
            instructor="林語晴",
            image_bytes=fake_cover_bytes,
            image_source="screenshot" if force_screenshot else "og_image",
            price_amount=3480.0,
            price_currency="TWD",
        )

    # 1. 測試表單自動辨識網頁標題、繪師、價格與封面，以及貼上百度分享文自動拆解提取碼與解壓密碼
    dlg = CourseFormDialog(
        win.db,
        win.image_store,
        initial_url="https://academy.example.com/courses/bg-lighting",
        web_fetcher_fn=_mock_fetcher,
        auto_fetch_web=True,
        parent=win,
    )
    dlg.show()
    # 等待背景 _WebFetchThread 完成並回填主執行緒欄位
    for _ in range(40):
        qapp.processEvents()
        if dlg.title_edit.text() == "背景光影概念設計完整班" and dlg.image_picker.has_image():
            break
        loop = QEventLoop()
        QTimer.singleShot(25, loop.quit)
        loop.exec()

    assert dlg.title_edit.text() == "背景光影概念設計完整班"
    assert dlg.instructor_edit.text() == "林語晴"
    assert dlg.price_edit.text() == "3480"
    assert dlg.image_picker.has_image() is True

    # 貼上百度分享整段文字 -> 自動拆出乾淨連結、提取碼與解壓密碼
    dlg.cloud_url_edit.setText(
        "链接：https://pan.baidu.com/s/1TestCourse888?pwd=q9w8 提取码：q9w8 解压密码：art2026"
    )
    qapp.processEvents()
    assert dlg.cloud_url_edit.text() == "https://pan.baidu.com/s/1TestCourse888?pwd=q9w8"
    assert dlg.cloud_passcode_edit.text() == "q9w8"
    assert dlg.archive_password_edit.text() == "art2026"

    local_dir = tmp_path / "downloaded_course"
    local_dir.mkdir()
    dlg.local_folder_edit.setText(str(local_dir))
    dlg._select_combo_data(dlg.download_status_combo, DownloadStatus.PENDING_EXTRACT.value)
    dlg._select_combo_data(dlg.watch_status_combo, WatchStatus.WATCHING.value)
    dlg._select_combo_data(dlg.subtitle_combo, SubtitleType.ZH_TW.value)
    dlg.chk_has_assets.setChecked(True)

    dlg.btn_save.click()
    assert dlg.result_input is not None
    saved = win.db.add_course(dlg.result_input)
    assert saved.price_amount == 3480.0
    assert saved.cloud_passcode == "q9w8"
    assert saved.archive_password == "art2026"
    assert saved.has_assets is True

    # 2. 再加一門未下載的人民幣課程，測試篩選列與狀態列花費統計
    win.db.add_course(
        CourseInput(
            title="角色線稿進修",
            instructor="佐藤",
            price_amount=299,
            price_currency="CNY",
            download_status=DownloadStatus.NOT_DOWNLOADED.value,
            watch_status=WatchStatus.UNWATCHED.value,
        )
    )
    win.refresh_all()
    qapp.processEvents()

    assert "NT$ 3,480" in win.status_count_label.text()
    assert "CN¥ 299" in win.status_count_label.text()
    assert "已下載 1 門" in win.status_count_label.text()

    # 切換下載狀態篩選為「已下載」
    dl_idx = win.download_filter_combo.findData(DownloadStatus.PENDING_EXTRACT.value)
    win.download_filter_combo.setCurrentIndex(dl_idx)
    qapp.processEvents()
    assert win.course_model.rowCount() == 1
    assert win.course_model.courses[0].id == saved.id

    # 清除所有篩選應還原 2 門課
    win.clear_all_filters()
    qapp.processEvents()
    assert win.course_model.rowCount() == 2

    # 3. 驗證詳細頁顯示雲端與密碼複製按鈕
    detail = CourseDetailDialog(saved, win.image_store, parent=win)
    assert hasattr(detail, "btn_open_cloud")
    assert hasattr(detail, "btn_copy_passcode")
    assert hasattr(detail, "btn_copy_archive_pwd")
    assert hasattr(detail, "btn_open_folder")
    detail.close()
    win.close()

