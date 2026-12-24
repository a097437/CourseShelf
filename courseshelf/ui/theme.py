"""介面配色：把 FluentQt 色票套用到 FluentQt 元件、一般 Qt 元件與自繪卡片，並支援即時切換。

顏色只有一個來源，就是 FluentQt 的色票；主題色系（`ColorFamily`）只改寫其中幾個。
`ThemeColors` 把色票對應到一般 Qt 元件的各個部位，調色盤、樣式表與自繪都讀它。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, replace
from enum import Enum
import sys
from typing import NamedTuple

import fluentqt
from fluentqt import Theme
from fluentqt.foundation import apply_theme_overrides, derive_brand_overrides, reset_theme_tokens
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from courseshelf.logging_setup import get_logger
from courseshelf.models import ColorFamily, ThemeMode, WindowMaterial
from courseshelf.ui import motion
from courseshelf.ui.cover import set_muted_covers
from courseshelf.ui.glass_plate import transparency_enabled

# ----------------------------------------------------------------------
# 主題色系
# ----------------------------------------------------------------------


class _Family(NamedTuple):
    """強調色，以及淺色的（視窗底, 內容底, 強調文字）與深色的（視窗底, 內容底）。"""

    accent: str
    light: tuple[str, str, str] | None = None
    dark: tuple[str, str] | None = None


_FAMILIES: dict[ColorFamily, _Family] = {
    # 強調色取自程式圖示，底色沿用 FluentQt 的中性灰
    ColorFamily.DEFAULT: _Family("#2855B8"),
    ColorFamily.MORANDI_BLUE: _Family("#7289A0", ("#E9EDF1", "#F9FBFC", "#475D73"), ("#1E2124", "#292D31")),
    ColorFamily.MORANDI_SAGE: _Family("#7B8C75", ("#EAEEE9", "#F9FBF9", "#50604B"), ("#1F221E", "#2A2D29")),
    ColorFamily.MORANDI_ROSE: _Family("#A47881", ("#F1EBEC", "#FCF9FA", "#764E56"), ("#242020", "#312B2C")),
    ColorFamily.MORANDI_MAUVE: _Family("#907E9B", ("#EEEBF0", "#FBFAFC", "#64536E"), ("#222023", "#2E2B30")),
    ColorFamily.MORANDI_OAT: _Family("#9A8167", ("#F0ECE8", "#FCFAF8", "#6D563D"), ("#23201D", "#2F2C28")),
}

# 莫蘭迪色系共用的狀態色：黃、綠、紅、藍的意義不變，只降低彩度，和灰調底色才協調
_MORANDI_STATUS = {
    "light": {
        "systemCaution": "#735727", "systemCautionBg": "#EFE6D7",
        "systemSuccess": "#476643", "systemSuccessBg": "#DFEBDE",
        "systemCritical": "#983830", "systemCriticalBg": "#FADFDB",
        "systemInfo": "#435F7A", "systemInfoBg": "#DCE9F6",
    },
    "dark": {
        "systemCaution": "#E0C59C", "systemCautionBg": "#3A3328",
        "systemSuccess": "#B3D4AF", "systemSuccessBg": "#2E372D",
        "systemCritical": "#F7A096", "systemCriticalBg": "#472C28",
        "systemInfo": "#AACDF0", "systemInfoBg": "#2B353F",
    },
}


# 保存流程五個階段的顏色：待下載、待解壓、待上傳、已上雲、已歸檔。
# 相鄰兩色（尤其是黃與紅）對色弱的人也分得開；改動後要重新檢查，每一段旁邊一定要有文字
_STAGES = {
    "light": ("#5B6B82", "#BF8400", "#C2384A", "#2855B8", "#1F8A5B"),
    "dark": ("#8E9DB5", "#C49318", "#D9546A", "#5C8BE8", "#35A574"),
    "contrast": ("#FFFFFF", "#FFD400", "#FF8FA0", "#4CC2FF", "#3FF23F"),
}
_MORANDI_STAGES = {
    "light": ("#6E7B8C", "#B08A3E", "#A34A55", "#4A6FAE", "#4F8A62"),
    "dark": ("#98A4B3", "#C4A05A", "#BF6A78", "#6C93CF", "#68AB79"),
}


def family_accent(family: ColorFamily) -> str:
    """色系的代表色（設定選單的色票）。"""
    return _FAMILIES[family].accent


# ----------------------------------------------------------------------
# 玻璃材質
# ----------------------------------------------------------------------


class _Tint(NamedTuple):
    """最透明時，主題色蓋住玻璃的比例；內容底疊在視窗底上面。"""

    window: float
    surface: float


# 清透玻璃會透出任何顏色。這些下限是在 Windows 11 上墊著黑、白與各種純色實測的：
# 再低的話，最差的背景會讓次要文字低於 4.5:1（tests/test_window_glass.py 會用實測值檢查）
_CLEAREST = {
    (WindowMaterial.ACRYLIC, Theme.Light): _Tint(0.40, 0.65),
    (WindowMaterial.ACRYLIC, Theme.Dark): _Tint(0.52, 0.35),
    (WindowMaterial.MICA, Theme.Light): _Tint(0.0, 0.50),
    (WindowMaterial.MICA, Theme.Dark): _Tint(0.0, 0.30),
}
_LEAST_CLEAR = 0.92
# 玻璃上的次要文字：淺色加深、深色加亮，玻璃才能更透明
_GLASS_TEXT_SECONDARY = {"light": "#3A3A3A", "dark": "#E6E6E6"}


# 玻璃底板疊在模糊畫面上的顏色（紅、綠、藍、不透明度）。後面是全黑或全白時，
# 看到的顏色不會超出系統玻璃實測的範圍（清透玻璃：淺色最暗 #898989，深色最亮 #919191），文字對比才有保證
_PLATE_TINT = {
    (WindowMaterial.ACRYLIC, Theme.Light): (255, 255, 255, 0.54),
    (WindowMaterial.ACRYLIC, Theme.Dark): (20, 20, 20, 0.47),
    (WindowMaterial.MICA, Theme.Light): (243, 243, 243, 0.80),
    (WindowMaterial.MICA, Theme.Dark): (32, 32, 32, 0.80),
}


def glass_supported() -> bool:
    """Windows 11 22H2 起才有系統提供的視窗材質。"""
    return (
        sys.platform == "win32"
        and sys.getwindowsversion().build >= 22621
        and QGuiApplication.platformName() == "windows"
    )


def set_caption_color(widget: QWidget, color: str | None) -> None:
    """指定原生標題列的顏色，讓它和視窗底色看起來是同一塊畫面。

    `None` 是不畫顏色：使用者在 Windows 開啟「標題列顯示強調色」時，強調色會蓋住玻璃的上緣。
    """
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    # Windows 11 才支援；舊版會回傳錯誤，標題列維持系統顏色
    dwmwa_caption_color, dwmwa_color_none = 35, 0xFFFFFFFE
    c = QColor(color or "")
    value = wintypes.DWORD(dwmwa_color_none if color is None else c.red() | c.green() << 8 | c.blue() << 16)
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(int(widget.winId())), dwmwa_caption_color, ctypes.byref(value), ctypes.sizeof(value)
        )
    except OSError:
        pass


def set_window_lit(widget: QWidget, lit: bool) -> None:
    """告訴 Windows 這個視窗要不要畫成使用中的樣子；不是使用中的視窗，玻璃會變成實色。"""
    if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
        wm_ncactivate = 0x0086
        ctypes.windll.user32.SendMessageW(wintypes.HWND(int(widget.winId())), wm_ncactivate, int(lit), 0)


def token_overrides(
    family: ColorFamily, material: WindowMaterial = WindowMaterial.SOLID
) -> dict[str, dict[str, str]]:
    """這個色系要改寫的 FluentQt 色票；高對比使用固定配色，不改寫。"""
    spec = _FAMILIES[family]
    overrides = derive_brand_overrides(spec.accent)
    if spec.light is not None:
        canvas, layer, text_accent = spec.light
        overrides["light"] |= _MORANDI_STATUS["light"] | {
            "textAccentPrimary": text_accent,
            "bgCanvas": canvas,
            "bgLayer": layer,
            "bgLayerAlt": _over("#80FFFFFF", canvas),
            "bgSolid": _over("#05000000", canvas),
        }
    if spec.dark is not None:
        canvas, layer = spec.dark
        overrides["dark"] |= _MORANDI_STATUS["dark"] | {
            "bgCanvas": canvas,
            "bgLayer": layer,
            "bgLayerAlt": _over("#14FFFFFF", layer),
            "bgSolid": _over("#1E000000", canvas),
        }
    if material != WindowMaterial.SOLID:
        for key, color in _GLASS_TEXT_SECONDARY.items():
            overrides[key]["textSecondary"] = color
    return overrides


def _over(top: str, base: str) -> str:
    """把半透明色疊在底色上，算出畫面上實際看到的顏色。"""
    t, b = QColor(top), QColor(base)
    a = t.alphaF()
    return QColor.fromRgbF(*(x * a + y * (1 - a) for x, y in zip(t.getRgbF()[:3], b.getRgbF()[:3]))).name()


def _alpha(color: str, opacity: float) -> str:
    c = QColor(color)
    c.setAlphaF(opacity)
    return c.name(QColor.NameFormat.HexArgb)


# ----------------------------------------------------------------------
# 一般 Qt 元件與自繪卡片的顏色
# ----------------------------------------------------------------------


class Tone(Enum):
    """狀態膠囊的語意。"""

    NEUTRAL = "neutral"
    ACCENT = "accent"
    CAUTION = "caution"
    CRITICAL = "critical"
    SUCCESS = "success"


@dataclass(frozen=True)
class ThemeColors:
    """各部位的顏色字串；`#AARRGGBB` 是半透明色，可以疊在任何底色上。"""

    theme: Theme
    # 底色
    bg_window: str
    bg_surface: str
    bg_elevated: str
    bg_card: str
    bg_card_hover: str
    bg_card_selected: str
    # 按鈕與輸入框
    control_bg: str
    control_hover: str
    control_pressed: str
    subtle_hover: str
    # 線條
    border: str
    border_control: str
    border_strong: str
    # 文字
    text_primary: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    text_accent: str
    # 強調色
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_fg: str
    accent_subtle: str
    # 選取的列與選單項目
    selection_bg: str
    selection_fg: str
    # 膠囊與狀態色
    pill_bg: str
    pill_fg: str
    warn_bg: str
    warn_fg: str
    success_bg: str
    success_fg: str
    danger_bg: str
    danger: str
    # 保存刻度還沒完成的段落
    step_rail: str
    # 保存流程五個階段的顏色
    stages: tuple[str, ...]
    # 主視窗的材質；玻璃材質時，視窗底與內容底改用這兩個半透明色
    material: WindowMaterial = WindowMaterial.SOLID
    glass_window: str = ""
    glass_surface: str = ""

    @property
    def is_dark(self) -> bool:
        return self.theme != Theme.Light

    @property
    def is_high_contrast(self) -> bool:
        return self.theme == Theme.HighContrast

    @property
    def is_glass(self) -> bool:
        return self.material != WindowMaterial.SOLID

    @property
    def plate_tint(self) -> tuple[int, int, int, float]:
        return _PLATE_TINT[self.material, self.theme]

    def with_transparency(self, percent: int) -> ThemeColors:
        """換算透明程度（0～100）的半透明底色；實色材質不變。"""
        if not self.is_glass:
            return self
        clearest = _CLEAREST[self.material, self.theme]
        window, surface = (_LEAST_CLEAR + (low - _LEAST_CLEAR) * percent / 100 for low in clearest)
        return replace(
            self,
            glass_window=_alpha(self.bg_window, window),
            glass_surface=_alpha(self.bg_surface, surface),
        )

    def tone(self, tone: Tone) -> tuple[str, str]:
        """狀態膠囊的（底色, 文字色）。"""
        return {
            Tone.NEUTRAL: (self.pill_bg, self.pill_fg),
            Tone.ACCENT: (self.accent_subtle, self.text_accent),
            Tone.CAUTION: (self.warn_bg, self.warn_fg),
            Tone.CRITICAL: (self.danger_bg, self.danger),
            Tone.SUCCESS: (self.success_bg, self.success_fg),
        }[tone]

    def solid_tone(self, tone: Tone) -> tuple[str, str]:
        """疊在封面圖上的徽章（底色, 文字色）；底色不透明，不受圖片影響。"""
        if tone == Tone.NEUTRAL:
            return self.bg_surface, self.text_primary
        if tone == Tone.ACCENT:
            return self.accent, self.accent_fg
        bg, fg = self.tone(tone)
        return fg, bg


def _builtin_tokens() -> dict[Theme, dict[str, str]]:
    """FluentQt 內建的三套色票。"""
    exported = fluentqt.export_dtcg_tokens()["color"]
    result: dict[Theme, dict[str, str]] = {}
    for theme, key in ((Theme.Light, "light"), (Theme.Dark, "dark"), (Theme.HighContrast, "contrast")):
        result[theme] = {}
        for name, token in exported[key].items():
            value = token["$value"]
            color = QColor.fromRgbF(*value["components"], value.get("alpha", 1.0))
            result[theme][name] = color.name(QColor.NameFormat.HexArgb)
    return result


_BUILTIN_TOKENS = _builtin_tokens()


def theme_colors(
    theme: Theme,
    family: ColorFamily = ColorFamily.DEFAULT,
    material: WindowMaterial = WindowMaterial.SOLID,
    transparency: int = 0,
) -> ThemeColors:
    """把 FluentQt 色票換算成一般 Qt 元件要用的顏色；高對比一律用實色。"""
    t = dict(_BUILTIN_TOKENS[theme])
    if theme == Theme.HighContrast:
        material = WindowMaterial.SOLID
    else:
        t |= token_overrides(family, material)["dark" if theme == Theme.Dark else "light"]
    key = {Theme.Light: "light", Theme.Dark: "dark"}.get(theme, "contrast")
    stages = (_STAGES if family == ColorFamily.DEFAULT or key == "contrast" else _MORANDI_STAGES)[key]
    canvas, layer = t["bgCanvas"], t["bgLayer"]
    accent = t["accentDefault"]
    # 強調色疊在底色上的淡色塊；淺色主題再淡一點，上面的灰字才夠清楚
    selected = _over(_alpha(accent, 0.14 if theme == Theme.Dark else 0.08), layer)
    colors = ThemeColors(
        theme=theme,
        bg_window=_over(canvas, canvas),
        bg_surface=_over(layer, layer),
        bg_elevated=_over(t["bgLayerOverlay"], canvas),
        bg_card=_over(layer, layer),
        bg_card_hover=_over(t["controlSecondary"], canvas),
        bg_card_selected=selected,
        control_bg=_over(t["controlDefault"], layer),
        control_hover=_over(t["controlSecondary"], layer),
        control_pressed=_over(t["controlTertiary"], layer),
        subtle_hover=t["subtleSecondary"],
        border=_over(t["strokeDivider"], layer),
        border_control=_over(t["strokeSecondary"], layer),
        border_strong=_over(t["strokeStrong"], layer),
        text_primary=_over(t["textPrimary"], layer),
        text_secondary=_over(t["textSecondary"], layer),
        # FluentQt 的第三層文字在淺色主題只有 3.2:1，要讀的字一律用到第二層
        text_muted=_over(t["textSecondary"], layer),
        text_disabled=_over(t["textDisabled"], layer),
        text_accent=_over(t["textAccentPrimary"], layer),
        accent=_over(accent, layer),
        accent_hover=_over(t["accentSecondary"], layer),
        accent_pressed=_over(t["accentTertiary"], layer),
        accent_fg=_over(t["textOnAccent"], layer),
        accent_subtle=_alpha(accent, 0.14 if theme == Theme.Dark else 0.10),
        selection_bg=_over(_alpha(accent, 0.20), layer),
        selection_fg=_over(t["textPrimary"], layer),
        pill_bg=t["subtleSecondary"],
        pill_fg=_over(t["textSecondary"], layer),
        warn_bg=_over(t["systemCautionBg"], layer),
        warn_fg=_over(t["systemCaution"], layer),
        success_bg=_over(t["systemSuccessBg"], layer),
        success_fg=_over(t["systemSuccess"], layer),
        danger_bg=_over(t["systemCriticalBg"], layer),
        danger=_over(t["systemCritical"], layer),
        step_rail=_over(_alpha(t["textPrimary"], 0.16 if theme == Theme.Dark else 0.10), layer),
        stages=stages,
        material=material,
    )
    if colors.is_high_contrast:
        # 高對比不靠底色深淺分辨狀態：選取的列整條反白，膠囊改成黑底加外框
        colors = replace(
            colors,
            bg_card_selected=colors.bg_card_hover,
            selection_bg=colors.accent,
            selection_fg=colors.accent_fg,
            text_accent=colors.accent,
            accent_subtle=colors.bg_card,
            pill_bg=colors.bg_card,
        )
    if material != WindowMaterial.SOLID:
        # 底下的顏色不固定：膠囊改用不透明底，刻度軌道改成半透明，才不會剛好和背景同色
        colors = replace(
            colors,
            accent_subtle=_over(colors.accent_subtle, layer),
            step_rail=_alpha(colors.text_primary, 0.24 if theme == Theme.Dark else 0.16),
        )
    return colors.with_transparency(transparency)


LIGHT_COLORS = theme_colors(Theme.Light)
DARK_COLORS = theme_colors(Theme.Dark)
HIGH_CONTRAST_COLORS = theme_colors(Theme.HighContrast)

# ----------------------------------------------------------------------
# 跟隨系統
# ----------------------------------------------------------------------


class _HighContrastInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("dwFlags", wintypes.DWORD),
        ("lpszDefaultScheme", wintypes.LPWSTR),
    ]


def windows_high_contrast_on() -> bool:
    """Windows 是否開啟了對比佈景主題。"""
    if sys.platform != "win32":
        return False
    info = _HighContrastInfo()
    info.cbSize = ctypes.sizeof(info)
    spi_get_high_contrast, hcf_on = 0x0042, 0x00000001
    ok = ctypes.windll.user32.SystemParametersInfoW(spi_get_high_contrast, info.cbSize, ctypes.byref(info), 0)
    return bool(ok) and bool(info.dwFlags & hcf_on)


def system_theme() -> Theme:
    """「跟隨系統」目前要用的主題。"""
    if windows_high_contrast_on():
        return Theme.HighContrast
    if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark:
        return Theme.Dark
    return Theme.Light


# ----------------------------------------------------------------------
# 套用
# ----------------------------------------------------------------------

_FIXED_THEMES = {
    ThemeMode.LIGHT: Theme.Light,
    ThemeMode.DARK: Theme.Dark,
    ThemeMode.HIGH_CONTRAST: Theme.HighContrast,
}


_current = LIGHT_COLORS


def current_colors() -> ThemeColors:
    """目前套用中的主題顏色；給沒有直接拿到 ThemeManager 的對話框使用。"""
    return _current


class ThemeManager(QObject):
    """同步 FluentQt 主題、一般 Qt 元件的調色盤與樣式表，以及自繪卡片的顏色。"""

    theme_changed = Signal(object)  # 發送更新後的 ThemeColors
    glass_changed = Signal(object)  # 只有透明程度改變，不必重新上色

    def __init__(
        self,
        app: QApplication,
        initial_mode: ThemeMode = ThemeMode.SYSTEM,
        initial_family: ColorFamily = ColorFamily.DEFAULT,
        initial_material: WindowMaterial = WindowMaterial.SOLID,
        initial_transparency: int = 0,
    ) -> None:
        super().__init__(app)
        self._app = app
        self._mode = initial_mode
        self._family = initial_family
        self._material = initial_material
        self._transparency = initial_transparency
        self._colors = LIGHT_COLORS

        if not fluentqt.initialize_resources():
            get_logger().warning("FluentQt resources failed to load; icons and fonts may be missing")
        self._app.setStyle("Fusion")
        # Qt 先發出通知才更新自己的系統調色盤，排到下一輪事件再套用才不會被蓋回去
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            self._on_system_scheme_changed, Qt.ConnectionType.QueuedConnection
        )

        self._sync_family_tokens()
        self.set_theme_mode(initial_mode)

    @property
    def mode(self) -> ThemeMode:
        return self._mode

    @property
    def family(self) -> ColorFamily:
        return self._family

    @property
    def material(self) -> WindowMaterial:
        """使用者選的材質；實際套用的看 `colors.material`，高對比或 Windows 不提供玻璃時是實色。"""
        return self._material

    @property
    def transparency(self) -> int:
        return self._transparency

    @property
    def colors(self) -> ThemeColors:
        return self._colors

    def set_theme_mode(self, mode: ThemeMode) -> None:
        self._mode = mode
        # 視窗標題列跟著 Qt 的色彩模式走，要和程式選的主題一致；「跟隨系統」則交還給 Windows
        hints = QGuiApplication.styleHints()
        if mode == ThemeMode.SYSTEM:
            hints.unsetColorScheme()
        else:
            hints.setColorScheme(Qt.ColorScheme.Light if mode == ThemeMode.LIGHT else Qt.ColorScheme.Dark)
        self._apply()

    def set_color_family(self, family: ColorFamily) -> None:
        self._family = family
        self._sync_family_tokens()
        self._apply()

    def set_material(self, material: WindowMaterial) -> None:
        self._material = material
        self._sync_family_tokens()
        self._apply()

    def set_transparency(self, percent: int) -> None:
        """拖動滑桿時會連續呼叫，只更新半透明底色。"""
        self._transparency = max(0, min(100, percent))
        global _current
        self._colors = _current = self._colors.with_transparency(self._transparency)
        self.glass_changed.emit(self._colors)

    def recheck_material(self) -> None:
        """使用者開關 Windows 的「透明效果」、進出省電模式或遠端桌面後，在玻璃與實色之間切換。"""
        if self._available_material() != self._usable_material:
            self._sync_family_tokens()
            self._apply()

    def _available_material(self) -> WindowMaterial:
        """透明效果關閉時，Windows 的玻璃是一片不透明的灰色，也沒有大圓角，直接用實色比較好看。"""
        usable = self._material != WindowMaterial.SOLID and glass_supported() and transparency_enabled()
        return self._material if usable else WindowMaterial.SOLID

    def _sync_family_tokens(self) -> None:
        self._usable_material = self._available_material()
        reset_theme_tokens()
        apply_theme_overrides(token_overrides(self._family, self._usable_material))

    def _on_system_scheme_changed(self) -> None:
        if self._mode == ThemeMode.SYSTEM and system_theme() != self._colors.theme:
            self._apply()

    def _apply(self) -> None:
        theme = system_theme() if self._mode == ThemeMode.SYSTEM else _FIXED_THEMES[self._mode]
        global _current
        self._colors = _current = theme_colors(theme, self._family, self._usable_material, self._transparency)
        set_muted_covers(self._family != ColorFamily.DEFAULT and theme != Theme.HighContrast)
        with motion.everywhere():
            fluentqt.set_theme(theme)
            self._app.setPalette(_build_palette(self._colors))
            self._app.setStyleSheet(_build_stylesheet(self._colors))
            self.theme_changed.emit(self._colors)


def _build_palette(c: ThemeColors) -> QPalette:
    """一般 Qt 元件的調色盤。

    每個角色都要指定：漏掉的會沿用 Windows 的系統配色，淺色主題就會混進深色和系統強調色。
    """
    role = QPalette.ColorRole
    pal = QPalette()
    for r, color in {
        role.Window: c.bg_window,
        role.WindowText: c.text_primary,
        role.Base: c.control_bg,
        role.AlternateBase: c.bg_elevated,
        role.Text: c.text_primary,
        role.PlaceholderText: c.text_muted,
        role.ToolTipBase: c.bg_surface,
        role.ToolTipText: c.text_primary,
        role.Button: c.bg_surface,
        role.ButtonText: c.text_primary,
        role.BrightText: c.danger,
        role.Light: c.bg_surface,
        role.Midlight: c.border,
        role.Mid: c.border_control,
        role.Dark: c.border_strong,
        role.Shadow: "#000000",
        role.Highlight: c.accent,
        role.HighlightedText: c.accent_fg,
        role.Accent: c.accent,
        role.Link: c.text_accent,
        role.LinkVisited: c.text_accent,
    }.items():
        pal.setColor(r, QColor(color))
    disabled = QPalette.ColorGroup.Disabled
    for r in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText, role.HighlightedText):
        pal.setColor(disabled, r, QColor(c.text_disabled))
    pal.setColor(disabled, role.Highlight, QColor(_over(c.pill_bg, c.bg_surface)))
    return pal


def _build_stylesheet(c: ThemeColors) -> str:
    """少數一般 Qt 元件的樣式。FluentQt 元件自己上色，不受影響（`tests/test_theme.py` 會比對）。

    「.類別」只比對同名類別，不會連繼承自它的 FluentQt 元件一起改掉；程式自己的子類別要列出名稱。
    """
    return f"""
    /* Qt 內建的右鍵選單與提示 */
    .QMenu {{
        background-color: {c.bg_surface};
        color: {c.text_primary};
        border: 1px solid {c.border_control};
        padding: 4px;
    }}
    .QMenu::item {{
        padding: 7px 26px 7px 16px;
        border-radius: 4px;
    }}
    .QMenu::item:selected {{
        background-color: {c.selection_bg};
        color: {c.selection_fg};
    }}
    .QMenu::item:disabled {{
        background-color: transparent;
        color: {c.text_disabled};
    }}
    .QMenu::separator {{
        height: 1px;
        background-color: {c.border};
        margin: 4px 8px;
    }}
    QToolTip {{
        color: {c.text_primary};
        background-color: {c.bg_surface};
        border: 1px solid {c.border_strong};
        padding: 5px;
    }}

    /* 等寬文字：指令、日誌、目錄樹 */
    .MonoText {{
        background-color: {c.control_bg};
        color: {c.text_primary};
        border: 1px solid {c.border_control};
        border-bottom: 2px solid {c.border_strong};
        border-radius: 4px;
        padding: 6px 10px;
        placeholder-text-color: {c.text_muted};
        selection-background-color: {c.accent};
        selection-color: {c.accent_fg};
    }}
    .MonoText:hover {{
        border-color: {c.border_strong};
    }}
    .MonoText:focus {{
        border-bottom-color: {c.accent};
    }}
    .MonoText:read-only {{
        background-color: {c.bg_elevated};
    }}
    .MonoText::corner {{
        background: transparent;
    }}

    /* 自動完成清單與查重結果的表頭 */
    QListView#SuggestionList {{
        background-color: {c.bg_surface};
        color: {c.text_primary};
        border: 1px solid {c.border_control};
        outline: none;
    }}
    QListView#SuggestionList::item {{
        padding: 6px 8px;
        border-radius: 4px;
    }}
    QListView#SuggestionList::item:selected, QListView#SuggestionList::item:hover {{
        background-color: {c.selection_bg};
        color: {c.selection_fg};
    }}
    QHeaderView#ResultHeader {{
        background-color: {c.bg_surface};
        border: none;
    }}
    QHeaderView#ResultHeader::section {{
        background-color: {c.bg_surface};
        color: {c.text_secondary};
        padding: 8px 12px 8px 38px;
        border: none;
        border-bottom: 1px solid {c.border};
    }}

    /* 捲軸與分隔線 */
    .QScrollBar:vertical {{
        background: transparent;
        width: 12px;
        margin: 2px;
    }}
    .QScrollBar:horizontal {{
        background: transparent;
        height: 12px;
        margin: 2px;
    }}
    .QScrollBar::handle {{
        background: {_alpha(c.border_strong, 0.55)};
        border-radius: 4px;
    }}
    .QScrollBar::handle:vertical {{
        min-height: 32px;
    }}
    .QScrollBar::handle:horizontal {{
        min-width: 32px;
    }}
    .QScrollBar::handle:hover {{
        background: {c.border_strong};
    }}
    .QScrollBar::sub-line, .QScrollBar::add-line {{
        width: 0;
        height: 0;
    }}
    .QScrollBar::sub-page, .QScrollBar::add-page {{
        background: transparent;
    }}
    .QSplitter::handle {{
        background-color: transparent;
    }}

    /* 主視窗的批次操作列與課程清單 */
    QFrame#BatchBar {{
        background-color: {c.bg_card_selected};
        border: 1px solid {c.border};
        border-radius: 4px;
    }}
    QListView#CourseListView {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    """
