"""v1.4 介面骨架：左側導覽、右側詳細面板、卡片版面、懸停快捷鈕、批次操作列與編輯視窗新欄位。"""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from pathlib import Path
import time

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_EXPIRING, QUICK_VIEW_WISHLIST, CourseDatabase
from courseshelf.i18n import ENGLISH, S, V14_KEYS_START, Strings
from courseshelf.image_store import ImageStore
from courseshelf.models import (
    Course,
    CourseInput,
    CourseResource,
    ExpiryState,
    FolderScanResult,
    ThemeMode,
    ViewMode,
    format_size_bytes,
)
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.course_delegate import (
    ACTION_COPY_CODE,
    ACTION_EDIT,
    ACTION_OPEN_FOLDER,
    ACTION_OPEN_URL,
    attr_badges_for,
    corner_badge_for,
    hover_actions_for,
)
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.course_model import INFO_FOLDER, INFO_NOTES, make_info_line
from courseshelf.ui.fluent import Notice
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import DARK_COLORS, LIGHT_COLORS, ThemeManager

TODAY = date.today()


def _window(qapp: QApplication, base: Path, *, theme: ThemeMode = ThemeMode.LIGHT) -> MainWindow:
    paths = DataPaths.create(base)
    win = MainWindow(
        paths=paths,
        db=CourseDatabase(paths.db_path),
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=theme),
    )
    win.resize(1400, 860)
    return win


def _seed(win: MainWindow) -> dict[str, int]:
    db = win.db
    ids: dict[str, int] = {}

    def add(key: str, **kw) -> None:
        ids[key] = db.add_course(CourseInput(title=key, **kw)).id

    add(
        "背景課",
        instructor="Ikegami",
        url="https://coloso.global/products/ikegami",
        cloud_url="https://pan.baidu.com/s/1abc",
        cloud_passcode="h7k9",
        archive_password="art2026",
        local_folder="E:/課程/背景課",
        archive_media_label="HDD-01",
        download_status="pending_upload",
        tags=["插畫"],
        price_amount=180,
        price_currency="USD",
        resources=[CourseResource(label="筆刷素材", url="https://pan.baidu.com/s/1brush", passcode="b123")],
    )
    add(
        "快到期",
        instructor="Hou",
        source_expires_on=(TODAY + timedelta(days=2)).isoformat(),
        tags=["插畫", "角色"],
    )
    add("願望課", instructor="王", ownership="wishlist", price_amount=2980)
    add("雙備份", instructor="Neko", download_status="dual_backup", archive_media_label="HDD-02")
    db.save_folder_scan(ids["背景課"], FolderScanResult(13_314_398_617, 42, 2, "背景課/\n  01_線稿.mp4\n"))
    win.refresh_all()
    return ids


def _titles(win: MainWindow) -> list[str]:
    return [c.title for c in win.course_model.courses]


def _select(win: MainWindow, qapp: QApplication, course_id: int) -> None:
    row = win.course_model.find_row_by_id(course_id)
    win.course_view.setCurrentIndex(win.course_model.index(row, 0))
    qapp.processEvents()


# ----------------------------------------------------------------------
# 文字與小工具
# ----------------------------------------------------------------------


def test_every_string_has_english() -> None:
    names = [f.name for f in dataclasses.fields(Strings)]
    assert names.index(V14_KEYS_START) > 100  # v1.4 之前的舊字串也必須有英文
    assert [n for n in names if not ENGLISH.get(n, "").strip()] == []
    assert [k for k in ENGLISH if k not in names] == []
    # 帶參數的字串，中英文的 {欄位} 必須一致
    import string

    def fields(text: str) -> set[str]:
        return {f for _, f, _, _ in string.Formatter().parse(text) if f}

    zh = Strings()
    assert [n for n in names if fields(getattr(zh, n)) != fields(ENGLISH[n])] == []


def test_format_size_bytes() -> None:
    assert format_size_bytes(None) == ""
    assert format_size_bytes(512) == "512 B"
    assert format_size_bytes(13_314_398_617) == "12.4 GB"
    assert format_size_bytes(150 * 1024**3) == "150 GB"
    assert format_size_bytes(3 * 1024**4) == "3.0 TB"


def test_card_badges_and_info_line() -> None:
    base = Course(id=1, title="t", instructor="", url="", tags=[], notes="", image_filename="", created_at="", updated_at="")
    # 角落徽章只有一個，依優先順序
    expiring = dataclasses.replace(base, source_expires_on=(TODAY + timedelta(days=2)).isoformat(), ownership="wishlist")
    assert corner_badge_for(expiring, ExpiryState.SOON)[0] == S.card_expires_in.format(days=2)
    assert corner_badge_for(expiring, ExpiryState.EXPIRED)[0] == S.card_expired
    assert corner_badge_for(dataclasses.replace(base, ownership="wishlist"), ExpiryState.NONE)[0] == S.ownership_wishlist
    assert corner_badge_for(dataclasses.replace(base, watch_status="completed"), ExpiryState.NONE)[0].endswith(S.watch_completed)
    assert corner_badge_for(base, ExpiryState.NONE) is None

    # 處理狀態變成資訊區的徽章；願望清單不顯示處理狀態
    rich = dataclasses.replace(base, download_status="pending_upload", integrity_status="defective", archive_media_label="HDD-01")
    texts = [t for t, _ in attr_badges_for(rich)]
    assert texts[:2] == [S.dl_short_pending_upload, S.integrity_defective] and "HDD-01" in texts
    assert attr_badges_for(dataclasses.replace(rich, ownership="wishlist"))[0][0] == S.integrity_defective

    # 沒有筆記 → 顯示資料夾資訊，不再顯示「尚無筆記」
    assert make_info_line(base) == ("", [], False)
    assert make_info_line(dataclasses.replace(base, notes="重點\n\n第二行\n第三行")) == (INFO_NOTES, ["重點", "第二行"], False)
    assert make_info_line(dataclasses.replace(base, local_folder="E:/x")) == (INFO_FOLDER, ["E:/x"], False)
    scanned = dataclasses.replace(base, local_folder="E:/x", folder_scanned_at="2026-01-01", folder_size_bytes=2048, folder_video_count=3, folder_has_archives=True)
    kind, lines, warn = make_info_line(scanned)
    assert kind == INFO_FOLDER and warn and lines[0].startswith("2.0 KB") and S.card_folder_archives in lines[0]

    # 快捷按鈕依課程內容出現
    full = dataclasses.replace(base, url="https://a.example", local_folder="E:/x", cloud_passcode="c")
    assert hover_actions_for(full) == [ACTION_OPEN_URL, ACTION_OPEN_FOLDER, ACTION_COPY_CODE, ACTION_EDIT]
    assert hover_actions_for(dataclasses.replace(base, url="http://insecure.example")) == [ACTION_EDIT]


# ----------------------------------------------------------------------
# 主視窗
# ----------------------------------------------------------------------


def test_sidebar_quick_views_media_labels_and_tags(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "nav")
    win.show()
    ids = _seed(win)
    sb = win.sidebar
    assert sb.quick_count(QUICK_VIEW_ALL) == 4
    assert sb.quick_count(QUICK_VIEW_WISHLIST) == 1
    assert sb.quick_count(QUICK_VIEW_EXPIRING) == 1
    # 快到期的課程置頂
    assert _titles(win)[0] == "快到期"

    sb.set_quick_view(QUICK_VIEW_WISHLIST)
    qapp.processEvents()
    assert _titles(win) == ["願望課"]
    assert win.btn_reset_quick_filters.isVisibleTo(win)
    # 願望清單內新增課程時預設為願望清單（在對話框建立時帶入）
    seen: dict[str, str] = {}
    orig_init = CourseFormDialog.__init__

    def spy(self, *a, **kw):
        seen["ownership"] = kw.get("initial_ownership", "")
        orig_init(self, *a, **kw)
        self.reject()

    CourseFormDialog.__init__ = spy
    try:
        CourseFormDialog.exec = lambda self: 0  # type: ignore[method-assign]
        win.action_add_course()
    finally:
        CourseFormDialog.__init__ = orig_init
        del CourseFormDialog.exec
    assert seen["ownership"] == "wishlist"

    sb.set_quick_view(QUICK_VIEW_ALL)
    labels = [sb.media_list.text(i) for i in range(sb.media_list.count())]
    assert labels == [S.nav_media_all, "HDD-01", "HDD-02"]
    sb.set_media_label("hdd-02")
    qapp.processEvents()
    assert _titles(win) == ["雙備份"]

    win.clear_all_filters()
    assert sb.current_quick_view() == QUICK_VIEW_ALL and sb.current_media_label() == ""
    assert len(_titles(win)) == 4

    sb.select_tag("角色")
    qapp.processEvents()
    assert _titles(win) == ["快到期"]
    assert sb.btn_clear_tags.isVisibleTo(win)
    win.clear_tag_selection()
    assert len(_titles(win)) == 4

    # 搜尋也找得到目錄樹裡的檔名
    win.search_edit.setText("01_線稿")
    win.flush_search()
    assert _titles(win) == ["背景課"]

    # 刪掉唯一使用 HDD-02 的課程後，選中的位置自動回到全部
    win.search_edit.setText("")
    win.flush_search()
    sb.set_media_label("HDD-02")
    win.move_to_trash([ids["雙備份"]])
    assert sb.current_media_label() == ""
    assert len(_titles(win)) == 3
    win.close()


def test_detail_drawer_follows_selection_and_persists(qapp: QApplication, tmp_path: Path) -> None:
    base = tmp_path / "drawer"
    win = _window(qapp, base)
    win.show()
    ids = _seed(win)
    assert win.drawer.course is None  # 尚未選取

    _select(win, qapp, ids["背景課"])
    d = win.drawer
    assert d.course.id == ids["背景課"]
    assert d.btn_open_url.isEnabled()
    assert d.btn_copy_passcode.text() == S.drawer_passcode.format(code="h7k9")
    # 立刻排好版（不會先擠成一團）
    assert d.body.height() >= d.body.minimumSizeHint().height()

    d.btn_copy_passcode.click()
    assert QGuiApplication.clipboard().text() == "h7k9"

    _select(win, qapp, ids["快到期"])
    assert win.drawer.course.title == "快到期"
    assert isinstance(win.drawer.lbl_expiry, Notice)  # 快到期用醒目的提示塊
    assert not hasattr(win.drawer, "btn_copy_passcode")

    # 面板內按「編輯」與雙擊、Enter 都會開編輯視窗
    edited: list[int] = []
    win.edit_course = lambda course: edited.append(course.id)  # type: ignore[method-assign]
    win.drawer.btn_edit.click()
    idx = win.course_model.index(win.course_model.find_row_by_id(ids["快到期"]), 0)
    win._on_course_double_clicked(idx)
    win.course_view.setFocus()
    QTest.keyClick(win.course_view, Qt.Key.Key_Return)
    assert edited == [ids["快到期"]] * 3

    # 收合面板並調整寬度後保存；重新開啟時還原
    win.set_drawer_visible(True)
    sizes = win.splitter.sizes()
    win.splitter.setSizes([sizes[0], sizes[1] - 60, sizes[2] + 60])
    win.splitter.splitterMoved.emit(0, 2)  # 等同使用者拖曳分隔線
    wanted_width = win.splitter.sizes()[2]
    win.set_drawer_visible(False)
    assert win.drawer.isHidden() and not win.btn_toggle_drawer.isChecked()
    win.sidebar.section_media.set_expanded(False)
    win.close()

    saved = SettingsStore(DataPaths.create(base).settings_path).load()
    assert saved.drawer_visible is False
    assert saved.splitter_sizes[2] == wanted_width
    assert saved.collapsed_nav_sections == ["media"]

    win2 = _window(qapp, base)
    win2.show()
    qapp.processEvents()
    assert win2.drawer.isHidden() and not win2.act_toggle_drawer.isChecked()
    assert not win2.sidebar.section_media.is_expanded()
    win2.act_toggle_drawer.trigger()
    qapp.processEvents()
    assert not win2.drawer.isHidden()
    assert abs(win2.splitter.sizes()[2] - wanted_width) <= 2
    win2.close()


def test_old_two_column_splitter_setting_still_loads(qapp: QApplication, tmp_path: Path) -> None:
    base = tmp_path / "old_settings"
    paths = DataPaths.create(base)
    store = SettingsStore(paths.settings_path)
    settings = store.load()
    settings.splitter_sizes = [260, 900]  # v1.3 只存左右兩欄
    store.save(settings)
    win = _window(qapp, base)
    win.show()
    qapp.processEvents()
    sizes = win.splitter.sizes()
    assert len(sizes) == 3 and sizes[2] >= win.MIN_DRAWER_WIDTH and not win.drawer.isHidden()
    win.close()


def test_hover_actions_and_hover_checkboxes(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "hover")
    win.show()
    ids = _seed(win)
    for mode in (ViewMode.GRID, ViewMode.LIST):
        win.set_view_mode(mode)
        qapp.processEvents()
        view = win.course_view
        idx = win.course_model.index(win.course_model.find_row_by_id(ids["背景課"]), 0)
        view.scrollTo(idx)
        qapp.processEvents()
        rect = view.visualRect(idx)
        course = win.course_model.course_at(idx)
        rects = dict(win.course_delegate.hover_action_rects(rect, course))
        assert set(rects) == {ACTION_OPEN_URL, ACTION_OPEN_FOLDER, ACTION_COPY_CODE, ACTION_EDIT}
        # 按鈕都在項目範圍內，也不會跟勾選框重疊
        box = win.course_delegate.checkbox_hit_rect(rect)
        for r in rects.values():
            assert rect.contains(r) and not r.intersects(box)

        QGuiApplication.clipboard().setText("")
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=rects[ACTION_COPY_CODE].center())
        qapp.processEvents()
        assert QGuiApplication.clipboard().text() == "h7k9"
        assert win.drawer.course.id == ids["背景課"]  # 點快捷鈕也會選取該課程
        assert win.course_model.checked_ids == set()

    # 畫出滑鼠移上與批次模式狀態（深淺主題、兩種檢視）不會出錯，且勾選框只在需要時出現
    delegate = win.course_delegate
    idx = win.course_model.index(0, 0)
    for colors in (LIGHT_COLORS, DARK_COLORS):
        delegate.set_colors(colors)
        for mode in (ViewMode.GRID, ViewMode.LIST):
            delegate.set_view_mode(mode)
            size = delegate.sizeHint(QStyleOptionViewItem(), idx) if mode == ViewMode.GRID else QRect(0, 0, 900, 118).size()
            outer = QRect(0, 0, size.width(), size.height())
            box = delegate.checkbox_rect(outer)

            def render(hovered: bool, check_mode: bool) -> QImage:
                img = QImage(outer.size(), QImage.Format.Format_ARGB32)
                img.fill(0)
                opt = QStyleOptionViewItem()
                opt.rect = outer
                opt.state = QStyle.StateFlag.State_Enabled | (QStyle.StateFlag.State_MouseOver if hovered else QStyle.StateFlag(0))
                delegate.set_check_mode(check_mode)
                p = QPainter(img)
                delegate.paint(p, opt, idx)
                p.end()
                return img

            plain, hover, batch = render(False, False), render(True, False), render(False, True)
            crop = lambda im: im.copy(box)  # noqa: E731
            assert crop(plain) != crop(hover)
            assert crop(plain) != crop(batch)
    delegate.set_check_mode(False)
    delegate.set_colors(LIGHT_COLORS)
    win.close()


def test_batch_bar_actions(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "batch")
    win.show()
    ids = _seed(win)
    assert not win.batch_bar.isVisibleTo(win)
    assert win.act_check_all_visible.isEnabled()

    win.course_model.set_checked(ids["背景課"], True)
    win.course_model.set_checked(ids["願望課"], True)
    assert win.batch_bar.isVisibleTo(win)
    assert not win.act_check_all_visible.isEnabled()
    assert win.batch_bar.lbl_count.text() == S.status_checked_count.format(count=2)

    assert win.action_batch_set_status("archived_hdd") == 2
    assert win.action_batch_set_ownership("owned") == 2
    assert win.action_batch_add_tags(["補檔"]) == 2
    for key in ("背景課", "願望課"):
        c = win.db.get_course(ids[key])
        assert (c.download_status, c.ownership) == ("archived_hdd", "owned")
        assert "補檔" in c.tags
    assert win.sidebar.quick_count(QUICK_VIEW_WISHLIST) == 0
    assert win.course_model.checked_ids == {ids["背景課"], ids["願望課"]}  # 批次後仍保持勾選

    win.batch_bar.btn_select_all.click()
    assert win.course_model.checked_ids == set(ids.values())
    win.batch_bar.btn_clear.click()
    assert not win.batch_bar.isVisibleTo(win)

    win.course_model.set_checked(ids["雙備份"], True)
    win.course_model.set_checked(ids["快到期"], True)
    assert win.action_batch_delete(ask_first=False) == 2
    assert sorted(_titles(win)) == ["背景課", "願望課"]
    assert win.course_model.checked_ids == set()
    # 移到回收桶可以還原，不用備份；永久刪除前才留一份
    assert not list(win.paths.backups_dir.glob("*before-delete*"))
    assert win.sidebar.quick_count("trash") == 2
    win.sidebar.set_quick_view("trash")
    win.batch_bar.btn_select_all.click()
    assert win.action_batch_delete(ask_first=False) == 2
    assert len(list(win.paths.backups_dir.glob("*before-delete*"))) == 1
    win.close()


def test_form_dialog_new_fields_roundtrip(qapp: QApplication, db: CourseDatabase, image_store: ImageStore) -> None:
    db.add_course(CourseInput(title="舊", purchase_channel="淘寶 A 店", archive_media_label="HDD-01"))
    dlg = CourseFormDialog(db, image_store, initial_ownership="wishlist")
    assert dlg.ownership_combo.currentData() == "wishlist"
    assert [dlg.media_label_combo.itemText(i) for i in range(dlg.media_label_combo.count())] == ["", "HDD-01"]
    dlg.title_edit.setText("新課")
    dlg.archive_url_edit.setText("gdrive:Courses/新課")
    dlg.expires_field.set_iso("2026/12/30")
    dlg.purchase_date_field.set_iso("2026-12-01")
    dlg.channel_edit.setText("官方")
    dlg._select_combo_data(dlg.integrity_combo, "ongoing")
    dlg.media_label_combo.setCurrentText("HDD-02")
    row = dlg.resource_table.add_row()
    # 在連結欄貼上整段分享文字 → 自動拆出提取碼與解壓密碼
    dlg.resource_table.table.item(row, 1).setText("链接：https://pan.baidu.com/s/1Brush?pwd=ab12 提取码：ab12 解压密码：zip99")
    dlg.resource_table.table.item(row, 0).setText("筆刷")
    dlg.resource_table.add_row()  # 空白列會被略過
    dlg._on_save_clicked()
    data = dlg.result_input
    assert data is not None
    assert (data.archive_url, data.source_expires_on, data.purchase_date) == ("gdrive:Courses/新課", "2026-12-30", "2026-12-01")
    assert (data.ownership, data.purchase_channel, data.integrity_status, data.archive_media_label) == (
        "wishlist", "官方", "ongoing", "HDD-02",
    )
    assert data.resources == [
        CourseResource(label="筆刷", url="https://pan.baidu.com/s/1Brush?pwd=ab12", passcode="ab12", archive_password="zip99")
    ]
    created = db.add_course(data)

    # 編輯既有課程：欄位帶入；清除日期後存成空字串
    dlg2 = CourseFormDialog(db, image_store, course=created)
    assert dlg2.expires_field.iso() == "2026-12-30"
    assert dlg2.ownership_combo.currentData() == "wishlist"
    assert dlg2.resource_table.resources()[0].passcode == "ab12"
    dlg2.expires_field.btn_clear.click()
    dlg2._on_save_clicked()
    updated = db.update_course(created.id, dlg2.result_input)
    assert updated.source_expires_on == "" and updated.archive_media_label == "HDD-02"
    assert [r.label for r in updated.resources] == ["筆刷"]


def test_600_courses_refresh_and_paint_stay_fast(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "perf")
    db = win.db
    for i in range(600):
        db.add_course(
            CourseInput(
                title=f"課程 {i:03d} 光影與色彩",
                instructor=f"講師{i % 37}",
                url=f"https://coloso.global/products/c{i}",
                tags=[f"標籤{i % 15}", "插畫"],
                notes="重點一\n重點二" if i % 2 else "",
                local_folder=f"E:/課程/{i}" if i % 3 == 0 else "",
                download_status=["not_downloaded", "pending_extract", "uploaded_cloud", "dual_backup"][i % 4],
                ownership="wishlist" if i % 10 == 0 else "owned",
                source_expires_on=(TODAY + timedelta(days=i % 5)).isoformat() if i % 7 == 0 else "",
                archive_media_label=f"HDD-0{i % 4}" if i % 2 == 0 else "",
                price_amount=float(i),
            )
        )
    win.show()
    t0 = time.perf_counter()
    win.refresh_all()
    qapp.processEvents()
    refresh_s = time.perf_counter() - t0
    assert win.course_model.rowCount() == 600
    assert win.sidebar.quick_count(QUICK_VIEW_ALL) == 600

    for mode in (ViewMode.GRID, ViewMode.LIST):
        win.set_view_mode(mode)
        qapp.processEvents()
        t1 = time.perf_counter()
        for _ in range(5):
            win.course_view.verticalScrollBar().setValue(win.course_view.verticalScrollBar().maximum() // 2)
            win.course_view.viewport().repaint()
            win.course_view.verticalScrollBar().setValue(0)
            win.course_view.viewport().repaint()
        paint_s = (time.perf_counter() - t1) / 10
        assert paint_s < 0.25, f"{mode} 每次重繪 {paint_s:.3f}s"

    t2 = time.perf_counter()
    win.sidebar.set_quick_view(QUICK_VIEW_EXPIRING)
    _select(win, qapp, win.course_model.courses[0].id)
    switch_s = time.perf_counter() - t2
    assert refresh_s < 2.0, f"重新整理 {refresh_s:.2f}s"
    assert switch_s < 1.0, f"切換檢視＋面板 {switch_s:.2f}s"
    win.close()
