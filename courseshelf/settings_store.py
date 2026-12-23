"""應用程式偏好設定與視窗位置／大小持久化模組。"""

from __future__ import annotations

import configparser
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import sys

from courseshelf.i18n import DEFAULT_LANGUAGE, normalize_language
from courseshelf.models import (
    AnimationMode,
    BOARD_SCALE_DEFAULT,
    BOARD_SCALE_MAX,
    BOARD_SCALE_MIN,
    CARD_SIZE_DEFAULT,
    CARD_SIZE_MAX,
    CARD_SIZE_MIN,
    ColorFamily,
    CopyImageMode,
    SortOrder,
    ThemeMode,
    ViewMode,
    WindowMaterial,
    normalize_copy_image_mode,
)

DEFAULT_GLASS_TRANSPARENCY = 60


def _bounded(value: object, default: int, low: int = 0, high: int = 100) -> int:
    try:
        return max(low, min(high, int(value)))  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        return default


def installed_language() -> str:
    """安裝時選的語言；不是用安裝檔安裝的，就用預設語言。"""
    if not getattr(sys, "frozen", False):
        return DEFAULT_LANGUAGE
    parser = configparser.ConfigParser()
    try:
        parser.read(Path(sys.executable).with_name("install.ini"), encoding="utf-8")
        return normalize_language(parser.get("Setup", "Language", fallback=DEFAULT_LANGUAGE))
    except (OSError, UnicodeDecodeError, configparser.Error):
        return DEFAULT_LANGUAGE


@dataclass
class AppSettings:
    theme_mode: str = ThemeMode.SYSTEM.value
    color_family: str = ColorFamily.DEFAULT.value
    window_material: str = WindowMaterial.SOLID.value
    glass_transparency: int = DEFAULT_GLASS_TRANSPARENCY  # 0～100，越大越透明
    animation_mode: str = AnimationMode.ON.value
    view_mode: str = ViewMode.GRID.value
    card_size: int = CARD_SIZE_DEFAULT
    board_scale: int = BOARD_SCALE_DEFAULT
    view_names: dict[str, str] = field(default_factory=dict)  # 使用者替快速檢視取的名稱
    sort_order: str = SortOrder.RECENT.value
    sort_descending: bool | None = None  # None = 該排序的預設方向
    window_geometry_b64: str = ""
    window_maximized: bool = False
    splitter_sizes: list[int] | None = None
    auto_check_updates: bool = True
    skipped_update_version: str = ""
    last_app_version: str = ""
    guide_seen: bool = False  # 新手導覽只會自動出現一次
    copy_image_mode: str = CopyImageMode.NONE.value
    # v1.4：右側詳細面板顯示與否、左側導覽收合的區段
    drawer_visible: bool = True
    collapsed_nav_sections: list[str] | None = None
    sidebar_collapsed: bool = False
    search_outlines: bool = True  # 搜尋時一併比對課程介紹與大綱
    # v1.4 階段 3：本機資料夾工具
    folder_name_template: str = ""  # 空白＝預設範本
    extractor_path: str = ""  # 空白＝自動偵測 7-Zip／Bandizip
    extract_trash_archives: bool = False
    # v1.4 階段 4：Rclone 上傳
    rclone_path: str = ""  # 空白＝自動尋找
    rclone_remote: str = ""  # 預設遠端目標，例如 gdrive:Courses/
    rclone_extra_args: str = ""
    rclone_backfill_archive: bool = True
    # v1.4 階段 6：介面語言（zh_TW／zh_CN／en），變更後重新啟動才套用
    language: str = DEFAULT_LANGUAGE
    # 找課程：上次選的網站，以及要用 Google 翻譯顯示的網站（使用者按過「翻譯」才會記錄）
    browser_site: str = ""
    browser_translated: list[str] = field(default_factory=list)

    def get_theme_mode(self) -> ThemeMode:
        try:
            return ThemeMode(self.theme_mode)
        except ValueError:
            return ThemeMode.SYSTEM

    def get_color_family(self) -> ColorFamily:
        try:
            return ColorFamily(self.color_family)
        except ValueError:
            return ColorFamily.DEFAULT

    def get_window_material(self) -> WindowMaterial:
        try:
            return WindowMaterial(self.window_material)
        except ValueError:
            return WindowMaterial.SOLID

    def get_animation_mode(self) -> AnimationMode:
        try:
            return AnimationMode(self.animation_mode)
        except ValueError:
            return AnimationMode.ON

    def get_view_mode(self) -> ViewMode:
        try:
            return ViewMode(self.view_mode)
        except ValueError:
            return ViewMode.GRID

    def __post_init__(self) -> None:
        if self.sort_order == SortOrder.PRICE_ASC.value:  # v1.8 以前的「價格：低 → 高」
            self.sort_order, self.sort_descending = SortOrder.PRICE_DESC.value, False

    def get_sort_order(self) -> SortOrder:
        try:
            return SortOrder(self.sort_order)
        except ValueError:
            return SortOrder.RECENT

    def get_copy_image_mode(self) -> CopyImageMode:
        return CopyImageMode(normalize_copy_image_mode(self.copy_image_mode))


class SettingsStore:
    """將設定以 JSON 格式儲存於使用者資料夾內的 settings.json。"""

    def __init__(self, settings_path: Path) -> None:
        self.settings_path = Path(settings_path)

    def load(self) -> AppSettings:
        if not self.settings_path.is_file():
            return AppSettings(language=installed_language())
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppSettings()
            return AppSettings(
                theme_mode=str(raw.get("theme_mode", ThemeMode.SYSTEM.value)),
                color_family=str(raw.get("color_family", ColorFamily.DEFAULT.value)),
                window_material=str(raw.get("window_material", WindowMaterial.SOLID.value)),
                glass_transparency=_bounded(raw.get("glass_transparency"), DEFAULT_GLASS_TRANSPARENCY),
                animation_mode=str(raw.get("animation_mode", AnimationMode.ON.value)),
                view_mode=str(raw.get("view_mode", ViewMode.GRID.value)),
                card_size=_bounded(raw.get("card_size"), CARD_SIZE_DEFAULT, CARD_SIZE_MIN, CARD_SIZE_MAX),
                board_scale=_bounded(
                    raw.get("board_scale"), BOARD_SCALE_DEFAULT, BOARD_SCALE_MIN, BOARD_SCALE_MAX
                ),
                view_names=(
                    {str(k): v for k, v in raw["view_names"].items() if isinstance(v, str) and v.strip()}
                    if isinstance(raw.get("view_names"), dict)
                    else {}
                ),
                sort_order=str(raw.get("sort_order", SortOrder.RECENT.value)),
                sort_descending=raw["sort_descending"] if isinstance(raw.get("sort_descending"), bool) else None,
                window_geometry_b64=str(raw.get("window_geometry_b64", "")),
                window_maximized=bool(raw.get("window_maximized", False)),
                splitter_sizes=(
                    [int(x) for x in raw["splitter_sizes"]]
                    if isinstance(raw.get("splitter_sizes"), list)
                    else None
                ),
                auto_check_updates=bool(raw.get("auto_check_updates", True)),
                skipped_update_version=str(raw.get("skipped_update_version", "")),
                last_app_version=str(raw.get("last_app_version", "")),
                copy_image_mode=normalize_copy_image_mode(str(raw.get("copy_image_mode", ""))),
                drawer_visible=bool(raw.get("drawer_visible", True)),
                collapsed_nav_sections=(
                    [str(x) for x in raw["collapsed_nav_sections"]]
                    if isinstance(raw.get("collapsed_nav_sections"), list)
                    else None
                ),
                sidebar_collapsed=bool(raw.get("sidebar_collapsed", False)),
                guide_seen=bool(raw.get("guide_seen", False)),
                search_outlines=bool(raw.get("search_outlines", True)),
                folder_name_template=str(raw.get("folder_name_template", "")),
                extractor_path=str(raw.get("extractor_path", "")),
                extract_trash_archives=bool(raw.get("extract_trash_archives", False)),
                rclone_path=str(raw.get("rclone_path", "")),
                rclone_remote=str(raw.get("rclone_remote", "")),
                rclone_extra_args=str(raw.get("rclone_extra_args", "")),
                rclone_backfill_archive=bool(raw.get("rclone_backfill_archive", True)),
                language=normalize_language(raw.get("language", DEFAULT_LANGUAGE)),
                browser_site=str(raw.get("browser_site", "")),
                browser_translated=(
                    [str(x) for x in raw["browser_translated"] if isinstance(x, str) and x]
                    if isinstance(raw.get("browser_translated"), list)
                    else []
                ),
            )
        except (OSError, ValueError, TypeError):
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.settings_path.with_suffix(".json.tmp")
        payload = json.dumps(asdict(settings), ensure_ascii=False, indent=2)
        temp.write_text(payload, encoding="utf-8")
        temp.replace(self.settings_path)
