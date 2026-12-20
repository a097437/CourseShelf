"""資料模型定義模組。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class SortOrder(str, Enum):
    RECENT = "recent"
    INSTRUCTOR_AZ = "instructor_az"
    TITLE = "title"
    PRICE_DESC = "price_desc"
    PRICE_ASC = "price_asc"


class ViewMode(str, Enum):
    GRID = "grid"
    LIST = "list"


class ThemeMode(str, Enum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


class CopyListMode(str, Enum):
    URL_AND_TITLE = "url"
    CLOUD_AND_TITLE = "cloud"


class CopyImageMode(str, Enum):
    """一鍵複製清單時，封面圖片要怎麼放進剪貼簿。"""

    NONE = "none"  # 只複製文字
    EMBED = "embed"  # 圖文一起（Word、OneNote、Gmail、Notion 等支援格式文字的地方）
    FILES = "files"  # 附上圖片檔（貼到資料夾、LINE、Discord 等會變成附件）


def normalize_copy_image_mode(value: str) -> str:
    cleaned = (value or "").strip().lower()
    valid = {item.value for item in CopyImageMode}
    return cleaned if cleaned in valid else CopyImageMode.NONE.value


class CurrencyCode(str, Enum):
    TWD = "TWD"
    CNY = "CNY"
    USD = "USD"
    JPY = "JPY"
    KRW = "KRW"


CURRENCY_PREFIXES: dict[str, str] = {
    CurrencyCode.TWD.value: "NT$",
    CurrencyCode.CNY.value: "CN¥",
    CurrencyCode.USD.value: "US$",
    CurrencyCode.JPY.value: "JP¥",
    CurrencyCode.KRW.value: "₩",
}


class DownloadStatus(str, Enum):
    NOT_DOWNLOADED = "not_downloaded"
    DOWNLOADING = "downloading"
    DOWNLOADED = "downloaded"
    ARCHIVED = "archived"


class WatchStatus(str, Enum):
    UNWATCHED = "unwatched"
    WATCHING = "watching"
    COMPLETED = "completed"


class SubtitleType(str, Enum):
    UNSET = ""
    ZH_TW = "zh_tw"
    ZH_CN = "zh_cn"
    MACHINE_ZH = "machine_zh"
    FOREIGN = "foreign"
    NONE = "none"


def normalize_currency(currency: str) -> str:
    cleaned = (currency or "").strip().upper()
    if cleaned in CURRENCY_PREFIXES:
        return cleaned
    return CurrencyCode.TWD.value


def normalize_download_status(value: str) -> str:
    cleaned = (value or "").strip().lower()
    valid = {item.value for item in DownloadStatus}
    return cleaned if cleaned in valid else DownloadStatus.NOT_DOWNLOADED.value


def normalize_watch_status(value: str) -> str:
    cleaned = (value or "").strip().lower()
    valid = {item.value for item in WatchStatus}
    return cleaned if cleaned in valid else WatchStatus.UNWATCHED.value


def normalize_subtitle_type(value: str) -> str:
    cleaned = (value or "").strip().lower()
    valid = {item.value for item in SubtitleType}
    return cleaned if cleaned in valid else SubtitleType.UNSET.value


def format_price(amount: float | None, currency: str = CurrencyCode.TWD.value) -> str:
    """將購買價格與幣別格式化為易讀字串（未填寫回傳空字串，0 回傳免費）。"""
    if amount is None:
        return ""
    if amount <= 0:
        return "免費"
    code = normalize_currency(currency)
    prefix = CURRENCY_PREFIXES.get(code, code)
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"{prefix} {int(rounded):,}"
    return f"{prefix} {rounded:,.2f}".rstrip("0").rstrip(".")


@dataclass
class CourseInput:
    """新增或更新課程時的輸入資料。"""

    title: str
    instructor: str = ""
    url: str = ""
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    image_filename: str = ""
    price_amount: float | None = None
    price_currency: str = CurrencyCode.TWD.value
    cloud_url: str = ""
    cloud_passcode: str = ""
    archive_password: str = ""
    download_status: str = DownloadStatus.NOT_DOWNLOADED.value
    local_folder: str = ""
    watch_status: str = WatchStatus.UNWATCHED.value
    subtitle_type: str = SubtitleType.UNSET.value
    has_assets: bool = False


@dataclass
class Course:
    """資料庫中的完整課程紀錄。"""

    id: int
    title: str
    instructor: str
    url: str
    tags: list[str]
    notes: str
    image_filename: str
    created_at: str
    updated_at: str
    price_amount: float | None = None
    price_currency: str = CurrencyCode.TWD.value
    cloud_url: str = ""
    cloud_passcode: str = ""
    archive_password: str = ""
    download_status: str = DownloadStatus.NOT_DOWNLOADED.value
    local_folder: str = ""
    watch_status: str = WatchStatus.UNWATCHED.value
    subtitle_type: str = SubtitleType.UNSET.value
    has_assets: bool = False


@dataclass(frozen=True)
class TagCount:
    """標籤與對應的課程數量。"""

    name: str
    count: int


@dataclass(frozen=True)
class ParsedUrlInfo:
    """網址解析與自動辨識結果。"""

    raw_url: str
    normalized_url: str
    is_https: bool
    site_label: str
    is_coloso: bool
    guessed_instructor: str


@dataclass(frozen=True)
class ParsedCloudShare:
    """百度網盤、Google 雲端等分享文字與連結的解析結果。"""

    cloud_url: str
    normalized_cloud_url: str
    provider_label: str
    passcode: str
    archive_password: str


@dataclass(frozen=True)
class WebPageMetadata:
    """自動擷取課程網頁的標題、繪師／講師、分類、字幕素材與封面／截圖結果。"""

    url: str
    title: str = ""
    instructor: str = ""
    image_bytes: bytes | None = None
    image_source: str = ""  # "og_image" | "screenshot" | ""
    price_amount: float | None = None
    price_currency: str = ""
    tags: tuple[str, ...] = ()
    subtitle_type: str = ""
    has_assets: bool | None = None
    error_message: str = ""


@dataclass(frozen=True)
class ImageOcrResult:
    """從課程圖片／截圖離線 OCR 辨識出的欄位與原始文字。"""

    title: str = ""
    instructor: str = ""
    tags: tuple[str, ...] = ()
    price_amount: float | None = None
    price_currency: str = ""
    has_assets: bool | None = None
    raw_text: str = ""
    error_message: str = ""


@dataclass(frozen=True)
class ImportResult:
    """匯入備份檔後的統計結果。"""

    mode: str
    imported_count: int
    skipped_count: int


@dataclass(frozen=True)
class UpdateCheckResult:
    """GitHub Releases 最新版本檢查結果。"""

    current_version: str
    latest_version: str = ""
    has_update: bool = False
    release_url: str = ""
    installer_url: str = ""
    installer_name: str = ""
    installer_size: int = 0
    installer_sha256: str = ""
    release_notes: str = ""
    published_at: str = ""
    error_message: str = ""
