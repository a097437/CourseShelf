"""健檢視窗：背景檢查、三頁結果與每一種處理動作。"""

from __future__ import annotations

import io
import os
from pathlib import Path
import threading
import time

from PIL import Image
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractButton, QApplication, QFileDialog

from courseshelf.health_check import FolderIssueKind, find_orphan_images
from courseshelf.i18n import S
from courseshelf.models import CourseInput, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import health_dialog
from courseshelf.ui.fluent import Label
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.volumes import VolumeInfo


@pytest.fixture
def win(qapp, temp_paths, db, image_store):
    window = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT),
        enable_startup_update_check=False,
    )
    window.show()
    qapp.processEvents()
    yield window
    window.close()


@pytest.fixture
def answers(monkeypatch):
    """記下詢問與通知的內容；`reply` 是確認視窗的回答。"""
    state = {"asked": [], "told": [], "reply": True}

    def confirm(_parent, title, text, *_args, **_kwargs):
        state["asked"].append((title, text))
        return state["reply"]

    monkeypatch.setattr(health_dialog, "confirm", confirm)
    monkeypatch.setattr(health_dialog, "inform", lambda _parent, title, text: state["told"].append((title, text)))
    return state


def _open(win: MainWindow):
    dlg = win.action_health_check()
    assert dlg.wait_done()
    return dlg


def _names(grid) -> list[str]:
    return [grid.item(row, 0).text() for row in range(grid.rowCount())]


def _orphan(image_store, color: str = "blue") -> Path:
    out = io.BytesIO()
    Image.new("RGB", (32, 18), color).save(out, "PNG")
    path = image_store.images_dir / image_store.save_image_from_bytes(out.getvalue())
    for file in (path, image_store.get_thumb_path(path.name) or image_store.ensure_thumbnail(path.name)):
        os.utime(file, (time.time() - 3600,) * 2)
    return path


# ---- 檢查 ----


def test_empty_library_has_no_problems(win) -> None:
    dlg = _open(win)
    assert dlg.lbl_summary.text() == S.health_all_good and dlg.progress.isHidden()
    assert not dlg.btn_clean.isEnabled() and not dlg.btn_ignore.isEnabled() and not dlg.btn_clear_path.isEnabled()
    assert dlg.btn_restore.isHidden() and win.action_health_check() is dlg
    dlg.wait_done()


def test_summary_and_tabs_show_counts(win, db, image_store, tmp_path) -> None:
    db.add_course(CourseInput(title="不見了", local_folder=str(tmp_path / "沒有")))
    for title in ("光影課", "另一個名字"):
        db.add_course(CourseInput(title=title, url="https://a.example/x"))
    _orphan(image_store)
    dlg = _open(win)
    size = health_dialog.format_size_bytes(dlg.report.reclaimable_bytes)
    assert dlg.lbl_summary.text() == S.health_summary.format(count=4, size=size)
    assert [dlg.tabs.itemAt(i).text for i in range(3)] == ["資料夾（1）", "重複課程（1）", "孤兒圖片（2）"]
    assert dlg.image_grid.rowCount() == 2
    dlg.tabs.setSelectedIndex(2)
    assert dlg.pages.currentIndex() == 2


def test_check_runs_in_background_and_can_stop(win, db, monkeypatch) -> None:
    started, threads = threading.Event(), []

    def slow(*_args, cancel_requested, **_kwargs):
        threads.append(threading.current_thread())
        started.set()
        while not cancel_requested():
            time.sleep(0.005)
        raise health_dialog.HealthCancelled

    monkeypatch.setattr(health_dialog, "run_health_check", slow)
    dlg = win.action_health_check()
    assert started.wait(5) and dlg.is_running and threads[0] is not threading.main_thread()
    assert dlg.btn_run.text() == S.health_btn_stop and not dlg.progress.isHidden()
    dlg.btn_run.click()
    assert dlg.wait_done()
    assert dlg.report is None and dlg.lbl_summary.text() == S.health_not_checked
    assert dlg.btn_run.text() == S.health_btn_rerun


def test_recheck_while_running_uses_latest_data(win, db, tmp_path) -> None:
    dlg = win.action_health_check()
    db.add_course(CourseInput(title="後來加的", local_folder=str(tmp_path / "沒有")))
    dlg.start_check()
    assert dlg.wait_done() and _names(dlg.folder_grid) == ["後來加的"]


# ---- 資料夾 ----


def test_clear_path_keeps_scanned_tree(win, db, answers, tmp_path) -> None:
    from courseshelf.models import FolderScanResult

    course = db.add_course(CourseInput(title="不見了", local_folder=str(tmp_path / "沒有")))
    db.save_folder_scan(course.id, FolderScanResult(10, 1, 0, "第 1 章.mp4"))
    dlg = _open(win)
    answers["reply"] = False
    dlg.btn_clear_path.click()
    assert db.get_course(course.id).local_folder
    answers["reply"] = True
    dlg.btn_clear_path.click()
    assert db.get_course(course.id).local_folder == ""
    assert db.get_folder_snapshot(course.id) == "第 1 章.mp4"
    assert dlg.folder_grid.rowCount() == 0 and dlg.lbl_summary.text() == S.health_all_good


def test_rebind_folder(win, db, monkeypatch, tmp_path) -> None:
    course = db.add_course(CourseInput(title="改名了", local_folder=str(tmp_path / "舊名")))
    new = tmp_path / "新名"
    new.mkdir()
    (new / "a.mp4").write_bytes(b"x" * 10)
    dlg = _open(win)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_args: "")
    dlg.btn_rebind.click()
    assert dlg.folder_grid.rowCount() == 1
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_args: new.as_posix())
    dlg.btn_rebind.click()
    win.wait_for_folder_scan()
    fresh = db.get_course(course.id)
    assert Path(fresh.local_folder) == new and fresh.folder_video_count == 1
    assert dlg.folder_grid.rowCount() == 0


def test_use_new_drive_letter(win, db, monkeypatch, tmp_path) -> None:
    (tmp_path / "課程").mkdir()
    course = db.add_course(CourseInput(title="換代號", local_folder=str(tmp_path / "舊代號" / "課程")))
    db.set_folder_location(course.id, course.local_folder, volume_serial="ABCD1234", relative_path="課程")
    monkeypatch.setattr(
        "courseshelf.health_check.list_volumes", lambda: [VolumeInfo(str(tmp_path), "ABCD1234", "課程碟")]
    )
    dlg = _open(win)
    assert dlg.report.folders[0].kind is FolderIssueKind.RELOCATED and not dlg.btn_use_new.isHidden()
    dlg.btn_use_new.click()
    fresh = db.get_course(course.id)
    assert Path(fresh.local_folder) == tmp_path / "課程" and fresh.local_volume_serial == "ABCD1234"
    assert dlg.folder_grid.rowCount() == 0 and dlg.btn_use_new.isHidden()


def test_clearing_offline_drive_warns(win, db, answers, monkeypatch) -> None:
    course = db.add_course(CourseInput(title="沒接上", local_folder="C:\\沒有\\課程"))
    db.set_folder_location(course.id, course.local_folder, volume_serial="FFFF0000", relative_path="課程")
    monkeypatch.setattr("courseshelf.health_check.list_volumes", lambda: [])
    dlg = _open(win)
    assert dlg.lbl_summary.text() == S.health_all_good  # 沒接上不算問題，但會提到
    assert S.health_offline_note.format(count=1) in dlg.lbl_detail.text()
    answers["reply"] = False
    dlg.btn_clear_path.click()
    assert S.health_clear_offline.format(count=1) in answers["asked"][0][1]


def test_course_changed_after_check_is_not_overwritten(win, db, answers, monkeypatch, tmp_path) -> None:
    course = db.add_course(CourseInput(title="課", local_folder=str(tmp_path / "舊")))
    dlg = _open(win)
    db.set_folder_location(course.id, str(tmp_path))
    dlg.clear_selected_paths()
    assert Path(db.get_course(course.id).local_folder) == tmp_path
    dlg.start_check()
    dlg.wait_done()
    db.set_folder_location(course.id, str(tmp_path / "舊"))
    dlg.start_check()
    dlg.wait_done()
    db.delete_course(course.id)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_args: pytest.fail("課程已經不在了"))
    dlg.rebind_selected()
    assert answers["told"] == [(S.health_changed_title, S.health_changed_msg)]
    dlg.wait_done()
    assert dlg.folder_grid.rowCount() == 0


def test_edit_opens_course_and_checks_again(win, db, tmp_path) -> None:
    course = db.add_course(CourseInput(title="不見了", local_folder=str(tmp_path / "沒有")))
    dlg = _open(win)
    opened = []

    def edit(target):
        opened.append(target.id)
        db.set_folder_location(target.id, str(tmp_path))

    dlg._edit_course = edit
    dlg.btn_edit_folder.click()
    assert dlg.wait_done()
    assert opened == [course.id] and dlg.folder_grid.rowCount() == 0


# ---- 重複課程 ----


def _card_button(dlg, text: str, title: str) -> QAbstractButton:
    return next(b for b in dlg.compare.findChildren(QAbstractButton) if b.text() == text and b.toolTip() == title)


def test_group_is_compared_side_by_side(win, db) -> None:
    db.add_course(CourseInput(
        title="光影課", instructor="Kim", url="https://a.example/x", price_amount=1200,
        cloud_url="https://pan.baidu.com/s/1AbCdEfGh",
    ))
    db.add_course(CourseInput(title="<b>光影課</b> 完整版", url="https://a.example/x"))
    dlg = _open(win)
    cards = dlg.compare.widget().findChildren(health_dialog.FormCard)
    texts = [[w.text() for w in card.findChildren(Label)] for card in cards]
    assert not any(b.icon().isNull() for b in dlg.compare.findChildren(QAbstractButton) if b.text())
    assert len(cards) == 2 and dlg.group_grid.item(0, 2).text() == S.health_reason_exact
    assert {"光影課", "Kim", "NT$ 1,200", "百度網盤"} <= set(texts[0]) and "a.example/x" in texts[0]
    assert "<b>光影課</b> 完整版" in texts[1] and S.health_empty_value in texts[1]


def test_delete_duplicate_goes_to_trash_and_keeps_cover(win, db, image_store, answers) -> None:
    cover = _orphan(image_store).name
    for title in ("留下", "刪掉"):
        db.add_course(CourseInput(title=title, url="https://a.example/x", image_filename=cover))
    dlg = _open(win)
    _card_button(dlg, S.health_btn_delete, "刪掉").click()
    assert [c.title for c in db.list_courses()] == ["留下"]
    assert dlg.group_grid.rowCount() == 0 and dlg.compare.isHidden()
    assert (image_store.images_dir / cover).exists()
    ids = [c.id for c in db.list_courses(include_trashed=True)]
    win.move_to_trash(ids)
    assert cover not in {f.path.name for f in find_orphan_images(image_store, dlg._used_images())}  # 回收桶裡的封面不算多餘
    win.delete_forever(ids[:1], ask_first=False)
    assert (image_store.images_dir / cover).exists()  # 另一門課還在用
    win.delete_forever(ids[1:], ask_first=False)
    assert not (image_store.images_dir / cover).exists()


def test_ignore_and_restore(win, db) -> None:
    for title in ("甲", "乙"):
        db.add_course(CourseInput(title=title, url="https://a.example/x"))
    dlg = _open(win)
    dlg.btn_ignore.click()
    assert dlg.group_grid.rowCount() == 0 and not dlg.btn_restore.isHidden()
    dlg.start_check()
    dlg.wait_done()
    assert dlg.group_grid.rowCount() == 0
    dlg.btn_restore.click()
    dlg.wait_done()
    assert dlg.group_grid.rowCount() == 1 and dlg.btn_restore.isHidden()


# ---- 孤兒圖片 ----


def test_clean_orphans(win, db, image_store, answers) -> None:
    first, used_later = _orphan(image_store), _orphan(image_store, "green")
    dlg = _open(win)
    size = health_dialog.format_size_bytes(dlg.report.reclaimable_bytes)
    answers["reply"] = False
    dlg.btn_clean.click()
    assert answers["asked"] == [(S.health_clean_title, S.health_clean_msg.format(count=4, size=size))]
    assert first.exists() and not dlg.is_running

    db.add_course(CourseInput(title="後來才用到", image_filename=used_later.name))
    answers["reply"] = True
    dlg.btn_clean.click()
    assert dlg.is_running and dlg.wait_done()
    assert not first.exists() and used_later.exists()
    assert dlg.image_grid.rowCount() == 0 and not dlg.btn_clean.isEnabled()
    assert "2" in answers["told"][0][1]


def test_long_file_list_is_shortened_but_counted_in_full(win, image_store, monkeypatch) -> None:
    monkeypatch.setattr(health_dialog, "MAX_LISTED_FILES", 1)
    _orphan(image_store)
    dlg = _open(win)
    size = health_dialog.format_size_bytes(dlg.report.reclaimable_bytes)
    assert dlg.image_grid.rowCount() == 1
    assert S.health_image_total.format(count=2, size=size) in dlg.lbl_images.text()
    assert S.health_image_listed.format(count=1) in dlg.lbl_images.text()


def test_files_in_use_are_reported(win, image_store, answers, monkeypatch) -> None:
    orphan = _orphan(image_store)

    def busy(_path, *_args, **_kwargs):
        raise PermissionError("使用中")

    dlg = _open(win)
    monkeypatch.setattr(Path, "unlink", busy)
    dlg.btn_clean.click()
    assert dlg.wait_done()
    assert orphan.exists() and orphan.name in answers["told"][0][1]
    assert dlg.image_grid.rowCount() == 2


def test_unexpected_error_does_not_leave_window_running(win, monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("壞掉了")

    monkeypatch.setattr(health_dialog, "run_health_check", broken)
    dlg = _open(win)
    assert not dlg.is_running and dlg.report is None and dlg.progress.isHidden()


def test_closing_window_stops_check(win, monkeypatch) -> None:
    def slow(*_args, cancel_requested, **_kwargs):
        while not cancel_requested():
            time.sleep(0.005)
        raise health_dialog.HealthCancelled

    monkeypatch.setattr(health_dialog, "run_health_check", slow)
    dlg = win.action_health_check()
    dlg.close()
    QApplication.processEvents()
    assert not dlg.is_running and dlg.isHidden() and dlg.windowModality() == Qt.WindowModality.NonModal
