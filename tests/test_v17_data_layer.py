"""v1.7 資料層：第 4 版結構遷移、大綱快照、忽略名單與備份 v4。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import zipfile

import pytest

from courseshelf import db as db_module
from courseshelf.backup import BACKUP_FORMAT_VERSION, export_backup_zip, import_backup_zip
from courseshelf.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, CourseDatabase
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, CourseResource, CourseSnapshot, FolderScanResult

SNAP = CourseSnapshot(
    description="掌握細膩的線條",
    syllabus="第 1 章 基礎\n01. 色溫與明度\n- Procreate 筆刷",
    source_url="https://coloso.global/zh-TW/products/x",
    captured_at="2026-12-20T10:00:00+00:00",
)
_OLD_TABLES = ("courses", "tags", "course_tags", "course_resources", "course_folder_snapshots")


def _dump(path: Path, tables: tuple[str, ...]) -> dict[str, list[tuple]]:
    con = sqlite3.connect(path)
    try:
        added = {"rating", "manual_order", "deleted_at"}  # 第 5 版新增的欄位，舊資料當然沒有
        result = {}
        for t in tables:
            names = [r[1] for r in con.execute(f"PRAGMA table_info({t})") if r[1] not in added]
            result[t] = con.execute(f"SELECT {', '.join(names)} FROM {t} ORDER BY 1, 2").fetchall()
        return result
    finally:
        con.close()


# ---- 遷移 ----


def test_v3_database_upgrades_without_losing_anything(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "courses.db"
    prepare = CourseDatabase._prepare_fields

    def without_new_columns(*args):
        return {k: v for k, v in prepare(*args).items() if k != "rating"}

    monkeypatch.setattr(CourseDatabase, "_prepare_fields", staticmethod(without_new_columns))  # 舊版還沒有評分欄位
    old = CourseDatabase(path, migrations=MIGRATIONS[:3])
    course = old.add_course(
        CourseInput(
            title="舊課",
            instructor="王老師",
            url="https://a.example/x",
            tags=["厚塗", "線稿"],
            notes="筆記",
            image_filename="a.png",
            price_amount=1200,
            local_folder="E:/課程",
            local_volume_serial="AB12CD34",
            resources=[CourseResource(label="筆刷", url="https://pan.baidu.com/s/1brush", passcode="h7k9")],
        )
    )
    old.save_folder_scan(course.id, FolderScanResult(10, 2, 0, "課程\n└ 01.mp4", "2026-12-01T00:00:00+00:00"))
    assert old.get_schema_version() == 3
    old.close()
    monkeypatch.undo()
    before = _dump(path, _OLD_TABLES)

    db = CourseDatabase(path, pre_migration_backup_dir=tmp_path / "backup")
    try:
        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION
        assert db.pre_migration_backup_path is not None
        assert db.get_course_snapshot(course.id) == CourseSnapshot()
        assert db.list_ignored_duplicates() == set()
        assert [c.title for c in db.list_courses(search="01.mp4")] == ["舊課"]
    finally:
        db.close()
    assert _dump(path, _OLD_TABLES) == before
    assert _dump(db.pre_migration_backup_path, _OLD_TABLES) == before


@pytest.mark.parametrize("start", [1, 2, 3, 4])
def test_every_old_version_reaches_the_latest(tmp_path: Path, start: int) -> None:
    path = tmp_path / "courses.db"
    old = CourseDatabase(path, migrations=MIGRATIONS[:start])
    old._conn.execute(
        "INSERT INTO courses (title, instructor, url, normalized_url, notes, image_filename, created_at, updated_at) "
        "VALUES ('課', '', '', '', '', '', '2026-01-01', '2026-01-01')"
    )
    old._conn.commit()
    old.close()
    db = CourseDatabase(path)
    try:
        assert [h["version"] for h in db.list_migration_history()] == list(range(1, CURRENT_SCHEMA_VERSION + 1))
        only = db.list_courses()[0]
        db.update_course(only.id, CourseInput(title="課", snapshot=SNAP))
        assert db.get_course_snapshot(only.id) == SNAP
    finally:
        db.close()


def test_migration_can_run_again_without_touching_data(db: CourseDatabase) -> None:
    a = db.add_course(CourseInput(title="A", snapshot=SNAP))
    b = db.add_course(CourseInput(title="B"))
    db.ignore_duplicates([a.id, b.id])
    MIGRATIONS[3][2](db._conn)
    MIGRATIONS[3][2](db._conn)
    assert db.get_course_snapshot(a.id) == SNAP
    assert db.list_ignored_duplicates() == {(a.id, b.id)}
    assert [c.id for c in db.list_courses(search="色溫")] == [a.id]


# ---- 快照與搜尋 ----


def test_snapshot_is_kept_replaced_and_cleared(db: CourseDatabase) -> None:
    course = db.add_course(CourseInput(title="課", snapshot=SNAP))
    db.update_course(course.id, CourseInput(title="改名"))
    assert db.get_course_snapshot(course.id) == SNAP
    db.update_course(course.id, CourseInput(title="改名", snapshot=CourseSnapshot(syllabus="手動貼上")))
    changed = db.get_course_snapshot(course.id)
    assert changed.syllabus == "手動貼上" and changed.description == "" and changed.captured_at
    assert db.list_courses(search="色溫") == []  # 舊內容要從索引移除
    db.update_course(course.id, CourseInput(title="改名", snapshot=CourseSnapshot()))
    assert db.get_course_snapshot(course.id).is_empty
    assert db.list_courses(search="手動貼上") == []


@pytest.mark.parametrize("use_index", [True, False])
def test_search_finds_outline_text(db: CourseDatabase, use_index: bool) -> None:
    db._has_outline_fts = use_index and db._has_outline_fts
    hit = db.add_course(CourseInput(title="插畫課", snapshot=SNAP))
    db.add_course(CourseInput(title="別的課", snapshot=CourseSnapshot(description="折扣 100%_特價")))
    for word in ("色溫", "色", "procreate", "細膩的線條", "01. 色溫與明度"):
        assert [c.id for c in db.list_courses(search=word)] == [hit.id], word
    assert db.list_courses(search="色溫", search_outlines=False) == []
    assert [c.title for c in db.list_courses(search="100%_")] == ["別的課"]  # 萬用字元照字面比對
    assert db.list_courses(search="色%明度") == []


def test_deleting_courses_removes_snapshot_and_ignored_pairs(db: CourseDatabase) -> None:
    ids = [db.add_course(CourseInput(title=t, snapshot=SNAP)).id for t in "ABC"]
    db.ignore_duplicates(reversed(ids))
    db.ignore_duplicates(ids)  # 重複標記不會多出資料
    assert db.list_ignored_duplicates() == {(ids[0], ids[1]), (ids[0], ids[2]), (ids[1], ids[2])}
    db.delete_course(ids[1])
    assert db.list_ignored_duplicates() == {(ids[0], ids[2])}
    assert len(db.list_courses(search="色溫")) == 2
    db.clear_all_courses()
    assert db.list_ignored_duplicates() == set()
    assert db._conn.execute("SELECT COUNT(*) FROM course_web_snapshots").fetchone()[0] == 0
    db._conn.execute("INSERT INTO course_web_snapshot_fts(course_web_snapshot_fts) VALUES ('integrity-check')")


# ---- 備份 ----


@pytest.fixture
def other(tmp_path: Path):
    database = CourseDatabase(tmp_path / "other" / "courses.db")
    yield database, ImageStore(tmp_path / "other" / "images")
    database.close()


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_backup_v4_roundtrip(tmp_path: Path, db: CourseDatabase, image_store: ImageStore, other, mode: str) -> None:
    ids = [db.add_course(CourseInput(title=t)).id for t in "ABC"]
    db.update_course(ids[0], CourseInput(title="A", snapshot=SNAP))
    db.ignore_duplicates([ids[0], ids[2]])
    path = tmp_path / "v4.zip"
    export_backup_zip(db, image_store, path)
    with zipfile.ZipFile(path) as zf:
        data = json.loads(zf.read("data.json"))
    assert data["version"] == BACKUP_FORMAT_VERSION

    dst, images = other
    dst.add_course(CourseInput(title="原有的課"))  # 讓匯入後的編號和原本不同
    assert import_backup_zip(dst, images, path, mode=mode).imported_count == 3
    by_title = {c.title: c.id for c in dst.list_courses()}
    assert dst.get_course_snapshot(by_title["A"]) == SNAP
    assert dst.get_course_snapshot(by_title["B"]).is_empty
    assert dst.list_ignored_duplicates() == {(by_title["A"], by_title["C"])}
    assert ("原有的課" in by_title) == (mode == "merge")


def _write_backup(path: Path, version: int, courses: list[dict], **extra: object) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("data.json", json.dumps({"format": "courseshelf-backup", "version": version, "courses": courses, **extra}))
    return path


@pytest.mark.parametrize("version", [1, 2, 3])
@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_old_backups_without_outline_still_import(tmp_path: Path, db, image_store, version: int, mode: str) -> None:
    path = _write_backup(tmp_path / "old.zip", version, [{"title": "舊課", "url": "https://x.example/1"}])
    assert import_backup_zip(db, image_store, path, mode=mode).imported_count == 1
    assert db.get_course_snapshot(db.list_courses()[0].id).is_empty


def test_broken_outline_data_does_not_stop_the_import(tmp_path: Path, db, image_store) -> None:
    courses = [
        {"title": "A", "snapshot": "不是物件"},
        {"title": "B", "snapshot": {"description": None, "syllabus": "第 1 章"}},
        {"title": "C", "snapshot": {}},
    ]
    pairs = [[0, 1], [0, 99], ["0", 1], [True, 2], [1], "x", [2, 2]]
    path = _write_backup(tmp_path / "odd.zip", 4, courses, ignored_duplicates=pairs)
    assert import_backup_zip(db, image_store, path).imported_count == 3
    ids = {c.title: c.id for c in db.list_courses()}
    assert db.get_course_snapshot(ids["B"]).syllabus == "第 1 章"
    assert db.list_ignored_duplicates() == {(ids["A"], ids["B"])}


def test_merge_keeps_courses_that_share_a_link_inside_the_same_backup(tmp_path: Path, db, image_store, other) -> None:
    """整包課程常共用同一個雲端連結，合併匯入時每一門都要進來；再匯入一次則全部略過。"""
    shared = "https://pan.baidu.com/s/1bundle"
    db.add_course(CourseInput(title="上集", cloud_url=shared))
    db.add_course(CourseInput(title="下集", cloud_url=shared))
    db.add_course(CourseInput(title="贈品", resources=[CourseResource(url=shared)]))
    path = tmp_path / "bundle.zip"
    export_backup_zip(db, image_store, path)
    dst, images = other
    first = import_backup_zip(dst, images, path, mode="merge")
    assert (first.imported_count, first.skipped_count) == (3, 0)
    again = import_backup_zip(dst, images, path, mode="merge")
    assert (again.imported_count, again.skipped_count) == (0, 3)


def test_search_works_when_sqlite_has_no_trigram(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(db_module, "ensure_outline_fts", lambda _conn: False)
    database = CourseDatabase(tmp_path / "plain.db")
    try:
        assert database._has_outline_fts is False
        course = database.add_course(CourseInput(title="課", snapshot=SNAP))
        assert [c.id for c in database.list_courses(search="色溫")] == [course.id]
    finally:
        database.close()
