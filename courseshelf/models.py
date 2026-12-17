"""資料模型定義模組。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class SortOrder(str, Enum):
    RECENT = "recent"
    INSTRUCTOR_AZ = "instructor_az"
    TITLE = "title"


class ViewMode(str, Enum):
    GRID = "grid"
    LIST = "list"


class ThemeMode(str, Enum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


@dataclass
class CourseInput:
    """新增或更新課程時的輸入資料。"""

    title: str
    instructor: str = ""
    url: str = ""
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    image_filename: str = ""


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
class ImportResult:
    """匯入備份檔後的統計結果。"""

    mode: str
    imported_count: int
    skipped_count: int
