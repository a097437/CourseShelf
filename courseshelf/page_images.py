"""找出課程網頁裡的圖片，下載網站提供的最大版本，並存成檔案。

不會放大圖片：尺寸不足的圖片放大後只會變模糊，所以只如實回報實際大小。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import hashlib
from html.parser import HTMLParser
import io
from pathlib import Path
import re
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

from PIL import Image, ImageOps

from courseshelf import web_fetcher
from courseshelf.naming import sanitize_folder_name

# 預設可以下載的最小尺寸：1440×500，直式圖片用同樣的長短邊標準
MIN_LONG_SIDE, MIN_SHORT_SIDE = 1440, 500
MAX_IMAGES = 150
MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_TOTAL_BYTES = 400 * 1024 * 1024
_MIN_WIDTH, _MIN_HEIGHT = 120, 80  # 更小的是圖示
_THUMB_SIZE = (360, 240)
_WORKERS = 6
_FEW_IMAGES = 5
_TIMEOUT = 12.0

_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "AVIF": ".avif", "BMP": ".bmp"}
_IMAGE_PATH = re.compile(r"\.(?:jpe?g|png|webp|gif|avif|bmp)$", re.I)
_EMBEDDED_URL = re.compile(r"https?://[^\"'\\\s<>()]+?\.(?:jpe?g|png|webp|gif|avif)(?![\w.])(?:\?[^\"'\\\s<>()]*)?", re.I)
_ICON_NAME = re.compile(r"(?:^|[/_-])(?:favicon|apple-(?:touch-)?icon|sprite)", re.I)
_WORDPRESS_SIZE = re.compile(r"-\d{2,4}x\d{2,4}(?=\.\w+$)")
_SIZE_PARAMS = {"w", "h", "width", "height", "resize", "fit", "q", "quality", "size", "dpr", "crop"}
_LAZY_ATTRS = ("data-original", "data-full", "data-large_image", "data-zoom-image", "data-src", "data-lazy-src", "src")
_COVER_META = ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")


@dataclass(frozen=True)
class PageImage:
    """已下載並確認可以開啟的圖片；`data` 是網站提供的原始檔案內容。"""

    order: int
    url: str
    name: str  # 不含副檔名
    data: bytes
    extension: str
    width: int
    height: int
    thumb_png: bytes

    @property
    def is_large(self) -> bool:
        return max(self.width, self.height) >= MIN_LONG_SIDE and min(self.width, self.height) >= MIN_SHORT_SIDE


def _best_in_srcset(srcset: str) -> str:
    """srcset 裡最大的一張（1920w 或 2x）。"""
    best, best_size = "", -1.0
    for url, size in re.findall(r"(\S+?)(?:\s+([\d.]+)[wx])?\s*(?:,\s+|,?$)", srcset.strip()):
        value = float(size or 1)
        if url and value > best_size:
            best, best_size = url, value
    return best


class _ImageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base = ""
        self.covers: list[str] = []
        self.images: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "").strip() for k, v in attrs}
        if tag == "base" and not self.base:
            self.base = a.get("href", "")
        elif tag == "meta" and (a.get("property") or a.get("name", "")).lower() in _COVER_META:
            self.covers.append(a.get("content", ""))
        elif tag == "a" and _IMAGE_PATH.search(a.get("href", "").split("?")[0]):
            self.images.append(a["href"])  # 縮圖連到的原圖
        elif tag in ("img", "source"):
            largest = _best_in_srcset(a.get("srcset") or a.get("data-srcset") or "")
            if largest:
                self.images.append(largest)
            elif tag == "img":
                self.images.append(next((a[k] for k in _LAZY_ATTRS if a.get(k)), ""))
        elif tag == "video":
            self.images.append(a.get("poster", ""))


def _unwrap(url: str) -> str:
    """Next.js 會把原圖包在 /_next/image?url=… 裡，取出原圖網址。"""
    parts = urlsplit(url)
    if parts.path.endswith("/_next/image"):
        inner = parse_qs(parts.query).get("url", [""])[0]
        if inner:
            return urljoin(url, inner)
    return url


def find_image_urls(html_text: str, page_url: str) -> list[str]:
    """依頁面順序列出圖片網址，封面在最前面；去掉重複、圖示與網站預設標誌。"""
    parser = _ImageParser()
    try:
        parser.feed(html_text)
    except Exception:  # 不完整的網頁：用已經讀到的部分
        pass
    # 有些網站把圖片寫在程式資料裡，捲動後才顯示
    raw = html_text.replace("\\/", "/").replace("\\u0026", "&").replace("&amp;", "&")
    base = urljoin(page_url, parser.base)
    seen: set[str] = set()
    result: list[str] = []
    for candidate in (*parser.covers, *parser.images, *_EMBEDDED_URL.findall(raw)):
        if not candidate or candidate.startswith("data:"):
            continue
        try:
            url = _unwrap(urljoin(base, candidate)).split("#")[0]
            path = urlsplit(url).path
        except ValueError:
            continue
        if (
            url in seen
            or not web_fetcher._is_http_url(url)
            or path.lower().endswith(".svg")
            or _ICON_NAME.search(path)
            or web_fetcher.is_generic_logo_image_url(url)
        ):
            continue
        seen.add(url)
        result.append(url)
    return result


def larger_versions(url: str) -> list[str]:
    """同一張圖可能的原尺寸網址（拿掉縮圖後綴與縮放參數），最可能是原圖的在前。"""
    parts = urlsplit(url)
    path = _WORDPRESS_SIZE.sub("", parts.path)
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in query if k.lower() not in _SIZE_PARAMS]
    full = urlunsplit((parts.scheme, parts.netloc, path, urlencode(kept) if len(kept) != len(query) else parts.query, ""))
    return [] if full == url else [full]


def _name_from_url(url: str, order: int) -> str:
    stem = Path(unquote(urlsplit(url).path)).stem
    return sanitize_folder_name(stem, fallback=f"image-{order + 1:02d}")


def _open(data: bytes) -> tuple[str, int, int, bytes] | None:
    """完整解碼一次，確認檔案沒壞；回傳副檔名、寬、高與預覽圖。"""
    try:
        with Image.open(io.BytesIO(data)) as img:
            extension = _EXTENSIONS.get(img.format or "")
            if not extension:
                return None
            width, height = img.size
            if width < _MIN_WIDTH or height < _MIN_HEIGHT:
                return None
            img.load()
            thumb = ImageOps.exif_transpose(img).convert("RGBA")
            thumb.thumbnail(_THUMB_SIZE)
            out = io.BytesIO()
            thumb.save(out, "PNG")
            return extension, width, height, out.getvalue()
    except Exception:  # 內容不受控：壞檔、過大的圖或不支援的格式都略過
        return None


def _fetch(url: str, referer: str) -> bytes:
    try:
        data, _ = web_fetcher._fetch_url_bytes(url, max_bytes=MAX_IMAGE_BYTES + 1, timeout=_TIMEOUT, referer=referer)
    except (OSError, ValueError):  # 連線失敗、逾時、網址格式錯誤
        return b""
    return data if len(data) <= MAX_IMAGE_BYTES else b""


def download_image(url: str, order: int, referer: str, cancelled: Callable[[], bool] = lambda: False) -> PageImage | None:
    """下載一張圖；網址看起來是縮圖時先試原圖，原圖沒有比較大就用原本的。"""
    best: PageImage | None = None
    for candidate in (*larger_versions(url), url):
        if cancelled():
            return None
        data = _fetch(candidate, referer)
        opened = _open(data) if data else None
        if opened is None:
            continue
        extension, width, height, thumb = opened
        if best is None or width * height > best.width * best.height:
            best = PageImage(order, candidate, _name_from_url(candidate, order), data, extension, width, height, thumb)
        if best.is_large:
            break
    return best


def list_page_images(page_url: str) -> list[str]:
    """讀取網頁並列出圖片；靜態內容幾乎沒有圖片時，再用本機瀏覽器載入一次，補上捲動才出現的圖。"""
    urls: list[str] = []
    try:
        raw, charset = web_fetcher._fetch_url_bytes(page_url, max_bytes=web_fetcher._MAX_HTML_BYTES, timeout=_TIMEOUT)
        urls = find_image_urls(raw.decode(charset, errors="replace"), page_url)
    except (OSError, ValueError, LookupError):
        pass
    if len(urls) < _FEW_IMAGES:
        urls += find_image_urls(web_fetcher.dump_rendered_dom_via_browser(page_url), page_url)
    return list(dict.fromkeys(urls))


def load_page_images(
    page_url: str,
    on_image: Callable[[PageImage], None],
    on_found: Callable[[int], None] = lambda _total: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> bool:
    """同時下載數張，每完成一張就回報；內容相同的只留一張。回傳是否因為太多而沒有全部載入。"""
    urls = list_page_images(page_url)
    truncated = len(urls) > MAX_IMAGES
    urls = urls[:MAX_IMAGES]
    on_found(len(urls))
    seen: set[bytes] = set()
    total = 0
    with ThreadPoolExecutor(_WORKERS) as pool:
        futures = [pool.submit(download_image, url, i, page_url, cancelled) for i, url in enumerate(urls)]
        for future in as_completed(futures):
            if cancelled():
                break
            image = future.result()
            if image is None:
                continue
            digest = hashlib.sha256(image.data).digest()
            if digest in seen:
                continue
            if total + len(image.data) > MAX_TOTAL_BYTES:
                truncated = True
                break
            seen.add(digest)
            total += len(image.data)
            on_image(image)
        pool.shutdown(wait=False, cancel_futures=True)
    return truncated


def save_images(images: Iterable[PageImage], folder: Path) -> list[Path]:
    """存到資料夾；同名檔案不覆蓋，改加 (2)、(3)。"""
    saved: list[Path] = []
    for image in images:
        number = 1
        while True:
            suffix = f" ({number})" if number > 1 else ""
            target = folder / f"{image.name}{suffix}{image.extension}"
            try:
                handle = target.open("xb")
            except FileExistsError:
                number += 1
                continue
            break
        try:
            with handle:
                handle.write(image.data)
        except OSError:
            target.unlink(missing_ok=True)  # 不留下寫到一半的檔案
            raise
        saved.append(target)
    return saved


def as_cover_bytes(image: PageImage) -> bytes:
    """封面儲存功能只收 JPG、PNG、WebP、GIF，其他格式先轉成 PNG。"""
    if image.extension in (".jpg", ".png", ".webp", ".gif"):
        return image.data
    with Image.open(io.BytesIO(image.data)) as img:
        out = io.BytesIO()
        img.convert("RGBA").save(out, "PNG")
        return out.getvalue()
