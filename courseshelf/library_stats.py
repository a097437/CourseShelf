"""資料庫統計的計算；只讀課程資料，不碰資料庫與介面。"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from courseshelf.models import Course, DownloadStatus, WatchStatus, format_iso_to_local

NOT_SET = ""  # 沒有填寫


@dataclass(frozen=True)
class SpendingYears:
    currency: str
    total: float
    by_year: list[tuple[str, float]]  # 由新到舊，沒有日期的放最後


@dataclass(frozen=True)
class LibraryStats:
    total: int = 0
    owned: int = 0
    wishlist: int = 0
    finished: int = 0
    average_rating: float | None = None
    download: list[tuple[str, int]] = field(default_factory=list)
    watch: list[tuple[str, int]] = field(default_factory=list)
    ratings: list[tuple[int, int]] = field(default_factory=list)  # 5 → 1，最後是未評分
    added_years: list[tuple[str, int]] = field(default_factory=list)
    instructors: list[tuple[str, int]] = field(default_factory=list)
    tags: list[tuple[str, int]] = field(default_factory=list)
    channels: list[tuple[str, int]] = field(default_factory=list)
    spending: list[SpendingYears] = field(default_factory=list)
    scanned: int = 0
    file_bytes: int = 0
    videos: int = 0
    media: list[tuple[str, int]] = field(default_factory=list)  # 歸檔位置, 位元組


def _named_counts(names: Iterable[str], limit: int | None = None) -> list[tuple[str, int]]:
    """統計名稱出現次數，不分大小寫；數量相同時依名稱排序。"""
    counts: Counter[str] = Counter()
    shown: dict[str, str] = {}
    for name in names:
        key = name.strip().casefold()
        shown.setdefault(key, name.strip())
        counts[key] += 1
    ordered = sorted(counts.items(), key=lambda pair: (pair[0] == "", -pair[1], pair[0]))
    return [(shown[key], count) for key, count in ordered][:limit]


def collect_stats(courses: Iterable[Course], *, top: int = 10) -> LibraryStats:
    items = list(courses)
    owned = [c for c in items if not c.is_wishlist]
    rated = [c.rating for c in items if c.rating]
    download, watch = Counter(c.download_status for c in items), Counter(c.watch_status for c in items)
    ratings = Counter(c.rating for c in items)
    years = Counter(format_iso_to_local(c.created_at)[:4] for c in items if c.created_at)

    money: dict[str, Counter[str]] = {}
    for c in owned:
        if c.price_amount:
            money.setdefault(c.price_currency, Counter())[c.purchase_date[:4]] += c.price_amount
    spending = [
        SpendingYears(
            currency,
            sum(by_year.values()),
            sorted(by_year.items(), key=lambda pair: (pair[0] != NOT_SET, pair[0]), reverse=True),
        )
        for currency, by_year in money.items()
    ]
    spending.sort(key=lambda s: -sum(1 for c in owned if c.price_currency == s.currency))

    scanned = [c for c in items if c.folder_size_bytes is not None]
    media: Counter[str] = Counter()
    for c in scanned:
        media[c.archive_media_label.strip()] += c.folder_size_bytes or 0

    return LibraryStats(
        total=len(items),
        owned=len(owned),
        wishlist=len(items) - len(owned),
        finished=watch[WatchStatus.COMPLETED.value],
        average_rating=sum(rated) / len(rated) if rated else None,
        download=[(s.value, download[s.value]) for s in DownloadStatus],
        watch=[(s.value, watch[s.value]) for s in WatchStatus],
        ratings=[(n, ratings[n]) for n in (5, 4, 3, 2, 1, 0)],
        added_years=sorted(years.items(), reverse=True)[:top],
        instructors=_named_counts((c.instructor for c in items if c.instructor.strip()), top),
        tags=_named_counts((t for c in items for t in c.tags), top),
        channels=_named_counts((c.purchase_channel for c in owned), top),
        spending=spending,
        scanned=len(scanned),
        file_bytes=sum(c.folder_size_bytes or 0 for c in scanned),
        videos=sum(c.folder_video_count or 0 for c in scanned),
        media=sorted(media.items(), key=lambda pair: (pair[0] == NOT_SET, -pair[1])),
    )
