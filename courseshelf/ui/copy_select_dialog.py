"""挑選課程複製清單對話框：勾選想要的課程，再一鍵複製「網址與標題」或「百度網盤與標題」。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from courseshelf.i18n import S
from courseshelf.models import CopyListMode, Course

_ID_ROLE = Qt.ItemDataRole.UserRole + 1


def _cloud_tag(course: Course) -> str:
    url = (course.cloud_url or "").strip()
    if not url:
        return S.picker_tag_none
    if "baidu.com" in url.lower():
        return S.picker_tag_baidu
    return S.picker_tag_cloud


def _item_text(course: Course) -> str:
    head = f"{course.instructor}｜{course.title}" if course.instructor.strip() else course.title
    return f"{_cloud_tag(course)}  {head}"


def _search_blob(course: Course) -> str:
    return " ".join(
        [course.title, course.instructor, " ".join(course.tags), course.notes, course.url]
    ).lower()


class CopySelectDialog(QDialog):
    """挑課勾選視窗。

    結束後可讀取：
    - ``chosen_mode``：使用者按下的複製格式（取消時為 ``None``）
    - ``checked_ids``：最終勾選的課程 ID（依候選清單順序）
    - ``checked_courses()``：最終勾選的課程物件（依候選清單順序）
    """

    def __init__(
        self,
        courses: list[Course],
        initial_checked_ids: set[int] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(S.picker_title)
        self.resize(640, 620)

        self._courses = [c for c in courses if c.id is not None]
        self._blobs = {c.id: _search_blob(c) for c in self._courses}
        self.chosen_mode: CopyListMode | None = None
        initial = set(initial_checked_ids or set())

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        hint = QLabel(S.picker_hint)
        hint.setObjectName("SecondaryLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(S.picker_search_placeholder)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search_edit)

        batch_row = QHBoxLayout()
        self.btn_check_visible = QPushButton(S.picker_check_visible)
        self.btn_check_visible.clicked.connect(self.check_visible)
        self.btn_check_cloud = QPushButton(S.picker_check_cloud)
        self.btn_check_cloud.clicked.connect(self.check_only_cloud)
        self.btn_clear = QPushButton(S.picker_clear)
        self.btn_clear.clicked.connect(self.clear_all)
        batch_row.addWidget(self.btn_check_visible)
        batch_row.addWidget(self.btn_check_cloud)
        batch_row.addWidget(self.btn_clear)
        batch_row.addStretch(1)
        self.lbl_count = QLabel()
        self.lbl_count.setObjectName("SecondaryLabel")
        batch_row.addWidget(self.lbl_count)
        layout.addLayout(batch_row)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setUniformItemSizes(True)
        for course in self._courses:
            item = QListWidgetItem(_item_text(course))
            item.setData(_ID_ROLE, course.id)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(
                Qt.CheckState.Checked if course.id in initial else Qt.CheckState.Unchecked
            )
            self.list_widget.addItem(item)
        self.list_widget.itemPressed.connect(self._on_item_pressed)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.list_widget.itemChanged.connect(lambda _item: self._update_count())
        layout.addWidget(self.list_widget, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton(S.form_btn_cancel)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_copy_url = QPushButton(S.picker_copy_url)
        self.btn_copy_url.clicked.connect(lambda: self._finish(CopyListMode.URL_AND_TITLE))
        self.btn_copy_cloud = QPushButton(S.picker_copy_cloud)
        self.btn_copy_cloud.setObjectName("PrimaryButton")
        self.btn_copy_cloud.clicked.connect(lambda: self._finish(CopyListMode.CLOUD_AND_TITLE))
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_copy_url)
        btn_row.addWidget(self.btn_copy_cloud)
        layout.addLayout(btn_row)

        self._update_count()
        self.search_edit.setFocus()

    # ---- 內部 ----
    def _items(self) -> list[QListWidgetItem]:
        return [self.list_widget.item(i) for i in range(self.list_widget.count())]

    def _on_item_pressed(self, item: QListWidgetItem) -> None:
        self._pressed_state = (id(item), item.checkState())

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        # 點擊整列文字即可切換勾選；若點在勾選框上 Qt 已自行切換，就不再重複切換
        pressed = getattr(self, "_pressed_state", None)
        self._pressed_state = None
        if pressed is not None and pressed[0] == id(item) and pressed[1] != item.checkState():
            return
        self._toggle(item)

    @staticmethod
    def _toggle(item: QListWidgetItem) -> None:
        item.setCheckState(
            Qt.CheckState.Unchecked
            if item.checkState() == Qt.CheckState.Checked
            else Qt.CheckState.Checked
        )

    def _apply_filter(self, text: str) -> None:
        keywords = [k for k in text.lower().split() if k]
        for item in self._items():
            blob = self._blobs.get(item.data(_ID_ROLE), "")
            item.setHidden(bool(keywords) and not all(k in blob for k in keywords))

    def _update_count(self) -> None:
        checked = len(self.checked_ids)
        self.lbl_count.setText(S.picker_count.format(checked=checked, total=len(self._courses)))
        self.btn_copy_url.setEnabled(checked > 0)
        self.btn_copy_cloud.setEnabled(checked > 0)

    def _set_states(self, decide) -> None:
        self.list_widget.blockSignals(True)
        try:
            for item in self._items():
                state = decide(item)
                if state is not None:
                    item.setCheckState(state)
        finally:
            self.list_widget.blockSignals(False)
        self._update_count()

    def _finish(self, mode: CopyListMode) -> None:
        if not self.checked_ids:
            return
        self.chosen_mode = mode
        self.accept()

    # ---- 公開操作（亦供測試使用）----
    def check_visible(self) -> None:
        self._set_states(lambda it: None if it.isHidden() else Qt.CheckState.Checked)

    def check_only_cloud(self) -> None:
        by_id = {c.id: c for c in self._courses}

        def decide(item: QListWidgetItem):
            course = by_id.get(item.data(_ID_ROLE))
            has_cloud = bool(course and (course.cloud_url or "").strip())
            return Qt.CheckState.Checked if has_cloud else Qt.CheckState.Unchecked

        self._set_states(decide)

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

    def checked_courses(self) -> list[Course]:
        ids = set(self.checked_ids)
        return [c for c in self._courses if c.id in ids]
