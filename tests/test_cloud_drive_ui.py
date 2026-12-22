"""Google 雲端硬碟的介面：登入、左側欄的雲端資料夾、拖曳上傳、選單與設定（連到本機的模擬伺服器）。"""

from __future__ import annotations

from functools import partial
from pathlib import Path
import sys
import threading
import time

import fluentqt
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QMenu

from courseshelf import gdrive
from courseshelf.db import QUICK_VIEW_TRASH
from courseshelf.gdrive import DriveFolder, DriveSession, OAuthClient, SessionStore, folder_link
from courseshelf.i18n import S
from courseshelf.models import CourseInput, CourseResource, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import cloud_actions, cloud_drive
from courseshelf.ui.course_drag import course_mime
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.sidebar import (
    CLOUD_NEW,
    CLOUD_OPEN,
    CLOUD_PICK,
    CLOUD_RENAME,
    CLOUD_SIGN_OUT,
    CLOUD_UPLOAD_CHECKED,
)
from courseshelf.ui.theme import ThemeManager
from tests.fake_google import FakeGoogle

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="登入憑證用 Windows 的帳號加密")
CLIENT = OAuthClient("client-1")


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(gdrive, "RETRY_BASE_SECONDS", 0.001)
    fake = FakeGoogle()

    def browse(url: str) -> bool:
        threading.Thread(target=fake.browser, args=(url,), daemon=True).start()
        return True

    monkeypatch.setattr(cloud_drive, "open_in_browser", browse)
    yield fake
    fake.close()


@pytest.fixture
def make_window(qapp, db, image_store, temp_paths, google, monkeypatch):
    monkeypatch.setattr(cloud_actions, "load_client", lambda: CLIENT)
    monkeypatch.setattr(
        cloud_actions, "DriveController", partial(cloud_drive.DriveController, endpoints=google.endpoints)
    )
    windows = []

    def make(*, signed_in: bool = True) -> MainWindow:
        if signed_in:
            folders = [DriveFolder(f["id"], f["name"], f["parents"][0].replace("root", "")) for f in google.files.values()]
            session = DriveSession("refresh-1", google.email, google.used, google.limit, folders)
            SessionStore(temp_paths.base_dir / "google_drive.bin").save(session)
        window = MainWindow(
            temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT)
        )
        window.resize(1440, 900)
        window.show()
        qapp.processEvents()
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.upload_manager.kill_now()
        window.drive.shutdown()
        window._stop_library()
        window.hide()


def _until(qapp, done, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "等太久"
        qapp.processEvents()
        time.sleep(0.005)


def _folders(win: MainWindow) -> list[tuple[str, int]]:
    side = win.sidebar.cloud_list
    return [(side.text(i).strip(), side.count_of(side.key(i))) for i in range(1, side.count())]


def _course(win: MainWindow, folder: Path, title: str, **fields) -> int:
    folder.mkdir()
    (folder / "01.mp4").write_bytes(b"video" * 1000)
    course = win.db.add_course(CourseInput(title=title, local_folder=str(folder), **fields))
    win.refresh_all()
    return int(course.id)


def test_hidden_without_login_code(qapp, db, image_store, temp_paths) -> None:
    win = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT)
    )
    win.show()
    assert not win.drive.available and win.sidebar.section_cloud.isHidden() and win.sidebar.rail_cloud.isHidden()
    assert not win.batch_bar.cloud_menu.menuAction().isVisible() and not win.cloud_upload_menu.menuAction().isVisible()
    win._stop_library()


def test_first_sign_in_prepares_a_folder_and_survives_restart(qapp, google, make_window, temp_paths) -> None:
    win = make_window(signed_in=False)
    side = win.sidebar
    assert side.lbl_cloud.text() == S.cloud_sign_in_hint and side.btn_cloud_sign_in.isVisible()
    assert side.cloud_list.isHidden() and side.btn_add_cloud.isHidden()
    side.btn_cloud_sign_in.click()
    assert side.lbl_cloud.text() == S.cloud_signing_in and side.btn_cloud_cancel.isVisible()
    _until(qapp, lambda: win.drive.signed_in)
    assert _folders(win) == [(S.app_title, 0)] and side.btn_cloud_sign_in.isHidden() and side.lbl_cloud.isHidden()
    assert google.email in win.statusBar().currentMessage()
    bar = side.scroll.verticalScrollBar()
    _until(qapp, lambda: bar.value() > 0 or bar.maximum() == 0)  # 捲到看得到雲端資料夾的位置

    again = make_window(signed_in=False)  # 重新啟動：不必再登入，沒有網路也先看得到資料夾
    assert again.drive.signed_in and _folders(again) == [(S.app_title, 0)]


def test_sign_in_problems_stay_visible(qapp, google, make_window, monkeypatch) -> None:
    google.deny = True
    win = make_window(signed_in=False)
    win.sidebar.btn_cloud_sign_in.click()
    _until(qapp, lambda: not win.drive.signing_in)
    assert win.sidebar.lbl_cloud.text() == S.cloud_err_denied and win.sidebar.btn_cloud_sign_in.isVisible()

    monkeypatch.setattr(cloud_drive, "open_in_browser", lambda _url: True)  # 使用者沒有理會瀏覽器
    win.sidebar.btn_cloud_sign_in.click()
    assert win.drive.signing_in
    win.sidebar.btn_cloud_cancel.click()
    _until(qapp, lambda: not win.drive.signing_in)
    assert win.sidebar.lbl_cloud.text() == S.cloud_sign_in_hint


def test_drop_course_on_folder_uploads_and_links_it(qapp, google, make_window, tmp_path: Path, monkeypatch) -> None:
    top = google.add_folder("課程收藏簿")
    art = google.add_folder("插畫", top)
    win = make_window()
    a = _course(win, tmp_path / "光影", "光影", download_status="pending_upload")
    b = _course(win, tmp_path / "構圖", "構圖", archive_url="https://pan.baidu.com/s/1abc")
    c = win.db.add_course(CourseInput(title="沒有資料夾")).id
    asked: list[str] = []
    monkeypatch.setattr(cloud_actions, "confirm", lambda _w, title, text, *_a, **_k: asked.append(title + text) or True)

    side = win.sidebar.cloud_list
    row = side.visualRect(side.model().index(side.row_of(art), 0)).center()
    mime = course_mime([a, b, c])  # 事件不會保留它，要自己留著
    args = (Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    side.dragEnterEvent(QDragEnterEvent(row, *args))
    side.dragMoveEvent(QDragMoveEvent(row, *args))
    drop = QDropEvent(QPointF(row), *args)
    side.dropEvent(drop)
    accepted = drop.isAccepted()
    assert accepted and not asked  # 拖曳結束後才詢問
    _until(qapp, lambda: bool(asked))
    assert "插畫" in asked[0] and S.cloud_confirm_skipped.format(count=1) in asked[0]
    assert win.upload_manager.wait_idle()

    assert set(google.tree(art)) == {"光影", "構圖"} and google.tree(art)["光影"]["01.mp4"] == b"video" * 1000
    ids = {f["name"]: f["id"] for f in google.files.values()}
    got_a, got_b = win.db.get_course(a), win.db.get_course(b)
    assert (got_a.download_status, got_a.archive_url) == ("uploaded_cloud", folder_link(ids["光影"]))
    assert got_b.archive_url == "https://pan.baidu.com/s/1abc"  # 原本的連結不可被蓋掉
    assert [(r.label, r.url) for r in got_b.resources] == [(S.cloud_resource_label, folder_link(ids["構圖"]))]
    _until(qapp, lambda: _folders(win) == [("課程收藏簿", 2), ("插畫", 2)])  # 課程自己的資料夾不列出來

    win.sidebar.set_cloud_folder(art)
    assert {x.title for x in win.course_model.courses} == {"光影", "構圖"} and win.lbl_view_title.text() == "插畫"
    win.clear_all_filters()
    assert len(win.course_model.courses) == 3 and win.sidebar.current_cloud_folder() == ""

    win.upload_to_cloud(art, [b])  # 再傳一次：不重複加連結
    assert win.upload_manager.wait_idle() and len(win.db.get_course(b).resources) == 1


def test_drop_is_refused_in_trash_and_on_read_only_folders(qapp, google, make_window) -> None:
    ok = google.add_folder("可以放")
    win = make_window()
    google.add_folder("唯讀", capabilities={"canAddChildren": False})
    win.drive.refresh()
    _until(qapp, lambda: len(_folders(win)) == 2)
    locked = next(r.folder.id for r in win.drive.rows if not r.folder.can_add)
    assert win.sidebar._can_drop_on_cloud(ok) and not win.sidebar._can_drop_on_cloud(locked)
    assert not win.sidebar._can_drop_on_cloud("")  # 「全部」不是資料夾
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)
    assert not win.sidebar._can_drop_on_cloud(ok)


def test_sidebar_scrolls_while_dragging(qapp, google, make_window) -> None:
    """雲端資料夾在側欄下方，拖到邊緣要能捲過去。"""
    for n in range(12):
        google.add_folder(f"資料夾 {n}")
    win = make_window()
    win.resize(1200, 700)
    qapp.processEvents()
    side, bar = win.sidebar, win.sidebar.scroll.verticalScrollBar()
    bottom = side.scroll.viewport().height() - 1
    assert bar.value() == 0 and bar.maximum() > 0
    side.scroll_for_drag(QPoint(50, bottom // 2))
    assert bar.value() == 0
    for _ in range(200):
        side.scroll_for_drag(QPoint(50, bottom))
    assert bar.value() == bar.maximum()
    side.scroll_for_drag(QPoint(50, 0))
    assert bar.value() < bar.maximum()
    side.set_dragging(True)
    assert side._drag_timer.isActive()
    side.set_dragging(False)
    assert not side._drag_timer.isActive()


def test_failed_and_stopped_uploads(qapp, google, make_window, tmp_path: Path) -> None:
    art = google.add_folder("插畫")
    win = make_window()
    a = _course(win, tmp_path / "光影", "光影", download_status="pending_upload")
    google.used = google.limit
    win.upload_to_cloud(art, [a], ask_first=False)
    assert win.upload_manager.wait_idle()
    job = win.upload_manager.jobs[-1]
    assert (job.state, job.message) == ("failed", S.cloud_err_full)
    assert win.db.get_course(a).download_status == "pending_upload"

    google.used = 0
    win.upload_to_cloud(art, [a], ask_first=False)
    win.upload_manager.stop_all()
    assert win.upload_manager.wait_idle() and win.upload_manager.jobs[-1].state == "cancelled"
    log = win.action_show_upload_log()
    assert log.windowTitle() == S.upload_log_title and log.table.rowCount() == 2
    log.close()


def test_folder_actions(qapp, google, make_window, monkeypatch) -> None:
    top = google.add_folder("課程收藏簿")
    outside = google.new_id()
    win = make_window()
    monkeypatch.setattr(cloud_actions, "ask_text", lambda *_a: " 插畫 ")
    monkeypatch.setattr(cloud_actions, "confirm", lambda *_a, **_k: True)
    act = win.sidebar.cloud_action_requested.emit
    act(CLOUD_NEW, top)
    _until(qapp, lambda: _folders(win) == [("課程收藏簿", 0), ("插畫", 0)])
    act(CLOUD_RENAME, top)
    _until(qapp, lambda: _folders(win)[0][0] == "插畫")

    google.files[outside] = {**google.files[top], "id": outside, "name": "原本就有的", "parents": ["不能看的上層"]}
    google.picked = [outside]
    act(CLOUD_PICK, "")
    _until(qapp, lambda: len(_folders(win)) == 3 and not win.drive.signing_in)
    assert google.last_auth["trigger_onepick"] == "true"

    google.email = "other@example.com"  # 挑資料夾時選到別的帳號：不可悄悄換掉
    act(CLOUD_PICK, "")
    _until(qapp, lambda: not win.drive.signing_in)
    assert win.drive.session.email == "demo@example.com" and win.sidebar.lbl_cloud.text() == S.cloud_err_wrong_account

    opened: list[str] = []
    monkeypatch.setattr(cloud_drive, "open_in_browser", opened.append)
    act(CLOUD_OPEN, top)
    assert opened == [folder_link(top)]
    act(CLOUD_SIGN_OUT, "")
    assert not win.drive.signed_in and not (win.paths.base_dir / "google_drive.bin").exists()
    assert top in google.files and win.sidebar.btn_cloud_sign_in.isVisible()


def test_offline_keeps_folders_and_expired_asks_to_sign_in(qapp, google, make_window) -> None:
    google.add_folder("課程收藏簿")
    win = make_window()
    google.fail_next = [500] * gdrive.MAX_ATTEMPTS
    win.drive.refresh()
    _until(qapp, lambda: win.drive.offline)
    assert _folders(win) == [("課程收藏簿", 0)] and win.sidebar.lbl_cloud.text() == S.cloud_offline_hint
    win.drive.refresh()
    _until(qapp, lambda: not win.drive.offline)
    assert win.sidebar.lbl_cloud.isHidden()

    google.access, google.revoked = "access-9", True
    win.drive.refresh()
    _until(qapp, lambda: not win.drive.signed_in)
    assert win.sidebar.lbl_cloud.text() == S.cloud_err_signed_out and win.sidebar.btn_cloud_sign_in.isVisible()
    assert win.sidebar.cloud_list.isHidden()


def test_menus_offer_the_same_without_dragging(qapp, google, make_window, tmp_path: Path) -> None:
    art = google.add_folder("插畫 & 漫畫")
    win = make_window()
    a = _course(win, tmp_path / "光影", "光影")
    menu = QMenu(win)
    win.fill_cloud_menu(menu, [a])
    assert [x.text() for x in menu.actions()] == ["插畫 && 漫畫"]

    actions = {action: enabled for _text, action, enabled in win.sidebar.cloud_actions(art)}
    assert not actions[CLOUD_UPLOAD_CHECKED]  # 沒有勾選課程
    win.course_model.set_checked_ids({a})
    assert {action: enabled for _text, action, enabled in win.sidebar.cloud_actions(art)}[CLOUD_UPLOAD_CHECKED]

    win.drive.sign_out()
    menu.clear()
    win.fill_cloud_menu(menu, [a])
    assert [x.text() for x in menu.actions()] == [S.cloud_sign_in]


def test_settings_card(qapp, google, make_window, tmp_path: Path) -> None:
    google.add_folder("課程收藏簿")
    win = make_window()
    dialog = SettingsDialog(tmp_path, win.theme_manager, drive=win.drive, page=SettingsDialog.PAGE_CLOUD)
    dialog.show()
    qapp.processEvents()
    page = dialog.pages.currentWidget()
    assert [c.title() for c in page.findChildren(fluentqt.SettingCard)][0] == S.nav_section_cloud
    assert page.verticalScrollBar().maximum() == 0  # 預設大小不需要捲動
    assert "demo@example.com" in dialog.card_drive.description() and "15.0 GB" in dialog.card_drive.description()
    dialog.btn_drive.click()
    assert not win.drive.signed_in and dialog.btn_drive.text() == S.cloud_sign_in
    dialog.btn_drive.click()
    _until(qapp, lambda: win.drive.signed_in)
    assert dialog.btn_drive.text() == S.cloud_sign_out
    dialog.close()


def test_links_ignore_trash_and_other_sites(db) -> None:
    link = folder_link("f1")
    a = db.add_course(CourseInput(title="A", archive_url=link)).id
    b = db.add_course(CourseInput(title="B", resources=[CourseResource(label="備份", url=link + "?usp=sharing")])).id
    c = db.add_course(CourseInput(title="C", archive_url=link)).id
    db.add_course(CourseInput(title="D", archive_url="gdrive:Courses/f1"))
    db.trash_courses([c])
    assert db.courses_by_drive_folder() == {"f1": {a, b}}
    db.record_drive_copy(a, link, "x")
    assert db.get_course(a).resources == []
