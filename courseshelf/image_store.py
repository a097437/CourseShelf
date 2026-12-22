"""課程封面圖片儲存、縮放（最大寬度 1600px）、480px 縮圖快取與預設色塊雜湊模組。"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from courseshelf.i18n import S

MAX_IMAGE_WIDTH = 1600
THUMBNAIL_WIDTH = 480

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif"})

_FORMAT_TO_EXT: dict[str, str] = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif",
}

# 16 組高對比沉穩色票（確保搭配白色文字在淺色／深色模式下皆清晰易讀）
PLACEHOLDER_PALETTE: tuple[str, ...] = (
    "#2B5B84",  # 鋼青藍
    "#3B6E5C",  # 森林綠
    "#7A4988",  # 紫羅蘭
    "#A24B3B",  # 赤陶紅
    "#2F6F7E",  # 深海青
    "#5C548E",  # 靛紫藍
    "#8C5A2B",  # 琥珀棕
    "#3D5A80",  # 岩灰藍
    "#8E3B5E",  # 莓果紅
    "#4A6B3E",  # 橄欖綠
    "#6B4E71",  # 煙燻紫
    "#2A6F68",  # 松石綠
    "#9A5B25",  # 古銅橘
    "#3A506B",  # 午夜藍
    "#7D4E57",  # 玫瑰褐
    "#4B6584",  # 霧藍灰
)


class UnsupportedImageError(ValueError):
    """當輸入的檔案或資料不是支援的圖片格式時拋出。"""


def image_extension(raw_bytes: bytes) -> str:
    """依實際內容判斷副檔名；不是支援的圖片時回傳空字串。"""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            return _FORMAT_TO_EXT.get((img.format or "").upper(), "")
    except (UnidentifiedImageError, OSError):
        return ""


def is_supported_image_file(path: Path | str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def get_placeholder_info(instructor: str, fallback_title: str = "") -> tuple[str, str]:
    """依講師名稱產生前兩個字與固定雜湊背景色（使用 SHA-256 確保跨執行期一致）。

    若未填寫講師，則退回使用課程名稱前兩個字。
    """
    source = instructor.strip() or fallback_title.strip()
    label = source[:2] if source else S.placeholder_course_label
    hash_seed = instructor.strip() or fallback_title.strip() or "CourseShelf"
    digest = hashlib.sha256(hash_seed.encode("utf-8")).digest()
    color_index = int.from_bytes(digest[:4], "big") % len(PLACEHOLDER_PALETTE)
    return label, PLACEHOLDER_PALETTE[color_index]


class ImageStore:
    """管理 images/ 資料夾中的主圖與 480px 縮圖快取。"""

    def __init__(self, images_dir: Path) -> None:
        self.images_dir = Path(images_dir)
        self.thumbs_dir = self.images_dir / "thumbs"
        self.ensure_dirs()

    def ensure_dirs(self) -> None:
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)

    def get_image_path(self, image_filename: str) -> Path | None:
        safe_name = self._sanitize_filename(image_filename)
        if not safe_name:
            return None
        candidate = self.images_dir / safe_name
        return candidate if candidate.is_file() else None

    def get_thumb_path(self, image_filename: str) -> Path | None:
        safe_name = self._sanitize_filename(image_filename)
        if not safe_name:
            return None
        stem = Path(safe_name).stem
        candidate = self.thumbs_dir / f"{stem}.png"
        return candidate if candidate.is_file() else None

    def save_image_from_path(self, src_path: Path | str) -> str:
        """從本機檔案讀取圖片、必要時縮小至 1600px 寬，並產生 480px 寬縮圖。"""
        path = Path(src_path)
        if not path.is_file():
            raise FileNotFoundError(S.err_image_not_found.format(path=path))
        raw_bytes = path.read_bytes()
        return self.save_image_from_bytes(raw_bytes, hint_filename=path.name)

    def save_image_from_bytes(self, raw_bytes: bytes, *, hint_filename: str = "") -> str:
        """從二進位資料驗證並儲存圖片（支援 JPG、PNG、WebP、GIF），回傳儲存後的圖片檔名。"""
        if not raw_bytes:
            raise UnsupportedImageError(S.err_image_empty)

        self.ensure_dirs()
        try:
            with Image.open(io.BytesIO(raw_bytes)) as opened:
                fmt = (opened.format or "").upper()
                if fmt not in _FORMAT_TO_EXT:
                    raise UnsupportedImageError(S.err_image_format.format(format=fmt or S.err_image_format_unknown))

                ext = _FORMAT_TO_EXT[fmt]
                file_id = uuid.uuid4().hex
                dest_filename = f"{file_id}{ext}"
                dest_path = self.images_dir / dest_filename

                # GIF 特例：若寬度未超過 1600px，直接保留原始 GIF（保留動態幀），並取首幀做縮圖
                if fmt == "GIF" and opened.width <= MAX_IMAGE_WIDTH:
                    dest_path.write_bytes(raw_bytes)
                    first_frame = opened.convert("RGBA")
                    self._write_thumbnail(first_frame, file_id)
                    return dest_filename

                # 一般靜態圖片（或超過 1600px 的 GIF 首幀）：處理 EXIF 旋轉方向
                transposed = ImageOps.exif_transpose(opened)
                working = transposed.copy()
        except UnsupportedImageError:
            raise
        except (UnidentifiedImageError, OSError) as exc:
            raise UnsupportedImageError(S.err_image_unreadable) from exc

        # 寬度超過 1600px 先等比例縮小
        if working.width > MAX_IMAGE_WIDTH:
            new_height = max(1, round(working.height * (MAX_IMAGE_WIDTH / working.width)))
            working = working.resize((MAX_IMAGE_WIDTH, new_height), Image.Resampling.LANCZOS)

        self._write_main_image(working, dest_path, fmt)
        self._write_thumbnail(working, file_id)
        return dest_filename

    def ensure_thumbnail(self, image_filename: str) -> Path | None:
        """取得 480px 縮圖路徑；若快取遺失但原圖存在，會自動重新產生縮圖。"""
        existing_thumb = self.get_thumb_path(image_filename)
        if existing_thumb is not None:
            return existing_thumb

        main_path = self.get_image_path(image_filename)
        if main_path is None:
            return None

        self.ensure_dirs()
        stem = main_path.stem
        try:
            with Image.open(main_path) as img:
                transposed = ImageOps.exif_transpose(img)
                self._write_thumbnail(transposed, stem)
        except (UnidentifiedImageError, OSError):
            return None
        return self.get_thumb_path(image_filename)

    def delete_image(self, image_filename: str) -> None:
        """刪除指定圖片檔與其對應的 480px 縮圖快取。"""
        safe_name = self._sanitize_filename(image_filename)
        if not safe_name:
            return

        main_path = self.images_dir / safe_name
        thumb_path = self.thumbs_dir / f"{Path(safe_name).stem}.png"

        for target in (main_path, thumb_path):
            try:
                if target.is_file():
                    target.unlink()
            except OSError:
                pass

    def clear_all_images(self) -> None:
        """清空所有儲存的主圖與縮圖（供匯入備份「全部取代」模式使用）。"""
        self.ensure_dirs()
        for folder in (self.thumbs_dir, self.images_dir):
            for entry in folder.iterdir():
                if entry.is_file():
                    try:
                        entry.unlink()
                    except OSError:
                        pass

    @staticmethod
    def _sanitize_filename(filename: str) -> str:
        cleaned = filename.strip()
        if not cleaned:
            return ""
        return Path(cleaned).name

    @staticmethod
    def _write_main_image(img: Image.Image, dest_path: Path, fmt: str) -> None:
        if fmt == "JPEG":
            if img.mode not in ("RGB", "L"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                img_to_save = bg
            else:
                img_to_save = img
            img_to_save.save(dest_path, format="JPEG", quality=88, optimize=True)
        elif fmt == "PNG":
            img.save(dest_path, format="PNG", optimize=True)
        elif fmt == "WEBP":
            img.save(dest_path, format="WEBP", quality=88)
        elif fmt == "GIF":
            img.convert("RGBA").save(dest_path, format="GIF")
        else:
            img.save(dest_path, format="PNG", optimize=True)

    def _write_thumbnail(self, img: Image.Image, stem: str) -> Path:
        thumb_height = max(1, round(img.height * (THUMBNAIL_WIDTH / max(1, img.width))))
        rgba = img.convert("RGBA")
        resized = rgba.resize((THUMBNAIL_WIDTH, thumb_height), Image.Resampling.LANCZOS)
        thumb_path = self.thumbs_dir / f"{stem}.png"
        resized.save(thumb_path, format="PNG", optimize=True)
        return thumb_path
