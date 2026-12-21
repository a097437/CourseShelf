"""v1.4 階段 3：本機資料夾掃描、磁碟區與找回搬移的資料夾、範本重新命名、外部程式解壓縮。"""

from __future__ import annotations

import dataclasses
from pathlib import Path
import subprocess
import sys
import time
import zipfile

import pytest
from PySide6.QtWidgets import QApplication

from courseshelf.db import CourseDatabase
from courseshelf.extractors import (
    ExtractOutcome,
    Extractor,
    ExtractorKind,
    build_extract_args,
    classify_result,
    detect_extractors,
    kind_from_exe,
    parse_progress,
)
from courseshelf.folder_scan import (
    ScanCancelled,
    archive_base_name,
    archive_volume_set,
    find_archives,
    is_archive_file,
    scan_folder,
)
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import Course, CourseInput, FolderScanResult, ThemeMode
from courseshelf.naming import (
    DEFAULT_FOLDER_TEMPLATE,
    RenameStatus,
    apply_rename,
    plan_rename,
    plan_renames,
    render_folder_name,
    sanitize_folder_name,
)
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import folder_tools
from courseshelf.ui.dialogs_misc import SettingsDialog
from courseshelf.ui.folder_tools import ExtractDialog, RenameDialog, filter_tree_text
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.volumes import LocateStatus, VolumeInfo, describe_folder_volume, get_volume_info, locate_folder

WINDOWS = sys.platform == "win32"


def _course(**kw) -> Course:
    base = dict(id=1, title="課", instructor="", url="", tags=[], notes="", image_filename="", created_at="2025-03-01", updated_at="")
    base.update(kw)
    return Course(**base)


def _make_tree(root: Path) -> Path:
    course = root / "背景課"
    (course / "第10章").mkdir(parents=True)
    (course / "第2章").mkdir()
    (course / "第2章" / "01_線稿.mp4").write_bytes(b"v" * 1000)
    (course / "第2章" / "02_上色.MKV").write_bytes(b"v" * 500)
    (course / "第10章" / "練習.psd").write_bytes(b"p" * 24)
    (course / "素材.part1.rar").write_bytes(b"r" * 10)
    (course / "素材.part2.rar").write_bytes(b"r" * 10)
    (course / "說明.txt").write_bytes(b"t" * 6)
    return course


# ----------------------------------------------------------------------
# 掃描
# ----------------------------------------------------------------------


def test_scan_folder_counts_and_tree(tmp_path: Path) -> None:
    course = _make_tree(tmp_path)
    result = scan_folder(course)
    assert result.total_bytes == 1000 + 500 + 24 + 10 + 10 + 6
    assert result.video_count == 2
    assert result.archive_count == 2
    # 資料夾在前、自然排序（第2章在第10章前）、每層縮排兩格
    assert result.tree_text.splitlines() == [
        "背景課/",
        "  第2章/",
        "    01_線稿.mp4",
        "    02_上色.MKV",
        "  第10章/",
        "    練習.psd",
        "  素材.part1.rar",
        "  素材.part2.rar",
        "  說明.txt",
    ]
    assert result.scanned_at

    short = scan_folder(course, max_tree_lines=3)
    assert short.tree_text.splitlines()[-1] == "  … (+6)"
    assert short.total_bytes == result.total_bytes  # 截斷只影響目錄樹，不影響統計

    with pytest.raises(ScanCancelled):
        scan_folder(course, cancel_requested=lambda: True)
    with pytest.raises(FileNotFoundError):
        scan_folder(tmp_path / "不存在")


def test_archive_detection_and_volume_sets(tmp_path: Path) -> None:
    for name in ["a.part1.rar", "a.part2.rar", "a.part10.rar", "b.7z.001", "b.7z.002", "c.rar", "c.r00",
                 "d.zip", "d.z01", "e.7z", "x.mp4", "notes.txt"]:
        (tmp_path / name).write_bytes(b"x")
    assert is_archive_file("B.7Z.003") and is_archive_file("c.r00") and not is_archive_file("x.mp4")
    first = find_archives(tmp_path)
    assert [p.name for p in first] == ["a.part1.rar", "b.7z.001", "c.rar", "d.zip", "e.7z"]
    sets = {p.name: [q.name for q in archive_volume_set(p)] for p in first}
    assert sets["a.part1.rar"] == ["a.part1.rar", "a.part2.rar", "a.part10.rar"]
    assert sets["c.rar"] == ["c.rar", "c.r00"]
    assert sets["d.zip"] == ["d.zip", "d.z01"]
    assert [archive_base_name(p) for p in first] == ["a", "b", "c", "d", "e"]
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "f.zip").write_bytes(b"x")
    assert len(find_archives(tmp_path)) == 5
    assert len(find_archives(tmp_path, recursive=True)) == 6


def test_filter_tree_keeps_parent_folders() -> None:
    tree = "課/\n  第1章/\n    a.mp4\n    b.mp4\n  第2章/\n    c.mp4\n  說明.txt\n"
    assert filter_tree_text(tree, "B.MP4") == "課/\n  第1章/\n    b.mp4"
    assert filter_tree_text(tree, "說明") == "課/\n  說明.txt"
    assert filter_tree_text(tree, "") == tree.rstrip("\n")


# ----------------------------------------------------------------------
# 磁碟區與找回資料夾
# ----------------------------------------------------------------------


def test_locate_folder_statuses(tmp_path: Path) -> None:
    moved_root = tmp_path / "新代號"
    (moved_root / "課程" / "背景課").mkdir(parents=True)
    vols = [VolumeInfo(root=str(moved_root), serial="A1B2C3D4", label="HDD-01")]
    existing = str(moved_root / "課程" / "背景課")
    assert locate_folder(existing, "", "").status == LocateStatus.OK
    found = locate_folder("Z:/課程/背景課", "a1b2c3d4", "課程/背景課", volumes=vols)
    assert found.status == LocateStatus.RELOCATED and Path(found.path) == Path(existing) and found.volume_label == "HDD-01"
    offline = locate_folder("Z:/課程/背景課", "FFFF0000", "課程/背景課", volume_label="HDD-02", volumes=vols)
    assert offline.status == LocateStatus.DRIVE_OFFLINE and offline.volume_label == "HDD-02"
    assert locate_folder("Z:/課程/不見了", "A1B2C3D4", "課程/不見了", volumes=vols).status == LocateStatus.MISSING
    assert locate_folder("Z:/x", "", "").status == LocateStatus.MISSING


@pytest.mark.skipif(not WINDOWS, reason="磁碟區序號只在 Windows 讀取")
def test_real_volume_info(tmp_path: Path) -> None:
    info = get_volume_info(tmp_path)
    assert info is not None and len(info.serial) == 8 and info.root.endswith("\\")
    serial, _label, rel = describe_folder_volume(tmp_path)
    assert serial == info.serial
    assert Path(info.root, rel) == tmp_path.resolve() or Path(info.root, rel) == tmp_path
    assert describe_folder_volume(tmp_path / "沒有") is None


# ----------------------------------------------------------------------
# 命名
# ----------------------------------------------------------------------


def test_sanitize_and_render_names() -> None:
    assert sanitize_folder_name('Lee - 光影:基礎/進階?') == "Lee - 光影 基礎 進階"
    assert sanitize_folder_name(" - 標題") == "標題"
    assert sanitize_folder_name("CON") == "CON_"
    assert sanitize_folder_name("a.  ") == "a"
    assert sanitize_folder_name("Kim -  - 課") == "Kim - 課"
    assert sanitize_folder_name("") == "Course"
    assert len(sanitize_folder_name("長" * 300)) == 120

    c = _course(instructor="Ikegami", title="背景表現", url="https://coloso.global/products/x",
                purchase_date="2026-11-02", archive_media_label="HDD-01", purchase_channel="官方")
    assert render_folder_name(DEFAULT_FOLDER_TEMPLATE, c) == "Ikegami - 背景表現"
    assert render_folder_name("[{year}] {platform} {title} ({media})", c) == "[2026] 國際站 背景表現 (HDD-01)"
    # 講師空白 → 不留下孤零零的「 - 」；未知欄位視為空白；括號不成對時退回預設
    assert render_folder_name("{instructor} - {title}", dataclasses.replace(c, instructor="")) == "背景表現"
    assert render_folder_name("{unknown}{title}", c) == "背景表現"
    assert render_folder_name("{title", c) == "Ikegami - 背景表現"
    assert render_folder_name("{year}", dataclasses.replace(c, purchase_date="")) == "2025"


def test_plan_and_apply_renames(tmp_path: Path) -> None:
    (tmp_path / "old1").mkdir()
    (tmp_path / "old2").mkdir()
    (tmp_path / "王 - 課").mkdir()  # 目標名稱已被佔用
    (tmp_path / "abc").mkdir()
    a = _course(id=1, instructor="王", title="課", local_folder=str(tmp_path / "old1"))
    b = _course(id=2, instructor="王", title="課", local_folder=str(tmp_path / "old2"))
    same = _course(id=3, instructor="", title="王 - 課", local_folder=str(tmp_path / "王 - 課"))
    missing = _course(id=4, title="x", local_folder=str(tmp_path / "不存在"))
    none = _course(id=5, title="y")
    case_only = _course(id=6, title="ABC", local_folder=str(tmp_path / "abc"))
    plans = plan_renames([a, b, same, missing, none, case_only], "{instructor} - {title}")
    assert [p.status for p in plans] == [
        RenameStatus.CONFLICT, RenameStatus.CONFLICT, RenameStatus.UNCHANGED,
        RenameStatus.MISSING, RenameStatus.NO_FOLDER, RenameStatus.READY,
    ]
    assert [Path(p.target).name for p in plans[:2]] == ["王 - 課 (2)", "王 - 課 (3)"]
    for plan in plans:
        apply_rename(plan)
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["ABC", "王 - 課", "王 - 課 (2)", "王 - 課 (3)"]
    assert plan_rename(dataclasses.replace(case_only, local_folder=str(tmp_path / "ABC")), "{title}").status == RenameStatus.UNCHANGED


# ----------------------------------------------------------------------
# 解壓程式
# ----------------------------------------------------------------------


def test_extractor_commands_and_results(tmp_path: Path) -> None:
    seven = Extractor(ExtractorKind.SEVEN_ZIP, "7z.exe")
    bz = Extractor(ExtractorKind.BANDIZIP, "bz.exe")
    args = build_extract_args(seven, "C:/a.7z", "C:/out", "pw")
    assert args[:4] == ["x", "C:/a.7z", "-oC:/out", "-ppw"] and "-aos" in args
    assert "-p" in build_extract_args(seven, "a.7z", "o")  # 沒密碼也要給，避免卡在等待輸入
    assert build_extract_args(bz, "a.rar", "o", "pw") == ["x", "-o:o", "-aos", "-y", "-p:pw", "a.rar"]
    assert parse_progress("  5% 1\b\b\b 42% 3 - a.mp4") == 42
    assert parse_progress("Everything is Ok") is None
    assert classify_result(seven, 0, "Everything is Ok") == ExtractOutcome.OK
    assert classify_result(seven, 1, "WARNING") == ExtractOutcome.OK
    assert classify_result(seven, 2, "ERROR: Wrong password : a.mp4") == ExtractOutcome.WRONG_PASSWORD
    assert classify_result(bz, 3, "error") == ExtractOutcome.FAILED
    assert kind_from_exe("C:/x/7z.EXE") == ExtractorKind.SEVEN_ZIP and kind_from_exe("bz.exe") == ExtractorKind.BANDIZIP
    assert kind_from_exe("winrar.exe") is None
    fake = tmp_path / "tools" / "bz.exe"
    fake.parent.mkdir()
    fake.write_bytes(b"MZ")
    assert detect_extractors(custom_path=str(fake))[0] == Extractor(ExtractorKind.BANDIZIP, str(fake))


# ----------------------------------------------------------------------
# 資料庫
# ----------------------------------------------------------------------


def test_db_folder_location_updates(db: CourseDatabase) -> None:
    c = db.add_course(CourseInput(title="課", local_folder="E:/課/a"))
    db.save_folder_scan(c.id, FolderScanResult(100, 2, 0, "a/\n"))
    db.set_folder_location(c.id, "F:/課/a", volume_serial="a1b2c3d4", volume_label="HDD", relative_path="課/a")
    got = db.get_course(c.id)
    assert (got.local_folder, got.local_volume_serial, got.local_volume_label, got.local_relative_path) == ("F:/課/a", "A1B2C3D4", "HDD", "課/a")
    assert got.folder_size_bytes == 100 and db.get_folder_snapshot(c.id) == "a/\n"  # 換代號不清除掃描結果
    db.set_folder_location(c.id, "G:/課/a")
    assert db.get_course(c.id).local_volume_serial == "A1B2C3D4"  # None ＝不變

    # 在編輯視窗換成別的資料夾：掃描結果與舊硬碟資訊一起清掉
    updated = db.update_course(c.id, CourseInput(title="課", local_folder="D:/別的"))
    assert updated.folder_size_bytes is None and updated.local_volume_serial == "" and updated.local_relative_path == ""
    assert db.get_folder_snapshot(c.id) == ""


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


def test_background_scan_records_volume_and_relocates(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "app")
    folder = _make_tree(tmp_path / "disk")
    c = win.db.add_course(CourseInput(title="背景課", local_folder=str(folder)))
    win.refresh_all()
    assert win.start_folder_scan([c])
    assert not win.start_folder_scan([c])  # 掃描中不能重複開始
    win.wait_for_folder_scan()
    got = win.db.get_course(c.id)
    assert (got.folder_video_count, got.folder_has_archives) == (2, True)
    assert "01_線稿.mp4" in win.db.get_folder_snapshot(c.id)
    assert not win.scan_progress.isVisibleTo(win)
    if WINDOWS:
        assert len(got.local_volume_serial) == 8 and got.local_relative_path.endswith("disk/背景課")

    # 卡片顯示掃描結果，面板出現目錄樹按鈕
    win.show_course_in_drawer(c.id)
    assert hasattr(win.drawer, "btn_view_tree") and hasattr(win.drawer, "btn_extract")

    if WINDOWS:
        # 模擬換磁碟代號：記錄的路徑失效，但序號＋相對路徑仍能找回
        win.db.set_folder_location(c.id, "Q:/不存在的代號/背景課")
        assert win.start_folder_scan([win.db.get_course(c.id)])
        win.wait_for_folder_scan()
        assert Path(win.db.get_course(c.id).local_folder) == folder.resolve()

        # 硬碟沒接上（序號找不到）→ 不會改動記錄
        win.db.set_folder_location(c.id, "Q:/x", volume_serial="00000000", volume_label="HDD-09")
        win.start_folder_scan([win.db.get_course(c.id)])
        win.wait_for_folder_scan()
        assert win.db.get_course(c.id).local_folder == "Q:/x"
        assert win._scan_stats["failed"] == 1
    win.close()


def test_rename_dialog_through_main_window(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    root = tmp_path / "courses"
    (root / "dl_001").mkdir(parents=True)
    (root / "dl_002").mkdir()
    a = win.db.add_course(CourseInput(title="光影", instructor="Kim", local_folder=str(root / "dl_001")))
    b = win.db.add_course(CourseInput(title="色彩", instructor="Lee", local_folder=str(root / "dl_002")))
    win.refresh_all()
    win._settings.folder_name_template = "{instructor}｜{title}"

    seen: dict = {}

    def fake_exec(self) -> int:
        seen["preview"] = [self.table.item(r, 2).text() for r in range(self.table.rowCount())]
        self.template_edit.setText("{instructor} - {title}")
        self.apply()
        return self.result()

    monkeypatch.setattr(RenameDialog, "exec", fake_exec)
    win.course_model.set_checked(a.id, True)
    win.course_model.set_checked(b.id, True)
    assert win.action_rename_folders() == 2
    assert seen["preview"] == ["Kim｜光影", "Lee｜色彩"]
    assert sorted(p.name for p in root.iterdir()) == ["Kim - 光影", "Lee - 色彩"]
    assert win.db.get_course(a.id).local_folder == str(root / "Kim - 光影")
    assert win._settings.folder_name_template == "{instructor} - {title}"
    win.wait_for_folder_scan()
    assert win.db.get_course(a.id).folder_scanned_at  # 改名後自動重新掃描
    win.close()


def test_settings_dialog_folder_fields(qapp: QApplication, tmp_path: Path) -> None:
    dlg = SettingsDialog(tmp_path, ThemeManager(qapp, initial_mode=ThemeMode.LIGHT), folder_name_template="", extractor_path="")
    assert dlg.template_edit.placeholderText() == DEFAULT_FOLDER_TEMPLATE
    dlg.template_edit.setText(DEFAULT_FOLDER_TEMPLATE)
    assert dlg.folder_name_template == ""  # 跟預設相同就不另存
    dlg.template_edit.setText("{title}")
    dlg.extractor_edit.setText(" C:/tools/7z.exe ")
    assert (dlg.folder_name_template, dlg.extractor_path) == ("{title}", "C:/tools/7z.exe")


# ----------------------------------------------------------------------
# 實際解壓（需要這台電腦有 7-Zip 相容程式）
# ----------------------------------------------------------------------

_SEVEN = [e for e in detect_extractors() if e.kind == ExtractorKind.SEVEN_ZIP]


def _wait_extract(dlg: ExtractDialog, qapp: QApplication, timeout: float = 30.0) -> None:
    end = time.monotonic() + timeout
    while dlg.btn_stop.isEnabled() and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.02)
    assert not dlg.btn_stop.isEnabled(), "解壓逾時"


@pytest.mark.skipif(not _SEVEN, reason="這台電腦沒有 7-Zip")
def test_extract_dialog_real_archives(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    seven = _SEVEN[0]
    folder = tmp_path / "課程"
    folder.mkdir()
    with zipfile.ZipFile(folder / "講義.zip", "w") as zf:
        zf.writestr("講義/第1課.txt", "內容")
    src = tmp_path / "src"
    src.mkdir()
    (src / "影片.mp4").write_bytes(b"v" * 2048)
    subprocess.run([seven.exe, "a", "-pSECRET", "-mhe=on", str(folder / "影片.7z"), str(src / "影片.mp4")],
                   check=True, capture_output=True, timeout=60)
    trashed: list[Path] = []
    monkeypatch.setattr(folder_tools, "move_to_trash", lambda p: trashed.append(p) or True)

    course = _course(title="課程", download_status="pending_extract", archive_password="WRONG")
    dlg = ExtractDialog(course, str(folder), [seven], trash_after=True)
    assert [p.name for p in dlg.checked_archives()] == ["影片.7z", "講義.zip"]
    assert dlg.chk_advance.isChecked()
    dlg.radio_subfolder.setChecked(True)

    dlg.start()
    _wait_extract(dlg, qapp)
    # 密碼錯：停在第一個，後面的不做，也不會丟到資源回收筒
    assert [p.name for p in dlg.failed] == ["影片.7z"] and dlg.succeeded == []
    assert S.extract_wrong_password.split("：")[0] in dlg.lbl_status.text()
    assert not dlg.advance_status_requested and trashed == []

    dlg.password_edit.setText("SECRET")
    dlg.start()
    _wait_extract(dlg, qapp)
    assert sorted(p.name for p in dlg.succeeded) == ["影片.7z", "講義.zip"]
    assert (folder / "影片" / "影片.mp4").read_bytes() == b"v" * 2048
    assert (folder / "講義" / "講義" / "第1課.txt").read_text(encoding="utf-8") == "內容"
    assert dlg.all_ok and dlg.advance_status_requested
    assert sorted(p.name for p in trashed) == ["影片.7z", "講義.zip"]
    dlg.close()


@pytest.mark.skipif(not _SEVEN, reason="這台電腦沒有 7-Zip")
def test_extract_from_main_window_advances_status(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    win = _window(qapp, tmp_path / "app")
    folder = tmp_path / "dl"
    folder.mkdir()
    with zipfile.ZipFile(folder / "a.zip", "w") as zf:
        zf.writestr("a.mp4", "x")
    c = win.db.add_course(CourseInput(title="課", local_folder=str(folder), download_status="pending_extract"))
    win.refresh_all()
    win._settings.extractor_path = _SEVEN[0].exe

    def fake_exec(self) -> int:
        self.chk_trash.setChecked(False)
        self.start()
        _wait_extract(self, qapp)
        return 1

    monkeypatch.setattr(ExtractDialog, "exec", fake_exec)
    dlg = win.action_extract_course(c)
    assert dlg is not None and dlg.all_ok
    assert (folder / "a.mp4").exists()
    assert win.db.get_course(c.id).download_status == "pending_upload"
    win.wait_for_folder_scan()
    assert win.db.get_course(c.id).folder_video_count == 1
    win.close()
