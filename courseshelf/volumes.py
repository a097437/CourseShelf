"""Windows 磁碟區資訊：記錄外接硬碟的序號／名稱與相對路徑，磁碟代號變了也能找回資料夾。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path, PureWindowsPath
import sys
import string


@dataclass(frozen=True)
class VolumeInfo:
    root: str  # 例如 "E:\\"
    serial: str  # 8 位大寫十六進位，例如 "A1B2C3D4"
    label: str  # 磁碟區名稱，例如 "COURSES01"


class LocateStatus(str, Enum):
    OK = "ok"  # 原路徑還在
    RELOCATED = "relocated"  # 同一顆硬碟換了代號，已找到新路徑
    DRIVE_OFFLINE = "drive_offline"  # 有記錄硬碟序號，但目前沒接上
    MISSING = "missing"  # 找不到（硬碟在但資料夾不見，或沒有記錄序號）


@dataclass(frozen=True)
class LocateResult:
    status: LocateStatus
    path: str = ""
    volume_label: str = ""


def _is_windows() -> bool:
    return sys.platform == "win32"


def _format_serial(value: int) -> str:
    return f"{value & 0xFFFFFFFF:08X}"


def get_volume_info(path: str | Path) -> VolumeInfo | None:
    """回傳路徑所在磁碟區的根目錄、序號與名稱；非 Windows 或讀不到時回傳 None。"""
    if not _is_windows():
        return None
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buf = ctypes.create_unicode_buffer(1024)
    if not kernel32.GetVolumePathNameW(str(path), buf, len(buf)):
        return None
    root = buf.value
    name_buf = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD()
    max_comp = wintypes.DWORD()
    flags = wintypes.DWORD()
    fs_buf = ctypes.create_unicode_buffer(261)
    old_mode = kernel32.SetErrorMode(0x0001)  # SEM_FAILCRITICALERRORS：沒插光碟時不要跳系統對話框
    try:
        ok = kernel32.GetVolumeInformationW(
            root,
            name_buf,
            len(name_buf),
            ctypes.byref(serial),
            ctypes.byref(max_comp),
            ctypes.byref(flags),
            fs_buf,
            len(fs_buf),
        )
    finally:
        kernel32.SetErrorMode(old_mode)
    if not ok:
        return None
    return VolumeInfo(root=root, serial=_format_serial(serial.value), label=name_buf.value)


def list_volumes() -> list[VolumeInfo]:
    """目前接上的所有磁碟機（A–Z）。"""
    if not _is_windows():
        return []
    import ctypes

    mask = ctypes.windll.kernel32.GetLogicalDrives()
    result: list[VolumeInfo] = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            info = get_volume_info(f"{letter}:\\")
            if info is not None:
                result.append(info)
    return result


def relative_to_volume(path: str | Path, volume: VolumeInfo) -> str:
    """資料夾相對於磁碟區根目錄的路徑（以 / 分隔，方便跨機器比對）。"""
    p = PureWindowsPath(os.path.abspath(str(path)))
    root = PureWindowsPath(volume.root)
    try:
        rel = p.relative_to(root)
    except ValueError:
        return ""
    return rel.as_posix().strip("/")


def describe_folder_volume(path: str | Path) -> tuple[str, str, str] | None:
    """（序號, 名稱, 相對路徑）；資料夾不存在或讀不到磁碟區時回傳 None。"""
    if not str(path).strip() or not Path(path).is_dir():
        return None
    info = get_volume_info(path)
    if info is None:
        return None
    return info.serial, info.label, relative_to_volume(path, info)


def locate_folder(
    local_folder: str,
    volume_serial: str,
    relative_path: str,
    *,
    volume_label: str = "",
    volumes: list[VolumeInfo] | None = None,
) -> LocateResult:
    """找出課程資料夾目前的位置。

    1. 原路徑存在 → OK
    2. 有記錄硬碟序號：在目前接上的磁碟區中找相同序號，組回「新代號 + 相對路徑」→ RELOCATED
    3. 相同序號的硬碟沒接上 → DRIVE_OFFLINE（提醒接上哪顆硬碟）
    """
    folder = (local_folder or "").strip()
    if folder and Path(folder).is_dir():
        return LocateResult(LocateStatus.OK, folder, volume_label)
    serial = (volume_serial or "").strip().upper()
    if not serial:
        return LocateResult(LocateStatus.MISSING, folder, volume_label)
    if volumes is None:
        volumes = list_volumes()
    for vol in volumes:
        if vol.serial.upper() != serial:
            continue
        rel = (relative_path or "").strip().strip("/\\")
        candidate = Path(vol.root) / PureWindowsPath(rel) if rel else Path(vol.root)
        if candidate.is_dir():
            return LocateResult(LocateStatus.RELOCATED, str(candidate), vol.label or volume_label)
        return LocateResult(LocateStatus.MISSING, folder, vol.label or volume_label)
    return LocateResult(LocateStatus.DRIVE_OFFLINE, folder, volume_label)
