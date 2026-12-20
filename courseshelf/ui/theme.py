"""淺色、深色與跟隨系統主題配色管理模組。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from courseshelf.models import ThemeMode
from courseshelf.ui.icons import icon_png_path


@dataclass(frozen=True)
class ThemeColors:
    is_dark: bool
    bg_window: str
    bg_surface: str
    bg_elevated: str
    bg_card: str
    bg_card_hover: str
    bg_card_selected: str
    bg_input: str
    border: str
    border_strong: str
    border_selected: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_fg: str
    tag_bg: str
    tag_fg: str
    site_bg: str
    site_fg: str
    warn_bg: str
    warn_border: str
    warn_fg: str
    danger: str
    danger_hover: str


LIGHT_COLORS = ThemeColors(
    is_dark=False,
    bg_window="#F4F6F9",
    bg_surface="#FFFFFF",
    bg_elevated="#FAFBFD",
    bg_card="#FFFFFF",
    bg_card_hover="#F8FAFF",
    bg_card_selected="#EEF4FF",
    bg_input="#FFFFFF",
    border="#DCE1EB",
    border_strong="#C3CBD9",
    border_selected="#2E6BE6",
    text_primary="#1B2230",
    text_secondary="#4B5568",
    text_muted="#7A8599",
    accent="#2E6BE6",
    accent_hover="#2357C4",
    accent_fg="#FFFFFF",
    tag_bg="#EAF0FC",
    tag_fg="#2554B8",
    site_bg="#EEF1F6",
    site_fg="#445066",
    warn_bg="#FFF7E6",
    warn_border="#F0B849",
    warn_fg="#8A5300",
    danger="#D63B3B",
    danger_hover="#B82E2E",
)

DARK_COLORS = ThemeColors(
    is_dark=True,
    bg_window="#161920",
    bg_surface="#1E222B",
    bg_elevated="#252A35",
    bg_card="#202530",
    bg_card_hover="#272D3B",
    bg_card_selected="#24334F",
    bg_input="#181C24",
    border="#313847",
    border_strong="#414A5E",
    border_selected="#5B93FF",
    text_primary="#ECEFF5",
    text_secondary="#B2BAC9",
    text_muted="#7F8A9E",
    accent="#4C86F9",
    accent_hover="#6698FF",
    accent_fg="#FFFFFF",
    tag_bg="#293856",
    tag_fg="#99BEFF",
    site_bg="#2B3140",
    site_fg="#C2C9D6",
    warn_bg="#3A2E1A",
    warn_border="#C78F2C",
    warn_fg="#FFD584",
    danger="#E55353",
    danger_hover="#F06A6A",
)


def detect_system_dark() -> bool:
    """偵測作業系統目前是否為深色模式。"""
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorScheme"):
        scheme = hints.colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    palette = QGuiApplication.palette()
    return palette.color(QPalette.ColorRole.Window).lightness() < 128


class ThemeManager(QObject):
    """統一管理 QPalette、QSS 樣式表與自繪卡片色票，並支援即時切換。"""

    theme_changed = Signal(object)  # 發送更新後的 ThemeColors

    def __init__(self, app: QApplication, initial_mode: ThemeMode = ThemeMode.SYSTEM) -> None:
        super().__init__(app)
        self._app = app
        self._mode = initial_mode
        self._colors = LIGHT_COLORS

        self._app.setStyle("Fusion")
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._on_system_scheme_changed)

        self.set_theme_mode(initial_mode)

    @property
    def mode(self) -> ThemeMode:
        return self._mode

    @property
    def colors(self) -> ThemeColors:
        return self._colors

    def set_theme_mode(self, mode: ThemeMode) -> None:
        self._mode = mode
        use_dark = (
            True
            if mode == ThemeMode.DARK
            else False
            if mode == ThemeMode.LIGHT
            else detect_system_dark()
        )
        self._colors = DARK_COLORS if use_dark else LIGHT_COLORS
        self._apply_palette(self._colors)
        self._app.setStyleSheet(self._build_stylesheet(self._colors))
        self.theme_changed.emit(self._colors)

    def _on_system_scheme_changed(self) -> None:
        if self._mode == ThemeMode.SYSTEM:
            self.set_theme_mode(ThemeMode.SYSTEM)

    def _apply_palette(self, c: ThemeColors) -> None:
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Window, QColor(c.bg_window))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(c.text_primary))
        pal.setColor(QPalette.ColorRole.Base, QColor(c.bg_input))
        pal.setColor(QPalette.ColorRole.AlternateBase, QColor(c.bg_elevated))
        pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(c.bg_elevated))
        pal.setColor(QPalette.ColorRole.ToolTipText, QColor(c.text_primary))
        pal.setColor(QPalette.ColorRole.Text, QColor(c.text_primary))
        pal.setColor(QPalette.ColorRole.Button, QColor(c.bg_surface))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor(c.text_primary))
        pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(c.accent))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(c.accent_fg))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(c.text_muted))
        pal.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.Text,
            QColor(c.text_muted),
        )
        pal.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.ButtonText,
            QColor(c.text_muted),
        )
        self._app.setPalette(pal)

    @staticmethod
    def _build_stylesheet(c: ThemeColors) -> str:
        try:
            arrow = icon_png_path("chevron", c.text_secondary)
            arrow_off = icon_png_path("chevron", c.text_muted)
        except Exception:  # 暫存資料夾無法寫入時仍維持可用的樣式
            arrow = arrow_off = ""
        arrow_css = (
            f"""
        QComboBox::down-arrow, QDateEdit::down-arrow {{
            image: url("{arrow}");
            width: 11px;
            height: 11px;
        }}
        QComboBox::down-arrow:disabled, QDateEdit::down-arrow:disabled {{
            image: url("{arrow_off}");
        }}
        QPushButton::menu-indicator {{
            image: url("{arrow}");
            subcontrol-origin: padding;
            subcontrol-position: center right;
            width: 10px;
            height: 10px;
            right: 6px;
        }}
        QToolButton#SectionHeader {{
            qproperty-iconSize: 12px 12px;
        }}
        """
            if arrow
            else ""
        )
        return arrow_css + f"""
        QMainWindow, QDialog {{
            background-color: {c.bg_window};
            color: {c.text_primary};
        }}
        QMenuBar {{
            background-color: {c.bg_surface};
            color: {c.text_primary};
            border-bottom: 1px solid {c.border};
            padding: 2px 6px;
        }}
        QMenuBar::item {{
            padding: 5px 10px;
            border-radius: 5px;
        }}
        QMenuBar::item:selected {{
            background-color: {c.bg_card_selected};
        }}
        QMenu {{
            background-color: {c.bg_surface};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            padding: 4px;
        }}
        QMenu::item {{
            padding: 6px 24px 6px 14px;
            border-radius: 4px;
        }}
        QMenu::item:selected {{
            background-color: {c.accent};
            color: {c.accent_fg};
        }}
        QFrame#TopToolbar {{
            background-color: {c.bg_surface};
            border-bottom: 1px solid {c.border};
        }}
        QFrame#SidebarPanel {{
            background-color: {c.bg_surface};
            border-right: 1px solid {c.border};
        }}
        QFrame#CardPanel, QFrame#DetailHeaderCard {{
            background-color: {c.bg_surface};
            border: 1px solid {c.border};
            border-radius: 10px;
        }}
        QFrame#WarningBanner {{
            background-color: {c.warn_bg};
            border: 1px solid {c.warn_border};
            border-radius: 8px;
        }}
        QLabel#WarningBannerText {{
            color: {c.warn_fg};
            font-weight: 600;
        }}
        QFrame#UpdateBanner {{
            background-color: {c.tag_bg};
            border-bottom: 1px solid {c.border_selected};
        }}
        QFrame#SafetyNoteBox {{
            background-color: {c.tag_bg};
            border: 1px solid {c.border_selected};
            border-radius: 8px;
        }}
        QLabel#UpdateBannerText {{
            color: {c.tag_fg};
            font-weight: 600;
        }}
        QLabel#MutedLabel {{
            color: {c.text_muted};
        }}
        QLabel#SecondaryLabel {{
            color: {c.text_secondary};
        }}
        QLineEdit, QPlainTextEdit, QComboBox {{
            background-color: {c.bg_input};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            border-radius: 7px;
            padding: 6px 10px;
            selection-background-color: {c.accent};
            selection-color: {c.accent_fg};
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
            border: 1.5px solid {c.accent};
        }}
        QDateEdit {{
            background-color: {c.bg_input};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            border-radius: 7px;
            padding: 5px 8px;
        }}
        QDateEdit:focus {{
            border: 1.5px solid {c.accent};
        }}
        QComboBox {{
            padding-right: 26px;
        }}
        QComboBox::drop-down, QDateEdit::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: center right;
            border: none;
            width: 24px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {c.bg_surface};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            selection-background-color: {c.accent};
            selection-color: {c.accent_fg};
            outline: none;
        }}
        QPushButton[hasMenu="true"] {{
            padding-right: 24px;
        }}
        QFrame#Segmented {{
            background-color: {c.bg_window};
            border: 1px solid {c.border_strong};
            border-radius: 8px;
        }}
        QFrame#Segmented QPushButton {{
            background-color: transparent;
            border: none;
            border-radius: 6px;
            margin: 2px;
            padding: 4px 12px;
            color: {c.text_secondary};
        }}
        QFrame#Segmented QPushButton:hover {{
            background-color: {c.bg_card_hover};
            color: {c.text_primary};
        }}
        QFrame#Segmented QPushButton:checked {{
            background-color: {c.bg_surface};
            color: {c.accent};
            font-weight: 600;
            border: 1px solid {c.border};
        }}
        QPushButton#IconButton {{
            padding: 6px 8px;
        }}
        QFrame#BatchBar {{
            background-color: {c.tag_bg};
            border-bottom: 1px solid {c.border_selected};
        }}
        QLabel#BatchBarCount {{
            color: {c.tag_fg};
            font-weight: 600;
        }}
        QFrame#DetailDrawer {{
            background-color: {c.bg_surface};
            border-left: 1px solid {c.border};
        }}
        QScrollArea#DrawerScroll, QWidget#DrawerBody {{
            background-color: {c.bg_surface};
            border: none;
        }}
        QLabel#DrawerTitle {{
            color: {c.text_primary};
        }}
        QLabel#DrawerSectionTitle {{
            color: {c.text_muted};
            font-weight: 600;
            padding-top: 6px;
        }}
        QLabel#DrawerValue {{
            color: {c.text_primary};
        }}
        QLabel#DrawerWarn {{
            color: {c.warn_fg};
            background-color: {c.warn_bg};
            border: 1px solid {c.warn_border};
            border-radius: 6px;
            padding: 4px 8px;
            font-weight: 600;
        }}
        QLabel#Pill {{
            background-color: {c.site_bg};
            color: {c.site_fg};
            border-radius: 5px;
            padding: 2px 7px;
        }}
        QLabel#TagPill {{
            background-color: {c.tag_bg};
            color: {c.tag_fg};
            border-radius: 5px;
            padding: 2px 7px;
        }}
        QPushButton#DrawerLinkButton {{
            padding: 3px 8px;
            border-radius: 6px;
        }}
        QToolButton#SectionHeader {{
            background-color: transparent;
            border: none;
            color: {c.text_muted};
            font-weight: 600;
            padding: 6px 2px 4px 2px;
            text-align: left;
        }}
        QToolButton#SectionHeader:hover {{
            color: {c.text_primary};
        }}
        QListView#NavList {{
            background-color: transparent;
            border: none;
            outline: none;
        }}
        QSplitter::handle {{
            background-color: {c.border};
        }}
        QSplitter::handle:horizontal {{
            width: 1px;
        }}
        QPushButton {{
            background-color: {c.bg_surface};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            border-radius: 7px;
            padding: 6px 13px;
        }}
        QPushButton:hover {{
            background-color: {c.bg_card_hover};
            border-color: {c.border_selected};
        }}
        QPushButton:pressed {{
            background-color: {c.bg_card_selected};
        }}
        QPushButton:checked {{
            background-color: {c.bg_card_selected};
            border-color: {c.accent};
            color: {c.accent};
            font-weight: 600;
        }}
        QPushButton:disabled {{
            color: {c.text_muted};
            border-color: {c.border};
        }}
        QPushButton#PrimaryButton {{
            background-color: {c.accent};
            color: {c.accent_fg};
            border: 1px solid {c.accent};
            font-weight: 600;
        }}
        QPushButton#PrimaryButton:hover {{
            background-color: {c.accent_hover};
            border-color: {c.accent_hover};
        }}
        QPushButton#DangerButton {{
            background-color: transparent;
            color: {c.danger};
            border: 1px solid {c.danger};
        }}
        QPushButton#DangerButton:hover {{
            background-color: {c.danger};
            color: #FFFFFF;
        }}
        QListWidget#TagListWidget {{
            background-color: transparent;
            border: none;
            outline: none;
        }}
        QListWidget#TagListWidget::item {{
            padding: 7px 10px;
            margin: 2px 4px;
            border-radius: 7px;
            color: {c.text_primary};
        }}
        QListWidget#TagListWidget::item:hover {{
            background-color: {c.bg_card_hover};
        }}
        QListWidget#TagListWidget::item:selected {{
            background-color: {c.tag_bg};
            color: {c.tag_fg};
            font-weight: 600;
        }}
        QListView#CourseListView {{
            background-color: {c.bg_window};
            border: none;
            outline: none;
        }}
        QGroupBox {{
            border: 1px solid {c.border};
            border-radius: 8px;
            margin-top: 12px;
            padding-top: 10px;
            font-weight: 600;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 6px;
        }}
        QStatusBar {{
            background-color: {c.bg_surface};
            color: {c.text_secondary};
            border-top: 1px solid {c.border};
        }}
        """
