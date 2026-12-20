"""測試備份匯出（.zip 含 data.json 與 images/）與匯入（合併略過重複、全部取代完整一致）。"""

from __future__ import annotations

import json
from pathlib import Path
import zipfile

from PIL import Image

from courseshelf.backup import export_backup_zip, import_backup_zip
from courseshelf.db import CourseDatabase
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput, SortOrder


def test_export_and_replace_import_roundtrip(tmp_path: Path) -> None:
    # 建立來源資料夾與兩門課（一門有圖片、一門無圖片）
    src_dir = tmp_path / "source"
    src_db = CourseDatabase(src_dir / "courses.db")
    src_imgs = ImageStore(src_dir / "images")

    raw_cover = tmp_path / "cover.png"
    Image.new("RGB", (800, 450), color=(40, 100, 180)).save(raw_cover, format="PNG")
    saved_img = src_imgs.save_image_from_path(raw_cover)

    src_db.add_course(
        CourseInput(
            title="角色設計完整攻略",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us",
            tags=["插畫", "角色設計"],
            notes="第一章重點\n第二章色彩配置",
            image_filename=saved_img,
        ),
        created_at="2026-01-15T08:00:00+00:00",
        updated_at="2026-01-16T09:00:00+00:00",
    )
    src_db.add_course(
        CourseInput(
            title="Python 桌面軟體開發",
            instructor="陳老師",
            url="https://example.org/python-qt",
            tags=["Python", "Qt"],
            notes="SQLite 與 PySide6 實作",
            image_filename="",
        ),
        created_at="2026-02-20T10:30:00+00:00",
        updated_at="2026-02-20T10:30:00+00:00",
    )

    backup_zip = tmp_path / "backup.zip"
    exported_count = export_backup_zip(src_db, src_imgs, backup_zip)
    assert exported_count == 2
    assert backup_zip.is_file()

    # 檢查壓縮檔內部結構：必含 data.json 與 images/
    with zipfile.ZipFile(backup_zip, "r") as zf:
        names = zf.namelist()
        assert "data.json" in names
        assert any(n.startswith("images/") for n in names)
        assert f"images/{saved_img}" in names
        payload = json.loads(zf.read("data.json").decode("utf-8"))
        assert len(payload["courses"]) == 2

    # 建立目標環境，先放一筆舊資料，再執行「全部取代」匯入
    dst_dir = tmp_path / "dest"
    dst_db = CourseDatabase(dst_dir / "courses.db")
    dst_imgs = ImageStore(dst_dir / "images")
    old_img = dst_imgs.save_image_from_path(raw_cover)
    dst_db.add_course(CourseInput(title="應被取代的舊課程", image_filename=old_img))

    res = import_backup_zip(dst_db, dst_imgs, backup_zip, mode="replace")
    assert res.mode == "replace"
    assert res.imported_count == 2
    assert res.skipped_count == 0
    assert dst_imgs.get_image_path(old_img) is None

    # 比對匯出前與匯入後結果完全一致
    orig_list = src_db.list_courses(sort_order=SortOrder.TITLE)
    restored_list = dst_db.list_courses(sort_order=SortOrder.TITLE)
    assert len(orig_list) == len(restored_list) == 2

    for orig, rest in zip(orig_list, restored_list):
        assert rest.title == orig.title
        assert rest.instructor == orig.instructor
        assert rest.url == orig.url
        assert rest.tags == orig.tags
        assert rest.notes == orig.notes
        assert rest.created_at == orig.created_at
        if orig.image_filename:
            assert rest.image_filename != ""
            assert dst_imgs.get_image_path(rest.image_filename) is not None
            assert dst_imgs.get_thumb_path(rest.image_filename) is not None
        else:
            assert rest.image_filename == ""

    src_db.close()
    dst_db.close()


def test_merge_import_skips_duplicate_urls_ignoring_query_and_slash(tmp_path: Path) -> None:
    src_dir = tmp_path / "src_merge"
    src_db = CourseDatabase(src_dir / "courses.db")
    src_imgs = ImageStore(src_dir / "images")
    src_db.add_course(
        CourseInput(
            title="重複的課程",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us/?utm_source=newsletter",
            tags=["插畫"],
        )
    )
    src_db.add_course(
        CourseInput(
            title="全新的課程",
            instructor="Tanaka",
            url="https://coloso.jp/products/2danimator-tanaka-jp",
            tags=["動畫"],
        )
    )
    zip_path = tmp_path / "merge.zip"
    export_backup_zip(src_db, src_imgs, zip_path)
    src_db.close()

    dst_dir = tmp_path / "dst_merge"
    dst_db = CourseDatabase(dst_dir / "courses.db")
    dst_imgs = ImageStore(dst_dir / "images")
    dst_db.add_course(
        CourseInput(
            title="清單原有的 Kanda 課",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us",
            tags=["既有標籤"],
        )
    )

    result = import_backup_zip(dst_db, dst_imgs, zip_path, mode="merge")
    assert result.imported_count == 1
    assert result.skipped_count == 1

    all_after = dst_db.list_courses(sort_order=SortOrder.INSTRUCTOR_AZ)
    assert len(all_after) == 2
    assert [c.title for c in all_after] == ["清單原有的 Kanda 課", "全新的課程"]
    dst_db.close()


def test_bundled_sample_backup_is_valid(db: CourseDatabase, image_store: ImageStore) -> None:
    sample_zip = Path(__file__).resolve().parent.parent / "sample" / "sample-backup.zip"
    assert sample_zip.is_file()
    res = import_backup_zip(db, image_store, sample_zip, mode="merge")
    assert res.imported_count == 3
    assert db.count_courses() == 3


def test_v2_fields_roundtrip_and_v1_backward_compat_and_cloud_dedup(tmp_path: Path) -> None:
    # 1. v2 完整欄位匯出與還原一致
    src_db = CourseDatabase(tmp_path / "v2_src.db")
    src_imgs = ImageStore(tmp_path / "v2_src_imgs")
    src_db.add_course(
        CourseInput(
            title="厚塗角色課",
            instructor="Kanda",
            url="https://coloso.global/products/illustrator-kanda-us",
            price_amount=3280,
            price_currency="TWD",
            cloud_url="https://pan.baidu.com/s/1BaiduUnique123?pwd=abcd",
            cloud_passcode="abcd",
            archive_password="secret",
            download_status="downloaded",
            local_folder=r"E:\Courses\Kanda",
            watch_status="watching",
            subtitle_type="zh_tw",
            has_assets=True,
        )
    )
    zip_v2 = tmp_path / "v2.zip"
    export_backup_zip(src_db, src_imgs, zip_v2)
    src_db.close()

    dst_db = CourseDatabase(tmp_path / "v2_dst.db")
    dst_imgs = ImageStore(tmp_path / "v2_dst_imgs")
    res_replace = import_backup_zip(dst_db, dst_imgs, zip_v2, mode="replace")
    assert res_replace.imported_count == 1
    restored = dst_db.list_courses()[0]
    assert restored.price_amount == 3280.0
    assert restored.price_currency == "TWD"
    assert restored.cloud_passcode == "abcd"
    assert restored.archive_password == "secret"
    # 舊版的「已下載」匯入後對應到新管線的「待解壓整理」
    assert restored.download_status == "pending_extract"
    assert restored.local_folder == r"E:\Courses\Kanda"
    assert restored.watch_status == "watching"
    assert restored.subtitle_type == "zh_tw"
    assert restored.has_assets is True

    # 2. 合併模式亦會依相同百度雲端連結略過重複課程（即使官網網址不同）
    dup_cloud_zip = tmp_path / "dup_cloud.zip"
    dup_payload = {
        "format": "courseshelf-backup",
        "version": 2,
        "courses": [
            {
                "title": "不同官網但相同百度盤連結",
                "instructor": "Kanda",
                "url": "",
                "cloud_url": "https://pan.baidu.com/share/init?surl=BaiduUnique123",
            }
        ],
    }
    with zipfile.ZipFile(dup_cloud_zip, "w") as zf:
        zf.writestr("data.json", json.dumps(dup_payload, ensure_ascii=False))
    res_dup = import_backup_zip(dst_db, dst_imgs, dup_cloud_zip, mode="merge")
    assert res_dup.imported_count == 0
    assert res_dup.skipped_count == 1

    # 3. 舊版 v1 備份（無價格／雲端等新欄位）應可向下相容匯入
    v1_zip = tmp_path / "legacy_v1.zip"
    v1_payload = {
        "format": "courseshelf-backup",
        "version": 1,
        "courses": [
            {
                "title": "舊版 v1 課程",
                "instructor": "舊講師",
                "url": "https://example.org/legacy-v1",
                "tags": ["插畫"],
                "notes": "舊備份測試",
                "image_filename": "",
            }
        ],
    }
    with zipfile.ZipFile(v1_zip, "w") as zf:
        zf.writestr("data.json", json.dumps(v1_payload, ensure_ascii=False))
    res_v1 = import_backup_zip(dst_db, dst_imgs, v1_zip, mode="merge")
    assert res_v1.imported_count == 1
    assert dst_db.count_courses() == 2
    dst_db.close()
