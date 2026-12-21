"""三款概念圖共用的示範資料（合成資料，不讀取使用者資料庫）。

全部數字都是虛構的：收藏 501 門，畫面上看得到 12 門。
狀態涵蓋：一門正在上傳（62%）、一門正在下載、一門雲端連結 3 天後到期、
一門在願望清單、其餘為一般課程。
"""

from __future__ import annotations

from dataclasses import dataclass, field

FIXTURE_ID = "courseshelf-501-demo"

# 保存流程的 5 個步驟（把 7 種下載狀態合併成使用者看得懂的 5 步）。
STEPS = ("下載", "解壓", "上傳", "歸檔", "雙備份")

# 7 種下載狀態 → (已完成步數, 中文名稱)
STAGE_INFO = {
    "not_downloaded": (0, "未下載"),
    "downloading": (0, "下載中"),
    "pending_extract": (1, "待解壓"),
    "pending_upload": (2, "待上傳"),
    "uploaded_cloud": (3, "已上雲端"),
    "archived_hdd": (4, "硬碟歸檔"),
    "dual_backup": (5, "雙重備份"),
}

# 501 門課程在 7 種狀態的分布（加總 = 468 門已購買；另有 33 門願望清單）。
STAGE_COUNTS = {
    "not_downloaded": 39,
    "downloading": 3,
    "pending_extract": 11,
    "pending_upload": 18,
    "uploaded_cloud": 96,
    "archived_hdd": 179,
    "dual_backup": 122,
}
TOTAL = 501
WISHLIST = 33
OWNED = TOTAL - WISHLIST
SPENT = "NT$ 1,284,560"
SPENT_THIS_YEAR = "NT$ 186,400"
EXPIRING = 3
MONTHLY_ADDS = [14, 22, 18, 31, 26, 19, 24, 35, 28, 41, 33, 38]
MONTHLY_SPEND = [3.1, 4.8, 2.6, 6.2, 5.0, 3.9, 4.4, 7.1, 5.5, 8.3, 6.0, 7.6]


@dataclass(frozen=True)
class Course:
    key: str
    title: str
    instructor: str
    domain: str
    price: str
    category: str
    stage: str
    watch: str
    subtitle: str
    channel: str
    bought: str
    tags: tuple[str, ...] = ()
    owned: bool = True
    expires_in_days: int | None = None
    progress: int | None = None
    size: str = ""
    videos: int = 0
    volume: str = ""
    seed: int = 0
    extra: dict = field(default_factory=dict)


COURSES: tuple[Course, ...] = (
    Course("light", "光影與色彩敘事：數位插畫完整實戰", "林語晴", "academy.example.org",
           "NT$ 3,280", "插畫", "pending_upload", "觀看中", "繁中字幕", "官方網站",
           "2026-11-08", ("插畫", "色彩學", "光影構圖"), progress=62,
           size="12.4 GB", videos=86, volume="Studio-SSD", seed=11),
    Course("stylized3d", "風格化 3D 場景建模與材質貼圖入門", "佐藤健太", "learn.example.com",
           "CN¥ 399", "3D", "dual_backup", "已看完", "簡中字幕", "Udemy",
           "2026-03-02", ("3D 建模", "場景設計"), size="21.7 GB", videos=132,
           volume="Studio-SSD", seed=23),
    Course("lineart", "日系角色線稿與厚塗上色基礎班", "陳柏翰", "courses.example.net",
           "US$ 149", "插畫", "not_downloaded", "未觀看", "機翻中文", "—",
           "—", ("角色設計", "厚塗"), owned=False, seed=5),
    Course("landscape", "風景攝影｜山海之間的構圖", "林禾", "photo.example.org",
           "NT$ 1,880", "攝影", "archived_hdd", "已看完", "繁中字幕", "Hahow",
           "2025-12-19", ("攝影", "構圖"), size="8.9 GB", videos=41,
           volume="HDD-02", seed=31),
    Course("kinetic", "動態字體與節奏設計", "Nora Lee", "motion.example.com",
           "US$ 89", "動態設計", "uploaded_cloud", "觀看中", "外語字幕", "官方網站",
           "2026-09-14", ("動態設計", "字體"), expires_in_days=3,
           size="6.2 GB", videos=38, seed=47),
    Course("blender", "用 Blender 打造微縮世界", "魏青", "learn.example.com",
           "NT$ 2,480", "3D", "pending_extract", "未觀看", "繁中字幕", "Hahow",
           "2026-12-01", ("3D 建模", "Blender"), size="18.2 GB", videos=64,
           volume="Studio-SSD", seed=53, extra={"archives": 3}),
    Course("story", "從故事到分鏡的剪輯思維", "夏夏", "film.example.net",
           "NT$ 2,680", "剪輯", "dual_backup", "已看完", "繁中字幕", "官方網站",
           "2025-08-30", ("剪輯", "分鏡"), size="14.1 GB", videos=57,
           volume="HDD-02", seed=61),
    Course("sketch", "角色速寫與造型設計", "川島", "draw.example.jp",
           "JP¥ 12,800", "插畫", "archived_hdd", "觀看中", "外語字幕", "官方網站",
           "2026-01-22", ("速寫", "角色設計"), size="9.6 GB", videos=45,
           volume="HDD-02", seed=71),
    Course("studio", "商業攝影棚燈光全攻略", "周以安", "photo.example.org",
           "NT$ 4,200", "攝影", "downloading", "未觀看", "繁中字幕", "Hahow",
           "2026-12-18", ("攝影", "燈光"), progress=48, size="16.0 GB",
           videos=72, seed=83),
    Course("ae", "After Effects 動態圖像入門", "王子豪", "motion.example.com",
           "NT$ 1,990", "動態設計", "uploaded_cloud", "已看完", "繁中字幕", "Udemy",
           "2026-05-06", ("動態設計", "AE"), size="7.3 GB", videos=49, seed=97),
    Course("watercolor", "水彩植物圖鑑繪製", "葉小舟", "art.example.tw",
           "NT$ 1,500", "水彩", "not_downloaded", "未觀看", "繁中字幕", "官方網站",
           "2026-12-20", ("水彩", "植物"), seed=101),
    Course("grading", "電影感調色：DaVinci Resolve 實務", "黃以恩", "film.example.net",
           "NT$ 3,600", "調色", "archived_hdd", "觀看中", "繁中字幕", "官方網站",
           "2026-02-11", ("調色", "剪輯"), size="11.8 GB", videos=53,
           volume="HDD-02", seed=109),
)

SELECTED = COURSES[0]

# 左側導覽：快速檢視
QUICK_VIEWS = (
    ("全部課程", TOTAL, "AllApps"),
    ("願望清單", WISHLIST, "Heart"),
    ("連結快過期", EXPIRING, "Clock"),
    ("待整理", 29, "Flag"),
    ("待補檔", 7, "Warning"),
    ("個人雲端", 96, "Cloud"),
)
LOCATIONS = (("Studio-SSD", 214), ("HDD-02", 117))
TAG_COUNTS = (("插畫", 128), ("3D 建模", 74), ("攝影", 57), ("剪輯", 61), ("動態設計", 49))

# 篩選面板（帳本概念用）
FACETS = (
    ("保存狀態", tuple((STAGE_INFO[k][1], v) for k, v in STAGE_COUNTS.items())),
    ("擁有", (("已購買", OWNED), ("願望清單", WISHLIST))),
    ("購買管道", (("官方網站", 212), ("Udemy", 143), ("Hahow", 88), ("其他", 25))),
    ("字幕", (("繁中字幕", 301), ("簡中字幕", 97), ("機翻中文", 41), ("外語字幕", 38))),
)

# 傳輸佇列（看板概念用）
TRANSFERS = (
    ("upload", "光影與色彩敘事：數位插畫完整實戰", "gdrive:課程/插畫", 62,
     "3.2 / 5.1 GB · 12.6 MB/s · 剩 2 分 30 秒"),
    ("extract", "用 Blender 打造微縮世界", "Studio-SSD", None, "3 個壓縮檔 · 18.2 GB"),
    ("upload", "AI 輔助概念設計工作流", "gdrive:課程/設計", None, "4.4 GB"),
)

HISTORY = (
    ("2026-11-08", "購買", "官方網站 · NT$ 3,280", "done"),
    ("2026-11-10", "下載完成", "86 部影片 · 12.4 GB", "done"),
    ("2026-11-10", "解壓完成", "Studio-SSD", "done"),
    ("今天", "上傳中 62%", "gdrive:課程/插畫", "active"),
    ("", "硬碟歸檔", "尚未開始", "pending"),
)
