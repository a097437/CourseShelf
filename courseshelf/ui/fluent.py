"""建立 FluentQt 元件的共用小工具：統一字級、按鈕樣式、選單與圖示上色。"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import fluentqt as fluent
from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QPainter, QPen, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractScrollArea,
    QAbstractSlider,
    QApplication,
    QCompleter,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QScrollBar,
    QSizePolicy,
    QWidget,
)

from courseshelf.i18n import LANG_ZH_CN, S, current_language
from courseshelf.ui.icons import draw_icon, make_icon
from courseshelf.ui.theme import ThemeColors, Tone, current_colors

Role = fluent.FontRole
TextRole = fluent.Label.TextColorRole
ButtonStyle = fluent.Button.ButtonStyle

ICON_PROPERTY = "courseshelfIcon"

_FLUENT_FAMILIES = ("FluentQt UI Text", "FluentQt UI Heading", "FluentQt UI Display")
_SIMPLIFIED_FAMILY = "Microsoft YaHei UI"


def apply_language_font(app: QApplication) -> None:
    """簡體中文介面改用微軟雅黑：正黑體的逗號與句號在字的正中間，簡體應該靠左下。

    FluentQt 的字型不含中文，載入主題時會把系統字型排進替代清單；所以要在建立 ThemeManager 之前呼叫，
    雅黑才會排在前面。
    """
    if current_language() != LANG_ZH_CN:
        return
    for family in _FLUENT_FAMILIES:
        QFont.insertSubstitutions(family, [_SIMPLIFIED_FAMILY])
    font = app.font()
    font.setFamilies([_SIMPLIFIED_FAMILY])
    app.setFont(font)


def label(
    text: str,
    parent: QWidget,
    role: Role = Role.Body,
    *,
    secondary: bool = False,
    wrap: bool = False,
    selectable: bool = False,
) -> fluent.Label:
    lbl = fluent.Label(text, parent)
    lbl.setFluentTypography(role)
    # 一定要指定角色：FluentQt 預設的 Default 只在建立時取色，切換主題後不會跟著換
    lbl.setTextColorRole(TextRole.Secondary if secondary else TextRole.Primary)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lbl


class Surface(fluent.Card):
    """主視窗的內容表面；玻璃材質時改畫半透明底，讓後面的畫面透出來。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAppearance(fluent.Card.Appearance.Layer)
        self._glass: tuple[QColor, QColor] | None = None

    def set_glass(self, colors: ThemeColors) -> None:
        self._glass = (QColor(colors.glass_surface), QColor(colors.border)) if colors.is_glass else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._glass is None:
            super().paintEvent(event)
            return
        fill, border = self._glass
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        painter.end()


def setup_button(
    btn: fluent.Button, icon: str = "", style: ButtonStyle = ButtonStyle.Standard, small: bool = False, tip: str = "",
    on_click: Callable | None = None,
) -> None:
    btn.setFluentStyle(style)
    if small:
        btn.setFluentSize(fluent.Button.ButtonSize.Small)
    if icon:
        btn.setProperty(ICON_PROPERTY, icon)
        btn.setIconSize(QSize(16, 16))
        only = not btn.text()
        btn.setFluentLayout(
            fluent.Button.ButtonLayout.IconOnly if only else fluent.Button.ButtonLayout.IconBefore
        )
    if tip:
        btn.setToolTip(tip)
        if not btn.text():
            btn.setAccessibleName(tip)
    if on_click is not None:
        btn.clicked.connect(lambda _checked=False: on_click())


def button(
    text: str,
    parent: QWidget,
    *,
    icon: str = "",
    style: ButtonStyle = ButtonStyle.Standard,
    small: bool = False,
    tip: str = "",
    on_click: Callable | None = None,
) -> fluent.Button:
    """一般按鈕；`text` 留空就是只有圖示的按鈕，這時一定要給 `tip` 當作無障礙名稱。"""
    btn = fluent.Button(text, parent)
    setup_button(btn, icon, style, small, tip, on_click)
    return btn


def menu_button(
    text: str,
    parent: QWidget,
    menu: QMenu,
    *,
    icon: str = "",
    style: ButtonStyle = ButtonStyle.Standard,
    tip: str = "",
) -> fluent.DropDownButton:
    btn = fluent.DropDownButton(text, parent)
    setup_button(btn, icon, style, False, tip, None)
    btn.setMenu(menu)
    return btn


def menu(parent: QWidget, title: str = "") -> fluent.FluentMenu:
    m = fluent.FluentMenu(title, parent)
    m.setToolTipsVisible(True)
    return m


def submenu(parent_menu: QMenu, title: str) -> fluent.FluentMenu:
    """`QMenu.addMenu(文字)` 建立的是一般選單，外觀會不一致，所以自己建立再加進去。"""
    m = menu(parent_menu, title)
    parent_menu.addMenu(m)
    return m


def setup_line_edit(edit: fluent.LineEdit, placeholder: str = "", clear: bool = False) -> None:
    edit.setPlaceholderText(placeholder)
    # FluentQt 的清除鈕名稱是英文，不管有沒有顯示都換掉，螢幕閱讀器才不會唸出來
    edit.setClearButtonAccessibleName(S.field_clear)
    edit.setClearButtonEnabled(clear)


def line_edit(parent: QWidget, text: str = "", placeholder: str = "", *, clear: bool = False) -> fluent.LineEdit:
    edit = fluent.LineEdit(parent)  # 建構子直接帶文字會出現 NameError
    setup_line_edit(edit, placeholder, clear)
    edit.setText(text)
    return edit


def completer(words: Iterable[str], edit: QWidget) -> QCompleter:
    comp = QCompleter(list(words), edit)
    comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    comp.setFilterMode(Qt.MatchFlag.MatchContains)
    comp.popup().setObjectName("SuggestionList")
    return comp


def combo(parent: QWidget, options: Iterable[tuple[str, object]] = (), *, editable: bool = False, placeholder: str = "") -> fluent.ComboBox:
    """`options` 是（顯示文字, 資料）。寬度交給版面分配，不會被最長的選項撐開。"""
    box = fluent.ComboBox(parent)
    if editable:
        box.setEditable(True)
        box.setInsertPolicy(fluent.ComboBox.InsertPolicy.NoInsert)
        setup_line_edit(box.lineEdit(), placeholder)
    for text, data in options:
        box.addItem(text, data)
    box.setSizeAdjustPolicy(fluent.ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(8)
    return box


def check(text: str, parent: QWidget, checked: bool = False, tip: str = "") -> fluent.CheckBox:
    box = fluent.CheckBox(text, parent)
    box.setChecked(checked)
    box.setToolTip(tip)
    return box


def text_box(
    parent: QWidget, placeholder: str = "", *, read_only: bool = False, lines: tuple[int, int] | None = None
) -> fluent.TextEdit:
    """多行文字。`lines` 是（最少, 最多）顯示幾行，高度跟著內容變；不指定就填滿版面。

    大量或等寬文字改用 MonoText，FluentQt 的文字框載入兩萬行要一秒以上。
    """
    box = fluent.TextEdit(parent)
    box.setLineHeight(20)  # 預設行距是給單行用的，多行中文會太鬆
    box.setPlaceholderText(placeholder)
    box.setReadOnly(read_only)
    box.setTabChangesFocus(True)
    if lines is None:
        box.setAutoResizeEnabled(False)
    else:
        box.setMaxVisibleLines(lines[1])
        box.setMinVisibleLines(lines[0])
    return box


class ClearScroll(fluent.ScrollView):
    """內容直接放在後面的底色上；FluentQt 的捲動區預設會自己填一層視窗底色。"""

    def clear_fill(self) -> None:
        for widget in (self.viewport(), self.widget()):
            if widget is not None:
                widget.setAutoFillBackground(False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.clear_fill()

    def onThemeUpdated(self) -> None:  # noqa: N802
        super().onThemeUpdated()  # 換主題時 FluentQt 會把底色加回來
        self.clear_fill()


class MonoText(QPlainTextEdit):
    """等寬、不自動換行的文字區：目錄樹、指令、上傳日誌與貼上的清單。"""

    def __init__(self, parent: QWidget | None = None, *, read_only: bool = False, max_lines: int = 0) -> None:
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        # 中文要指定字型，否則 Windows 會挑到點陣的細明體
        han = _SIMPLIFIED_FAMILY if current_language() == LANG_ZH_CN else "Microsoft JhengHei UI"
        font.setFamilies(["Cascadia Mono", "Consolas", han, font.family()])
        font.setPointSize(max(9, QFont().pointSize()))
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setReadOnly(read_only)
        self.setTabChangesFocus(True)
        if max_lines:
            self.setMaximumBlockCount(max_lines)


class MarkdownText(fluent.MarkdownView):
    """排版好的 Markdown，內容太長會捲動。只有 https 連結點了會用瀏覽器打開，圖片不會下載。"""

    _SCROLL_KEYS = {
        Qt.Key.Key_Up: QAbstractSlider.SliderAction.SliderSingleStepSub,
        Qt.Key.Key_Down: QAbstractSlider.SliderAction.SliderSingleStepAdd,
        Qt.Key.Key_PageUp: QAbstractSlider.SliderAction.SliderPageStepSub,
        Qt.Key.Key_PageDown: QAbstractSlider.SliderAction.SliderPageStepAdd,
        Qt.Key.Key_Home: QAbstractSlider.SliderAction.SliderToMinimum,
        Qt.Key.Key_End: QAbstractSlider.SliderAction.SliderToMaximum,
    }

    def __init__(self, parent: QWidget, text: str, name: str) -> None:
        super().__init__(parent)
        self.setMarkdown(text)
        self.setAccessibleName(name)
        self.setAccessibleDescription(self.plainText())
        # FluentQt 的 MarkdownView 不接收鍵盤焦點，只能用滑鼠捲動
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.linkActivated.connect(self._open_link)

    @staticmethod
    def _open_link(url: QUrl) -> None:
        if url.scheme() == "https":
            QDesktopServices.openUrl(url)

    def scroll_bar(self) -> QScrollBar:
        return self.findChild(QAbstractScrollArea).verticalScrollBar()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        action = self._SCROLL_KEYS.get(event.key())
        if action is None:
            super().keyPressEvent(event)
            return
        self.scroll_bar().triggerAction(action)
        event.accept()


class ProgressLine(fluent.ProgressBar):
    """寬度跟著版面走的進度條（FluentQt 預設固定寬度）。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setRange(0, 100)
        self.setValue(0)

    def sizeHint(self) -> QSize:
        return QSize(120, super().sizeHint().height())

    minimumSizeHint = sizeHint

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.barWidth() != self.width():
            self.setBarWidth(self.width())


class Grid(fluent.DataGrid):
    """表格與勾選清單。儲存格用 `item(列, 欄)` 讀寫；`stretch` 是跟著視窗變寬的欄。"""

    def __init__(self, parent: QWidget, headers: list[str], *, stretch: tuple[int, ...] = (0,), empty: str = "") -> None:
        super().__init__(parent)
        self.cells = QStandardItemModel(0, len(headers), self)
        self.cells.setHorizontalHeaderLabels(headers)
        self.setModel(self.cells)
        self.setPlaceholderText(empty)
        self.verticalHeader().hide()
        self.setWordWrap(False)  # 換行時只會截斷最後一行，省略號才有效
        # FluentQt 1.13.5 的 setSelectionMode 會出現 NameError，直接呼叫 Qt 的版本
        QAbstractItemView.setSelectionMode(self, QAbstractItemView.SelectionMode.NoSelection)
        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        for col in range(len(headers)):
            mode = QHeaderView.ResizeMode.Stretch if col in stretch else QHeaderView.ResizeMode.Interactive
            header.setSectionResizeMode(col, mode)

    def rowCount(self) -> int:  # noqa: N802 - 沿用 QTableWidget 的名稱
        return self.cells.rowCount()

    def setRowCount(self, count: int) -> None:  # noqa: N802
        self.cells.setRowCount(count)

    def item(self, row: int, col: int) -> QStandardItem | None:
        return self.cells.item(row, col)

    def set_text(self, row: int, col: int, text: str, tip: str = "") -> QStandardItem:
        cell = self.cells.item(row, col)
        if cell is None:
            cell = QStandardItem()
            cell.setEditable(False)
            self.cells.setItem(row, col, cell)
        cell.setText(text)
        cell.setToolTip(tip)
        return cell


class Notice(QWidget):
    """有底色的提醒區塊，文字會自動換行。FluentQt 的 InfoBar 沒有標題時會多出一行空白，所以自己畫。"""

    _ICONS = {Tone.ACCENT: "check", Tone.SUCCESS: "check"}

    def __init__(self, parent: QWidget, tone: Tone = Tone.CAUTION, text: str = "") -> None:
        super().__init__(parent)
        self._tone = tone
        lay = QHBoxLayout(self)
        lay.setContentsMargins(40, 10, 14, 10)
        self._label = label("", self, wrap=True, selectable=True)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self._label)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setText(text)

    def text(self) -> str:
        return self._label.text()

    def setText(self, text: str) -> None:  # noqa: N802 - 與 QLabel 相同的名稱
        """文字清空時整塊隱藏。"""
        self._label.setText(text)
        self.setVisible(bool(text))

    def set_message(self, text: str, tone: Tone) -> None:
        self._tone = tone
        self.setText(text)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        colors = current_colors()
        bg, fg = (QColor(c) for c in colors.tone(self._tone))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(fg if colors.is_high_contrast else QColor(colors.border), 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        draw_icon(painter, self._ICONS.get(self._tone, "alert"), QRectF(14, 12, 16, 16), fg)


def tint_icons(root: QWidget, colors: ThemeColors) -> None:
    """依主題重畫底下所有按鈕與設定卡片的圖示。"""
    for card in root.findChildren(fluent.SettingCard):
        card.findChild(fluent.FontIcon).setColor(QColor(colors.text_primary))  # FluentQt 換主題時不會更新它
    buttons = root.findChildren(QAbstractButton)
    if isinstance(root, QAbstractButton):
        buttons.append(root)
    for btn in buttons:
        name = btn.property(ICON_PROPERTY)
        if name:
            accent = isinstance(btn, fluent.Button) and btn.fluentStyle() == ButtonStyle.Accent
            btn.setIcon(make_icon(name, colors.accent_fg if accent else colors.text_primary))


class Chip(QLabel):
    """圓角小膠囊。顏色依語意取自目前主題；標籤一律用中性色。"""

    def __init__(self, text: str, parent: QWidget, colors: ThemeColors, tone: Tone = Tone.NEUTRAL, icon: str = "") -> None:
        super().__init__(text, parent)
        self._colors = colors
        self._tone = tone
        self._icon = icon
        self.setFont(fluent.font_for_role(Role.Caption))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + (34 if self._icon else 18), 24)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, 24)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_chip(painter, QRectF(self.rect()), self.text(), self._colors, self._tone, self._icon)


def paint_chip(
    painter: QPainter, rect: QRectF, text: str, colors: ThemeColors, tone: Tone, icon: str = ""
) -> None:
    """詳細面板與課程卡片共用的膠囊畫法；使用畫筆目前的字型。"""
    bg, fg = (QColor(color) for color in colors.tone(tone))
    r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    # 高對比主題的膠囊和背景同色，靠外框分辨
    painter.setPen(QPen(fg, 1.0) if colors.is_high_contrast else Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    left = r.left() + 8
    if icon:
        draw_icon(painter, icon, QRectF(left, r.center().y() - 6.5, 13, 13), fg)
        left += 16
    area = QRectF(left, r.top(), r.right() - 8 - left + 1, r.height())
    painter.setPen(fg)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    align = Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignLeft if icon else Qt.AlignmentFlag.AlignHCenter)
    fm = painter.fontMetrics()
    painter.drawText(area, align, fm.elidedText(text, Qt.TextElideMode.ElideRight, int(area.width()) + 1))


class InfoStrip(fluent.InfoBar):
    """寬度跟著版面走的黃色提示列（FluentQt 預設固定 600 像素）。"""

    def __init__(self, parent: QWidget, close_name: str) -> None:
        super().__init__(parent)
        self.setSeverity(fluent.InfoBar.InfoBarSeverity.Warning)
        self.setCloseButtonAccessibleName(close_name)
        # FluentQt 會用英文朗讀嚴重程度
        self.setAccessibleDescription(S.severity_warning)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.setSizePolicy(policy)
        self.setIsOpen(False)
        self.hide()

    def set_informational(self) -> None:
        """只是說明、不需要警覺的提示：改成中性外觀，也不能關閉。"""
        self.setSeverity(fluent.InfoBar.InfoBarSeverity.Informational)
        self.setAccessibleDescription(S.severity_info)
        self.setIsIconVisible(False)  # FluentQt 1.13.5 的說明圖示對到錯的字元，會畫成星號
        self.setIsClosable(False)

    def set_open(self, is_open: bool) -> None:
        self.setIsOpen(is_open)
        self.setVisible(is_open)
