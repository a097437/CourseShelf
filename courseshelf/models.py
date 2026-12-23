"""資料模型定義模組。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
import re

from courseshelf.i18n import S


class SortOrder(str, Enum):
    RECENT = "recent"
    INSTRUCTOR_AZ = "instructor_az"
    TITLE = "title"
    PRICE_DESC = "price_desc"
    PRICE_ASC = "price_asc"  # v1.8 以前的獨立選項；現在是「價格」加上升冪
    UPDATED = "updated"
    PURCHASED = "purchased"
    RATING = "rating"
    SIZE = "size"
    MANUAL = "manual"
    RANDOM = "random"


# 選這幾種排序時，預設由大到小（新到舊）
DESCENDING_SORTS: frozenset[SortOrder] = frozenset(
    {SortOrder.RECENT, SortOrder.UPDATED, SortOrder.PURCHASED, SortOrder.RATING, SortOrder.SIZE, SortOrder.PRICE_DESC}
)
# 沒有升冪、降冪可言
UNDIRECTED_SORTS: frozenset[SortOrder] = frozenset({SortOrder.MANUAL, SortOrder.RANDOM})


class ViewMode(str, Enum):
    GRID = "grid"
    LIST = "list"


class ThemeMode(str, Enum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"
    HIGH_CONTRAST = "high_contrast"


class ColorFamily(str, Enum):
    """主題色系，可搭配淺色或深色模式。"""

    DEFAULT = "default"  # 程式圖示的藍
    MORANDI_BLUE = "morandi_blue"
    MORANDI_SAGE = "morandi_sage"
    MORANDI_ROSE = "morandi_rose"
    MORANDI_MAUVE = "morandi_mauve"
    MORANDI_OAT = "morandi_oat"


class WindowMaterial(str, Enum):
    """主視窗底層的材質；半透明的兩種需要 Windows 11。"""

    SOLID = "solid"
    MICA = "mica"  # 柔和玻璃：透出桌布的色調
    ACRYLIC = "acrylic"  # 清透玻璃：透出視窗後面的畫面


class AnimationMode(str, Enum):
    """視窗、選單與面板要不要播放過場動畫。"""

    ON = "on"
    SYSTEM = "system"  # 照 Windows 的「動畫效果」
    OFF = "off"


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
    """下載 → 解壓整理 → 上傳雲端／歸檔硬碟的處理管線狀態（依流程先後排列）。"""

    NOT_DOWNLOADED = "not_downloaded"
    DOWNLOADING = "downloading"
    PENDING_EXTRACT = "pending_extract"
    PENDING_UPLOAD = "pending_upload"
    UPLOADED_CLOUD = "uploaded_cloud"
    ARCHIVED_HDD = "archived_hdd"
    DUAL_BACKUP = "dual_backup"


# v1.3 以前的舊狀態值 → 新管線狀態
LEGACY_DOWNLOAD_STATUS_MAP: dict[str, str] = {
    "downloaded": DownloadStatus.PENDING_EXTRACT.value,
    "archived": DownloadStatus.ARCHIVED_HDD.value,
}

# 已經把檔案抓下來（不論後續整理到哪一步）的狀態
DOWNLOADED_STATUSES: frozenset[str] = frozenset(
    {
        DownloadStatus.PENDING_EXTRACT.value,
        DownloadStatus.PENDING_UPLOAD.value,
        DownloadStatus.UPLOADED_CLOUD.value,
        DownloadStatus.ARCHIVED_HDD.value,
        DownloadStatus.DUAL_BACKUP.value,
    }
)
# 還在下載前段、來源連結過期就拿不到檔案的狀態
NOT_YET_DOWNLOADED_STATUSES: frozenset[str] = frozenset(
    {DownloadStatus.NOT_DOWNLOADED.value, DownloadStatus.DOWNLOADING.value}
)
# 已下載但還沒整理完的「待整理／待上傳」
PENDING_WORK_STATUSES: frozenset[str] = frozenset(
    {DownloadStatus.PENDING_EXTRACT.value, DownloadStatus.PENDING_UPLOAD.value}
)
# 已有個人雲端備份的狀態
CLOUD_ARCHIVED_STATUSES: frozenset[str] = frozenset(
    {DownloadStatus.UPLOADED_CLOUD.value, DownloadStatus.DUAL_BACKUP.value}
)


def status_after_cloud_upload(current: str) -> str:
    """上傳個人雲端完成後的新狀態：原本已歸檔硬碟則成為雙備份。"""
    current = normalize_download_status(current)
    if current in (DownloadStatus.ARCHIVED_HDD.value, DownloadStatus.DUAL_BACKUP.value):
        return DownloadStatus.DUAL_BACKUP.value
    return DownloadStatus.UPLOADED_CLOUD.value


def status_after_hdd_archive(current: str) -> str:
    """歸檔到硬碟後的新狀態：原本已上傳雲端則成為雙備份。"""
    current = normalize_download_status(current)
    if current in CLOUD_ARCHIVED_STATUSES:
        return DownloadStatus.DUAL_BACKUP.value
    return DownloadStatus.ARCHIVED_HDD.value


class Ownership(str, Enum):
    OWNED = "owned"  # 已購買
    WISHLIST = "wishlist"  # 願望清單（觀望中／待買）


class IntegrityStatus(str, Enum):
    UNKNOWN = "unknown"  # 未確認
    VERIFIED = "verified"  # 完整已驗檔
    ONGOING = "ongoing"  # 連載待補檔
    DEFECTIVE = "defective"  # 缺字幕／檔案損毀


# 需要找賣家補檔的完整性狀態
NEEDS_REFILL_STATUSES: frozenset[str] = frozenset(
    {IntegrityStatus.ONGOING.value, IntegrityStatus.DEFECTIVE.value}
)

# 來源連結在幾天內到期就提醒
EXPIRY_WARN_DAYS = 3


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
    cleaned = LEGACY_DOWNLOAD_STATUS_MAP.get(cleaned, cleaned)
    valid = {item.value for item in DownloadStatus}
    return cleaned if cleaned in valid else DownloadStatus.NOT_DOWNLOADED.value


def normalize_ownership(value: str) -> str:
    cleaned = (value or "").strip().lower()
    return cleaned if cleaned == Ownership.WISHLIST.value else Ownership.OWNED.value


def normalize_integrity_status(value: str) -> str:
    cleaned = (value or "").strip().lower()
    valid = {item.value for item in IntegrityStatus}
    return cleaned if cleaned in valid else IntegrityStatus.UNKNOWN.value


_DATE_RE = re.compile(r"^\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")


def normalize_iso_date(value: str) -> str:
    """接受 2026-12-21、2026/12/21、2026.12.21（可帶時間），回傳 YYYY-MM-DD；無效則回傳空字串。"""
    m = _DATE_RE.match(value or "")
    if not m:
        return ""
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return ""


MAX_RATING = 5
# 卡片的理想寬度（像素）；實際寬度會再撐滿整排，清單的列高依同樣的比例變化
CARD_SIZE_MIN, CARD_SIZE_DEFAULT, CARD_SIZE_MAX = 140, 204, 360
BOARD_SCALE_MIN, BOARD_SCALE_DEFAULT, BOARD_SCALE_MAX = 50, 100, 180  # 看板卡片的大小（%）；100 是五欄剛好放滿


def normalize_rating(value: object) -> int:
    """評分 1～5；0 代表未評分。"""
    try:
        return max(0, min(MAX_RATING, int(value)))  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


class ExpiryState(str, Enum):
    NONE = ""
    SOON = "soon"  # EXPIRY_WARN_DAYS 天內到期
    EXPIRED = "expired"


def link_expiry_state(
    expires_on: str,
    download_status: str,
    today: date | None = None,
    *,
    warn_days: int = EXPIRY_WARN_DAYS,
) -> ExpiryState:
    """來源連結效期提醒：只在還沒下載完成時提醒。"""
    iso = normalize_iso_date(expires_on)
    if not iso or normalize_download_status(download_status) not in NOT_YET_DOWNLOADED_STATUSES:
        return ExpiryState.NONE
    days_left = (date.fromisoformat(iso) - (today or date.today())).days
    if days_left < 0:
        return ExpiryState.EXPIRED
    if days_left <= warn_days:
        return ExpiryState.SOON
    return ExpiryState.NONE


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
        return S.price_free
    code = normalize_currency(currency)
    prefix = CURRENCY_PREFIXES.get(code, code)
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"{prefix} {int(rounded):,}"
    return f"{prefix} {rounded:,.2f}".rstrip("0").rstrip(".")


def format_iso_to_local(iso_str: str) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


def format_size_bytes(size: int | None) -> str:
    """把位元組數轉成好讀的大小（1024 進位），例如 13314398617 → 「12.4 GB」。"""
    if size is None or size < 0:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
        value /= 1024.0
    return ""


@dataclass
class CourseResource:
    """課程附加的雲端資源項目（例如：正片、筆刷素材、字幕補丁）。

    課程主欄位的 cloud_url／cloud_passcode／archive_password 是「主要來源連結」，
    這裡存放的是其他額外的資源項目。
    """

    label: str = ""
    url: str = ""
    passcode: str = ""
    archive_password: str = ""
    id: int | None = None


@dataclass(frozen=True)
class CourseSnapshot:
    """課程介紹與章節大綱的純文字快照；網頁下架後仍能查閱與搜尋。"""

    description: str = ""
    syllabus: str = ""
    source_url: str = ""
    captured_at: str = ""  # 從網頁擷取的時間；手動貼上的內容則是儲存時間

    @property
    def is_empty(self) -> bool:
        return not self.description.strip() and not self.syllabus.strip()


@dataclass
class CourseInput:
    """新增或更新課程時的輸入資料。

    v1.4 新增的欄位預設為 None：新增課程時代表使用預設值，
    更新課程時代表「保留原值」，讓只改部分欄位的呼叫端不會誤清新欄位。
    """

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
    # ---- v1.4 新增（None = 保留原值／使用預設值）----
    archive_url: str | None = None
    source_expires_on: str | None = None
    ownership: str | None = None
    purchase_channel: str | None = None
    purchase_date: str | None = None
    integrity_status: str | None = None
    archive_media_label: str | None = None
    local_volume_serial: str | None = None
    local_volume_label: str | None = None
    local_relative_path: str | None = None
    resources: list[CourseResource] | None = None
    snapshot: CourseSnapshot | None = None  # None = 保留原有快照；空白快照 = 清除
    rating: int | None = None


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
    # ---- v1.4 新增 ----
    archive_url: str = ""  # 個人雲端歸檔連結或遠端路徑（例如 gdrive:Courses/xxx）
    source_expires_on: str = ""  # 來源連結到期日 YYYY-MM-DD
    ownership: str = Ownership.OWNED.value
    purchase_channel: str = ""
    purchase_date: str = ""
    integrity_status: str = IntegrityStatus.UNKNOWN.value
    archive_media_label: str = ""  # 歸檔媒體標籤（例如 HDD-01 角色設計）
    local_volume_serial: str = ""  # 本機資料夾所在磁碟區序號（8 位十六進位）
    local_volume_label: str = ""
    local_relative_path: str = ""  # 相對磁碟區根目錄的路徑
    folder_size_bytes: int | None = None
    folder_video_count: int | None = None
    folder_has_archives: bool = False
    folder_scanned_at: str = ""
    resources: list[CourseResource] = field(default_factory=list)
    rating: int = 0  # 1～5，0 = 未評分
    manual_order: int = 0  # 手動排序的位置，0 = 還沒排過
    deleted_at: str = ""  # 移到回收桶的時間；空白 = 不在回收桶

    @property
    def is_trashed(self) -> bool:
        return bool(self.deleted_at)

    @property
    def is_wishlist(self) -> bool:
        return self.ownership == Ownership.WISHLIST.value

    def expiry_state(self, today: date | None = None) -> ExpiryState:
        if self.is_wishlist:
            return ExpiryState.NONE
        return link_expiry_state(self.source_expires_on, self.download_status, today)

    def all_source_urls(self) -> list[str]:
        """主要來源連結 + 所有額外資源連結（供撞課比對）。"""
        urls = [self.cloud_url] + [r.url for r in self.resources]
        return [u for u in urls if u.strip()]


@dataclass(frozen=True)
class FolderScanResult:
    """本機資料夾掃描結果（目錄樹快照另存）。"""

    total_bytes: int
    video_count: int
    archive_count: int
    tree_text: str
    scanned_at: str = ""


@dataclass(frozen=True)
class QuickStats:
    """側欄的統計摘要；算法和資料庫統計視窗相同，不含回收桶。"""

    total: int = 0
    owned: int = 0
    finished: int = 0
    average_rating: float | None = None
    file_bytes: int = 0
    spending: tuple[tuple[str, float], ...] = ()  # （幣別, 金額），常用的在前


@dataclass(frozen=True)
class QuickViewCounts:
    """左側「快速檢視」各項目的課程數。"""

    all: int = 0
    wishlist: int = 0
    expiring: int = 0
    pending_work: int = 0
    needs_refill: int = 0
    cloud: int = 0
    board: int = 0
    trash: int = 0


@dataclass(frozen=True)
class Folder:
    """使用者自己建立的課程資料夾；只是分類，不對應電腦裡的檔案。"""

    id: int
    name: str
    count: int = 0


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
    description: str = ""  # 課程介紹純文字
    syllabus: str = ""  # 章節大綱純文字
    is_list_page: bool = False  # 貼到的是列出很多門課的分類頁，沒有讀取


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
