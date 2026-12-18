"""ZIP 備份匯出與匯入模組（內含 data.json 與 images/）。"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import zipfile

from courseshelf import __version__
from courseshelf.db import CourseDatabase, normalize_tag_list, utc_now_iso
from courseshelf.image_store import ImageStore, UnsupportedImageError
from courseshelf.models import (
    CourseInput,
    CurrencyCode,
    DownloadStatus,
    ImportResult,
    SubtitleType,
    WatchStatus,
    normalize_currency,
    normalize_download_status,
    normalize_subtitle_type,
    normalize_watch_status,
)
from courseshelf.url_parser import normalize_cloud_url_for_compare, normalize_url_for_compare

BACKUP_FORMAT_ID = "courseshelf-backup"
BACKUP_FORMAT_VERSION = 2


class BackupError(ValueError):
    """備份檔格式錯誤或損毀時拋出。"""


def export_backup_zip(
    db: CourseDatabase,
    image_store: ImageStore,
    dest_zip_path: Path | str,
) -> int:
    """將目前所有課程資料與圖片打包成一個 .zip（內含 data.json 與 images/）。

    回傳匯出的課程總數。
    """
    target_path = Path(dest_zip_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    # 依加入時間／ID 由舊至新匯出，確保匯入時還原相同順序
    all_courses = sorted(db.list_courses(), key=lambda c: (c.created_at, c.id))

    serialized_courses: list[dict[str, object]] = []
    referenced_images: list[str] = []
    seen_images: set[str] = set()

    for course in all_courses:
        img_name = Path(course.image_filename).name if course.image_filename.strip() else ""
        if img_name and image_store.get_image_path(img_name) is None:
            img_name = ""
        if img_name and img_name not in seen_images:
            seen_images.add(img_name)
            referenced_images.append(img_name)

        serialized_courses.append(
            {
                "title": course.title,
                "instructor": course.instructor,
                "url": course.url,
                "tags": list(course.tags),
                "notes": course.notes,
                "image_filename": img_name,
                "price_amount": course.price_amount,
                "price_currency": course.price_currency,
                "cloud_url": course.cloud_url,
                "cloud_passcode": course.cloud_passcode,
                "archive_password": course.archive_password,
                "download_status": course.download_status,
                "local_folder": course.local_folder,
                "watch_status": course.watch_status,
                "subtitle_type": course.subtitle_type,
                "has_assets": course.has_assets,
                "created_at": course.created_at,
                "updated_at": course.updated_at,
            }
        )

    payload = {
        "format": BACKUP_FORMAT_ID,
        "version": BACKUP_FORMAT_VERSION,
        "app_version": __version__,
        "exported_at": utc_now_iso(),
        "courses": serialized_courses,
    }
    json_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    temp_zip = target_path.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(temp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("data.json", json_bytes)
            # 確保壓縮檔中一定存在 images/ 目錄項目
            zf.writestr("images/", b"")
            for img_name in referenced_images:
                img_path = image_store.get_image_path(img_name)
                if img_path is not None:
                    zf.write(img_path, arcname=f"images/{img_name}")
        temp_zip.replace(target_path)
    finally:
        if temp_zip.exists():
            try:
                temp_zip.unlink()
            except OSError:
                pass

    return len(serialized_courses)


def import_backup_zip(
    db: CourseDatabase,
    image_store: ImageStore,
    src_zip_path: Path | str,
    *,
    mode: str = "merge",
) -> ImportResult:
    """從 .zip 備份檔匯入課程與圖片。

    mode:
      - "merge": 保留現有資料，依標準化網址略過重複課程（忽略查詢參數與結尾斜線）
      - "replace": 清空現有課程與圖片，完整還原備份內容
    """
    if mode not in ("merge", "replace"):
        raise ValueError(f"不支援的匯入模式：{mode}")

    zip_path = Path(src_zip_path)
    if not zip_path.is_file() or not zipfile.is_zipfile(zip_path):
        raise BackupError("選擇的檔案不是有效的 ZIP 備份壓縮檔。")

    # 第一階段：完整驗證 data.json 並預先載入圖片位元組（避免半途失敗破壞現有資料）
    parsed_items: list[dict[str, object]] = []
    bundled_images: dict[str, bytes] = {}

    try:
        with zipfile.ZipFile(zip_path, mode="r") as zf:
            namelist = set(zf.namelist())
            if "data.json" not in namelist:
                raise BackupError("備份檔中找不到 data.json。")

            raw_json = zf.read("data.json").decode("utf-8")
            payload = json.loads(raw_json)
            if not isinstance(payload, dict) or not isinstance(payload.get("courses"), list):
                raise BackupError("data.json 格式不正確：缺少 courses 清單。")

            # 建立壓縮檔內的圖片索引（防範路徑穿越，僅比對 images/ 下的純檔名）
            zip_image_entries: dict[str, str] = {}
            for member in zf.namelist():
                normalized_member = member.replace("\\", "/")
                if normalized_member.startswith("images/") and not normalized_member.endswith("/"):
                    rel = normalized_member[len("images/") :]
                    if "/" not in rel and rel and rel not in (".", ".."):
                        zip_image_entries[rel] = member

            for idx, entry in enumerate(payload["courses"]):
                if not isinstance(entry, dict):
                    raise BackupError(f"data.json 第 {idx + 1} 筆課程格式錯誤。")
                title = str(entry.get("title", "")).strip()
                if not title:
                    raise BackupError(f"data.json 第 {idx + 1} 筆課程缺少必填的課程名稱。")

                raw_tags = entry.get("tags", [])
                if isinstance(raw_tags, list):
                    tags = normalize_tag_list([str(t) for t in raw_tags])
                elif isinstance(raw_tags, str):
                    tags = normalize_tag_list(raw_tags.split(","))
                else:
                    tags = []

                raw_img = str(entry.get("image_filename", "")).strip()
                safe_img = Path(raw_img).name if raw_img else ""
                if safe_img and safe_img in zip_image_entries and safe_img not in bundled_images:
                    bundled_images[safe_img] = zf.read(zip_image_entries[safe_img])

                raw_price = entry.get("price_amount", None)
                price_amount: float | None = None
                if raw_price is not None and raw_price != "":
                    try:
                        parsed_p = float(raw_price)
                        if parsed_p >= 0:
                            price_amount = round(parsed_p, 2)
                    except (ValueError, TypeError):
                        price_amount = None

                parsed_items.append(
                    {
                        "title": title,
                        "instructor": str(entry.get("instructor", "")).strip(),
                        "url": str(entry.get("url", "")).strip(),
                        "tags": tags,
                        "notes": str(entry.get("notes", "")).strip(),
                        "image_filename": safe_img,
                        "price_amount": price_amount,
                        "price_currency": normalize_currency(
                            str(entry.get("price_currency", CurrencyCode.TWD.value))
                        ),
                        "cloud_url": str(entry.get("cloud_url", "")).strip(),
                        "cloud_passcode": str(entry.get("cloud_passcode", "")).strip(),
                        "archive_password": str(entry.get("archive_password", "")).strip(),
                        "download_status": normalize_download_status(
                            str(entry.get("download_status", DownloadStatus.NOT_DOWNLOADED.value))
                        ),
                        "local_folder": str(entry.get("local_folder", "")).strip(),
                        "watch_status": normalize_watch_status(
                            str(entry.get("watch_status", WatchStatus.UNWATCHED.value))
                        ),
                        "subtitle_type": normalize_subtitle_type(
                            str(entry.get("subtitle_type", SubtitleType.UNSET.value))
                        ),
                        "has_assets": bool(entry.get("has_assets", False)),
                        "created_at": str(entry.get("created_at", "")).strip() or None,
                        "updated_at": str(entry.get("updated_at", "")).strip() or None,
                    }
                )
    except BackupError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile, OSError) as exc:
        raise BackupError(f"無法讀取備份檔內容：{exc}") from exc

    # 第二階段：寫入資料庫與圖片儲存區
    if mode == "replace":
        db.clear_all_courses()
        image_store.clear_all_images()
        existing_norm_urls: set[str] = set()
        existing_norm_cloud_urls: set[str] = set()
    else:
        existing_all = db.list_courses()
        existing_norm_urls = {
            normalize_url_for_compare(c.url)
            for c in existing_all
            if normalize_url_for_compare(c.url)
        }
        existing_norm_cloud_urls = {
            normalize_cloud_url_for_compare(c.cloud_url)
            for c in existing_all
            if normalize_cloud_url_for_compare(c.cloud_url)
        }

    imported_count = 0
    skipped_count = 0

    for item in parsed_items:
        url_str = str(item["url"])
        cloud_url_str = str(item["cloud_url"])
        norm_url = normalize_url_for_compare(url_str)
        norm_cloud_url = normalize_cloud_url_for_compare(cloud_url_str)

        if mode == "merge":
            is_dup_url = bool(norm_url and norm_url in existing_norm_urls)
            is_dup_cloud = bool(norm_cloud_url and norm_cloud_url in existing_norm_cloud_urls)
            if is_dup_url or is_dup_cloud:
                skipped_count += 1
                continue
            if norm_url:
                existing_norm_urls.add(norm_url)
            if norm_cloud_url:
                existing_norm_cloud_urls.add(norm_cloud_url)

        stored_img_name = ""
        orig_img_name = str(item["image_filename"])
        if orig_img_name and orig_img_name in bundled_images:
            try:
                stored_img_name = image_store.save_image_from_bytes(
                    bundled_images[orig_img_name],
                    hint_filename=orig_img_name,
                )
            except UnsupportedImageError:
                stored_img_name = ""

        db.add_course(
            CourseInput(
                title=str(item["title"]),
                instructor=str(item["instructor"]),
                url=url_str,
                tags=list(item["tags"]),  # type: ignore[arg-type]
                notes=str(item["notes"]),
                image_filename=stored_img_name,
                price_amount=item["price_amount"],  # type: ignore[arg-type]
                price_currency=str(item["price_currency"]),
                cloud_url=cloud_url_str,
                cloud_passcode=str(item["cloud_passcode"]),
                archive_password=str(item["archive_password"]),
                download_status=str(item["download_status"]),
                local_folder=str(item["local_folder"]),
                watch_status=str(item["watch_status"]),
                subtitle_type=str(item["subtitle_type"]),
                has_assets=bool(item["has_assets"]),
            ),
            created_at=item["created_at"],  # type: ignore[arg-type]
            updated_at=item["updated_at"],  # type: ignore[arg-type]
        )
        imported_count += 1

    return ImportResult(
        mode=mode,
        imported_count=imported_count,
        skipped_count=skipped_count,
    )


def create_auto_safety_backup(
    db: CourseDatabase,
    image_store: ImageStore,
    backups_dir: Path | str,
    *,
    reason: str = "before-update",
    version_tag: str = "",
    max_keep: int = 5,
) -> Path | None:
    """在自動更新或版本升級時建立完整資料與圖片的自動保護備份。

    若目前資料庫尚無任何課程則略過回傳 None；建立後會自動保留最近 max_keep 份自動備份檔。
    """
    if db.count_courses() <= 0:
        return None

    target_dir = Path(backups_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    safe_reason = re.sub(r"[^A-Za-z0-9._-]+", "_", reason.strip() or "auto")
    safe_ver = re.sub(r"[^A-Za-z0-9._-]+", "_", (version_tag or __version__).strip())
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    base_stem = f"auto-{safe_reason}-v{safe_ver}-{timestamp}"
    dest_zip = target_dir / f"{base_stem}.zip"
    counter = 1
    while dest_zip.exists():
        dest_zip = target_dir / f"{base_stem}-{counter}.zip"
        counter += 1

    export_backup_zip(db, image_store, dest_zip)

    if max_keep > 0:
        auto_files = sorted(
            target_dir.glob("auto-*.zip"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old_file in auto_files[max_keep:]:
            try:
                old_file.unlink()
            except OSError:
                pass

    return dest_zip
