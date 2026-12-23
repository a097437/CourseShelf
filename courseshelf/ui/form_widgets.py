"""編輯視窗用的小元件：可留空的日期欄位、額外雲端資源表格。"""

from __future__ import annotations

from datetime import date

import fluentqt as fluent
from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QHBoxLayout,
    QLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import LANG_EN, LANG_ZH_CN, S, current_language
from courseshelf.models import CourseResource, normalize_iso_date
from courseshelf.ui import motion
from courseshelf.ui.fluent import ButtonStyle, DatePicker, Grid, Role, button, label
from courseshelf.url_parser import parse_cloud_share_text


def _calendar_locale() -> QLocale:
    """月份與星期跟著介面語言，不跟著 Windows 的地區設定。"""
    if current_language() == LANG_EN:
        return QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    if current_language() == LANG_ZH_CN:
        return QLocale(QLocale.Language.Chinese, QLocale.Script.SimplifiedHanScript, QLocale.Country.China)
    return QLocale(QLocale.Language.Chinese, QLocale.Script.TraditionalHanScript, QLocale.Country.Taiwan)


def hbox(*items: QWidget | tuple[QWidget, int], spacing: int = 8) -> QHBoxLayout:
    """並排的欄位；要跟著變寬的寫成（元件, 比例），都沒寫就靠左。"""
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for item in items:
        widget, stretch = item if isinstance(item, tuple) else (item, 0)
        lay.addWidget(widget, stretch)
    if not any(isinstance(item, tuple) for item in items):
        lay.addStretch(1)
    return lay


def half(item: QWidget) -> QHBoxLayout:
    """內容很短的欄位只佔左半邊，上下幾列的右緣才會對齊。"""
    return hbox((item, 1), (QWidget(), 1))


def vbox(*widgets: QWidget, spacing: int = 6) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for widget in widgets:
        lay.addWidget(widget)
    return lay


class FormCard(fluent.Card):
    """一組相關欄位：上方是標題，下面每列左邊名稱、右邊欄位。"""

    def __init__(self, parent: QWidget, title: str = "") -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(12)
        if title:
            lay.addWidget(label(title, self, Role.BodyStrong))
        self.form = QFormLayout()
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setHorizontalSpacing(16)
        self.form.setVerticalSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        lay.addLayout(self.form)
        self._labels: list[QWidget] = []

    def row(self, text: str, field: QWidget | QLayout) -> None:
        name = label(text, self)
        if isinstance(field, QWidget):
            name.setBuddy(field)
            if not field.accessibleName():
                field.setAccessibleName(text.rstrip("：: "))
        self._labels.append(name)
        self.form.addRow(name, field)

    @staticmethod
    def align(*cards: "FormCard") -> None:
        """讓多張卡片的欄位從同一條垂直線開始。"""
        names = [name for card in cards for name in card._labels]
        width = max(name.sizeHint().width() for name in names)
        for name in names:
            name.setMinimumWidth(width)


class OptionalDateField(QWidget):
    """日期欄位：可選日期，也可以「清除」成未設定（存成空字串）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.date_edit = DatePicker(self)
        self.date_edit.setLocale(_calendar_locale())
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDateRange(QDate(2000, 1, 1), QDate(2100, 12, 31))
        self.date_edit.setPlaceholderText(S.form_date_unset)
        self.date_edit.setMinimumWidth(150)
        self.date_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.date_edit.setAutoDefault(False)
        self.date_edit.dateChanged.connect(self._sync_clear_button)
        lay.addWidget(self.date_edit, 1)
        self.btn_clear = button(
            S.form_btn_clear_date, self, style=ButtonStyle.Subtle, on_click=self._clear
        )
        lay.addWidget(self.btn_clear)
        self.set_iso("")

    def _clear(self) -> None:
        self.date_edit.setFocus()  # 「清除」馬上會隱藏，鍵盤焦點留在日期欄位
        self.set_iso("")

    def set_iso(self, value: str) -> None:
        iso = normalize_iso_date(value)
        if iso:
            d = date.fromisoformat(iso)
            self.date_edit.setDate(QDate(d.year, d.month, d.day))
        else:
            self.date_edit.clearDate()
        self._sync_clear_button()

    def iso(self) -> str:
        qd = self.date_edit.date()
        if not qd.isValid():
            return ""
        return f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"

    def _sync_clear_button(self, *_args) -> None:
        self.btn_clear.setEnabled(bool(self.iso()))
        self.btn_clear.setVisible(bool(self.iso()))


class ResourceTable(QWidget):
    """額外雲端資源（名稱、連結、提取碼、解壓密碼）。在「連結」欄貼上整段分享文字會自動拆出提取碼。"""

    COL_LABEL, COL_URL, COL_PASSCODE, COL_ARCHIVE = range(4)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        self.table = Grid(
            self,
            [S.res_col_label, S.res_col_url, S.res_col_passcode, S.res_col_archive],
            stretch=(self.COL_URL,),
            empty=S.res_empty,
        )
        # 連結欄用剩下的寬度，其他欄位只要放得下標題（英文較長）與常見的內容
        header_font = self.table.horizontalHeader().fontMetrics()
        for col, width in ((self.COL_LABEL, 100), (self.COL_PASSCODE, 84), (self.COL_ARCHIVE, 104)):
            title_width = header_font.horizontalAdvance(self.table.cells.horizontalHeaderItem(col).text()) + 36
            self.table.setColumnWidth(col, max(width, title_width))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        QAbstractItemView.setSelectionMode(self.table, QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.table.cells.itemChanged.connect(self._on_item_changed)
        self._splitting = False
        lay.addWidget(self.table)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        self.btn_add = button(S.form_btn_add_resource, self, on_click=lambda: self.add_row(focus=True))
        btns.addWidget(self.btn_add)
        self.btn_remove = button(
            S.form_btn_remove_resource, self, style=ButtonStyle.Subtle, on_click=self.remove_selected
        )
        btns.addWidget(self.btn_remove)
        btns.addStretch(1)
        lay.addLayout(btns)
        self._update_height()

    def add_row(self, resource: CourseResource | None = None, *, focus: bool = False) -> int:
        res = resource or CourseResource()
        row = self.table.rowCount()
        self._splitting = True
        try:
            values = (res.label, res.url, res.passcode, res.archive_password)  # 順序與 COL_* 相同
            self.table.cells.appendRow([QStandardItem(value) for value in values])
        finally:
            self._splitting = False
        self._update_height()
        if focus:
            index = self.table.cells.index(row, self.COL_LABEL)
            self.table.setCurrentIndex(index)
            self.table.edit(index)
        return row

    def remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedIndexes()}, reverse=True)
        if not rows and self.table.currentIndex().isValid():
            rows = [self.table.currentIndex().row()]
        for row in rows:
            self.table.cells.removeRow(row)
        self._update_height()

    def set_resources(self, resources: list[CourseResource]) -> None:
        self.table.setRowCount(0)
        for res in resources:
            self.add_row(res)
        self._update_height()

    def resources(self) -> list[CourseResource]:
        out: list[CourseResource] = []
        for row in range(self.table.rowCount()):
            def cell(col: int) -> str:
                item = self.table.item(row, col)
                return item.text().strip() if item is not None else ""

            res = CourseResource(
                label=cell(self.COL_LABEL),
                url=cell(self.COL_URL),
                passcode=cell(self.COL_PASSCODE),
                archive_password=cell(self.COL_ARCHIVE),
            )
            if res.label or res.url or res.passcode or res.archive_password:
                out.append(res)
        return out

    def _on_item_changed(self, item: QStandardItem) -> None:
        if self._splitting or item.column() != self.COL_URL:
            return
        raw = item.text().strip()
        parsed = parse_cloud_share_text(raw)
        if not parsed.cloud_url or parsed.cloud_url == raw and not parsed.passcode:
            return
        row = item.row()
        self._splitting = True
        try:
            item.setText(parsed.cloud_url)
            for col, value in ((self.COL_PASSCODE, parsed.passcode), (self.COL_ARCHIVE, parsed.archive_password)):
                cell = self.table.item(row, col)
                if value and not cell.text().strip():
                    cell.setText(value)
        finally:
            self._splitting = False

    def _update_height(self) -> None:
        motion.changing(self)
        # 沒有資源時只留「新增資源」，不要讓空的表格佔位置
        self.table.setVisible(self.table.rowCount() > 0)
        self.btn_remove.setVisible(self.table.rowCount() > 0)
        rows = max(1, min(self.table.rowCount(), 4))
        row_h = self.table.verticalHeader().defaultSectionSize()
        header = self.table.horizontalHeader()
        header_h = max(header.sizeHint().height(), header.minimumHeight(), header.height())
        self.table.setFixedHeight(header_h + rows * row_h + 6)
