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
    bg_window="#F1F4F8",
    bg_surface="#FFFFFF",
    bg_elevated="#F7F9FC",
    bg_card="#FFFFFF",
    bg_card_hover="#F7FBFF",
    bg_card_selected="#E8F3FF",
    bg_input="#FFFFFF",
    border="#DCE2E9",
    border_strong="#BBC4CF",
    border_selected="#005FB8",
    text_primary="#192330",
    text_secondary="#414E5D",
    text_muted="#596575",
    accent="#005FB8",
    accent_hover="#004E99",
    accent_fg="#FFFFFF",
    tag_bg="#DFEEFF",
    tag_fg="#004C94",
    site_bg="#EDF1F5",
    site_fg="#425264",
    warn_bg="#FFF7E6",
    warn_border="#F0B849",
    warn_fg="#8A5300",
    danger="#B4232D",
    danger_hover="#9F1F28",
)

DARK_COLORS = ThemeColors(
    is_dark=True,
    bg_window="#191B1F",
    bg_surface="#22252A",
    bg_elevated="#282C32",
    bg_card="#272B31",
    bg_card_hover="#303740",
    bg_card_selected="#193956",
    bg_input="#2C3037",
    border="#383E46",
    border_strong="#505863",
    border_selected="#72C4FF",
    text_primary="#F6F8FC",
    text_secondary="#C8D0DB",
    text_muted="#ACB9CA",
    accent="#72C4FF",
    accent_hover="#91D0FF",
    accent_fg="#082034",
    tag_bg="#213E59",
    tag_fg="#A9D8FF",
    site_bg="#343B45",
    site_fg="#D0D8E4",
    warn_bg="#3A2E1A",
    warn_border="#C78F2C",
    warn_fg="#FFD584",
    danger="#FF9CA2",
    danger_hover="#FFB5BB",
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
            padding: 5px 9px;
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
            padding: 7px 26px 7px 16px;
            border-radius: 4px;
        }}
        QMenu::item:selected {{
            background-color: {c.tag_bg};
            color: {c.tag_fg};
        }}
        QMenu::separator {{
            height: 1px;
            background-color: {c.border};
            margin: 4px 8px;
        }}
        QToolTip {{
            color: {c.text_primary};
            background-color: {c.bg_elevated};
            border: 1px solid {c.border_strong};
            padding: 5px;
        }}
        QFrame#TopToolbar {{
            background-color: {c.bg_surface};
            border-bottom: 1px solid {c.border};
        }}
        QFrame#SidebarPanel, QScrollArea#NavigationScroll {{
            background-color: {c.bg_window};
            border: none;
        }}
        QFrame#TopToolbar[filters="true"] {{
            background-color: {c.bg_elevated};
        }}
        QFrame#TopToolbar QPushButton[command="true"] {{
            background-color: transparent;
            border-color: transparent;
            padding: 6px 8px;
        }}
        QFrame#TopToolbar QPushButton[command="true"][hasMenu="true"] {{
            padding-right: 20px;
        }}
        QFrame#TopToolbar QPushButton[command="true"]:hover {{
            background-color: {c.site_bg};
        }}
        QFrame#TopToolbar QPushButton[command="true"]:pressed {{
            background-color: {c.tag_bg};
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
        QLineEdit, QPlainTextEdit, QComboBox, QDateEdit, QTextEdit {{
            background-color: {c.bg_input};
            color: {c.text_primary};
            border: 1px solid {c.border_strong};
            border-radius: 5px;
            padding: 6px 10px;
            selection-background-color: {c.accent};
            selection-color: {c.accent_fg};
        }}
        QLineEdit, QPlainTextEdit, QDateEdit, QTextEdit {{
            border-bottom: 2px solid {c.border_strong};
        }}
        QLineEdit:read-only, QPlainTextEdit:read-only {{
            background-color: {c.bg_elevated};
        }}
        QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover, QDateEdit:hover {{
            border-color: {c.text_muted};
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QDateEdit:focus, QTextEdit:focus {{
            border-color: {c.border_strong};
            border-bottom-color: {c.accent};
        }}
        QComboBox {{
            padding-right: 6px;
        }}
        QComboBox:focus {{
            border-color: {c.accent};
        }}
        QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled {{
            color: {c.text_muted};
            background-color: {c.bg_window};
            border-color: {c.border};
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
            border-radius: 6px;
        }}
        QFrame#Segmented QPushButton {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 4px;
            margin: 1px;
            padding: 4px 8px;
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
            border-bottom: 2px solid {c.accent};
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
            border: none;
        }}
        QScrollArea#DrawerScroll, QWidget#DrawerBody {{
            background-color: {c.bg_surface};
            border: none;
        }}
        QFrame#DrawerFooter {{
            background-color: {c.bg_elevated};
            border-top: 1px solid {c.border};
        }}
        QLabel#DrawerHeading {{
            font-weight: 600;
            font-size: 11pt;
            color: {c.text_primary};
        }}
        QLabel#DrawerTitle {{
            color: {c.text_primary};
        }}
        QLabel#DrawerSectionTitle {{
            color: {c.text_primary};
            font-size: 10pt;
            font-weight: 600;
            border-top: 1px solid {c.border};
            margin-top: 6px;
            padding-top: 10px;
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
            padding: 4px 8px;
            border-radius: 4px;
        }}
        QToolButton#SectionHeader {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 4px;
            color: {c.text_secondary};
            font-weight: 600;
            padding: 6px 3px;
            text-align: left;
        }}
        QToolButton#SectionHeader:hover, QToolButton#DrawerCollapse:hover {{
            color: {c.text_primary};
            background-color: {c.site_bg};
        }}
        QToolButton#DrawerCollapse {{
            border: 1px solid transparent;
            border-radius: 4px;
            padding: 5px;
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
            border: 1px solid {c.border};
            border-bottom-color: {c.border_strong};
            border-radius: 5px;
            padding: 6px 12px;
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
            color: {c.accent_fg};
        }}
        QPushButton#PrimaryButton:pressed {{
            background-color: {c.accent};
            border-color: {c.text_primary};
        }}
        QPushButton#DangerButton:pressed {{
            background-color: {c.danger_hover};
            color: {c.accent_fg};
        }}
        QPushButton#PrimaryButton:disabled, QPushButton#DangerButton:disabled {{
            color: {c.text_muted};
            background-color: {c.site_bg};
            border-color: {c.border};
        }}
        QPushButton:focus, QToolButton#SectionHeader:focus, QToolButton#DrawerCollapse:focus,
        QPushButton#IconButton:focus, QPushButton#DrawerLinkButton:focus,
        QFrame#TopToolbar QPushButton[command="true"]:focus, QFrame#Segmented QPushButton:focus {{
            border-color: {c.accent};
        }}
        QPushButton#PrimaryButton:focus, QPushButton#DangerButton:focus {{
            border-color: {c.text_primary};
        }}
        QListWidget#TagListWidget {{
            background-color: transparent;
            border: none;
            outline: none;
        }}
        QListWidget#TagListWidget::item {{
            padding: 7px 10px;
            margin: 2px 4px;
            border-radius: 5px;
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
            background-color: {c.bg_surface};
            border: 1px solid {c.border};
            border-radius: 8px;
            padding-top: 24px;
            font-weight: 600;
        }}
        QGroupBox::title {{
            subcontrol-origin: padding;
            subcontrol-position: top left;
            left: 14px;
            top: 10px;
            color: {c.text_primary};
        }}
        QTableWidget, QTreeWidget {{
            background-color: {c.bg_surface};
            border: 1px solid {c.border};
            gridline-color: {c.border};
            selection-background-color: {c.tag_bg};
            selection-color: {c.tag_fg};
        }}
        QHeaderView::section {{
            background-color: {c.bg_elevated};
            color: {c.text_secondary};
            padding: 5px;
            border: none;
            border-bottom: 1px solid {c.border};
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 12px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background: {c.border_strong};
            border-radius: 4px;
            min-height: 32px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {c.text_muted};
        }}
        QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {{
            height: 0;
        }}
        QScrollBar::sub-page:vertical, QScrollBar::add-page:vertical {{
            background: transparent;
        }}
        QStatusBar {{
            background-color: {c.bg_surface};
            color: {c.text_secondary};
            border-top: 1px solid {c.border};
        }}
        """
