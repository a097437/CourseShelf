"""跨平台使用者資料路徑管理模組（使用 platformdirs）。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
import platformdirs

from courseshelf import __app_name__


def get_default_data_dir() -> Path:
    """取得各作業系統的使用者資料夾。

    - Windows: %APPDATA%\\CourseShelf (Roaming AppData)
    - macOS: ~/Library/Application Support/CourseShelf
    - Linux: ~/.local/share/CourseShelf (依 XDG 規範)

    若設定了環境變數 COURSESHELF_DATA_DIR，則優先使用該路徑（方便測試或可攜模式）。
    """
    override = os.environ.get("COURSESHELF_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return Path(platformdirs.user_data_dir(__app_name__, appauthor=False, roaming=True))


@dataclass(frozen=True)
class DataPaths:
    """集中管理應用程式所需的各項資料路徑。"""

    base_dir: Path

    @classmethod
    def create(cls, base_dir: Path | None = None) -> "DataPaths":
        target = Path(base_dir).resolve() if base_dir is not None else get_default_data_dir()
        paths = cls(base_dir=target)
        paths.ensure_dirs()
        return paths

    @property
    def db_path(self) -> Path:
        return self.base_dir / "courses.db"

    @property
    def images_dir(self) -> Path:
        return self.base_dir / "images"

    @property
    def thumbs_dir(self) -> Path:
        return self.images_dir / "thumbs"

    @property
    def backups_dir(self) -> Path:
        return self.base_dir / "backups"

    @property
    def settings_path(self) -> Path:
        return self.base_dir / "settings.json"

    @property
    def log_path(self) -> Path:
        return self.base_dir / "courseshelf.log"

    @property
    def browser_dir(self) -> Path:
        """「找課程」的登入狀態與暫存檔：只留在這台電腦（Local），不放進會跟著帳號同步的資料夾，也不備份。"""
        if os.environ.get("COURSESHELF_DATA_DIR", "").strip() or self.base_dir != get_default_data_dir():
            return self.base_dir / "browser"
        return Path(platformdirs.user_data_dir(__app_name__, appauthor=False, roaming=False)) / "browser"

    def ensure_dirs(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)


def get_package_assets_dir() -> Path:
    """取得套件內建圖示資源目錄（相容原始碼執行與 PyInstaller 打包環境）。"""
    import sys

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "courseshelf" / "assets"
        if bundled.exists():
            return bundled
        alt_bundled = Path(meipass) / "assets"
        if alt_bundled.exists():
            return alt_bundled
    return Path(__file__).resolve().parent / "assets"
