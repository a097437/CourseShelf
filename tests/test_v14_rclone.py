"""v1.4 階段 4：Rclone 指令組成與輸出解析、背景上傳佇列、上傳後更新狀態與回填歸檔路徑。"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest
from PySide6.QtWidgets import QApplication

from courseshelf import rclone as rclone_mod
from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, ThemeMode
from courseshelf.paths import DataPaths
from courseshelf.rclone import (
    UploadOutcome,
    build_copy_args,
    classify_exit,
    copy_command_for,
    detect_rclone,
    exit_code_key,
    format_command_line,
    is_valid_remote,
    join_remote,
    parse_listremotes,
    parse_stats_line,
    remote_name,
    remote_target_for,
    split_extra_args,
)
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui import main_window as main_window_mod
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.rclone_upload import UploadJob, UploadLogDialog, UploadManager, stats_detail
from courseshelf.ui.theme import ThemeManager

FAKE_RCLONE = Path(__file__).with_name("fake_rclone.py")


@pytest.fixture()
def fake_rclone(monkeypatch, tmp_path: Path) -> Path:
    """把 rclone 換成假的 Python 腳本；回傳「雲端」根目錄。"""
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    monkeypatch.setenv("FAKE_RCLONE_ROOT", str(cloud))
    monkeypatch.setattr(rclone_mod, "rclone_invocation", lambda exe: (sys.executable, ["-u", str(FAKE_RCLONE)]))
    return cloud


# ----------------------------------------------------------------------
# 純邏輯
# ----------------------------------------------------------------------


def test_remote_validation_and_join() -> None:
    assert is_valid_remote("gdrive:Courses/")
    assert is_valid_remote("my remote:")
    assert is_valid_remote("od-1:備份/課程")
    assert not is_valid_remote("")
    assert not is_valid_remote("Courses/")
    assert not is_valid_remote("D:\\Backup")  # 單一字母是 Windows 磁碟代號，不是遠端
    assert not is_valid_remote("-bad:x")
    assert remote_name(" gdrive:Courses ") == "gdrive"

    assert join_remote("gdrive:Courses/", "Kim - 光影") == "gdrive:Courses/Kim - 光影"
    assert join_remote("gdrive:Courses", "A") == "gdrive:Courses/A"
    assert join_remote("gdrive:", "A") == "gdrive:A"
    assert remote_target_for("gdrive:C/", "E:\\課程\\Kim - 光影\\") == "gdrive:C/Kim - 光影"
    assert remote_target_for("gdrive:C/", "E:/課程/Lee") == "gdrive:C/Lee"


def test_extra_args_and_command_building(monkeypatch) -> None:
    assert split_extra_args('--transfers 4  --bwlimit "20M"') == ["--transfers", "4", "--bwlimit", "20M"]
    assert split_extra_args('--exclude "*.part" --log-file "C:\\My Logs\\r.log"') == [
        "--exclude",
        "*.part",
        "--log-file",
        "C:\\My Logs\\r.log",
    ]
    assert split_extra_args("--x ''") == ["--x", ""]
    assert split_extra_args("   ") == []

    args = build_copy_args("E:/課/A", "gdrive:C/A", "--transfers 4", dry_run=True)
    assert args[:3] == ["copy", "E:/課/A", "gdrive:C/A"]
    assert "--stats-one-line" in args and "-v" in args and "--dry-run" in args
    assert args[-2:] == ["--transfers", "4"]
    assert build_copy_args("a", "r:b", ["--dry-run"], dry_run=True).count("--dry-run") == 1
    interactive = build_copy_args("a", "r:b", interactive=True)
    assert "--progress" in interactive and "--stats-one-line" not in interactive

    monkeypatch.setattr(rclone_mod.shutil, "which", lambda name: None)
    line = format_command_line("C:\\Program Files\\rclone\\rclone.exe", ["copy", "E:\\課 程", "gdrive:C/課 程"])
    assert line.startswith('& "C:\\Program Files\\rclone\\rclone.exe" copy "E:\\課 程" "gdrive:C/課 程"')
    assert format_command_line("", ["copy", "a", "r:b"]) == "rclone copy a r:b"
    monkeypatch.setattr(rclone_mod.shutil, "which", lambda name: "C:\\bin\\rclone.exe")
    assert format_command_line("C:\\bin\\rclone.exe", ["version"]) == "rclone version"

    cmd = copy_command_for("", "E:\\dl\\Kim - 光影", "gdrive:Courses/", "--transfers 8")
    assert cmd == 'rclone copy "E:\\dl\\Kim - 光影" "gdrive:Courses/Kim - 光影" --progress --transfers 8'


def test_parse_stats_and_exit_codes() -> None:
    s = parse_stats_line("2025/01/01 10:00:00 NOTICE:   500 MiB / 1.953 GiB, 25%, 50.5 MiB/s, ETA 29s")
    assert s is not None
    assert (s.percent, s.transferred, s.total, s.speed, s.eta) == (25, "500 MiB", "1.953 GiB", "50.5 MiB/s", "29s")
    start = parse_stats_line("2025/01/01 10:00:00 NOTICE:   0 B / 0 B, -, 0 B/s, ETA -")
    assert start is not None and start.percent is None and start.eta == ""
    assert parse_stats_line("2025/01/01 10:00:00 INFO  : a.mp4: Copied (new)") is None
    assert parse_stats_line("Transferred: 3 / 10, 30%") is None  # 檔案數統計不是容量統計
    assert stats_detail(s) == f"25% · 500 MiB / 1.953 GiB · 50.5 MiB/s · {S.upload_eta.format(eta='29s')}"

    assert exit_code_key(0) == ""
    assert exit_code_key(3) == "rclone_exit_3"
    assert exit_code_key(42) == "rclone_exit_other"
    for code in range(1, 10):
        assert "{code}" in getattr(S, exit_code_key(code))
    assert classify_exit(0) == UploadOutcome.OK
    assert classify_exit(6) == UploadOutcome.FAILED
    assert classify_exit(0, crashed=True) == UploadOutcome.FAILED
    assert classify_exit(1, cancelled=True) == UploadOutcome.CANCELLED
    assert parse_listremotes("gdrive:\r\nmy box:\n\nnoise\n") == ["gdrive", "my box"]


def test_detect_rclone(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(rclone_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(rclone_mod, "_candidate_paths", lambda: [])
    assert detect_rclone("") == ""
    exe = tmp_path / "tools" / "rclone.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    assert detect_rclone(str(exe)) == str(exe)
    assert detect_rclone(f'"{exe}"') == str(exe)
    assert detect_rclone(str(exe.parent)) == str(exe)  # 指定資料夾也可以
    assert detect_rclone(str(tmp_path / "nope.exe")) == ""
    monkeypatch.setattr(rclone_mod, "_candidate_paths", lambda: [tmp_path / "x.exe", exe])
    assert detect_rclone("") == str(exe)


def test_mark_cloud_uploaded(db: CourseDatabase) -> None:
    a = db.add_course(CourseInput(title="A", download_status="pending_upload"))
    b = db.add_course(CourseInput(title="B", download_status="archived_hdd", archive_url="https://drive.google.com/x"))
    got = db.mark_cloud_uploaded(a.id, archive_url=" gdrive:C/A ")
    assert (got.download_status, got.archive_url) == ("uploaded_cloud", "gdrive:C/A")
    got = db.mark_cloud_uploaded(b.id)
    assert (got.download_status, got.archive_url) == ("dual_backup", "https://drive.google.com/x")
    got = db.mark_cloud_uploaded(a.id, archive_url="gdrive:New/A", update_status=False)
    assert (got.download_status, got.archive_url) == ("uploaded_cloud", "gdrive:New/A")
    assert db.mark_cloud_uploaded(9999) is None
    assert db.count_quick_views().cloud == 2


def test_settings_store_rclone_fields(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load().rclone_backfill_archive is True
    store.save(AppSettings(rclone_path="C:/r/rclone.exe", rclone_remote="gdrive:C/", rclone_extra_args="--transfers 4", rclone_backfill_archive=False))
    got = store.load()
    assert (got.rclone_path, got.rclone_remote, got.rclone_extra_args, got.rclone_backfill_archive) == (
        "C:/r/rclone.exe",
        "gdrive:C/",
        "--transfers 4",
        False,
    )


# ----------------------------------------------------------------------
# 背景佇列（假 rclone）
# ----------------------------------------------------------------------


def _folder(root: Path, name: str, files: dict[str, str]) -> Path:
    folder = root / name
    for rel, text in files.items():
        f = folder / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return folder


def test_upload_manager_runs_queue(qapp: QApplication, tmp_path: Path, fake_rclone: Path) -> None:
    ok_dir = _folder(tmp_path / "dl", "光影課", {"01_線稿.mp4": "a", "素材/筆刷.abr": "b"})
    bad_dir = _folder(tmp_path / "dl", "FAIL課", {"x.mp4": "c"})
    mgr = UploadManager()
    started, finished, progress = [], [], []
    mgr.job_started.connect(lambda j: started.append(j.title))
    mgr.job_finished.connect(lambda j: finished.append((j.title, j.state)))
    mgr.job_progress.connect(lambda j: progress.append(j.percent))
    jobs = [
        UploadJob(1, "光影課", str(ok_dir), "gdrive:C/光影課", "rclone.exe"),
        UploadJob(2, "壞掉的課", str(bad_dir), "gdrive:C/FAIL課", "rclone.exe"),
    ]
    assert mgr.enqueue(jobs) == 2
    assert mgr.is_busy() and mgr.is_queued_or_running(2)
    assert mgr.enqueue([UploadJob(1, "重複", str(ok_dir), "gdrive:C/x", "rclone.exe")]) == 0
    log = UploadLogDialog(mgr)  # 上傳中途打開日誌，前面的紀錄也要看得到
    assert mgr.wait_idle()

    assert started == ["光影課", "壞掉的課"]
    assert finished == [("光影課", "ok"), ("壞掉的課", "failed")]
    assert progress and progress[-1] == 100
    assert jobs[0].percent == 100 and jobs[0].stats is not None and jobs[0].stats.speed == "12.5 MiB/s"
    assert jobs[1].exit_code == 3 and jobs[1].message == S.rclone_exit_3.format(code=3)
    assert (fake_rclone / "gdrive_C" / "光影課" / "素材" / "筆刷.abr").read_text(encoding="utf-8") == "b"

    text = "\n".join(mgr.log_lines)
    assert "01_線稿.mp4: Copied (new)" in text  # UTF-8 檔名不亂碼
    assert "directory not found" in text
    assert "MiB/s" not in text  # 每秒統計只更新進度，不塞進日誌
    assert log.table.rowCount() == 2 and log.table.item(1, 2).text() == S.upload_state_failed
    assert "Copied (new)" in log.log_view.toPlainText()
    assert [j.title for j in mgr.batch_jobs] == ["光影課", "壞掉的課"]
    mgr.clear_finished()
    assert mgr.jobs == [] and log.table.rowCount() == 0


def test_upload_manager_stop_all(qapp: QApplication, tmp_path: Path, fake_rclone: Path) -> None:
    slow = _folder(tmp_path / "dl", "SLOW課", {"a.mp4": "a"})
    other = _folder(tmp_path / "dl", "其他", {"b.mp4": "b"})
    mgr = UploadManager()
    jobs = [
        UploadJob(1, "慢", str(slow), "r:slow", "rclone.exe"),
        UploadJob(2, "後面", str(other), "r:other", "rclone.exe"),
    ]
    mgr.enqueue(jobs)
    # 等到有進度輸出（rclone 確實在跑）再停
    for _ in range(200):
        mgr.wait_idle(50)
        if jobs[0].percent > 0:
            break
    assert jobs[0].percent > 0
    mgr.stop_all()
    assert mgr.wait_idle()
    assert [j.state for j in jobs] == ["cancelled", "cancelled"]
    assert not (fake_rclone / "r_other").exists()
    # 停止後還能再加入新的上傳
    assert mgr.enqueue([UploadJob(2, "後面", str(other), "r:other", "rclone.exe")]) == 1
    assert mgr.wait_idle()
    assert mgr.jobs[-1].state == "ok"


def test_failed_to_start(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(rclone_mod, "rclone_invocation", lambda exe: (str(tmp_path / "missing-rclone.exe"), []))
    mgr = UploadManager()
    job = UploadJob(1, "課", str(tmp_path), "r:x", "x")
    mgr.enqueue([job])
    assert mgr.wait_idle()
    assert job.state == "failed" and job.message == S.upload_failed_start


# ----------------------------------------------------------------------
# 主視窗整合
# ----------------------------------------------------------------------


def _window(qapp: QApplication, base: Path) -> MainWindow:
    paths = DataPaths.create(base)
    win = MainWindow(
        paths=paths,
        db=CourseDatabase(paths.db_path),
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    win.resize(1300, 820)
    win.show()
    return win


def test_upload_from_main_window_updates_status(qapp: QApplication, tmp_path: Path, fake_rclone: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    monkeypatch.setattr(main_window_mod, "detect_rclone", lambda custom="": "C:/fake/rclone.exe")
    dl = tmp_path / "dl"
    a = win.db.add_course(CourseInput(title="光影", local_folder=str(_folder(dl, "Kim - 光影", {"a.mp4": "a"})), download_status="pending_upload"))
    b = win.db.add_course(
        CourseInput(
            title="色彩",
            local_folder=str(_folder(dl, "Lee - 色彩", {"b.mp4": "b"})),
            download_status="archived_hdd",
            archive_url="https://drive.google.com/drive/folders/keep",
        )
    )
    c = win.db.add_course(CourseInput(title="沒有資料夾"))
    win.refresh_all()
    win._settings.rclone_remote = "gdrive:Courses/"

    # 面板與右鍵選單都有上傳入口
    win.show_course_in_drawer(a.id)
    assert hasattr(win.drawer, "btn_upload") and hasattr(win.drawer, "btn_rclone_cmd")

    for cid in (a.id, b.id, c.id):
        win.course_model.set_checked(cid, True)
    dlg = win.action_upload_courses(exec_dialog=False)
    assert dlg is not None and dlg.table.rowCount() == 2  # 沒有資料夾的課略過
    assert [dlg.table.item(r, 2).text() for r in range(2)] == ["gdrive:Courses/Kim - 光影", "gdrive:Courses/Lee - 色彩"]
    assert "--progress" in dlg.command_view.toPlainText()
    dlg.remote_edit.setText("x")
    dlg.refresh()
    assert not dlg.btn_start.isEnabled() and dlg.lbl_remote_warn.isVisibleTo(dlg)
    dlg.remote_edit.setText("gdrive:Backup/")
    dlg.refresh()
    assert dlg.btn_start.isEnabled()

    assert win.start_uploads_from_dialog(dlg) == 2
    assert win._settings.rclone_remote == "gdrive:Backup/"  # 記住最後用的遠端
    assert win.upload_status.isVisibleTo(win)
    assert win.action_upload_courses([win.db.get_course(a.id)], exec_dialog=False) is None  # 已在佇列中
    assert win.upload_manager.wait_idle()

    got_a, got_b = win.db.get_course(a.id), win.db.get_course(b.id)
    assert (got_a.download_status, got_a.archive_url) == ("uploaded_cloud", "gdrive:Backup/Kim - 光影")
    # 已歸檔硬碟 → 雙備份；原本的 https 分享連結不覆蓋
    assert (got_b.download_status, got_b.archive_url) == ("dual_backup", "https://drive.google.com/drive/folders/keep")
    assert (fake_rclone / "gdrive_Backup" / "Kim - 光影" / "a.mp4").exists()
    assert not win.upload_status.isVisibleTo(win)
    assert win.statusBar().currentMessage() == S.upload_all_done.format(ok=2, failed=0, cancelled=0)

    log = win.action_show_upload_log()
    assert log.isVisible() and log.table.rowCount() == 2
    log.hide()
    win.close()


def test_dry_run_does_not_change_course(qapp: QApplication, tmp_path: Path, fake_rclone: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    monkeypatch.setattr(main_window_mod, "detect_rclone", lambda custom="": "C:/fake/rclone.exe")
    a = win.db.add_course(CourseInput(title="試跑", local_folder=str(_folder(tmp_path, "試跑課", {"a.mp4": "a"})), download_status="pending_upload"))
    win.refresh_all()
    win._settings.rclone_remote = "gdrive:C/"
    dlg = win.action_upload_courses([a], exec_dialog=False)
    dlg.chk_dry_run.setChecked(True)
    dlg.refresh()
    assert dlg.btn_start.text() == S.upload_btn_dry_run and "--dry-run" in dlg.command_view.toPlainText()
    win.start_uploads_from_dialog(dlg)
    assert win.upload_manager.wait_idle()
    job = win.upload_manager.jobs[-1]
    assert job.state == "ok" and job.state_label() == S.upload_state_dry_ok
    assert "Skipped copy as --dry-run" in "\n".join(win.upload_manager.log_lines)
    got = win.db.get_course(a.id)
    assert (got.download_status, got.archive_url) == ("pending_upload", "")
    assert not (fake_rclone / "gdrive_C").exists()
    win.close()


def test_copy_commands_and_missing_rclone(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    folder = _folder(tmp_path, "Kim - 光影", {"a.mp4": "a"})
    a = win.db.add_course(CourseInput(title="光影", local_folder=str(folder)))
    win.refresh_all()

    # 還沒設定遠端：提示並可開設定（這裡直接關掉提示）
    shown: list[str] = []
    monkeypatch.setattr(main_window_mod, "choose", lambda _parent, _title, text, *a, **k: shown.append(text) or "")
    assert win.action_copy_rclone_commands([a]) == ""
    assert shown == [S.rclone_remote_missing_msg]

    # 沒裝 rclone 也能複製指令（寫成 rclone，讓使用者自己裝好再執行）
    monkeypatch.setattr(main_window_mod, "detect_rclone", lambda custom="": "")
    monkeypatch.setattr(rclone_mod.shutil, "which", lambda name: None)
    win._settings.rclone_remote = "gdrive:C/"
    win._settings.rclone_extra_args = "--transfers 4"
    text = win.action_copy_rclone_commands([a])
    assert text == f'rclone copy "{folder}" "gdrive:C/Kim - 光影" --progress --transfers 4'
    assert QApplication.clipboard().text() == text

    # 上傳則需要 rclone：友善提示，不開確認視窗、不影響其他功能
    asked: list[bool] = []
    monkeypatch.setattr(main_window_mod, "show_rclone_missing", lambda parent: asked.append(True) or "")
    assert win.action_upload_courses([a], exec_dialog=False) is None
    assert asked == [True]
    assert not win.upload_manager.jobs
    win.close()


def test_close_while_uploading_asks_first(qapp: QApplication, tmp_path: Path, fake_rclone: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    slow = _folder(tmp_path, "SLOW課", {"a.mp4": "a"})
    win.upload_manager.enqueue([UploadJob(1, "慢", str(slow), "r:slow", "rclone.exe")])
    monkeypatch.setattr(MainWindow, "_confirm_quit_during_upload", lambda self: False)
    win.close()
    assert win.isVisible() and win.upload_manager.is_busy()  # 使用者選「否」：不關閉
    monkeypatch.setattr(MainWindow, "_confirm_quit_during_upload", lambda self: True)
    win.close()
    assert not win.isVisible() and not win.upload_manager.is_busy()


def test_settings_dialog_rclone(qapp: QApplication, tmp_path: Path, fake_rclone: Path, monkeypatch) -> None:
    exe = tmp_path / "rclone.exe"
    exe.write_bytes(b"")
    dlg = SettingsDialog(
        tmp_path,
        ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
        rclone_path=str(exe),
        rclone_remote="nas:Courses/",
        rclone_extra_args="--transfers 4",
    )
    assert dlg.card_rclone.description() == S.settings_rclone_found.format(path=str(exe))
    assert (dlg.rclone_path, dlg.rclone_remote, dlg.rclone_extra_args) == (str(exe), "nas:Courses/", "--transfers 4")
    dlg.check_rclone_remotes()
    for _ in range(300):
        qapp.processEvents()
        if dlg._rclone_probe is None:
            break
        dlg._rclone_probe.waitForFinished(20)
    qapp.processEvents()
    text = dlg.notice_rclone.text()
    assert S.settings_rclone_remotes.format(names="gdrive、box") in text
    assert S.settings_rclone_remote_not_found.format(name="nas") in text

    dlg.remote_edit.setText("D:\\Backup")
    assert not dlg._validate_remote()
    dlg.remote_edit.setText("gdrive:Courses/")
    assert dlg._validate_remote()

    monkeypatch.setattr(rclone_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(rclone_mod, "_candidate_paths", lambda: [])
    dlg.rclone_edit.setText("")
    dlg._refresh_rclone_label()
    assert dlg.card_rclone.description() == S.settings_rclone_missing and not dlg.btn_rclone_test.isEnabled()
    dlg.reject()
