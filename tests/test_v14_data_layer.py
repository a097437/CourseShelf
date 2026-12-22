"""v1.4 資料層：結構第 3 版遷移、處理管線、多組資源、目錄樹快照、快速檢視、願望清單與備份 v3。"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
import zipfile

import pytest

from courseshelf.backup import BACKUP_FORMAT_VERSION, export_backup_zip, import_backup_zip
from courseshelf.db import (
    CURRENT_SCHEMA_VERSION,
    MIGRATIONS,
    QUICK_VIEW_CLOUD,
    QUICK_VIEW_EXPIRING,
    QUICK_VIEW_NEEDS_REFILL,
    QUICK_VIEW_PENDING_WORK,
    QUICK_VIEW_WISHLIST,
    CourseDatabase,
    _migration_003_workflow,
    summarize_courses,
)
from courseshelf.image_store import ImageStore
from courseshelf.models import (
    CourseInput,
    CourseResource,
    DownloadStatus,
    ExpiryState,
    FolderScanResult,
    IntegrityStatus,
    Ownership,
    link_expiry_state,
    normalize_download_status,
    normalize_iso_date,
    status_after_cloud_upload,
    status_after_hdd_archive,
)

TODAY = date(2026, 12, 21)


# ----------------------------------------------------------------------
# 遷移
# ----------------------------------------------------------------------


def _make_v2_db(path: Path) -> None:
    db = CourseDatabase(path, migrations=MIGRATIONS[:2])
    assert db.get_schema_version() == 2
    db._conn.execute(
        """
        INSERT INTO courses (title, instructor, url, normalized_url, notes, image_filename,
                             created_at, updated_at, cloud_url, cloud_passcode, download_status)
        VALUES ('舊課 A', '王老師', 'https://a.example/x', 'https://a.example/x', '筆記', '',
                '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00',
                'https://pan.baidu.com/s/1abc', 'h7k9', 'downloaded')
        """
    )
    db._conn.execute(
        """
        INSERT INTO courses (title, created_at, updated_at, download_status)
        VALUES ('舊課 B', '2026-01-02T00:00:00+00:00', '2026-01-02T00:00:00+00:00', 'archived')
        """
    )
    db._conn.commit()
    db._set_course_tags(1, ["厚塗"])
    db._conn.commit()
    db.close()


def test_migrates_v2_database_losslessly_with_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "courses.db"
    _make_v2_db(db_path)

    db = CourseDatabase(db_path, pre_migration_backup_dir=tmp_path / "backups")
    try:
        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION
        a, b = sorted(db.list_courses(), key=lambda c: c.id)
        # 原資料完整保留
        assert (a.title, a.instructor, a.notes, a.tags) == ("舊課 A", "王老師", "筆記", ["厚塗"])
        assert (a.cloud_url, a.cloud_passcode) == ("https://pan.baidu.com/s/1abc", "h7k9")
        # 舊狀態對應到新管線
        assert a.download_status == DownloadStatus.PENDING_EXTRACT.value
        assert b.download_status == DownloadStatus.ARCHIVED_HDD.value
        # 新欄位為預設值
        assert a.ownership == Ownership.OWNED.value
        assert a.integrity_status == IntegrityStatus.UNKNOWN.value
        assert a.resources == [] and a.folder_size_bytes is None
        assert [h["version"] for h in db.list_migration_history()] == list(range(1, CURRENT_SCHEMA_VERSION + 1))

        # 升級前備份是一份可開啟的 v2 原檔
        backup = db.pre_migration_backup_path
        assert backup is not None and backup.name.startswith(f"pre-migration-schema2-to-{CURRENT_SCHEMA_VERSION}-")
        con = sqlite3.connect(backup)
        try:
            assert con.execute("PRAGMA user_version").fetchone()[0] == 2
            assert con.execute("SELECT download_status FROM courses ORDER BY id").fetchall() == [
                ("downloaded",),
                ("archived",),
            ]
        finally:
            con.close()
    finally:
        db.close()

    # 已是最新版本時不會再建立備份
    again = CourseDatabase(db_path, pre_migration_backup_dir=tmp_path / "backups")
    try:
        assert again.pre_migration_backup_path is None
        assert len(list((tmp_path / "backups").glob("pre-migration-*.sqlite"))) == 1
    finally:
        again.close()


def test_fresh_database_needs_no_pre_migration_backup(tmp_path: Path) -> None:
    db = CourseDatabase(tmp_path / "new.db", pre_migration_backup_dir=tmp_path / "backups")
    try:
        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION
        assert db.pre_migration_backup_path is None
    finally:
        db.close()


def test_migration_003_is_idempotent(tmp_path: Path) -> None:
    db = CourseDatabase(tmp_path / "c.db")
    try:
        db.add_course(CourseInput(title="課", download_status="pending_upload"))
        # 重複執行不會出錯，也不會動到資料
        _migration_003_workflow(db._conn)
        _migration_003_workflow(db._conn)
        db._conn.commit()
        assert db.list_courses()[0].download_status == DownloadStatus.PENDING_UPLOAD.value
    finally:
        db.close()


def test_failed_migration_rolls_back_completely(tmp_path: Path) -> None:
    db_path = tmp_path / "courses.db"
    _make_v2_db(db_path)

    def broken(conn: sqlite3.Connection) -> None:
        _migration_003_workflow(conn)
        raise RuntimeError("模擬遷移中途失敗")

    with pytest.raises(RuntimeError):
        CourseDatabase(db_path, migrations=MIGRATIONS[:2] + [(3, "broken", broken)])

    con = sqlite3.connect(db_path)
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 2
        cols = {r[1] for r in con.execute("PRAGMA table_info(courses)")}
        assert "ownership" not in cols  # 新增的欄位也一起回復
        assert con.execute("SELECT download_status FROM courses ORDER BY id").fetchall() == [
            ("downloaded",),
            ("archived",),
        ]
    finally:
        con.close()

    # 之後用正常的遷移仍可升級
    db = CourseDatabase(db_path)
    try:
        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION
    finally:
        db.close()


# ----------------------------------------------------------------------
# 模型輔助
# ----------------------------------------------------------------------


def test_status_and_date_helpers() -> None:
    assert normalize_download_status("downloaded") == DownloadStatus.PENDING_EXTRACT.value
    assert normalize_download_status("ARCHIVED") == DownloadStatus.ARCHIVED_HDD.value
    assert normalize_download_status("bogus") == DownloadStatus.NOT_DOWNLOADED.value
    assert status_after_cloud_upload("pending_upload") == DownloadStatus.UPLOADED_CLOUD.value
    assert status_after_cloud_upload("archived_hdd") == DownloadStatus.DUAL_BACKUP.value
    assert status_after_hdd_archive("uploaded_cloud") == DownloadStatus.DUAL_BACKUP.value
    assert status_after_hdd_archive("pending_extract") == DownloadStatus.ARCHIVED_HDD.value

    assert normalize_iso_date("2026/2/3") == "2026-02-03"
    assert normalize_iso_date("2026-12-21T10:00:00") == "2026-12-21"
    assert normalize_iso_date("2026-02-30") == ""
    assert normalize_iso_date("明天") == ""

    assert link_expiry_state("2026-12-24", "not_downloaded", TODAY) == ExpiryState.SOON
    assert link_expiry_state("2026-12-25", "not_downloaded", TODAY) == ExpiryState.NONE
    assert link_expiry_state("2026-12-20", "downloading", TODAY) == ExpiryState.EXPIRED
    # 已下載完成就不再提醒
    assert link_expiry_state("2026-12-20", "pending_extract", TODAY) == ExpiryState.NONE
    assert link_expiry_state("", "not_downloaded", TODAY) == ExpiryState.NONE


# ----------------------------------------------------------------------
# 讀寫
# ----------------------------------------------------------------------


def test_partial_update_keeps_new_fields(db: CourseDatabase) -> None:
    created = db.add_course(
        CourseInput(
            title="課程",
            archive_url="gdrive:Courses/課程",
            source_expires_on="2026/12/30",
            purchase_channel="淘寶 A 店",
            purchase_date="2026-12-01",
            integrity_status="ongoing",
            archive_media_label="HDD-01 角色設計",
            local_volume_serial="a1b2c3d4",
            resources=[CourseResource(label="筆刷", url="https://pan.baidu.com/s/1brush", passcode="b123")],
        )
    )
    assert created.source_expires_on == "2026-12-30"
    assert created.local_volume_serial == "A1B2C3D4"

    # 只帶舊欄位的更新（例如右鍵快速改狀態）不會清掉新欄位
    updated = db.update_course(
        created.id,
        CourseInput(title="課程", download_status="pending_upload"),
    )
    assert updated.download_status == DownloadStatus.PENDING_UPLOAD.value
    assert updated.archive_url == "gdrive:Courses/課程"
    assert updated.purchase_channel == "淘寶 A 店"
    assert updated.integrity_status == IntegrityStatus.ONGOING.value
    assert [r.label for r in updated.resources] == ["筆刷"]

    # 明確給值才會修改；空清單代表移除所有額外資源
    cleared = db.update_course(created.id, CourseInput(title="課程", archive_url="", resources=[]))
    assert cleared.archive_url == "" and cleared.resources == []


def test_resources_order_dedupe_and_search(db: CourseDatabase) -> None:
    course = db.add_course(
        CourseInput(
            title="線稿課",
            cloud_url="https://pan.baidu.com/s/1main?pwd=aaaa",
            resources=[
                CourseResource(label="筆刷素材", url="https://pan.baidu.com/s/1brush?pwd=bbbb", passcode="bbbb"),
                CourseResource(label="", url="", passcode=""),  # 空白項目會被略過
                CourseResource(label="字幕補丁", url="https://drive.google.com/file/d/SUBS123/view"),
            ],
        )
    )
    assert [r.label for r in course.resources] == ["筆刷素材", "字幕補丁"]
    assert course.all_source_urls()[0].startswith("https://pan.baidu.com/s/1main")

    # 額外資源的連結也會被撞課比對抓到（忽略 ?pwd= 等參數）
    dups = db.find_duplicates_by_cloud_url("https://pan.baidu.com/s/1brush")
    assert [c.id for c in dups] == [course.id]
    assert db.find_duplicates_by_cloud_url("https://pan.baidu.com/s/1brush", exclude_course_id=course.id) == []

    assert [c.id for c in db.list_courses(search="字幕補丁")] == [course.id]

    db.delete_course(course.id)
    assert db._conn.execute("SELECT COUNT(*) FROM course_resources").fetchone()[0] == 0


@pytest.mark.parametrize("use_fts", [True, False])
def test_folder_snapshot_search_and_reset(db: CourseDatabase, use_fts: bool) -> None:
    if use_fts:
        assert db._has_snapshot_fts, "此環境的 SQLite 應支援 FTS5 trigram"
    db._has_snapshot_fts = use_fts and db._has_snapshot_fts
    course = db.add_course(CourseInput(title="厚塗課", local_folder="E:/課程/厚塗課"))
    other = db.add_course(CourseInput(title="別的課"))
    tree = "厚塗課/\n  01 基礎/\n    01_線稿入門.mp4\n  素材/\n    厚塗_brush_v2.abr\n"
    db.save_folder_scan(
        course.id,
        FolderScanResult(total_bytes=13_314_398_617, video_count=42, archive_count=1, tree_text=tree),
    )
    fresh = db.get_course(course.id)
    assert fresh.folder_size_bytes == 13_314_398_617
    assert fresh.folder_video_count == 42 and fresh.folder_has_archives
    assert fresh.folder_scanned_at
    assert db.get_folder_snapshot(course.id) == tree

    # 搜得到目錄樹裡的檔名（含底線字面比對），也可關掉目錄樹搜尋
    assert [c.id for c in db.list_courses(search="brush_v2")] == [course.id]
    assert [c.id for c in db.list_courses(search="線稿入門")] == [course.id]
    assert db.list_courses(search="線稿入門", search_snapshots=False) == []
    assert other.id not in [c.id for c in db.list_courses(search="mp4")]

    # 重新掃描覆蓋舊快照
    db.save_folder_scan(course.id, FolderScanResult(1, 0, 0, "厚塗課/\n  新檔.txt\n"))
    assert db.list_courses(search="線稿入門") == []

    # 換本機資料夾時，舊的掃描結果與快照一併清除
    db.update_course(course.id, CourseInput(title="厚塗課", local_folder="F:/其他"))
    cleared = db.get_course(course.id)
    assert cleared.folder_size_bytes is None and not cleared.folder_scanned_at
    assert db.get_folder_snapshot(course.id) == ""
    assert db.list_courses(search="新檔") == []


# ----------------------------------------------------------------------
# 快速檢視、歸檔位置與統計
# ----------------------------------------------------------------------


def _seed_views(db: CourseDatabase) -> dict[str, int]:
    def add(key: str, **kw) -> tuple[str, int]:
        return key, db.add_course(CourseInput(title=key, **kw)).id

    return dict(
        [
            add("過期", source_expires_on="2026-12-19", download_status="not_downloaded"),
            add("快到期", source_expires_on="2026-12-23", download_status="downloading"),
            add("還很久", source_expires_on="2027-02-01"),
            add("已下載不提醒", source_expires_on="2026-12-19", download_status="pending_upload"),
            add("待解壓", download_status="pending_extract", price_amount=500),
            add("待補檔", integrity_status="defective", archive_media_label="HDD-01"),
            add("已上雲", download_status="uploaded_cloud", archive_media_label="hdd-01"),
            add("有歸檔路徑", archive_url="gdrive:Courses/x", archive_media_label="HDD-02"),
            add(
                "願望",
                ownership="wishlist",
                price_amount=9999,
                source_expires_on="2026-12-19",
                download_status="pending_extract",
            ),
        ]
    )


def test_quick_views_counts_and_media_labels(db: CourseDatabase) -> None:
    ids = _seed_views(db)

    def titles(**kw) -> list[str]:
        return [c.title for c in db.list_courses(today=TODAY, **kw)]

    assert set(titles(quick_view=QUICK_VIEW_WISHLIST)) == {"願望"}
    # 已過期排在快到期前面；已下載與願望清單不算
    assert titles(quick_view=QUICK_VIEW_EXPIRING) == ["過期", "快到期"]
    assert set(titles(quick_view=QUICK_VIEW_PENDING_WORK)) == {"待解壓", "已下載不提醒"}
    assert titles(quick_view=QUICK_VIEW_NEEDS_REFILL) == ["待補檔"]
    assert set(titles(quick_view=QUICK_VIEW_CLOUD)) == {"已上雲", "有歸檔路徑"}
    assert set(titles(media_label="HDD-01")) == {"待補檔", "已上雲"}  # 不分大小寫
    assert titles(integrity_status="defective") == ["待補檔"]

    counts = db.count_quick_views(today=TODAY)
    assert (counts.all, counts.wishlist, counts.expiring) == (9, 1, 2)
    assert (counts.pending_work, counts.needs_refill, counts.cloud) == (2, 1, 2)

    assert [(m.name, m.count) for m in db.list_media_label_counts()] == [("HDD-01", 2), ("HDD-02", 1)]

    # 置頂：一般排序下，快到期／已過期的課程排在最前面
    pinned = titles(pin_expiring=True)
    assert pinned[:2] == ["過期", "快到期"]
    assert pinned.index("還很久") > 1


def test_wishlist_excluded_from_stats_and_batch_update(db: CourseDatabase) -> None:
    ids = _seed_views(db)
    summary = summarize_courses(db.list_courses())
    assert summary["spending_by_currency"] == {"TWD": 500.0}
    # 待解壓、已下載不提醒、已上雲（願望清單的 pending_extract 不算）
    assert summary["downloaded_count"] == 3

    changed = db.batch_update(
        [ids["願望"], ids["過期"]],
        ownership="owned",
        download_status="archived_hdd",
        add_tags=["補檔", "#厚塗"],
    )
    assert changed == 2
    for key in ("願望", "過期"):
        c = db.get_course(ids[key])
        assert c.ownership == Ownership.OWNED.value
        assert c.download_status == DownloadStatus.ARCHIVED_HDD.value
        assert c.tags == ["補檔", "厚塗"]
    assert db.batch_update([], ownership="wishlist") == 0
    assert db.batch_update([ids["過期"]]) == 0


# ----------------------------------------------------------------------
# 備份 v3 與舊版相容
# ----------------------------------------------------------------------


def _full_course(db: CourseDatabase) -> int:
    c = db.add_course(
        CourseInput(
            title="完整欄位課",
            instructor="Lee",
            url="https://coloso.global/products/lee",
            cloud_url="https://pan.baidu.com/s/1main?pwd=aaaa",
            cloud_passcode="aaaa",
            archive_password="unzip!",
            download_status="dual_backup",
            local_folder="E:/課程/完整欄位課",
            archive_url="gdrive:Courses/完整欄位課",
            source_expires_on="2026-12-28",
            ownership="owned",
            purchase_channel="淘寶 A 店",
            purchase_date="2026-12-01",
            integrity_status="verified",
            archive_media_label="HDD-01",
            local_volume_serial="A1B2C3D4",
            local_volume_label="COURSES01",
            local_relative_path="課程/完整欄位課",
            resources=[
                CourseResource(label="筆刷", url="https://pan.baidu.com/s/1brush", passcode="b1", archive_password="p1")
            ],
        )
    )
    db.save_folder_scan(c.id, FolderScanResult(123456, 7, 1, "完整欄位課/\n  01.mp4\n"))
    return c.id


def test_backup_v3_roundtrip(tmp_path: Path, db: CourseDatabase, image_store: ImageStore) -> None:
    _full_course(db)
    zip_path = tmp_path / "v3.zip"
    export_backup_zip(db, image_store, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        assert json.loads(zf.read("data.json"))["version"] == BACKUP_FORMAT_VERSION

    dst = CourseDatabase(tmp_path / "dst.db")
    try:
        result = import_backup_zip(dst, ImageStore(tmp_path / "dst_img"), zip_path, mode="replace")
        assert result.imported_count == 1
        c = dst.list_courses()[0]
        assert (c.archive_url, c.source_expires_on, c.purchase_channel) == (
            "gdrive:Courses/完整欄位課", "2026-12-28", "淘寶 A 店",
        )
        assert (c.purchase_date, c.integrity_status, c.archive_media_label) == (
            "2026-12-01", "verified", "HDD-01",
        )
        assert (c.local_volume_serial, c.local_volume_label, c.local_relative_path) == (
            "A1B2C3D4", "COURSES01", "課程/完整欄位課",
        )
        assert c.download_status == "dual_backup"
        assert [(r.label, r.passcode, r.archive_password) for r in c.resources] == [("筆刷", "b1", "p1")]
        assert (c.folder_size_bytes, c.folder_video_count, c.folder_has_archives) == (123456, 7, True)
        assert dst.get_folder_snapshot(c.id) == "完整欄位課/\n  01.mp4\n"
        assert [x.id for x in dst.list_courses(search="01.mp4")] == [c.id]

        # 合併時，額外資源連結相同也視為重複
        again = import_backup_zip(dst, ImageStore(tmp_path / "dst_img"), zip_path, mode="merge")
        assert (again.imported_count, again.skipped_count) == (0, 1)
    finally:
        dst.close()


def _write_backup(path: Path, version: int, courses: list[dict]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "data.json",
            json.dumps({"format": "courseshelf-backup", "version": version, "courses": courses}),
        )
        zf.writestr("images/", b"")


def test_old_v1_and_v2_backups_still_import(tmp_path: Path, db: CourseDatabase, image_store: ImageStore) -> None:
    v1 = tmp_path / "v1.zip"
    _write_backup(v1, 1, [{"title": "v1 課", "instructor": "A", "url": "https://x.example/1", "tags": "厚塗,線稿"}])
    v2 = tmp_path / "v2.zip"
    _write_backup(
        v2,
        2,
        [
            {
                "title": "v2 課",
                "cloud_url": "https://pan.baidu.com/s/1brush",
                "download_status": "archived",
                "price_amount": 300,
            }
        ],
    )

    assert import_backup_zip(db, image_store, v1, mode="merge").imported_count == 1
    c1 = db.list_courses(search="v1 課")[0]
    assert c1.tags == ["厚塗", "線稿"] and c1.ownership == "owned" and c1.resources == []

    # 現有課程的額外資源連結與 v2 備份的主要連結相同 → 合併時略過
    db.add_course(CourseInput(title="已有", resources=[CourseResource(url="https://pan.baidu.com/s/1brush")]))
    res = import_backup_zip(db, image_store, v2, mode="merge")
    assert (res.imported_count, res.skipped_count) == (0, 1)

    res = import_backup_zip(db, image_store, v2, mode="replace")
    c2 = db.list_courses()[0]
    assert res.imported_count == 1
    assert c2.download_status == DownloadStatus.ARCHIVED_HDD.value
    assert c2.integrity_status == IntegrityStatus.UNKNOWN.value and c2.folder_scanned_at == ""
