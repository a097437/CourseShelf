"""測試 SQLite 資料庫 CRUD、多對多標籤、重複網址偵測、搜尋／篩選／排序與遷移機制。"""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from courseshelf.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, CourseDatabase
from courseshelf.models import CourseInput, SortOrder


def test_schema_version_and_forward_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "mig_test.db"
    db1 = CourseDatabase(db_file)
    assert db1.get_schema_version() == CURRENT_SCHEMA_VERSION
    created = db1.add_course(CourseInput(title="遷移測試課程", instructor="王老師"))
    db1.close()

    # 模擬未來新增 v2 欄位遷移，確認遷移機制可無損升級既有資料庫
    def _migrate_v2(conn: sqlite3.Connection) -> None:
        conn.execute("ALTER TABLE courses ADD COLUMN rating INTEGER NOT NULL DEFAULT 0;")

    extended_migrations = list(MIGRATIONS) + [
        (2, "Add rating column to courses", _migrate_v2),
    ]
    db2 = CourseDatabase(db_file, migrations=extended_migrations)
    assert db2.get_schema_version() == 2
    history = db2.list_migration_history()
    assert [h["version"] for h in history] == [1, 2]

    loaded = db2.get_course(created.id)
    assert loaded is not None
    assert loaded.title == "遷移測試課程"
    db2.close()


def test_crud_and_tag_cleanup(db: CourseDatabase) -> None:
    with pytest.raises(ValueError):
        db.add_course(CourseInput(title="   "))

    c1 = db.add_course(
        CourseInput(
            title="角色插畫進階課",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us",
            tags=["插畫", "角色設計", "插畫"],  # 重複標籤應自動去重
            notes="第一行筆記\n第二行筆記\n第三行筆記",
            image_filename="cover1.png",
        )
    )
    assert c1.id > 0
    assert c1.tags == ["插畫", "角色設計"]

    c2 = db.add_course(
        CourseInput(
            title="背景透視實戰",
            instructor="Mogoon",
            url="https://example.com/bg-course",
            tags=["插畫", "背景"],
        )
    )

    tag_counts = {tc.name: tc.count for tc in db.list_tag_counts()}
    assert tag_counts == {"插畫": 2, "角色設計": 1, "背景": 1}

    # 編輯 c1：移除「角色設計」標籤並改名
    updated = db.update_course(
        c1.id,
        CourseInput(
            title="角色插畫大師班",
            instructor="Kanda",
            url=c1.url,
            tags=["插畫", "光影"],
            notes="更新後筆記",
            image_filename="cover2.png",
        ),
    )
    assert updated.title == "角色插畫大師班"
    assert updated.tags == ["插畫", "光影"]
    assert updated.image_filename == "cover2.png"

    # 「角色設計」已無任何課程使用，應自動從標籤表清理
    tag_counts_after_edit = {tc.name: tc.count for tc in db.list_tag_counts()}
    assert "角色設計" not in tag_counts_after_edit
    assert tag_counts_after_edit == {"插畫": 2, "光影": 1, "背景": 1}

    # 刪除 c2
    deleted = db.delete_course(c2.id)
    assert deleted is not None
    assert db.get_course(c2.id) is None
    tag_counts_after_del = {tc.name: tc.count for tc in db.list_tag_counts()}
    assert tag_counts_after_del == {"插畫": 1, "光影": 1}


def test_duplicate_url_detection(db: CourseDatabase) -> None:
    saved = db.add_course(
        CourseInput(
            title="日系插畫課",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us/",
        )
    )

    dups = db.find_duplicates_by_url(
        "https://coloso.global/products/illustrator-kanda-us?utm_source=google&utm_medium=cpc"
    )
    assert len(dups) == 1
    assert dups[0].id == saved.id

    # 編輯同一門課時，exclude_course_id 應排除自身不誤報重複
    self_check = db.find_duplicates_by_url(
        "https://coloso.global/products/illustrator-kanda-us",
        exclude_course_id=saved.id,
    )
    assert self_check == []

    # 空白網址不應互相視為重複
    db.add_course(CourseInput(title="無網址課程 A", url=""))
    assert db.find_duplicates_by_url("") == []


def test_search_filter_and_sort(db: CourseDatabase) -> None:
    db.add_course(
        CourseInput(
            title="Blender 建模入門",
            instructor="Charlie",
            tags=["3D", "Blender"],
            notes="包含材質節點教學",
        ),
        created_at="2026-01-01T10:00:00+00:00",
    )
    db.add_course(
        CourseInput(
            title="Anime 角色上色",
            instructor="Alice",
            tags=["插畫", "色彩"],
            notes="厚塗技巧",
        ),
        created_at="2026-02-01T10:00:00+00:00",
    )
    db.add_course(
        CourseInput(
            title="ZBrush 角色雕刻",
            instructor="Bob",
            tags=["3D", "雕刻"],
            notes="人體解剖基礎",
        ),
        created_at="2026-03-01T10:00:00+00:00",
    )

    # 1. 排序：最近加入
    recent = db.list_courses(sort_order=SortOrder.RECENT)
    assert [c.instructor for c in recent] == ["Bob", "Alice", "Charlie"]

    # 2. 排序：講師 A->Z
    by_inst = db.list_courses(sort_order=SortOrder.INSTRUCTOR_AZ)
    assert [c.instructor for c in by_inst] == ["Alice", "Bob", "Charlie"]

    # 3. 排序：課程名稱
    by_title = db.list_courses(sort_order=SortOrder.TITLE)
    assert [c.title for c in by_title] == ["Anime 角色上色", "Blender 建模入門", "ZBrush 角色雕刻"]

    # 4. 關鍵字搜尋（筆記與標籤皆可搜尋）
    note_hits = db.list_courses(search="材質節點")
    assert len(note_hits) == 1 and note_hits[0].instructor == "Charlie"

    tag_hits = db.list_courses(search="色彩")
    assert len(tag_hits) == 1 and tag_hits[0].instructor == "Alice"

    # 5. 多選標籤篩選
    filtered = db.list_courses(selected_tags=["色彩", "雕刻"], sort_order=SortOrder.INSTRUCTOR_AZ)
    assert [c.instructor for c in filtered] == ["Alice", "Bob"]
