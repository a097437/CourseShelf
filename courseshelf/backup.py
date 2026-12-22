"""ZIP 備份匯出與匯入模組（內含 data.json 與 images/）。

備份格式版本：
- v1：基本欄位（課名、講師、網址、標籤、筆記、封面）
- v2：價格、雲端連結／提取碼／解壓密碼、下載與觀看狀態、本機資料夾、字幕與素材
- v3：個人歸檔連結、多組資源、來源到期日、願望清單、購買管道與日期、檔案完整性、
      硬碟標籤與磁碟區資訊、資料夾掃描結果與離線目錄樹快照
- v4：課程介紹與大綱快照、確認非重複的課程配對
- v5：評分、手動排序、回收桶與課程資料夾
舊版備份缺少的欄位一律使用預設值，可正常合併或還原。
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import re
import zipfile

from courseshelf import __version__
from courseshelf.db import CourseDatabase, normalize_tag_list, utc_now_iso
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore, UnsupportedImageError
from courseshelf.models import (
    CourseInput,
    CourseResource,
    CourseSnapshot,
    CurrencyCode,
    DownloadStatus,
    FolderScanResult,
    ImportResult,
    IntegrityStatus,
    Ownership,
    SubtitleType,
    WatchStatus,
    normalize_currency,
    normalize_download_status,
    normalize_integrity_status,
    normalize_iso_date,
    normalize_ownership,
    normalize_rating,
    normalize_subtitle_type,
    normalize_watch_status,
)
from courseshelf.url_parser import normalize_cloud_url_for_compare, normalize_url_for_compare

BACKUP_FORMAT_ID = "courseshelf-backup"
BACKUP_FORMAT_VERSION = 5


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
    all_courses = sorted(db.list_courses(include_trashed=True), key=lambda c: (c.created_at, c.id))

    folders = db.list_folders()
    folder_names = {f.id: f.name for f in folders}
    membership = db.folder_membership()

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
                # ---- v3 ----
                "archive_url": course.archive_url,
                "source_expires_on": course.source_expires_on,
                "ownership": course.ownership,
                "purchase_channel": course.purchase_channel,
                "purchase_date": course.purchase_date,
                "integrity_status": course.integrity_status,
                "archive_media_label": course.archive_media_label,
                "local_volume_serial": course.local_volume_serial,
                "local_volume_label": course.local_volume_label,
                "local_relative_path": course.local_relative_path,
                "resources": [
                    {
                        "label": r.label,
                        "url": r.url,
                        "passcode": r.passcode,
                        "archive_password": r.archive_password,
                    }
                    for r in course.resources
                ],
                "folder_scan": _serialize_folder_scan(db, course),
                # ---- v4 ----
                "snapshot": _serialize_snapshot(db, course.id),
                # ---- v5 ----
                "rating": course.rating,
                "manual_order": course.manual_order,
                "deleted_at": course.deleted_at,
                "folders": [folder_names[i] for i in membership.get(course.id, [])],
            }
        )

    # 匯入後課程編號會變，所以配對記的是在 courses 清單裡的位置
    position = {course.id: i for i, course in enumerate(all_courses)}
    ignored_pairs = sorted(
        [position[a], position[b]]
        for a, b in db.list_ignored_duplicates()
        if a in position and b in position
    )

    payload = {
        "format": BACKUP_FORMAT_ID,
        "version": BACKUP_FORMAT_VERSION,
        "app_version": __version__,
        "exported_at": utc_now_iso(),
        "courses": serialized_courses,
        "ignored_duplicates": ignored_pairs,
        "folders": [f.name for f in folders],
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

    return db.count_courses()


def _serialize_folder_scan(db: CourseDatabase, course) -> dict[str, object] | None:
    if not course.folder_scanned_at:
        return None
    return {
        "total_bytes": course.folder_size_bytes or 0,
        "video_count": course.folder_video_count or 0,
        "has_archives": bool(course.folder_has_archives),
        "scanned_at": course.folder_scanned_at,
        "tree_text": db.get_folder_snapshot(course.id),
    }


def _serialize_snapshot(db: CourseDatabase, course_id: int) -> dict[str, str] | None:
    snapshot = db.get_course_snapshot(course_id)
    return None if snapshot.is_empty else asdict(snapshot)


def _parse_snapshot(raw: object) -> CourseSnapshot | None:
    if not isinstance(raw, dict):
        return None
    snapshot = CourseSnapshot(
        **{name: str(raw.get(name) or "").strip() for name in ("description", "syllabus", "source_url", "captured_at")}
    )
    return None if snapshot.is_empty else snapshot


def _parse_position(raw: object) -> int:
    return raw if type(raw) is int and raw > 0 else 0


def _parse_names(raw: object) -> list[str]:
    """資料夾名稱清單；空白與重複的略過。"""
    if not isinstance(raw, list):
        return []
    names = [" ".join(str(name).split()) for name in raw if isinstance(name, str)]
    return list({name.casefold(): name for name in reversed(names) if name}.values())[::-1]


def _parse_ignored_pairs(raw: object) -> list[tuple[int, int]]:
    if not isinstance(raw, list):
        return []
    return [
        (pair[0], pair[1])
        for pair in raw
        if isinstance(pair, list) and len(pair) == 2 and all(type(i) is int for i in pair)
    ]


def _parse_resources(raw: object) -> list[CourseResource]:
    if not isinstance(raw, list):
        return []
    result: list[CourseResource] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        res = CourseResource(
            label=str(item.get("label", "") or "").strip(),
            url=str(item.get("url", "") or "").strip(),
            passcode=str(item.get("passcode", "") or "").strip(),
            archive_password=str(item.get("archive_password", "") or "").strip(),
        )
        if res.label or res.url or res.passcode or res.archive_password:
            result.append(res)
    return result


def _parse_folder_scan(raw: object) -> FolderScanResult | None:
    if not isinstance(raw, dict):
        return None
    try:
        total = max(0, int(raw.get("total_bytes", 0) or 0))
        videos = max(0, int(raw.get("video_count", 0) or 0))
    except (TypeError, ValueError):
        return None
    return FolderScanResult(
        total_bytes=total,
        video_count=videos,
        archive_count=1 if raw.get("has_archives") else 0,
        tree_text=str(raw.get("tree_text", "") or ""),
        scanned_at=str(raw.get("scanned_at", "") or "").strip(),
    )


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
        raise ValueError(S.err_import_mode.format(mode=mode))

    zip_path = Path(src_zip_path)
    if not zip_path.is_file() or not zipfile.is_zipfile(zip_path):
        raise BackupError(S.err_backup_not_zip)

    # 第一階段：完整驗證 data.json 並預先載入圖片位元組（避免半途失敗破壞現有資料）
    parsed_items: list[dict[str, object]] = []
    bundled_images: dict[str, bytes] = {}

    try:
        with zipfile.ZipFile(zip_path, mode="r") as zf:
            namelist = set(zf.namelist())
            if "data.json" not in namelist:
                raise BackupError(S.err_backup_no_data)

            raw_json = zf.read("data.json").decode("utf-8")
            payload = json.loads(raw_json)
            if not isinstance(payload, dict) or not isinstance(payload.get("courses"), list):
                raise BackupError(S.err_backup_bad_data)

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
                    raise BackupError(S.err_backup_bad_entry.format(index=idx + 1))
                title = str(entry.get("title", "")).strip()
                if not title:
                    raise BackupError(S.err_backup_entry_no_title.format(index=idx + 1))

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
                        # ---- v3（舊版備份沒有這些欄位時使用預設值）----
                        "archive_url": str(entry.get("archive_url", "") or "").strip(),
                        "source_expires_on": normalize_iso_date(
                            str(entry.get("source_expires_on", "") or "")
                        ),
                        "ownership": normalize_ownership(
                            str(entry.get("ownership", Ownership.OWNED.value) or "")
                        ),
                        "purchase_channel": str(entry.get("purchase_channel", "") or "").strip(),
                        "purchase_date": normalize_iso_date(str(entry.get("purchase_date", "") or "")),
                        "integrity_status": normalize_integrity_status(
                            str(entry.get("integrity_status", IntegrityStatus.UNKNOWN.value) or "")
                        ),
                        "archive_media_label": str(entry.get("archive_media_label", "") or "").strip(),
                        "local_volume_serial": str(entry.get("local_volume_serial", "") or "").strip(),
                        "local_volume_label": str(entry.get("local_volume_label", "") or "").strip(),
                        "local_relative_path": str(entry.get("local_relative_path", "") or "").strip(),
                        "resources": _parse_resources(entry.get("resources")),
                        "folder_scan": _parse_folder_scan(entry.get("folder_scan")),
                        "snapshot": _parse_snapshot(entry.get("snapshot")),
                        "rating": normalize_rating(entry.get("rating")),
                        "manual_order": _parse_position(entry.get("manual_order")),
                        "deleted_at": str(entry.get("deleted_at", "") or "").strip(),
                        "folders": _parse_names(entry.get("folders")),
                    }
                )
            ignored_pairs = _parse_ignored_pairs(payload.get("ignored_duplicates"))
            folder_list = _parse_names(payload.get("folders"))
    except BackupError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile, OSError) as exc:
        raise BackupError(S.err_backup_read.format(error=exc)) from exc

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
            n
            for c in existing_all
            for n in (normalize_cloud_url_for_compare(u) for u in c.all_source_urls())
            if n
        }

    imported_count = 0
    skipped_count = 0
    imported_ids: dict[int, int] = {}  # 在備份清單裡的位置 → 匯入後的課程編號

    folder_ids = {f.name.casefold(): f.id for f in db.list_folders()}

    def folder_id_of(name: str) -> int:
        """同名的資料夾共用，沒有才建立。"""
        key = name.casefold()
        if key not in folder_ids:
            folder_ids[key] = db.add_folder(name).id
        return folder_ids[key]

    for name in folder_list:
        folder_id_of(name)

    for position, item in enumerate(parsed_items):
        if mode == "merge" and item["deleted_at"]:
            continue  # 備份當時已經在回收桶，合併時不帶進來
        url_str = str(item["url"])
        cloud_url_str = str(item["cloud_url"])
        resources: list[CourseResource] = item["resources"]  # type: ignore[assignment]
        norm_url = normalize_url_for_compare(url_str)
        norm_clouds = {
            n
            for n in (
                normalize_cloud_url_for_compare(u)
                for u in [cloud_url_str] + [r.url for r in resources]
            )
            if n
        }

        # 只和匯入前就有的課程比對；同一份備份裡的課程可能本來就共用連結（例如整包課程）
        if mode == "merge":
            is_dup_url = bool(norm_url and norm_url in existing_norm_urls)
            is_dup_cloud = bool(norm_clouds & existing_norm_cloud_urls)
            if is_dup_url or is_dup_cloud:
                skipped_count += 1
                continue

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

        created = db.add_course(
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
                archive_url=str(item["archive_url"]),
                source_expires_on=str(item["source_expires_on"]),
                ownership=str(item["ownership"]),
                purchase_channel=str(item["purchase_channel"]),
                purchase_date=str(item["purchase_date"]),
                integrity_status=str(item["integrity_status"]),
                archive_media_label=str(item["archive_media_label"]),
                local_volume_serial=str(item["local_volume_serial"]),
                local_volume_label=str(item["local_volume_label"]),
                local_relative_path=str(item["local_relative_path"]),
                resources=resources,
                snapshot=item["snapshot"],  # type: ignore[arg-type]
                rating=item["rating"],  # type: ignore[arg-type]
            ),
            created_at=item["created_at"],  # type: ignore[arg-type]
            updated_at=item["updated_at"],  # type: ignore[arg-type]
        )
        folder_scan = item["folder_scan"]
        if isinstance(folder_scan, FolderScanResult):
            db.save_folder_scan(created.id, folder_scan)
        for name in item["folders"]:  # type: ignore[attr-defined]
            db.add_to_folder(folder_id_of(name), [created.id])
        imported_ids[position] = created.id
        if mode == "replace":
            # 合併時順序以現有的為準，不套用備份裡的位置
            if item["manual_order"]:
                db.set_manual_order(created.id, item["manual_order"])  # type: ignore[arg-type]
            if item["deleted_at"]:
                db.trash_courses([created.id])
                continue
        imported_count += 1

    for a, b in ignored_pairs:
        if a in imported_ids and b in imported_ids:
            db.ignore_duplicates((imported_ids[a], imported_ids[b]))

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
    if db.count_courses(include_trashed=True) <= 0:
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
