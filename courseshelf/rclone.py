"""Rclone 上傳：找執行檔、組遠端路徑與指令、解析進度輸出、解讀結束代碼。實際執行交給介面層的 QProcess。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
import re
import shutil
import subprocess

RCLONE_DOWNLOAD_URL = "https://rclone.org/downloads/"

# 背景上傳用：每秒一行精簡統計（NOTICE 等級，不加 -v 也會印出），外加 -v 記錄每個傳完的檔案
_BACKGROUND_FLAGS = ["--stats", "1s", "--stats-one-line", "--stats-log-level", "NOTICE", "-v"]
# 複製到剪貼簿、讓使用者自己在終端機執行的指令：用互動式進度
_INTERACTIVE_FLAGS = ["--progress"]


class UploadOutcome(str, Enum):
    OK = "ok"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _candidate_paths() -> list[Path]:
    out: list[Path] = []
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        out.append(Path(local) / "Microsoft" / "WinGet" / "Links" / "rclone.exe")
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            out.append(Path(base) / "rclone" / "rclone.exe")
    program_data = os.environ.get("ProgramData", "")
    if program_data:
        out.append(Path(program_data) / "chocolatey" / "bin" / "rclone.exe")
    home = Path.home()
    out.append(home / "scoop" / "shims" / "rclone.exe")
    out.append(home / "rclone" / "rclone.exe")
    return out


def detect_rclone(custom_path: str = "") -> str:
    """回傳可用的 rclone 執行檔完整路徑；找不到回傳空字串。

    依序：使用者指定的路徑（可以是檔案或所在資料夾）、PATH、winget／Program Files／Chocolatey／Scoop 常見位置。
    """
    custom = custom_path.strip().strip('"')
    if custom:
        p = Path(custom)
        if p.is_dir():
            p = p / "rclone.exe"
        if p.is_file():
            return str(p)
    found = shutil.which("rclone")
    if found:
        return str(Path(found))
    for p in _candidate_paths():
        if p.is_file():
            return str(p)
    return ""


def rclone_invocation(exe: str) -> tuple[str, list[str]]:
    """要啟動的程式與放在 rclone 參數前面的參數（測試時會換成假的 rclone 腳本）。"""
    return exe, []


# ----------------------------------------------------------------------
# 遠端路徑
# ----------------------------------------------------------------------

# 遠端名稱：英數、底線、連字號、點、加號、@、空白（不以連字號或空白開頭）。
# 至少兩個字，避免把 Windows 磁碟代號（D:）當成遠端。
_REMOTE_RE = re.compile(r"^(?P<name>[\w.+@][\w.+@ -]+):(?P<path>.*)$")


def is_valid_remote(remote: str) -> bool:
    return bool(_REMOTE_RE.match(remote.strip()))


def remote_name(remote: str) -> str:
    m = _REMOTE_RE.match(remote.strip())
    return m.group("name") if m else ""


def join_remote(base: str, folder_name: str) -> str:
    """遠端目標＋資料夾名稱，例如 gdrive:Courses/ + 講師 - 課名 → gdrive:Courses/講師 - 課名。"""
    base = base.strip()
    name = folder_name.strip().strip("/\\")
    if not name:
        return base
    if base.endswith((":", "/")):
        return base + name
    return f"{base}/{name}"


def remote_target_for(base: str, local_folder: str) -> str:
    return join_remote(base, Path(local_folder.rstrip("/\\")).name)


# ----------------------------------------------------------------------
# 指令
# ----------------------------------------------------------------------


def split_extra_args(text: str) -> list[str]:
    """把設定裡的額外參數拆成清單：以空白分隔，雙引號或單引號包住的整段算一個（不處理反斜線跳脫，方便寫 Windows 路徑）。"""
    out: list[str] = []
    buf: list[str] = []
    quote = ""
    has_token = False
    for ch in text.strip():
        if quote:
            if ch == quote:
                quote = ""
            else:
                buf.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            has_token = True
        elif ch.isspace():
            if buf or has_token:
                out.append("".join(buf))
                buf = []
                has_token = False
        else:
            buf.append(ch)
    if buf or has_token:
        out.append("".join(buf))
    return out


def build_copy_args(
    source: str,
    dest: str,
    extra_args: str | list[str] = "",
    *,
    dry_run: bool = False,
    interactive: bool = False,
) -> list[str]:
    """rclone copy 的參數（不含執行檔本身）。copy 只新增／更新檔案，不會刪除遠端既有檔案。"""
    extra = split_extra_args(extra_args) if isinstance(extra_args, str) else list(extra_args)
    args = ["copy", str(source), dest]
    args += _INTERACTIVE_FLAGS if interactive else _BACKGROUND_FLAGS
    if dry_run and "--dry-run" not in extra and "-n" not in extra:
        args.append("--dry-run")
    args += extra
    return args


def format_command_line(exe: str, args: list[str]) -> str:
    """組成可以貼到命令提示字元或 PowerShell 執行的一行指令。

    rclone 在 PATH 上就只寫 rclone；完整路徑含空白時，PowerShell 需要 & 才能執行加引號的程式路徑。
    """
    program = "rclone"
    if exe:
        on_path = shutil.which("rclone")
        if not on_path or os.path.normcase(os.path.abspath(on_path)) != os.path.normcase(os.path.abspath(exe)):
            program = exe
    line = subprocess.list2cmdline([program, *args])
    if program != "rclone" and " " in program:
        line = "& " + line
    return line


def copy_command_for(exe: str, local_folder: str, remote_base: str, extra_args: str = "") -> str:
    dest = remote_target_for(remote_base, local_folder)
    return format_command_line(exe, build_copy_args(local_folder, dest, extra_args, interactive=True))


# ----------------------------------------------------------------------
# 輸出解析
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class RcloneStats:
    percent: int | None
    transferred: str = ""
    total: str = ""
    speed: str = ""
    eta: str = ""


_SIZE = r"[\d.]+\s*(?:[KMGTPE]i?)?B"
_STATS_RE = re.compile(rf"(?P<done>{_SIZE})\s*/\s*(?P<total>{_SIZE}),\s*(?P<pct>\d{{1,3}}%|-)")
_SPEED_RE = re.compile(rf"(?P<speed>{_SIZE}/s)")
_ETA_RE = re.compile(r"ETA\s+(?P<eta>[^\s,]+)")


def parse_stats_line(line: str) -> RcloneStats | None:
    """解析 --stats-one-line 的統計行，例如
    ``2025/01/01 10:00:00 NOTICE:   500 MiB / 1.953 GiB, 25%, 50 MiB/s, ETA 29s``。不是統計行回傳 None。"""
    m = _STATS_RE.search(line)
    if not m:
        return None
    pct_text = m.group("pct")
    percent = int(pct_text[:-1]) if pct_text.endswith("%") else None
    if percent is not None and not 0 <= percent <= 100:
        percent = None
    speed = _SPEED_RE.search(line, m.end())
    eta = _ETA_RE.search(line, m.end())
    eta_text = eta.group("eta") if eta else ""
    return RcloneStats(
        percent=percent,
        transferred=m.group("done").strip(),
        total=m.group("total").strip(),
        speed=speed.group("speed").strip() if speed else "",
        eta="" if eta_text == "-" else eta_text,
    )


# rclone 結束代碼（https://rclone.org/docs/#exit-code）
_EXIT_CODE_KEYS = {
    1: "rclone_exit_1",
    2: "rclone_exit_2",
    3: "rclone_exit_3",
    4: "rclone_exit_4",
    5: "rclone_exit_5",
    6: "rclone_exit_6",
    7: "rclone_exit_7",
    8: "rclone_exit_8",
    9: "rclone_exit_9",
}


def exit_code_key(code: int) -> str:
    """結束代碼對應的 i18n 鍵名；0 回傳空字串。"""
    if code == 0:
        return ""
    return _EXIT_CODE_KEYS.get(code, "rclone_exit_other")


def classify_exit(exit_code: int, *, crashed: bool = False, cancelled: bool = False) -> UploadOutcome:
    if cancelled:
        return UploadOutcome.CANCELLED
    if crashed or exit_code != 0:
        return UploadOutcome.FAILED
    return UploadOutcome.OK


def parse_listremotes(output: str) -> list[str]:
    """``rclone listremotes`` 的輸出（每行一個 ``name:``）轉成名稱清單。"""
    names: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        if line.endswith(":") and len(line) > 1:
            names.append(line[:-1])
    return names
