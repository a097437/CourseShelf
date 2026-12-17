"""新增／編輯課程對話框（含 Coloso 網址自動辨識、重複網址提醒、標籤自動完成與圖片拖放）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCompleter,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from courseshelf.db import CourseDatabase
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import Course, CourseInput
from courseshelf.ui.image_drop import ImagePickerWidget, extract_clipboard_image_bytes
from courseshelf.ui.tag_input import CommaTagLineEdit
from courseshelf.url_parser import parse_course_url


class CourseFormDialog(QDialog):
    """新增或編輯單門課程的對話框。"""

    def __init__(
        self,
        db: CourseDatabase,
        image_store: ImageStore,
        *,
        course: Course | None = None,
        initial_url: str = "",
        initial_image_bytes: bytes | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._image_store = image_store
        self._editing_course = course
        self._last_auto_instructor: str = ""
        self._result_input: CourseInput | None = None
        self._deleted_old_image: str = ""
        self._delete_requested: bool = False

        self.setWindowTitle(S.form_edit_title if course is not None else S.form_add_title)
        self.setMinimumWidth(560)
        self.setAcceptDrops(True)

        self._build_ui()
        self._populate_initial_state(
            course=course,
            initial_url=initial_url,
            initial_image_bytes=initial_image_bytes,
        )

    @property
    def result_input(self) -> CourseInput | None:
        return self._result_input

    @property
    def deleted_old_image(self) -> str:
        return self._deleted_old_image

    @property
    def delete_requested(self) -> bool:
        return self._delete_requested

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        # 1. 網址與自動辨識／重複提醒
        url_box = QVBoxLayout()
        url_box.setContentsMargins(0, 0, 0, 0)
        url_box.setSpacing(5)

        self.url_edit = QLineEdit(self)
        self.url_edit.setPlaceholderText(S.form_url_placeholder)
        self.url_edit.setClearButtonEnabled(True)
        url_box.addWidget(self.url_edit)

        self.url_info_label = QLabel("", self)
        self.url_info_label.setObjectName("SecondaryLabel")
        self.url_info_label.setWordWrap(True)
        self.url_info_label.hide()
        url_box.addWidget(self.url_info_label)

        self.dup_banner = QFrame(self)
        self.dup_banner.setObjectName("WarningBanner")
        dup_layout = QVBoxLayout(self.dup_banner)
        dup_layout.setContentsMargins(10, 8, 10, 8)
        dup_layout.setSpacing(3)
        self.dup_label = QLabel("", self.dup_banner)
        self.dup_label.setObjectName("WarningBannerText")
        self.dup_label.setWordWrap(True)
        dup_layout.addWidget(self.dup_label)
        self.dup_banner.hide()
        url_box.addWidget(self.dup_banner)

        form.addRow(S.form_url_label, url_box)

        # 2. 講師（附既有講師自動完成）
        self.instructor_edit = QLineEdit(self)
        self.instructor_edit.setPlaceholderText(S.form_instructor_placeholder)
        instructors = self._db.list_all_instructors()
        if instructors:
            inst_completer = QCompleter(instructors, self)
            inst_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            inst_completer.setFilterMode(Qt.MatchFlag.MatchContains)
            self.instructor_edit.setCompleter(inst_completer)
        form.addRow(S.form_instructor_label, self.instructor_edit)

        # 3. 課程名稱（必填）
        self.title_edit = QLineEdit(self)
        self.title_edit.setPlaceholderText(S.form_title_placeholder)
        form.addRow(S.form_title_label, self.title_edit)

        # 4. 分類標籤（逗號分隔 + 自動完成）
        self.tags_edit = CommaTagLineEdit(self._db.list_all_tag_names(), self)
        self.tags_edit.setPlaceholderText(S.form_tags_placeholder)
        form.addRow(S.form_tags_label, self.tags_edit)

        # 5. 筆記
        self.notes_edit = QPlainTextEdit(self)
        self.notes_edit.setPlaceholderText(S.form_notes_placeholder)
        self.notes_edit.setMinimumHeight(96)
        self.notes_edit.setMaximumHeight(140)
        form.addRow(S.form_notes_label, self.notes_edit)

        # 6. 圖片選擇／拖放／貼上
        existing_img = self._editing_course.image_filename if self._editing_course else ""
        self.image_picker = ImagePickerWidget(
            self._image_store,
            existing_filename=existing_img,
            parent=self,
        )
        form.addRow(S.form_image_label, self.image_picker)

        root.addLayout(form)

        # 底部按鈕列
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 0)
        btn_row.setSpacing(10)

        if self._editing_course is not None:
            self.btn_delete = QPushButton(S.form_btn_delete, self)
            self.btn_delete.setObjectName("DangerButton")
            self.btn_delete.clicked.connect(self._on_delete_clicked)
            btn_row.addWidget(self.btn_delete)

        btn_row.addStretch(1)

        self.btn_cancel = QPushButton(S.form_btn_cancel, self)
        self.btn_save = QPushButton(S.form_btn_save, self)
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.setDefault(True)

        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self._on_save_clicked)

        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        # 事件綁定
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.instructor_edit.textChanged.connect(self._sync_placeholder_preview)
        self.title_edit.textChanged.connect(self._sync_placeholder_preview)

        # 在對話框中若剪貼簿有圖片且焦點不在文字輸入框（或按 Alt+V），亦支援 Ctrl+V 直接貼圖
        paste_img_shortcut = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste_img_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        paste_img_shortcut.activated.connect(self._on_window_paste_shortcut)

    def _populate_initial_state(
        self,
        *,
        course: Course | None,
        initial_url: str,
        initial_image_bytes: bytes | None,
    ) -> None:
        if course is not None:
            self.instructor_edit.setText(course.instructor)
            self.title_edit.setText(course.title)
            self.tags_edit.set_tags(course.tags)
            self.notes_edit.setPlainText(course.notes)
            self.url_edit.setText(course.url)
        else:
            if initial_url:
                self.url_edit.setText(initial_url)
            if initial_image_bytes is not None:
                self.image_picker.load_from_bytes(initial_image_bytes, hint_name="clipboard.png")

        self._sync_placeholder_preview()

        if not self.title_edit.text().strip():
            self.title_edit.setFocus()

    def _on_url_changed(self, raw_url: str) -> None:
        parsed = parse_course_url(raw_url)
        info_parts: list[str] = []

        if parsed.is_coloso and parsed.guessed_instructor:
            info_parts.append(
                S.url_recognized_coloso_with_instructor.format(
                    site=parsed.site_label,
                    instructor=parsed.guessed_instructor,
                )
            )
            # 僅在講師欄位目前為空，或仍維持上一次自動推測的值時才自動填入
            current_inst = self.instructor_edit.text().strip()
            if not current_inst or current_inst == self._last_auto_instructor:
                self._last_auto_instructor = parsed.guessed_instructor
                self.instructor_edit.setText(parsed.guessed_instructor)
        elif parsed.site_label:
            info_parts.append(S.url_recognized_site_only.format(site=parsed.site_label))

        if raw_url.strip() and not parsed.is_https:
            info_parts.append(S.url_non_https_hint)

        if info_parts:
            self.url_info_label.setText("  ".join(info_parts))
            self.url_info_label.show()
        else:
            self.url_info_label.clear()
            self.url_info_label.hide()

        # 檢查重複網址（忽略查詢參數與結尾斜線，編輯時排除自身）
        exclude_id = self._editing_course.id if self._editing_course is not None else None
        duplicates = self._db.find_duplicates_by_url(raw_url, exclude_course_id=exclude_id)
        if duplicates:
            lines = [S.duplicate_url_warning_header]
            for dup in duplicates:
                if dup.instructor.strip():
                    lines.append(
                        S.duplicate_url_item.format(
                            instructor=dup.instructor.strip(),
                            title=dup.title,
                        )
                    )
                else:
                    lines.append(S.duplicate_url_item_no_instructor.format(title=dup.title))
            self.dup_label.setText("\n".join(lines))
            self.dup_banner.show()
        else:
            self.dup_label.clear()
            self.dup_banner.hide()

    def _sync_placeholder_preview(self) -> None:
        self.image_picker.set_placeholder_context(
            self.instructor_edit.text(),
            self.title_edit.text(),
        )

    def _on_window_paste_shortcut(self) -> None:
        focused = self.focusWidget()
        # 當焦點不在文字編輯元件時，Ctrl+V 可直接將剪貼簿中的圖片貼入封面
        if not isinstance(focused, (QLineEdit, QPlainTextEdit)):
            raw = extract_clipboard_image_bytes()
            if raw is not None:
                self.image_picker.load_from_bytes(raw, hint_name="clipboard.png")

    def _on_save_clicked(self) -> None:
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(
                self,
                S.validation_title_required_title,
                S.validation_title_required_msg,
            )
            self.title_edit.setFocus()
            return

        saved_img_name, deleted_old = self.image_picker.commit_changes()
        self._deleted_old_image = deleted_old
        self._result_input = CourseInput(
            title=title,
            instructor=self.instructor_edit.text().strip(),
            url=self.url_edit.text().strip(),
            tags=self.tags_edit.get_tags(),
            notes=self.notes_edit.toPlainText().strip(),
            image_filename=saved_img_name,
        )
        self.accept()

    def _on_delete_clicked(self) -> None:
        if self._editing_course is None:
            return
        reply = QMessageBox.question(
            self,
            S.confirm_delete_title,
            S.confirm_delete_msg.format(title=self._editing_course.title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._delete_requested = True
            self.accept()

    # 支援將圖片檔直接拖曳至對話框任意位置
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        self.image_picker.dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.image_picker.dropEvent(event)
