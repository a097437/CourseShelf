"""測試 SQLite 資料庫 CRUD、多對多標籤、重複網址偵測、搜尋／篩選／排序與遷移機制。"""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from courseshelf.db import (
    CURRENT_SCHEMA_VERSION,
    MIGRATIONS,
    CourseDatabase,
    format_spending_summary,
    summarize_courses,
)
from courseshelf.models import (
    CourseInput,
    CurrencyCode,
    DownloadStatus,
    SortOrder,
    SubtitleType,
    WatchStatus,
)


def test_schema_version_and_forward_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "mig_test.db"
    db1 = CourseDatabase(db_file)
    assert db1.get_schema_version() == CURRENT_SCHEMA_VERSION
    created = db1.add_course(CourseInput(title="遷移測試課程", instructor="王老師"))
    db1.close()

    # 模擬未來新增下一版欄位遷移，確認遷移機制可無損升級既有資料庫
    next_ver = CURRENT_SCHEMA_VERSION + 1

    def _migrate_next(conn: sqlite3.Connection) -> None:
        conn.execute("ALTER TABLE courses ADD COLUMN future_note INTEGER NOT NULL DEFAULT 0;")

    extended_migrations = list(MIGRATIONS) + [
        (next_ver, "Add a future column to courses", _migrate_next),
    ]
    db2 = CourseDatabase(db_file, migrations=extended_migrations)
    assert db2.get_schema_version() == next_ver
    history = db2.list_migration_history()
    assert [h["version"] for h in history] == list(range(1, next_ver + 1))

    loaded = db2.get_course(created.id)
    assert loaded is not None
    assert loaded.title == "遷移測試課程"
    db2.close()


def test_v1_to_v2_migration_preserves_courses_and_sets_defaults(tmp_path: Path) -> None:
    db_file = tmp_path / "v1_upgrade.db"
    v1_only = [MIGRATIONS[0]]
    db_v1 = CourseDatabase(db_file, migrations=v1_only)
    assert db_v1.get_schema_version() == 1
    with db_v1._conn:
        db_v1._conn.execute(
            """
            INSERT INTO courses (title, instructor, url, normalized_url, notes, image_filename, created_at, updated_at)
            VALUES ('舊版課程', '林老師', 'https://example.com/old', 'https://example.com/old', '舊筆記', '', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
    db_v1.close()

    # 使用現行完整遷移開啟舊資料庫，驗證自動升版至 v2 且舊資料無損
    db_v2 = CourseDatabase(db_file)
    assert db_v2.get_schema_version() == CURRENT_SCHEMA_VERSION
    courses = db_v2.list_courses()
    assert len(courses) == 1
    c = courses[0]
    assert c.title == "舊版課程"
    assert c.price_amount is None
    assert c.price_currency == CurrencyCode.TWD.value
    assert c.download_status == DownloadStatus.NOT_DOWNLOADED.value
    assert c.watch_status == WatchStatus.UNWATCHED.value
    assert c.has_assets is False
    db_v2.close()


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


def test_price_sort_spending_summary_and_buyer_filters(db: CourseDatabase) -> None:
    c1 = db.add_course(
        CourseInput(
            title="昂貴插畫課",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us",
            price_amount=3600,
            price_currency="TWD",
            cloud_url="https://pan.baidu.com/s/1AbCdEfG?pwd=1234",
            cloud_passcode="1234",
            archive_password="zippw",
            download_status=DownloadStatus.PENDING_EXTRACT.value,
            local_folder=r"D:\Courses\Kanda",
            watch_status=WatchStatus.WATCHING.value,
            subtitle_type=SubtitleType.ZH_TW.value,
            has_assets=True,
        )
    )
    c2 = db.add_course(
        CourseInput(
            title="平價速寫課",
            instructor="Mogoon",
            price_amount=299,
            price_currency="CNY",
            cloud_url="https://drive.google.com/drive/folders/1FolderXYZ?usp=sharing",
            download_status=DownloadStatus.ARCHIVED_HDD.value,
            watch_status=WatchStatus.COMPLETED.value,
            subtitle_type=SubtitleType.MACHINE_ZH.value,
            has_assets=False,
        )
    )
    c3 = db.add_course(
        CourseInput(
            title="未填價錢課",
            instructor="Tanaka",
            price_amount=None,
            download_status=DownloadStatus.NOT_DOWNLOADED.value,
            watch_status=WatchStatus.UNWATCHED.value,
            subtitle_type=SubtitleType.NONE.value,
            has_assets=False,
        )
    )

    # 價格高→低與低→高（未填價格一律排最後）
    desc_list = db.list_courses(sort_order=SortOrder.PRICE_DESC)
    assert [c.id for c in desc_list] == [c1.id, c2.id, c3.id]

    asc_list = db.list_courses(sort_order=SortOrder.PRICE_ASC)
    assert [c.id for c in asc_list] == [c2.id, c1.id, c3.id]

    # 下載狀態、觀看進度、中文字幕與附素材篩選
    assert [c.id for c in db.list_courses(download_status=DownloadStatus.ARCHIVED_HDD.value)] == [c2.id]
    assert [c.id for c in db.list_courses(watch_status=WatchStatus.WATCHING.value)] == [c1.id]
    assert {c.id for c in db.list_courses(subtitle_filter="any_zh")} == {c1.id, c2.id}
    assert [c.id for c in db.list_courses(has_assets_only=True)] == [c1.id]

    # 本機資料夾亦可被關鍵字搜尋命中
    assert [c.id for c in db.list_courses(search=r"D:\Courses\Kanda")] == [c1.id]

    # 雲端重複連結偵測（百度 surl= 等價於 /s/1...、Google Drive 忽略 usp=sharing）
    baidu_dups = db.find_duplicates_by_cloud_url("https://pan.baidu.com/share/init?surl=AbCdEfG")
    assert [d.id for d in baidu_dups] == [c1.id]
    gdrive_dups = db.find_duplicates_by_cloud_url("https://drive.google.com/drive/u/0/folders/1FolderXYZ")
    assert [d.id for d in gdrive_dups] == [c2.id]

    # 花費與已下載統計
    summary = summarize_courses([c1, c2, c3])
    assert summary["downloaded_count"] == 2
    assert summary["completed_count"] == 1
    assert format_spending_summary(summary["spending_by_currency"]) == "NT$ 3,600 · CN¥ 299"  # type: ignore[arg-type]
