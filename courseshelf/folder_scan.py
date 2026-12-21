"""本機課程資料夾掃描：總大小、影片數、殘留壓縮檔與離線目錄樹（純 Python，可在背景執行緒執行）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Callable

from courseshelf.models import FolderScanResult

VIDEO_EXTENSIONS = frozenset(
    {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".3gp"}
)
ARCHIVE_EXTENSIONS = frozenset({".zip", ".rar", ".7z"})
# 分卷：name.7z.001 / name.zip.001 / name.r00 / name.z01
_SPLIT_VOLUME_RE = re.compile(r"\.(?:(?:7z|zip|rar)\.\d{3}|r\d{2}|z\d{2})$", re.IGNORECASE)

# 不往下走的系統資料夾
SKIP_DIR_NAMES = frozenset({"$recycle.bin", "system volume information", ".git", "__macosx"})

MAX_TREE_LINES = 4000
MAX_DEPTH = 12


class ScanCancelled(Exception):
    """使用者取消掃描。"""


def is_video_file(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in VIDEO_EXTENSIONS


def is_archive_file(name: str) -> bool:
    lower = name.lower()
    return os.path.splitext(lower)[1] in ARCHIVE_EXTENSIONS or bool(_SPLIT_VOLUME_RE.search(lower))


def _natural_key(name: str) -> list:
    """「第2課」排在「第10課」前面。"""
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", name)]


@dataclass
class _Stats:
    total_bytes: int = 0
    video_count: int = 0
    archive_count: int = 0
    entries: int = 0
    lines: int = 0
    omitted: int = 0


def scan_folder(
    folder: str | Path,
    *,
    cancel_requested: Callable[[], bool] | None = None,
    progress: Callable[[int], None] | None = None,
    max_tree_lines: int = MAX_TREE_LINES,
    max_depth: int = MAX_DEPTH,
) -> FolderScanResult:
    """遞迴掃描資料夾；不跟隨捷徑／連結，讀不到的子資料夾直接略過。

    目錄樹格式（每層縮排兩格、資料夾以 / 結尾）：
        課程名/
          01 基礎/
            01_線稿入門.mp4
    """
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    stats = _Stats()
    lines: list[str] = [f"{root.name or str(root)}/"]
    stats.lines = 1

    def check_cancel() -> None:
        if cancel_requested is not None and cancel_requested():
            raise ScanCancelled()

    def walk(path: Path, depth: int) -> None:
        check_cancel()
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError:
            return
        dirs: list[os.DirEntry] = []
        files: list[os.DirEntry] = []
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.casefold() not in SKIP_DIR_NAMES:
                        dirs.append(entry)
                else:
                    files.append(entry)
            except OSError:
                continue
        dirs.sort(key=lambda e: _natural_key(e.name))
        files.sort(key=lambda e: _natural_key(e.name))
        indent = "  " * depth
        for d in dirs:
            stats.entries += 1
            add_line(f"{indent}{d.name}/")
            if depth < max_depth:
                walk(Path(d.path), depth + 1)
        for f in files:
            stats.entries += 1
            try:
                stats.total_bytes += f.stat(follow_symlinks=False).st_size
            except OSError:
                pass
            if is_video_file(f.name):
                stats.video_count += 1
            elif is_archive_file(f.name):
                stats.archive_count += 1
            add_line(f"{indent}{f.name}")
            if progress is not None and stats.entries % 200 == 0:
                progress(stats.entries)
                check_cancel()

    def add_line(text: str) -> None:
        if stats.lines < max_tree_lines:
            lines.append(text)
            stats.lines += 1
        else:
            stats.omitted += 1

    walk(root, 1)
    if stats.omitted:
        lines.append(f"  … (+{stats.omitted})")
    if progress is not None:
        progress(stats.entries)
    return FolderScanResult(
        total_bytes=stats.total_bytes,
        video_count=stats.video_count,
        archive_count=stats.archive_count,
        tree_text="\n".join(lines) + "\n",
        scanned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def find_archives(folder: str | Path, *, recursive: bool = False) -> list[Path]:
    """列出要解壓的壓縮檔：分卷只取第一卷（.part1.rar、.7z.001、.zip 搭配 .z01 時取 .zip）。"""
    root = Path(folder)
    if not root.is_dir():
        return []
    candidates = sorted(
        (p for p in (root.rglob("*") if recursive else root.iterdir()) if p.is_file() and is_archive_file(p.name)),
        key=lambda p: _natural_key(str(p)),
    )
    first_volumes: list[Path] = []
    for p in candidates:
        lower = p.name.lower()
        m = re.search(r"\.part(\d+)\.rar$", lower)
        if m:
            if int(m.group(1)) == 1:
                first_volumes.append(p)
            continue
        m = re.search(r"\.(7z|zip|rar)\.(\d{3})$", lower)
        if m:
            if int(m.group(2)) == 1:
                first_volumes.append(p)
            continue
        if re.search(r"\.(r|z)\d{2}$", lower):
            continue  # 舊式分卷的後續卷，跟著 .rar / .zip 一起解
        first_volumes.append(p)
    return first_volumes


def archive_volume_set(first: str | Path) -> list[Path]:
    """第一卷與它的所有後續分卷（解壓完要一起清掉的檔案）。"""
    first = Path(first)
    parent, name = first.parent, first.name
    lower = name.lower()
    patterns: list[re.Pattern[str]] = []
    m = re.match(r"^(.*)\.part\d+\.rar$", lower)
    if m:
        patterns.append(re.compile(re.escape(m.group(1)) + r"\.part\d+\.rar$"))
    m = re.match(r"^(.*\.(?:7z|zip|rar))\.\d{3}$", lower)
    if m:
        patterns.append(re.compile(re.escape(m.group(1)) + r"\.\d{3}$"))
    m = re.match(r"^(.*)\.rar$", lower)
    if m and not patterns:
        patterns.append(re.compile(re.escape(m.group(1)) + r"\.r\d{2}$"))
    m = re.match(r"^(.*)\.zip$", lower)
    if m and not patterns:
        patterns.append(re.compile(re.escape(m.group(1)) + r"\.z\d{2}$"))
    result = [first]
    if patterns and parent.is_dir():
        for sibling in sorted(parent.iterdir(), key=lambda p: _natural_key(p.name)):
            if sibling == first or not sibling.is_file():
                continue
            if any(pat.fullmatch(sibling.name.lower()) for pat in patterns):
                result.append(sibling)
    return result


def archive_base_name(first: str | Path) -> str:
    """解壓到子資料夾時用的名稱：去掉 .part1.rar、.7z.001 等副檔名。"""
    name = Path(first).name
    for pattern in (r"\.part\d+\.rar$", r"\.(?:7z|zip|rar)\.\d{3}$", r"\.(?:7z|zip|rar)$"):
        stripped = re.sub(pattern, "", name, flags=re.IGNORECASE)
        if stripped != name:
            return stripped or name
    return Path(name).stem
