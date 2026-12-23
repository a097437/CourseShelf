"""挑選課程複製清單對話框：勾選想要的課程，選擇是否附上封面圖片，再一鍵複製「網址與標題」或「百度網盤與標題」。"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QSize, Qt
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QAbstractItemView

from courseshelf.hanzi import fold
from courseshelf.i18n import S
from courseshelf.models import CopyImageMode, CopyListMode, Course
from courseshelf.ui.command_bar import FlowBar
from courseshelf.ui import motion
from courseshelf.ui.fluent import ButtonStyle, Grid, Role, button, combo, label, line_edit
from courseshelf.ui.form_widgets import hbox
from courseshelf.ui.work_dialog import WorkDialog

_ID_ROLE = Qt.ItemDataRole.UserRole + 1


def _cloud_tag(course: Course) -> str:
    url = (course.cloud_url or "").strip()
    if not url:
        return S.picker_tag_none
    if "baidu.com" in url.lower():
        return S.picker_tag_baidu
    return S.picker_tag_cloud


def _has_image(course: Course) -> bool:
    return bool((course.image_filename or "").strip())


def _course_name(course: Course) -> str:
    return f"{course.instructor}{S.fmt_name_separator}{course.title}" if course.instructor.strip() else course.title


def _search_blob(course: Course) -> str:
    return fold(" ".join([course.title, course.instructor, " ".join(course.tags), course.notes, course.url]))


class CopySelectDialog(WorkDialog):
    """挑課勾選視窗。

    結束後可讀取：
    - ``chosen_mode``：使用者按下的複製格式（取消時為 ``None``）
    - ``chosen_image_mode``：要不要附上封面圖片、用哪種方式
    - ``checked_ids``：最終勾選的課程 ID（依候選清單順序）
    - ``checked_courses()``：最終勾選的課程物件（依候選清單順序）
    """

    help_topic = "organize"

    def __init__(
        self,
        courses: list[Course],
        initial_checked_ids: set[int] | None = None,
        parent=None,
        *,
        image_mode: CopyImageMode = CopyImageMode.NONE,
    ) -> None:
        super().__init__(S.picker_title, parent)
        self.setMinimumSize(620, 460)
        self.fit_to_screen(QSize(760, 720))

        self._courses = [c for c in courses if c.id is not None]
        self._blobs = {c.id: _search_blob(c) for c in self._courses}
        self.chosen_mode: CopyListMode | None = None
        self._pressed_state: tuple[int, Qt.CheckState] | None = None
        initial = set(initial_checked_ids or set())

        self.body.addWidget(label(S.picker_hint, self, secondary=True, wrap=True))
        self.search_edit = line_edit(self, placeholder=S.picker_search_placeholder, clear=True)
        self.search_edit.setAccessibleName(S.picker_search_placeholder)
        self.search_edit.textChanged.connect(self._apply_filter)
        self.body.addWidget(self.search_edit)

        # 英文標籤較長，放不下時自動換到下一行
        tools = FlowBar(self)
        self.btn_check_visible = button(S.picker_check_visible, tools, on_click=self.check_visible)
        self.btn_check_cloud = button(S.picker_check_cloud, tools, on_click=self.check_only_cloud)
        self.btn_check_images = button(S.picker_check_images, tools, on_click=self.check_only_with_image)
        self.btn_clear = button(S.picker_clear, tools, style=ButtonStyle.Subtle, on_click=self.clear_all)
        for btn in (self.btn_check_visible, self.btn_check_cloud, self.btn_check_images, self.btn_clear):
            btn.setAutoDefault(False)
            tools.flow.addWidget(btn)
        self.body.addWidget(tools)

        self.table = Grid(self, [S.picker_col_course, S.picker_col_cloud, S.picker_col_cover])
        self.table.setAccessibleName(S.picker_title)
        self.table.setSelectionBehavior(Grid.SelectionBehavior.SelectRows)
        QAbstractItemView.setSelectionMode(self.table, QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(2, 90)
        for row, course in enumerate(self._courses):
            item = self.table.set_text(row, 0, _course_name(course))
            item.setCheckable(True)
            item.setCheckState(Qt.CheckState.Checked if course.id in initial else Qt.CheckState.Unchecked)
            item.setData(course.id, _ID_ROLE)
            self.table.set_text(row, 1, _cloud_tag(course))
            self.table.set_text(row, 2, S.picker_cover_yes if _has_image(course) else S.picker_cover_no)
        self.table.pressed.connect(self._on_row_pressed)
        self.table.clicked.connect(self._on_row_clicked)
        self.table.cells.itemChanged.connect(lambda _item: self._update_count())
        self.body.addWidget(self.table, 1)

        self.image_mode_combo = combo(self)
        self.image_mode_combo.setAccessibleName(S.picker_image_label.rstrip("：: "))
        for mode, text, tip in (
            (CopyImageMode.NONE, S.copy_image_mode_none, S.copy_image_mode_none_tip),
            (CopyImageMode.EMBED, S.copy_image_mode_embed, S.copy_image_mode_embed_tip),
            (CopyImageMode.FILES, S.copy_image_mode_files, S.copy_image_mode_files_tip),
        ):
            self.image_mode_combo.addItem(text, mode.value)
            self.image_mode_combo.setItemData(self.image_mode_combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.image_mode_combo.currentIndexChanged.connect(lambda _i: self._update_count())
        self.lbl_image_info = label("", self, Role.Caption, secondary=True)
        self.body.addLayout(hbox(label(S.picker_image_label, self), (self.image_mode_combo, 1), self.lbl_image_info))

        self.lbl_count = label("", self, secondary=True)
        self.add_side_action(self.lbl_count)
        self.btn_cancel = button(S.form_btn_cancel, self, on_click=self.reject)
        self.btn_copy_url = button(
            S.picker_copy_url, self, on_click=lambda: self._finish(CopyListMode.URL_AND_TITLE)
        )
        self.btn_copy_cloud = button(
            S.picker_copy_cloud,
            self,
            style=ButtonStyle.Accent,
            on_click=lambda: self._finish(CopyListMode.CLOUD_AND_TITLE),
        )
        for btn in (self.btn_cancel, self.btn_copy_url, self.btn_copy_cloud):
            self.add_action(btn)

        self.set_image_mode(image_mode)
        self._update_count()
        self.search_edit.setFocus()

    # ---- 內部 ----
    def _items(self) -> list[QStandardItem]:
        return [self.table.item(row, 0) for row in range(self.table.rowCount())]

    def _on_row_pressed(self, index: QModelIndex) -> None:
        item = self.table.item(index.row(), 0)
        self._pressed_state = (index.row(), item.checkState())

    def _on_row_clicked(self, index: QModelIndex) -> None:
        # 點擊整列文字即可切換勾選；若點在勾選框上已自行切換，就不再重複切換
        item = self.table.item(index.row(), 0)
        pressed, self._pressed_state = self._pressed_state, None
        if pressed is not None and pressed[0] == index.row() and pressed[1] != item.checkState():
            return
        self._toggle(item)

    @staticmethod
    def _toggle(item: QStandardItem) -> None:
        item.setCheckState(
            Qt.CheckState.Unchecked
            if item.checkState() == Qt.CheckState.Checked
            else Qt.CheckState.Checked
        )

    def _apply_filter(self, text: str) -> None:
        keywords = [k for k in fold(text).split() if k]
        for item in self._items():
            blob = self._blobs.get(item.data(_ID_ROLE), "")
            self.table.setRowHidden(item.row(), bool(keywords) and not all(k in blob for k in keywords))

    def _update_count(self) -> None:
        ids = self.checked_ids
        checked = len(ids)
        self.lbl_count.setText(S.picker_count.format(checked=checked, total=len(self._courses)))
        with_image = sum(1 for c in self.checked_courses(ids) if _has_image(c))
        self.lbl_image_info.setText(S.picker_image_info.format(with_image=with_image))
        self.lbl_image_info.setVisible(self.chosen_image_mode != CopyImageMode.NONE)
        self.image_mode_combo.setToolTip(
            str(self.image_mode_combo.currentData(Qt.ItemDataRole.ToolTipRole) or "")
        )
        self.btn_copy_url.setEnabled(checked > 0)
        self.btn_copy_cloud.setEnabled(checked > 0)

    def _set_states(self, decide) -> None:
        motion.changing(self.table)
        # 一次改幾百列時不逐列更新數量與畫面
        self.table.cells.blockSignals(True)
        try:
            for item in self._items():
                state = decide(item)
                if state is not None:
                    item.setCheckState(state)
        finally:
            self.table.cells.blockSignals(False)
        self.table.viewport().update()
        self._update_count()

    def _finish(self, mode: CopyListMode) -> None:
        if not self.checked_ids:
            return
        self.chosen_mode = mode
        self.accept()

    # ---- 公開操作（亦供測試使用）----
    def check_visible(self) -> None:
        self._set_states(lambda it: None if self.table.isRowHidden(it.row()) else Qt.CheckState.Checked)

    def check_only_cloud(self) -> None:
        by_id = {c.id: c for c in self._courses}

        def decide(item: QStandardItem):
            course = by_id.get(item.data(_ID_ROLE))
            has_cloud = bool(course and (course.cloud_url or "").strip())
            return Qt.CheckState.Checked if has_cloud else Qt.CheckState.Unchecked

        self._set_states(decide)

    def check_only_with_image(self) -> None:
        by_id = {c.id: c for c in self._courses}

        def decide(item: QStandardItem):
            course = by_id.get(item.data(_ID_ROLE))
            has_image = bool(course and _has_image(course))
            return Qt.CheckState.Checked if has_image else Qt.CheckState.Unchecked

        self._set_states(decide)

    @property
    def chosen_image_mode(self) -> CopyImageMode:
        return CopyImageMode(self.image_mode_combo.currentData() or CopyImageMode.NONE.value)

    def set_image_mode(self, mode: CopyImageMode) -> None:
        index = self.image_mode_combo.findData(CopyImageMode(mode).value)
        self.image_mode_combo.setCurrentIndex(max(0, index))

    def clear_all(self) -> None:
        self._set_states(lambda _it: Qt.CheckState.Unchecked)

    def set_checked(self, course_id: int, checked: bool) -> None:
        for item in self._items():
            if item.data(_ID_ROLE) == course_id:
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                break

    @property
    def checked_ids(self) -> list[int]:
        return [
            int(item.data(_ID_ROLE))
            for item in self._items()
            if item.checkState() == Qt.CheckState.Checked
        ]

    def checked_courses(self, checked_ids: list[int] | None = None) -> list[Course]:
        ids = set(self.checked_ids if checked_ids is None else checked_ids)
        return [c for c in self._courses if c.id in ids]
