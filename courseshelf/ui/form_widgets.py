"""編輯視窗用的小元件：可留空的日期欄位、額外雲端資源表格。"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.models import CourseResource, normalize_iso_date
from courseshelf.url_parser import parse_cloud_share_text

_UNSET_DATE = QDate(2000, 1, 1)


class OptionalDateField(QWidget):
    """日期欄位：可選日期，也可以「清除」成未設定（存成空字串）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumDate(_UNSET_DATE)
        self.date_edit.setMaximumDate(QDate(2100, 12, 31))
        self.date_edit.setSpecialValueText(S.form_date_unset)
        self.date_edit.setMinimumWidth(130)
        self.date_edit.dateChanged.connect(self._sync_clear_button)
        lay.addWidget(self.date_edit)
        self.btn_clear = QPushButton(S.form_btn_clear_date, self)
        self.btn_clear.clicked.connect(lambda: self.set_iso(""))
        lay.addWidget(self.btn_clear)
        lay.addStretch(1)
        self.set_iso("")

    def set_iso(self, value: str) -> None:
        iso = normalize_iso_date(value)
        if iso:
            d = date.fromisoformat(iso)
            self.date_edit.setDate(QDate(d.year, d.month, d.day))
        else:
            self.date_edit.setDate(_UNSET_DATE)
            today = date.today()
            # 打開日曆時直接跳到本月，而不是 2000 年
            self.date_edit.calendarWidget().setCurrentPage(today.year, today.month)
        self._sync_clear_button()

    def iso(self) -> str:
        qd = self.date_edit.date()
        if qd == _UNSET_DATE or not qd.isValid():
            return ""
        return f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"

    def _sync_clear_button(self, *_args) -> None:
        self.btn_clear.setEnabled(bool(self.iso()))


class ResourceTable(QWidget):
    """額外雲端資源（名稱、連結、提取碼、解壓密碼）。在「連結」欄貼上整段分享文字會自動拆出提取碼。"""

    COL_LABEL, COL_URL, COL_PASSCODE, COL_ARCHIVE = range(4)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        self.table = QTableWidget(0, 4, self)
        self.table.setHorizontalHeaderLabels([S.res_col_label, S.res_col_url, S.res_col_passcode, S.res_col_archive])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(self.COL_LABEL, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_URL, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_PASSCODE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_ARCHIVE, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(self.COL_LABEL, 110)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.table.itemChanged.connect(self._on_item_changed)
        self._splitting = False
        lay.addWidget(self.table)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        self.btn_add = QPushButton(S.form_btn_add_resource, self)
        self.btn_add.clicked.connect(lambda: self.add_row(focus=True))
        btns.addWidget(self.btn_add)
        self.btn_remove = QPushButton(S.form_btn_remove_resource, self)
        self.btn_remove.clicked.connect(self.remove_selected)
        btns.addWidget(self.btn_remove)
        btns.addStretch(1)
        lay.addLayout(btns)
        self._update_height()

    def add_row(self, resource: CourseResource | None = None, *, focus: bool = False) -> int:
        res = resource or CourseResource()
        row = self.table.rowCount()
        self._splitting = True
        try:
            self.table.insertRow(row)
            for col, value in (
                (self.COL_LABEL, res.label),
                (self.COL_URL, res.url),
                (self.COL_PASSCODE, res.passcode),
                (self.COL_ARCHIVE, res.archive_password),
            ):
                self.table.setItem(row, col, QTableWidgetItem(value))
        finally:
            self._splitting = False
        self._update_height()
        if focus:
            self.table.setCurrentCell(row, self.COL_LABEL)
            self.table.editItem(self.table.item(row, self.COL_LABEL))
        return row

    def remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        if not rows and self.table.currentRow() >= 0:
            rows = [self.table.currentRow()]
        for row in rows:
            self.table.removeRow(row)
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

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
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
                if value and (cell is None or not cell.text().strip()):
                    self.table.setItem(row, col, QTableWidgetItem(value))
        finally:
            self._splitting = False

    def _update_height(self) -> None:
        rows = max(1, min(self.table.rowCount(), 4))
        row_h = self.table.verticalHeader().defaultSectionSize()
        header_h = self.table.horizontalHeader().sizeHint().height()
        self.table.setFixedHeight(header_h + rows * row_h + 6)
