"""一鍵複製清單時，依使用者選擇把封面圖片一起放進剪貼簿。

三種方式（見 ``CopyImageMode``）：
- NONE：只放純文字（原本的行為）。
- EMBED：純文字之外再放一份 HTML，圖片以內嵌方式附在每門課下面；
  貼到 Word、OneNote、Outlook、Gmail、Notion 等支援格式文字的地方會圖文並茂，
  貼到記事本等純文字地方則自動退回純文字。
- FILES：純文字之外再附上圖片檔（以「繪師｜課名」命名的暫存複本）；
  貼到檔案總管資料夾會得到圖片檔，貼到 LINE、Discord 等會變成附件。
  只有一張圖時另外放入點陣圖，貼到聊天軟體會直接顯示成圖片。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import html
import io
from pathlib import Path
import re
import shutil
import tempfile
import time

from PIL import Image, ImageOps, UnidentifiedImageError
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QImage

from courseshelf.exporter import (
    format_courses_as_text,
    format_single_course_cloud_line,
    format_single_course_header,
)
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import CopyImageMode, CopyListMode, Course

EMBED_MAX_WIDTH = 640  # 內嵌圖片的實際像素寬（控制剪貼簿大小）
EMBED_DISPLAY_WIDTH = 360  # 貼上後在文件中的顯示寬度
CLIPBOARD_DIR_NAME = "CourseShelf_Clipboard"
STALE_COPY_SECONDS = 3600  # 超過一小時的舊暫存複本會在下次複製時清掉
_MAX_FILENAME_CHARS = 80
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass(frozen=True)
class ClipboardPayload:
    mime: QMimeData
    text: str
    image_count: int  # 實際放進剪貼簿的圖片數
    missing_image_count: int  # 有勾選但沒有封面（或圖檔遺失）的課程數


def build_clipboard_payload(
    courses: list[Course],
    mode: CopyListMode,
    image_mode: CopyImageMode,
    image_store: ImageStore,
    *,
    temp_root: Path | None = None,
) -> ClipboardPayload:
    """依複製格式與圖片方式產生剪貼簿內容。"""
    text = format_courses_as_text(courses, mode=mode)
    mime = QMimeData()
    mime.setText(text)

    if image_mode == CopyImageMode.NONE:
        return ClipboardPayload(mime, text, 0, 0)

    image_paths = [_image_path_of(c, image_store) for c in courses]
    missing = sum(1 for p in image_paths if p is None)

    if image_mode == CopyImageMode.EMBED:
        image_count = _fill_embedded_html(mime, courses, image_paths, mode)
    else:
        image_count = _fill_image_files(mime, courses, image_paths, temp_root)

    return ClipboardPayload(mime, text, image_count, missing)


def _image_path_of(course: Course, image_store: ImageStore) -> Path | None:
    name = (course.image_filename or "").strip()
    return image_store.get_image_path(name) if name else None


# ----------------------------------------------------------------------
# 圖文一起（HTML）
# ----------------------------------------------------------------------


def _fill_embedded_html(
    mime: QMimeData,
    courses: list[Course],
    image_paths: list[Path | None],
    mode: CopyListMode,
) -> int:
    blocks: list[str] = []
    image_count = 0
    for course, path in zip(courses, image_paths):
        parts = [f"<b>{html.escape(format_single_course_header(course))}</b><br>"]
        parts.append(_link_line_html(course, mode))
        encoded = _encode_for_embed(path) if path is not None else None
        if encoded is not None:
            data_uri, width, height = encoded
            shown_w = min(width, EMBED_DISPLAY_WIDTH)
            shown_h = max(1, round(height * shown_w / max(1, width)))
            parts.append(
                f'<br><img src="{data_uri}" width="{shown_w}" height="{shown_h}" '
                f'alt="{html.escape(course.title)}">'
            )
            image_count += 1
        blocks.append(f"<p>{''.join(parts)}</p>")
    mime.setHtml("\n".join(blocks))
    return image_count


def _link_line_html(course: Course, mode: CopyListMode) -> str:
    if mode == CopyListMode.CLOUD_AND_TITLE:
        line = format_single_course_cloud_line(course)
        url = course.cloud_url.strip()
    else:
        url = course.url.strip()
        line = url or S.copy_no_url

    if url and line.startswith(url) and url.lower().startswith(("http://", "https://")):
        rest = line[len(url) :]
        safe_url = html.escape(url, quote=True)
        return f'<a href="{safe_url}">{html.escape(url)}</a>{html.escape(rest)}'
    return html.escape(line)


def _encode_for_embed(path: Path) -> tuple[str, int, int] | None:
    """把圖片縮到 EMBED_MAX_WIDTH 內，編成 data URI（有透明度用 PNG，否則 JPEG）。"""
    try:
        with Image.open(path) as opened:
            img = ImageOps.exif_transpose(opened)
            if img.width > EMBED_MAX_WIDTH:
                new_h = max(1, round(img.height * EMBED_MAX_WIDTH / img.width))
                img = img.resize((EMBED_MAX_WIDTH, new_h), Image.Resampling.LANCZOS)
            has_alpha = img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            )
            buf = io.BytesIO()
            if has_alpha:
                img.convert("RGBA").save(buf, format="PNG", optimize=True)
                mime_type = "image/png"
            else:
                img.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True)
                mime_type = "image/jpeg"
            width, height = img.size
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:{mime_type};base64,{b64}", width, height


# ----------------------------------------------------------------------
# 附上圖片檔
# ----------------------------------------------------------------------


def _fill_image_files(
    mime: QMimeData,
    courses: list[Course],
    image_paths: list[Path | None],
    temp_root: Path | None,
) -> int:
    pairs = [(c, p) for c, p in zip(courses, image_paths) if p is not None]
    if not pairs:
        return 0

    base = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir()) / CLIPBOARD_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    _remove_stale_copies(base)
    target_dir = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=base))

    copied: list[Path] = []
    width = max(2, len(str(len(pairs))))
    for index, (course, src) in enumerate(pairs, start=1):
        stem = safe_filename(format_single_course_header(course)) or "course"
        dest = target_dir / f"{index:0{width}d} {stem}{src.suffix.lower()}"
        try:
            shutil.copyfile(src, dest)
        except OSError:
            continue
        copied.append(dest)

    if not copied:
        return 0
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in copied])
    if len(copied) == 1:
        image = QImage(str(copied[0]))
        if not image.isNull():
            mime.setImageData(image)
    return len(copied)


def safe_filename(name: str) -> str:
    """把「繪師｜課名」轉成 Windows 可用的檔名。"""
    cleaned = _INVALID_FILENAME_CHARS.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(". ")
    return cleaned[:_MAX_FILENAME_CHARS].rstrip(". ")


def _remove_stale_copies(base: Path) -> None:
    cutoff = time.time() - STALE_COPY_SECONDS
    for entry in base.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass
