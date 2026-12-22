"""資料庫健檢：遺失的資料夾、重複課程與孤兒圖片。

只做檢查與清理圖片檔，不碰資料庫與介面，可安全放在背景執行緒；
課程清單、忽略名單與圖片參照由主執行緒先讀好傳進來。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from itertools import combinations
import os
from pathlib import Path, PureWindowsPath
import re
import time
from typing import Callable, Iterable
import unicodedata
from urllib.parse import parse_qs, urlsplit

from courseshelf.dup_checker import CourseIndex, cloud_keys, normalize_name
from courseshelf.image_store import SUPPORTED_EXTENSIONS, ImageStore
from courseshelf.models import Course
from courseshelf.url_parser import normalize_url_for_compare
from courseshelf.volumes import LocateStatus, VolumeInfo, list_volumes, locate_folder

# 買前查重寧可多提醒（0.6）；健檢是整個資料庫兩兩比對，門檻要高一點才不會滿是誤報
SIMILAR_THRESHOLD = 0.8
OTHER_INSTRUCTOR_THRESHOLD = 0.9
RECENT_FILE_SECONDS = 600  # 剛建立的圖片可能屬於正在編輯、還沒存進資料庫的課程

Cancel = Callable[[], bool]
Progress = Callable[[int, int], None]


class HealthCancelled(Exception):
    """使用者中途停止檢查。"""


def _never() -> bool:
    return False


# ----------------------------------------------------------------------
# 綁定的資料夾
# ----------------------------------------------------------------------


class FolderIssueKind(str, Enum):
    MISSING = "missing"  # 磁碟機接著，但資料夾不見了
    RELOCATED = "relocated"  # 同一顆硬碟換了代號，已找到新位置
    OFFLINE = "offline"  # 磁碟機或網路位置沒接上，暫時無法驗證


@dataclass(frozen=True)
class FolderIssue:
    course: Course
    kind: FolderIssueKind
    new_path: str = ""  # RELOCATED 時的新位置
    volume_label: str = ""

    @property
    def is_problem(self) -> bool:
        """沒接上只是暫時無法驗證，不算問題。"""
        return self.kind is not FolderIssueKind.OFFLINE


def _location_reachable(folder: str) -> bool:
    """資料夾所在的磁碟機或網路分享目前是否連得到。"""
    anchor = PureWindowsPath(folder).anchor
    return not anchor or os.path.isdir(anchor)


def check_folder(
    course: Course, volumes: list[VolumeInfo], shares: dict[str, bool] | None = None
) -> FolderIssue | None:
    """`shares` 記住每個網路分享連不連得到；連不上的分享每次都要等很久，同一個只試一次。"""
    folder = course.local_folder.strip()
    if not folder:
        return None
    share = PureWindowsPath(folder).anchor.casefold()
    if share.startswith("\\\\"):
        known = {} if shares is None else shares
        if share not in known:
            known[share] = _location_reachable(folder)
        if not known[share]:
            return FolderIssue(course, FolderIssueKind.OFFLINE, volume_label=course.local_volume_label)
    try:
        found = locate_folder(
            folder,
            course.local_volume_serial,
            course.local_relative_path,
            volume_label=course.local_volume_label,
            volumes=volumes,
        )
    except OSError:  # 沒有權限或裝置尚未就緒，不能斷定資料夾不見了
        return FolderIssue(course, FolderIssueKind.OFFLINE, volume_label=course.local_volume_label)
    if found.status is LocateStatus.OK:
        return None
    if found.status is LocateStatus.RELOCATED:
        return FolderIssue(course, FolderIssueKind.RELOCATED, found.path, found.volume_label)
    offline = found.status is LocateStatus.DRIVE_OFFLINE or (
        # 沒有記錄硬碟序號的舊課程，改看磁碟機代號目前有沒有掛載
        not course.local_volume_serial.strip() and not _location_reachable(folder)
    )
    kind = FolderIssueKind.OFFLINE if offline else FolderIssueKind.MISSING
    return FolderIssue(course, kind, volume_label=found.volume_label)


def check_folders(
    courses: Iterable[Course],
    *,
    volumes: list[VolumeInfo] | None = None,
    progress: Progress | None = None,
    cancel_requested: Cancel = _never,
) -> list[FolderIssue]:
    bound = [c for c in courses if c.local_folder.strip()]
    mounted = list_volumes() if volumes is None else volumes
    shares: dict[str, bool] = {}
    issues: list[FolderIssue] = []
    for done, course in enumerate(bound, 1):
        if cancel_requested():
            raise HealthCancelled
        issue = check_folder(course, mounted, shares)
        if issue is not None:
            issues.append(issue)
        if progress is not None:
            progress(done, len(bound))
    order = list(FolderIssueKind)
    issues.sort(key=lambda i: (order.index(i.kind), i.course.local_folder.casefold()))
    return issues


# ----------------------------------------------------------------------
# 重複課程
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class DuplicateGroup:
    courses: tuple[Course, ...]  # 先加入的在前
    exact: bool  # True：網址或雲端連結相同；False：名稱相似
    score: float = 1.0


# 這些參數不影響是哪一門課；其他參數不同（例如 ?id=1 和 ?id=2）就是不同的課
_NEUTRAL_PARAMS = re.compile(
    r"^(?:utm_.*|fbclid|gclid|gad_.*|igshid|mc_.*|ref|ref_.*|source|from|lang|locale|hl|pwd|usp|surl|share.*|sr_.*)$", re.I
)
_CN_DIGITS = str.maketrans("一二三四五六七八九", "123456789")
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_MARK_RE = re.compile(
    r"\d+(?:\.\d+)?"
    r"|[上中下](?=[集冊册篇部卷半])"
    r"|基礎|基础|入門|入门|初階|初阶|初級|初级|中階|中阶|中級|中级|進階|进阶|高階|高阶|高級|高级"
    r"|\b(?:i{1,3}|iv|vi{0,3}|ix|basic|beginner|intermediate|advanced)\b"
)


class _Links:
    """把有關聯的課程併成一組。"""

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))

    def find(self, i: int) -> int:
        while self._parent[i] != i:
            self._parent[i] = self._parent[self._parent[i]]
            i = self._parent[i]
        return i

    def join(self, a: int, b: int) -> None:
        self._parent[self.find(b)] = self.find(a)

    def groups(self) -> list[list[int]]:
        found: dict[int, list[int]] = {}
        for i in range(len(self._parent)):
            found.setdefault(self.find(i), []).append(i)
        return [members for members in found.values() if len(members) > 1]


def _params(url: str) -> dict[str, list[str]]:
    try:
        query = parse_qs(urlsplit(url.strip()).query)
    except ValueError:
        return {}
    return {k.lower(): v for k, v in query.items() if not _NEUTRAL_PARAMS.match(k)}


def _identifies_course(key: str) -> bool:
    """只有網站首頁的連結不能代表某一門課。"""
    try:
        return key.startswith("gdrive-id:") or bool(urlsplit(key).path.strip("/"))
    except ValueError:
        return False


def _link_keys(course: Course) -> dict[str, dict[str, list[str]]]:
    keys = {f"url:{normalize_url_for_compare(course.url)}": _params(course.url)}
    for url in course.all_source_urls():
        for key in cloud_keys(url):
            keys[f"cloud:{key}"] = {} if key.startswith("gdrive-id:") else _params(url)
    return {k: params for k, params in keys.items() if _identifies_course(k.split(":", 1)[1])}


def series_marks(title: str) -> tuple[frozenset[str], frozenset[str], str]:
    """標題裡的（集數與程度, 年份, 去掉前兩者的名稱）；用來分辨同系列的不同課。"""
    text = unicodedata.normalize("NFKC", title).casefold()
    text = re.sub(r"第([一二三四五六七八九])", lambda m: "第" + m[1].translate(_CN_DIGITS), text)
    years = frozenset(_YEAR_RE.findall(text))
    text = _YEAR_RE.sub(" ", text)
    marks = frozenset(m.lstrip("0") or "0" for m in _MARK_RE.findall(text))
    return marks, years, normalize_name(re.sub(r"[第集冊册篇部卷期季章課课班版]", "", _MARK_RE.sub("", text)))


def _same_series_other_part(a: str, b: str) -> bool:
    marks_a, years_a, rest_a = series_marks(a)
    marks_b, years_b, rest_b = series_marks(b)
    if (marks_a and marks_b and marks_a != marks_b) or (years_a and years_b and years_a != years_b):
        return True
    return marks_a != marks_b and rest_a == rest_b


def find_duplicates(
    courses: Iterable[Course],
    ignored: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset(),
    *,
    progress: Progress | None = None,
    cancel_requested: Cancel = _never,
) -> list[DuplicateGroup]:
    """`ignored` 是已確認非重複的配對（編號小的在前）；一組裡全部配對都忽略了才不再列出。"""
    items = sorted(courses, key=lambda c: (c.created_at, c.id))

    def skipped(a: Course, b: Course) -> bool:
        return (min(a.id, b.id), max(a.id, b.id)) in ignored

    exact = _Links(len(items))
    by_key: dict[str, list[tuple[int, dict[str, list[str]]]]] = {}
    for i, course in enumerate(items):
        for key, params in _link_keys(course).items():
            by_key.setdefault(key, []).append((i, params))
    for members in by_key.values():
        for (i, a), (j, b) in combinations(members, 2):
            if any(a[name] != b[name] for name in a.keys() & b.keys()) or skipped(items[i], items[j]):
                continue
            exact.join(i, j)
        if cancel_requested():
            raise HealthCancelled

    similar = _Links(len(items))
    scores: dict[int, float] = {}
    pairs = CourseIndex(items).similar_pairs(
        SIMILAR_THRESHOLD, OTHER_INSTRUCTOR_THRESHOLD, progress=progress, cancel_requested=cancel_requested
    )
    for i, j, score in pairs:
        if exact.find(i) == exact.find(j) or skipped(items[i], items[j]):
            continue
        if _same_series_other_part(items[i].title, items[j].title):
            continue
        similar.join(i, j)
        for k in (i, j):
            scores[k] = max(score, scores.get(k, 0.0))
    if cancel_requested():
        raise HealthCancelled

    groups = [DuplicateGroup(tuple(items[i] for i in members), True) for members in exact.groups()]
    close = [
        DuplicateGroup(tuple(items[i] for i in members), False, max(scores[i] for i in members))
        for members in similar.groups()
    ]
    return groups + sorted(close, key=lambda g: -g.score)


# ----------------------------------------------------------------------
# 孤兒圖片
# ----------------------------------------------------------------------

# 程式存圖片時一律用 32 位十六進位的隨機檔名；其他檔名可能是使用者自己放進去的
_MANAGED_NAME_RE = re.compile(r"[0-9a-f]{32}")


class OrphanStatus(str, Enum):
    REMOVABLE = "removable"
    RECENT = "recent"  # 剛建立，可能正在編輯
    UNKNOWN = "unknown"  # 不是程式產生的檔案


@dataclass(frozen=True)
class OrphanFile:
    path: Path
    size: int
    is_thumb: bool
    status: OrphanStatus


@dataclass(frozen=True)
class CleanResult:
    removed: int = 0
    freed_bytes: int = 0
    failed: tuple[Path, ...] = ()  # 被占用或沒有權限，已略過


def image_references(courses: Iterable[Course]) -> frozenset[str]:
    """目前有課程使用的封面檔名（小寫，Windows 檔名不分大小寫）。"""
    return frozenset(Path(c.image_filename).name.casefold() for c in courses if c.image_filename.strip())


def _is_orphan(path: Path, is_thumb: bool, referenced: frozenset[str], stems: frozenset[str]) -> bool:
    return path.stem.casefold() not in stems if is_thumb else path.name.casefold() not in referenced


def find_orphan_images(
    image_store: ImageStore,
    referenced: frozenset[str],
    *,
    now: float | None = None,
    cancel_requested: Cancel = _never,
) -> list[OrphanFile]:
    stems = frozenset(Path(name).stem for name in referenced)
    current = time.time() if now is None else now
    found: list[OrphanFile] = []
    for folder, is_thumb in ((image_store.images_dir, False), (image_store.thumbs_dir, True)):
        if not folder.is_dir():
            continue
        with os.scandir(folder) as entries:
            for entry in entries:
                if cancel_requested():
                    raise HealthCancelled
                path = Path(entry.path)
                try:
                    if not entry.is_file(follow_symlinks=False) or not _is_orphan(path, is_thumb, referenced, stems):
                        continue
                    info = entry.stat(follow_symlinks=False)
                except OSError:  # 檢查途中被刪掉
                    continue
                suffixes = {".png"} if is_thumb else SUPPORTED_EXTENSIONS
                if not _MANAGED_NAME_RE.fullmatch(path.stem.lower()) or path.suffix.lower() not in suffixes:
                    status = OrphanStatus.UNKNOWN
                elif current - info.st_mtime < RECENT_FILE_SECONDS:
                    status = OrphanStatus.RECENT
                else:
                    status = OrphanStatus.REMOVABLE
                found.append(OrphanFile(path, info.st_size, is_thumb, status))
    order = list(OrphanStatus)
    found.sort(key=lambda f: (order.index(f.status), -f.size, f.path.name))
    return found


def clean_orphan_images(
    image_store: ImageStore,
    files: Iterable[OrphanFile],
    referenced: frozenset[str],
    *,
    progress: Progress | None = None,
    cancel_requested: Cancel = _never,
) -> CleanResult:
    """刪除可清理的孤兒圖片。`referenced` 要用清理前重新讀取的參照，避免刪到檢查後才用上的圖片。"""
    stems = frozenset(Path(name).stem for name in referenced)
    targets = [f for f in files if f.status is OrphanStatus.REMOVABLE]
    removed = freed = 0
    failed: list[Path] = []
    for done, item in enumerate(targets, 1):
        if cancel_requested():
            break
        folder = image_store.thumbs_dir if item.is_thumb else image_store.images_dir
        if item.path.parent == folder and _is_orphan(item.path, item.is_thumb, referenced, stems):
            try:
                item.path.unlink()
                removed += 1
                freed += item.size
            except FileNotFoundError:
                pass
            except OSError:
                failed.append(item.path)
        if progress is not None:
            progress(done, len(targets))
    return CleanResult(removed, freed, tuple(failed))


# ----------------------------------------------------------------------
# 整體報告
# ----------------------------------------------------------------------


class HealthStage(str, Enum):
    FOLDERS = "folders"
    DUPLICATES = "duplicates"
    IMAGES = "images"


@dataclass(frozen=True)
class HealthReport:
    folders: list[FolderIssue] = field(default_factory=list)
    duplicates: list[DuplicateGroup] = field(default_factory=list)
    orphans: list[OrphanFile] = field(default_factory=list)

    @property
    def folder_problems(self) -> int:
        return sum(issue.is_problem for issue in self.folders)

    @property
    def removable(self) -> list[OrphanFile]:
        return [f for f in self.orphans if f.status is OrphanStatus.REMOVABLE]

    @property
    def reclaimable_bytes(self) -> int:
        return sum(f.size for f in self.removable)

    @property
    def problem_count(self) -> int:
        return self.folder_problems + len(self.duplicates) + len(self.removable)

    # ---- 處理完一項後的報告，不必整個重新檢查 ----
    def without_folders(self, course_ids: set[int]) -> HealthReport:
        return replace(self, folders=[i for i in self.folders if i.course.id not in course_ids])

    def without_group(self, group: DuplicateGroup) -> HealthReport:
        return replace(self, duplicates=[g for g in self.duplicates if g is not group])

    def without_course(self, course_id: int) -> HealthReport:
        kept = [replace(g, courses=tuple(c for c in g.courses if c.id != course_id)) for g in self.duplicates]
        return replace(self.without_folders({course_id}), duplicates=[g for g in kept if len(g.courses) > 1])

    def with_orphans(self, orphans: list[OrphanFile]) -> HealthReport:
        return replace(self, orphans=orphans)


def run_health_check(
    courses: list[Course],
    ignored: set[tuple[int, int]],
    image_store: ImageStore,
    referenced: frozenset[str] | None = None,
    *,
    progress: Callable[[HealthStage, int, int], None] | None = None,
    cancel_requested: Cancel = _never,
) -> HealthReport:
    """依序檢查三類問題；中途取消時拋出 HealthCancelled。

    referenced 是使用中的圖片（含回收桶裡的課程），沒有提供時只看 courses。
    """

    def report(stage: HealthStage) -> Progress:
        return lambda done, total: progress(stage, done, total) if progress is not None else None

    return HealthReport(
        check_folders(courses, progress=report(HealthStage.FOLDERS), cancel_requested=cancel_requested),
        find_duplicates(courses, ignored, progress=report(HealthStage.DUPLICATES), cancel_requested=cancel_requested),
        find_orphan_images(
            image_store,
            image_references(courses) if referenced is None else referenced,
            cancel_requested=cancel_requested,
        ),
    )
