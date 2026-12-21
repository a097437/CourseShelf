"""本機課程資料夾命名範本與重新命名（Windows 檔名安全處理）。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
import re

from courseshelf.models import Course
from courseshelf.url_parser import extract_site_label

DEFAULT_FOLDER_TEMPLATE = "{instructor} - {title}"
MAX_NAME_LENGTH = 120

# 範本可用欄位：（欄位, 說明欄位名稱）—說明文字在 i18n
TEMPLATE_FIELDS = ("instructor", "title", "platform", "channel", "purchase_date", "year", "media", "id")

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_EDGE_JUNK = " .-_·|,;"


class RenameStatus(str, Enum):
    READY = "ready"
    UNCHANGED = "unchanged"
    MISSING = "missing"  # 資料夾不存在（硬碟沒接上或路徑錯）
    CONFLICT = "conflict"  # 目標已存在，已自動加上 (2)
    NO_FOLDER = "no_folder"  # 課程沒有設定本機資料夾


@dataclass(frozen=True)
class RenamePlan:
    course_id: int
    source: str
    target: str
    status: RenameStatus

    @property
    def will_rename(self) -> bool:
        return self.status in (RenameStatus.READY, RenameStatus.CONFLICT)


def sanitize_folder_name(name: str, *, fallback: str = "Course") -> str:
    """去掉 Windows 不允許的字元、結尾的點與空白、保留字（CON、NUL…），並限制長度。"""
    cleaned = _INVALID_CHARS.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # 範本欄位空白時留下的「 - 」等連接符號
    cleaned = re.sub(r"(\s[-–·|]\s)(?:\s*[-–·|]\s)+", r"\1", cleaned)
    cleaned = cleaned.strip(_EDGE_JUNK)
    if len(cleaned) > MAX_NAME_LENGTH:
        cleaned = cleaned[:MAX_NAME_LENGTH].rstrip(_EDGE_JUNK)
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"{cleaned}_"
    return cleaned or fallback


def template_values(course: Course) -> dict[str, str]:
    purchase_date = course.purchase_date or ""
    year = purchase_date[:4] if purchase_date else (course.created_at or "")[:4]
    return {
        "instructor": course.instructor.strip(),
        "title": course.title.strip(),
        "platform": extract_site_label(course.url),
        "channel": course.purchase_channel.strip(),
        "purchase_date": purchase_date,
        "year": year,
        "media": course.archive_media_label.strip(),
        "id": str(course.id or ""),
    }


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def render_folder_name(template: str, course: Course) -> str:
    tpl = (template or "").strip() or DEFAULT_FOLDER_TEMPLATE
    try:
        raw = tpl.format_map(_SafeDict(template_values(course)))
    except (ValueError, IndexError):  # 範本括號不成對
        raw = DEFAULT_FOLDER_TEMPLATE.format_map(_SafeDict(template_values(course)))
    return sanitize_folder_name(raw, fallback=sanitize_folder_name(course.title, fallback=f"Course {course.id}"))


def plan_rename(course: Course, template: str, *, taken: set[str] | None = None) -> RenamePlan:
    """規劃單一課程的資料夾重新命名（不動任何檔案）。taken：同一批次已預定的目標路徑。"""
    cid = int(course.id or 0)
    source = course.local_folder.strip()
    if not source:
        return RenamePlan(cid, "", "", RenameStatus.NO_FOLDER)
    src = Path(source)
    if not src.is_dir():
        return RenamePlan(cid, source, "", RenameStatus.MISSING)
    new_name = render_folder_name(template, course)
    target = src.parent / new_name
    if target.name == src.name:
        return RenamePlan(cid, source, source, RenameStatus.UNCHANGED)
    # 只差大小寫：Windows 視為同一個名稱，可以直接改（apply_rename 會經過暫存名稱）
    if target.name.casefold() == src.name.casefold():
        return RenamePlan(cid, source, str(target), RenameStatus.READY)
    taken_norm = {os.path.normcase(t) for t in (taken or set())}
    status = RenameStatus.READY
    n = 2
    while target.exists() or os.path.normcase(str(target)) in taken_norm:
        status = RenameStatus.CONFLICT
        target = src.parent / f"{new_name} ({n})"
        n += 1
    return RenamePlan(cid, source, str(target), status)


def plan_renames(courses: list[Course], template: str) -> list[RenamePlan]:
    taken: set[str] = set()
    plans: list[RenamePlan] = []
    for c in courses:
        plan = plan_rename(c, template, taken=taken)
        if plan.will_rename:
            taken.add(plan.target)
        plans.append(plan)
    return plans


def apply_rename(plan: RenamePlan) -> str:
    """執行重新命名，回傳新路徑。資料夾被其他程式使用中時會丟出 OSError。"""
    if not plan.will_rename:
        return plan.source
    src = Path(plan.source)
    dst = Path(plan.target)
    if dst.exists() and dst.name.casefold() != src.name.casefold():
        raise FileExistsError(str(dst))
    if dst.name.casefold() == src.name.casefold() and dst.name != src.name:
        # Windows 只改大小寫時要經過暫存名稱
        tmp = src.with_name(src.name + ".cs-rename-tmp")
        os.rename(src, tmp)
        os.rename(tmp, dst)
    else:
        os.rename(src, dst)
    return str(dst)
