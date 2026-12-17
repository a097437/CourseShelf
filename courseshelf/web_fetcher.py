"""課程網頁自動辨識（標題、繪師／講師、官方封面圖）與 Windows 內建瀏覽器無頭截圖模組。"""

from __future__ import annotations

from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from PIL import Image, UnidentifiedImageError

from courseshelf.models import CURRENCY_PREFIXES, WebPageMetadata
from courseshelf.url_parser import parse_course_url

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)

_MAX_HTML_BYTES = 2 * 1024 * 1024  # 2 MB
_MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
_MIN_COVER_WIDTH = 120
_MIN_COVER_HEIGHT = 80

_SITE_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Coloso(?:\s*(?:Global|Japan|Korea|台灣|日本|韓國))?)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:CLASS101(?:\+|Plus)?)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Wingfox|翼狐网|翼狐網)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Udemy|Palmie|パルミー|Gumroad|BOOTH|Domestika|Hahow|PressPlay)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:哔哩哔哩|bilibili|嗶哩嗶哩|虎课网|藍鉛筆|蓝铅笔).*$", re.I),
)

_ARTIST_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:插[畫画]師|插[畫画]家|[繪绘][師师]|[畫画][師师]|原[畫画][師师]|概念藝[術术]家|動畫[師师]|3D[藝艺][術术]家|講師|讲师|老師|老师|作者)\s*[:：]?\s*([A-Za-z0-9_\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][A-Za-z0-9_\-\s\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]{0,28}?)(?=\s*(?:的|老師|老师|所|親授|亲授|[\|\-–—:：,，。!！?？\)\）\]】]|$))"
    ),
    re.compile(
        r"(?:Illustrator|Concept\s+Artist|Character\s+Artist|3D\s+Artist|Animator|Artist|Instructor|Creator)\s+([A-Za-z0-9][A-Za-z0-9_.\- ]{0,28}?)(?='s\b|\s*[\|\-–—:,]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bby\s+([A-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][A-Za-z0-9_.\-\s\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]{0,28}?)(?:\s*[\|\-–—,\)\]]|$)",
        re.IGNORECASE,
    ),
)

_NEXT_INSTRUCTOR_KEYS: frozenset[str] = frozenset(
    {
        "instructorname",
        "creatorname",
        "teachername",
        "artistname",
        "authorname",
        "lecturername",
        "lecturer",
        "mentorname",
    }
)

_NEXT_TITLE_KEYS: frozenset[str] = frozenset(
    {
        "coursetitle",
        "producttitle",
        "classtitle",
        "productname",
        "coursename",
    }
)


def _is_http_url(url: str) -> bool:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _clean_page_title(raw_title: str, site_name: str = "") -> str:
    title = _clean_whitespace(raw_title)
    if not title:
        return ""
    for pattern in _SITE_SUFFIX_PATTERNS:
        cleaned = pattern.sub("", title).strip()
        if cleaned:
            title = cleaned
    if site_name:
        escaped = re.escape(site_name.strip())
        if escaped:
            cleaned = re.sub(rf"\s*[\|\-–—·•]\s*{escaped}\s*$", "", title, flags=re.IGNORECASE).strip()
            if cleaned:
                title = cleaned
    return title


def _extract_artist_from_text(text: str) -> str:
    cleaned = _clean_whitespace(text)
    if not cleaned:
        return ""
    for pattern in _ARTIST_TEXT_PATTERNS:
        m = pattern.search(cleaned)
        if m:
            candidate = _clean_whitespace(m.group(1)).strip(" -–—|:：'\"()（）[]【】")
            if 1 <= len(candidate) <= 32:
                return candidate
    return ""


def _parse_float_price(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    m = re.search(r"\d+(?:\.\d{1,2})?", text)
    if not m:
        return None
    try:
        num = float(m.group(0))
        return num if num >= 0 else None
    except ValueError:
        return None


class _CourseMetaHTMLParser(HTMLParser):
    """輕量級 HTML 中繼資料解析器（og/twitter meta、title、h1、JSON-LD、__NEXT_DATA__）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.json_ld_blocks: list[str] = []
        self.next_data_blocks: list[str] = []

        self._in_title = False
        self._in_h1 = False
        self._h1_done = False
        self._script_mode: str = ""  # "jsonld" | "nextdata" | ""
        self._script_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag_l == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").strip().lower()
            content = attr_map.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif tag_l == "title":
            self._in_title = True
        elif tag_l == "h1" and not self._h1_done:
            self._in_h1 = True
        elif tag_l == "script":
            stype = attr_map.get("type", "").strip().lower()
            sid = attr_map.get("id", "").strip()
            if "ld+json" in stype:
                self._script_mode = "jsonld"
                self._script_buf = []
            elif sid == "__NEXT_DATA__":
                self._script_mode = "nextdata"
                self._script_buf = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title":
            self._in_title = False
        elif tag_l == "h1" and self._in_h1:
            self._in_h1 = False
            self._h1_done = True
        elif tag_l == "script" and self._script_mode:
            raw = "".join(self._script_buf).strip()
            if raw:
                if self._script_mode == "jsonld":
                    self.json_ld_blocks.append(raw)
                elif self._script_mode == "nextdata":
                    self.next_data_blocks.append(raw)
            self._script_mode = ""
            self._script_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_h1:
            self.h1_parts.append(data)
        elif self._script_mode:
            self._script_buf.append(data)


def _extract_name_field(val: object) -> str:
    if isinstance(val, str):
        return _clean_whitespace(val)
    if isinstance(val, dict):
        name = val.get("name") or val.get("alternateName") or ""
        return _clean_whitespace(str(name)) if name else ""
    if isinstance(val, list):
        for item in val:
            found = _extract_name_field(item)
            if found:
                return found
    return ""


def _extract_image_field(val: object) -> str:
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        url = val.get("url") or val.get("contentUrl") or ""
        return str(url).strip() if url else ""
    if isinstance(val, list):
        for item in val:
            found = _extract_image_field(item)
            if found:
                return found
    return ""


def _parse_json_ld_blocks(blocks: list[str]) -> dict[str, object]:
    result: dict[str, object] = {}

    def _visit(node: object) -> None:
        if isinstance(node, list):
            for elem in node:
                _visit(elem)
            return
        if not isinstance(node, dict):
            return

        if "@graph" in node:
            _visit(node["@graph"])

        raw_type = node.get("@type", "")
        types = (
            [str(t).lower() for t in raw_type]
            if isinstance(raw_type, list)
            else [str(raw_type).lower()]
        )
        is_relevant = any(
            t in ("course", "product", "creativework", "videoobject", "article", "webpage")
            for t in types
        )
        if not is_relevant:
            return

        if not result.get("title"):
            name = node.get("name") or node.get("headline")
            if isinstance(name, str) and name.strip():
                result["title"] = _clean_whitespace(name)

        if not result.get("instructor"):
            for key in ("instructor", "creator", "author", "provider"):
                if key == "provider" and "course" not in types:
                    continue
                cand = _extract_name_field(node.get(key))
                if cand:
                    result["instructor"] = cand
                    break

        if not result.get("image_url"):
            img = _extract_image_field(node.get("image") or node.get("thumbnailUrl"))
            if img:
                result["image_url"] = img

        if result.get("price_amount") is None and "offers" in node:
            offers = node["offers"]
            offer_list = offers if isinstance(offers, list) else [offers]
            for offer in offer_list:
                if isinstance(offer, dict):
                    p = _parse_float_price(offer.get("price") or offer.get("lowPrice"))
                    cur = str(offer.get("priceCurrency") or "").strip().upper()
                    if p is not None:
                        result["price_amount"] = p
                        if cur in CURRENCY_PREFIXES:
                            result["price_currency"] = cur
                        break

    for raw in blocks:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        _visit(data)

    return result


def _parse_next_data_blocks(blocks: list[str]) -> dict[str, object]:
    result: dict[str, object] = {}

    def _walk(node: object, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(node, list):
            for item in node[:20]:
                _walk(item, depth + 1)
            return
        if not isinstance(node, dict):
            return

        for key, val in node.items():
            kl = key.lower()
            if isinstance(val, str) and val.strip():
                if not result.get("instructor") and kl in _NEXT_INSTRUCTOR_KEYS:
                    cleaned = _clean_whitespace(val)
                    if 1 <= len(cleaned) <= 40:
                        result["instructor"] = cleaned
                elif not result.get("title") and kl in _NEXT_TITLE_KEYS:
                    cleaned = _clean_whitespace(val)
                    if 2 <= len(cleaned) <= 160:
                        result["title"] = cleaned
            elif isinstance(val, (dict, list)):
                if not result.get("instructor") and kl in ("instructor", "creator", "teacher", "artist", "lecturer"):
                    name = _extract_name_field(val)
                    if 1 <= len(name) <= 40:
                        result["instructor"] = name
                _walk(val, depth + 1)

    for raw in blocks:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        _walk(data, 0)

    return result


def parse_html_metadata(html_text: str, base_url: str) -> dict[str, object]:
    """純函式解析 HTML 字串，回傳標題、繪師／講師、封面圖網址與選填價格。"""
    parser = _CourseMetaHTMLParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass

    meta = parser.meta
    site_name = meta.get("og:site_name", "")
    json_ld = _parse_json_ld_blocks(parser.json_ld_blocks)
    next_data = _parse_next_data_blocks(parser.next_data_blocks)

    raw_title = (
        meta.get("og:title")
        or meta.get("twitter:title")
        or str(json_ld.get("title") or "")
        or str(next_data.get("title") or "")
        or _clean_whitespace("".join(parser.title_parts))
        or _clean_whitespace("".join(parser.h1_parts))
    )
    title = _clean_page_title(raw_title, site_name=site_name)

    parsed_url = parse_course_url(base_url)
    instructor = (
        str(json_ld.get("instructor") or "")
        or str(next_data.get("instructor") or "")
        or _clean_whitespace(meta.get("author") or meta.get("article:author") or "")
        or _extract_artist_from_text(raw_title)
        or _extract_artist_from_text(meta.get("og:description") or meta.get("description") or "")
        or parsed_url.guessed_instructor
    )
    # 若 meta author 不小心填成網域或站名本身，改用 URL 推測
    if instructor and site_name and instructor.casefold() == site_name.casefold():
        instructor = parsed_url.guessed_instructor or ""

    raw_image_url = (
        meta.get("og:image:secure_url")
        or meta.get("og:image")
        or meta.get("twitter:image")
        or meta.get("twitter:image:src")
        or str(json_ld.get("image_url") or "")
    ).strip()
    image_url = urljoin(base_url, raw_image_url) if raw_image_url else ""

    price_amount = json_ld.get("price_amount")
    price_currency = str(json_ld.get("price_currency") or "")
    if price_amount is None:
        meta_price = meta.get("product:price:amount") or meta.get("og:price:amount")
        meta_cur = (meta.get("product:price:currency") or meta.get("og:price:currency") or "").upper()
        parsed_p = _parse_float_price(meta_price)
        if parsed_p is not None:
            price_amount = parsed_p
            if meta_cur in CURRENCY_PREFIXES:
                price_currency = meta_cur

    return {
        "title": title,
        "instructor": instructor,
        "image_url": image_url,
        "price_amount": price_amount,
        "price_currency": price_currency,
    }


def _fetch_url_bytes(url: str, *, max_bytes: int, timeout: float, referer: str = "") -> tuple[bytes, str]:
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,ko;q=0.7,en;q=0.6",
    }
    if referer:
        headers["Referer"] = referer
    req = Request(url, headers=headers)
    with urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        data = resp.read(max_bytes)
        return data, charset


def download_valid_image_bytes(image_url: str, *, referer: str = "", timeout: float = 10.0) -> bytes | None:
    """下載網路圖片並以 Pillow 驗證為有效且非過小圖示的封面圖。"""
    if not _is_http_url(image_url):
        return None
    try:
        raw, _ = _fetch_url_bytes(
            image_url,
            max_bytes=_MAX_IMAGE_BYTES,
            timeout=timeout,
            referer=referer,
        )
        if not raw:
            return None
        with Image.open(io.BytesIO(raw)) as img:
            if img.width < _MIN_COVER_WIDTH or img.height < _MIN_COVER_HEIGHT:
                return None
        return raw
    except (HTTPError, URLError, TimeoutError, OSError, UnidentifiedImageError, ValueError):
        return None


def find_headless_browser() -> Path | None:
    """尋找本機 Windows 內建 Microsoft Edge 或 Google Chrome 執行檔。"""
    candidates: list[Path] = []
    pf_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    local_app = os.environ.get("LOCALAPPDATA", "")

    candidates.extend(
        [
            Path(pf_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    )
    if local_app:
        candidates.append(Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe")
        candidates.append(Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe")

    for path in candidates:
        if path.is_file():
            return path

    for exe_name in ("msedge", "chrome", "chromium"):
        found = shutil.which(exe_name)
        if found:
            return Path(found)
    return None


def capture_webpage_screenshot_bytes(url: str, *, timeout: float = 20.0) -> bytes | None:
    """以本機 Edge / Chrome 無頭模式拍攝 1280×720 網頁畫面截圖（絕不跳出黑框）。"""
    if not _is_http_url(url):
        return None
    browser = find_headless_browser()
    if browser is None:
        return None

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with tempfile.TemporaryDirectory(prefix="courseshelf_shot_") as tmpdir:
            out_png = Path(tmpdir) / "capture.png"
            user_data_dir = Path(tmpdir) / "profile"
            cmd = [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--mute-audio",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={user_data_dir}",
                "--window-size=1280,720",
                "--virtual-time-budget=3500",
                f"--screenshot={out_png}",
                url,
            ]
            subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=creationflags,
            )
            if not out_png.is_file():
                return None
            raw = out_png.read_bytes()
            if not raw:
                return None
            with Image.open(io.BytesIO(raw)) as img:
                if img.width < _MIN_COVER_WIDTH or img.height < _MIN_COVER_HEIGHT:
                    return None
            return raw
    except (subprocess.SubprocessError, OSError, UnidentifiedImageError, ValueError):
        return None


def dump_rendered_dom_via_browser(url: str, *, timeout: float = 12.0) -> str:
    """當靜態 HTTP 無法取得標題（SPA 動態網站或 403）時，以無頭瀏覽器取得渲染後 DOM。"""
    if not _is_http_url(url):
        return ""
    browser = find_headless_browser()
    if browser is None:
        return ""

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with tempfile.TemporaryDirectory(prefix="courseshelf_dom_") as tmpdir:
            user_data_dir = Path(tmpdir) / "profile"
            cmd = [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={user_data_dir}",
                "--virtual-time-budget=3000",
                "--dump-dom",
                url,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=creationflags,
            )
            if proc.stdout:
                return proc.stdout[:_MAX_HTML_BYTES].decode("utf-8", errors="replace")
    except (subprocess.SubprocessError, OSError):
        pass
    return ""


def fetch_course_web_info(
    url: str,
    *,
    force_screenshot: bool = False,
    timeout: float = 12.0,
) -> WebPageMetadata:
    """智慧雙模式抓取課程網頁標題、繪師／講師與封面圖／網頁截圖。"""
    cleaned_url = url.strip()
    if not _is_http_url(cleaned_url):
        return WebPageMetadata(url=cleaned_url, error_message="無效的網址")

    title = ""
    instructor = ""
    image_url = ""
    price_amount: float | None = None
    price_currency = ""

    # 1. 嘗試快速擷取靜態 HTML 中繼資料
    try:
        raw_html, charset = _fetch_url_bytes(cleaned_url, max_bytes=_MAX_HTML_BYTES, timeout=timeout)
        html_text = raw_html.decode(charset, errors="replace")
        parsed = parse_html_metadata(html_text, cleaned_url)
        title = str(parsed.get("title") or "")
        instructor = str(parsed.get("instructor") or "")
        image_url = str(parsed.get("image_url") or "")
        price_amount = parsed.get("price_amount")  # type: ignore[assignment]
        price_currency = str(parsed.get("price_currency") or "")
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        pass

    # 2. 若靜態 HTML 抓不到標題，嘗試以本機無頭瀏覽器補抓渲染後 DOM
    if not title:
        rendered_html = dump_rendered_dom_via_browser(cleaned_url, timeout=min(timeout, 12.0))
        if rendered_html:
            parsed = parse_html_metadata(rendered_html, cleaned_url)
            title = str(parsed.get("title") or "")
            if not instructor:
                instructor = str(parsed.get("instructor") or "")
            if not image_url:
                image_url = str(parsed.get("image_url") or "")
            if price_amount is None:
                price_amount = parsed.get("price_amount")  # type: ignore[assignment]
                price_currency = str(parsed.get("price_currency") or "")

    if not instructor:
        instructor = parse_course_url(cleaned_url).guessed_instructor

    # 3. 決定封面圖片（智慧雙模式：預設優先抓官方高清 og:image，抓不到或強制模式則拍網頁截圖）
    image_bytes: bytes | None = None
    image_source = ""

    if force_screenshot:
        image_bytes = capture_webpage_screenshot_bytes(cleaned_url, timeout=max(timeout, 18.0))
        if image_bytes is not None:
            image_source = "screenshot"
    else:
        if image_url:
            image_bytes = download_valid_image_bytes(
                image_url,
                referer=cleaned_url,
                timeout=min(timeout, 10.0),
            )
            if image_bytes is not None:
                image_source = "og_image"

        if image_bytes is None:
            image_bytes = capture_webpage_screenshot_bytes(cleaned_url, timeout=max(timeout, 18.0))
            if image_bytes is not None:
                image_source = "screenshot"

    return WebPageMetadata(
        url=cleaned_url,
        title=title,
        instructor=instructor,
        image_bytes=image_bytes,
        image_source=image_source,
        price_amount=price_amount,
        price_currency=price_currency,
    )
