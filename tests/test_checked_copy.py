"""挑選課程複製清單：主畫面直接打勾與挑課勾選視窗測試。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, ThemeMode, ViewMode
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _make_window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    paths = DataPaths.create(tmp_path / "checked_copy")
    db = CourseDatabase(paths.db_path)
    db.add_course(
        CourseInput(
            title="光影與色彩少女插畫",
            instructor="Houkiboshi",
            url="https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
            cloud_url="https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9",
            cloud_passcode="h7k9",
        )
    )
    db.add_course(
        CourseInput(
            title="概念設計背景課",
            instructor="Kim",
            url="https://coloso.co.kr/products/conceptartist-kim02",
        )
    )
    db.add_course(
        CourseInput(
            title="厚塗光影基礎",
            instructor="Lee",
            url="https://example.com/lee",
            cloud_url="https://drive.google.com/drive/folders/abc123",
        )
    )
    win = MainWindow(
        paths=paths,
        db=db,
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    win.resize(1200, 800)
    win.show()
    qapp.processEvents()
    return win


def _row_of(win: MainWindow, instructor: str) -> int:
    for row, c in enumerate(win.course_model.courses):
        if c.instructor == instructor:
            return row
    raise AssertionError(instructor)


def _click_checkbox(win: MainWindow, qapp: QApplication, row: int) -> None:
    view = win.course_view
    idx = win.course_model.index(row, 0)
    view.scrollTo(idx)
    qapp.processEvents()
    box = win.course_delegate.checkbox_rect(view.visualRect(idx))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=box.center())
    qapp.processEvents()


def test_inline_checkbox_and_cross_search_copy(qapp: QApplication, tmp_path: Path) -> None:
    win = _make_window(qapp, tmp_path)
    clipboard = QGuiApplication.clipboard()
    try:
        assert win.btn_copy_list.text() == S.action_copy_list_btn

        # 卡片檢視：點擊勾選框切換，且不會開啟詳細視窗
        win.set_view_mode(ViewMode.GRID)
        qapp.processEvents()
        row_kim = _row_of(win, "Kim")
        _click_checkbox(win, qapp, row_kim)
        kim_id = win.course_model.courses[row_kim].id
        assert win.course_model.checked_ids == {kim_id}
        assert win.btn_copy_list.text() == S.action_copy_selected_btn.format(count=1)
        assert win.lbl_checked_count.isVisibleTo(win)
        assert win.toolbar_act_copy_url.text() == S.action_copy_selected_url.format(count=1)

        # 再點一次取消勾選
        _click_checkbox(win, qapp, row_kim)
        assert win.course_model.checked_ids == set()
        _click_checkbox(win, qapp, row_kim)

        # 清單檢視：點擊左側勾選框
        win.set_view_mode(ViewMode.LIST)
        qapp.processEvents()
        row_hou = _row_of(win, "Houkiboshi")
        _click_checkbox(win, qapp, row_hou)
        hou_id = win.course_model.courses[row_hou].id
        assert win.course_model.checked_ids == {kim_id, hou_id}

        # 跨搜尋：只搜尋 Kim，被隱藏的 Houkiboshi 仍保留勾選並一起複製
        win.search_edit.setText("Kim")
        win.flush_search()
        assert len(win.course_model.courses) == 1
        assert win.course_model.checked_ids == {kim_id, hou_id}
        win.toolbar_act_copy_url.trigger()
        text = clipboard.text()
        assert "Kim｜概念設計背景課" in text
        assert "Houkiboshi｜光影與色彩少女插畫" in text
        assert "Lee｜" not in text

        win.toolbar_act_copy_cloud.trigger()
        cloud_text = clipboard.text()
        assert "提取碼：h7k9" in cloud_text
        assert "Lee｜" not in cloud_text

        # 清除勾選後恢復「複製目前清單」
        win.search_edit.setText("")
        win.flush_search()
        win.action_clear_checked()
        assert win.btn_copy_list.text() == S.action_copy_list_btn
        win.toolbar_act_copy_url.trigger()
        assert "Lee｜厚塗光影基礎" in clipboard.text()

        # 全選本頁
        win.action_check_all_visible()
        assert len(win.course_model.checked_ids) == 3

        # 刪除課程時清理勾選
        win.db.delete_course(kim_id)
        win.refresh_all()
        assert kim_id not in win.course_model.checked_ids
        assert len(win.course_model.checked_ids) == 2
    finally:
        win.close()


def test_copy_select_dialog(qapp: QApplication, tmp_path: Path) -> None:
    win = _make_window(qapp, tmp_path)
    clipboard = QGuiApplication.clipboard()
    try:
        win.course_model.set_checked(win.course_model.courses[_row_of(win, "Lee")].id, True)
        dialog = win.action_open_copy_select_dialog(exec_dialog=False)
        assert dialog is not None
        # 預先帶入主畫面勾選
        assert len(dialog.checked_ids) == 1
        assert S.picker_count.format(checked=1, total=3) == dialog.lbl_count.text()

        # 搜尋過濾後「全選目前顯示」只勾選可見列，隱藏列勾選保留
        dialog.search_edit.setText("kim")
        dialog.check_visible()
        names = {c.instructor for c in dialog.checked_courses()}
        assert names == {"Lee", "Kim"}

        # 只勾選有百度／雲端連結
        dialog.search_edit.setText("")
        dialog.check_only_cloud()
        names = {c.instructor for c in dialog.checked_courses()}
        assert names == {"Houkiboshi", "Lee"}

        # 清除全部後複製按鈕停用
        dialog.clear_all()
        assert not dialog.btn_copy_cloud.isEnabled()

        # 手動勾選兩門並複製「百度網盤與標題」
        for c in win.db.list_courses():
            if c.instructor in ("Houkiboshi", "Kim"):
                dialog.set_checked(c.id, True)
        dialog.btn_copy_cloud.click()
        text = win.apply_copy_select_result(dialog)
        assert text == clipboard.text()
        assert "Houkiboshi｜光影與色彩少女插畫" in text
        assert f"Kim｜概念設計背景課\n{S.copy_no_cloud_url}" in text
        assert "Lee｜" not in text
        # 主畫面勾選同步
        assert len(win.course_model.checked_ids) == 2
        assert win.btn_copy_list.text() == S.action_copy_selected_btn.format(count=2)

        # 取消時不複製
        dialog2 = win.action_open_copy_select_dialog(exec_dialog=False)
        dialog2.reject()
        assert win.apply_copy_select_result(dialog2) == ""
    finally:
        win.close()
