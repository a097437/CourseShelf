"""外部解壓縮程式（7-Zip、Bandizip）偵測、指令組成與輸出解析。實際執行交給介面層的 QProcess。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
import re
import shutil
import sys


class ExtractorKind(str, Enum):
    SEVEN_ZIP = "7zip"
    BANDIZIP = "bandizip"


@dataclass(frozen=True)
class Extractor:
    kind: ExtractorKind
    exe: str

    @property
    def display_name(self) -> str:
        return "7-Zip" if self.kind == ExtractorKind.SEVEN_ZIP else "Bandizip"


class ExtractOutcome(str, Enum):
    OK = "ok"
    WRONG_PASSWORD = "wrong_password"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _registry_install_dirs() -> list[tuple[ExtractorKind, str]]:
    if sys.platform != "win32":
        return []
    import winreg

    found: list[tuple[ExtractorKind, str]] = []
    probes = (
        (ExtractorKind.SEVEN_ZIP, r"SOFTWARE\7-Zip", ("Path64", "Path")),
        (ExtractorKind.BANDIZIP, r"SOFTWARE\Bandizip", ("ProgramFolder", "InstallPath")),
    )
    for kind, key_path, values in probes:
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ | view) as key:
                        for name in values:
                            try:
                                value, _ = winreg.QueryValueEx(key, name)
                            except OSError:
                                continue
                            if value:
                                found.append((kind, str(value)))
                except OSError:
                    continue
    return found


def _exe_name(kind: ExtractorKind) -> str:
    return "7z.exe" if kind == ExtractorKind.SEVEN_ZIP else "bz.exe"


def kind_from_exe(path: str) -> ExtractorKind | None:
    name = Path(path).name.lower()
    if name in ("7z.exe", "7z", "7za.exe", "7za", "7zz", "7zz.exe"):
        return ExtractorKind.SEVEN_ZIP
    if name in ("bz.exe", "bz"):
        return ExtractorKind.BANDIZIP
    return None


def detect_extractors(*, custom_path: str = "") -> list[Extractor]:
    """依序：使用者指定的程式、登錄檔安裝位置、Program Files 預設位置、PATH。"""
    seen: set[str] = set()
    out: list[Extractor] = []

    def add(kind: ExtractorKind | None, exe: str) -> None:
        if kind is None or not exe or not Path(exe).is_file():
            return
        key = os.path.normcase(os.path.abspath(exe))
        if key not in seen:
            seen.add(key)
            out.append(Extractor(kind, str(Path(exe))))

    if custom_path.strip():
        add(kind_from_exe(custom_path.strip()), custom_path.strip())
    for kind, folder in _registry_install_dirs():
        add(kind, str(Path(folder) / _exe_name(kind)))
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            add(ExtractorKind.SEVEN_ZIP, str(Path(base) / "7-Zip" / "7z.exe"))
            add(ExtractorKind.BANDIZIP, str(Path(base) / "Bandizip" / "bz.exe"))
    for name in ("7z", "7za", "bz"):
        found = shutil.which(name)
        if found:
            add(kind_from_exe(found), found)
    return out


def build_extract_args(extractor: Extractor, archive: str | Path, dest: str | Path, password: str = "") -> list[str]:
    """解壓到 dest；已存在的同名檔案略過不覆蓋。密碼空白時也不會停下來等輸入。"""
    archive, dest = str(archive), str(dest)
    if extractor.kind == ExtractorKind.SEVEN_ZIP:
        # -bsp1：進度輸出到 stdout；-aos：略過已存在檔案；-p 一定要給，避免 7z 停下來問密碼
        return ["x", archive, f"-o{dest}", f"-p{password}", "-aos", "-y", "-bsp1", "-bb0", "-sccUTF-8"]
    # Bandizip 主控台版 bz.exe
    args = ["x", f"-o:{dest}", "-aos", "-y"]
    args.append(f"-p:{password}" if password else "-p:")
    args.append(archive)
    return args


_PERCENT_RE = re.compile(r"(\d{1,3})%")


def parse_progress(chunk: str) -> int | None:
    """從輸出片段取最後出現的百分比。"""
    matches = _PERCENT_RE.findall(chunk)
    if not matches:
        return None
    value = int(matches[-1])
    return value if 0 <= value <= 100 else None


_WRONG_PASSWORD_HINTS = (
    "wrong password",
    "can not open encrypted archive",
    "cannot open encrypted archive",
    "data error in encrypted file",
    "invalid password",
    "password is incorrect",
    "암호",  # Bandizip 韓文訊息
)


def classify_result(extractor: Extractor, exit_code: int, output: str) -> ExtractOutcome:
    lower = output.lower()
    if any(h in lower for h in _WRONG_PASSWORD_HINTS):
        return ExtractOutcome.WRONG_PASSWORD
    if exit_code == 0:
        return ExtractOutcome.OK
    if extractor.kind == ExtractorKind.SEVEN_ZIP and exit_code == 1:
        return ExtractOutcome.OK  # 7-Zip：1 代表有警告（例如略過已存在檔案）
    return ExtractOutcome.FAILED
