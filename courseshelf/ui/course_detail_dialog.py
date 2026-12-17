"""課程詳細資訊面板對話框（顯示大圖、完整筆記、加入日期與安全開啟 https:// 課程頁）。"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.image_store import ImageStore, get_placeholder_info
from courseshelf.models import Course
from courseshelf.url_parser import extract_site_label, is_safe_https_url


def format_iso_to_local(iso_str: str) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


class _LargeCoverBanner(QWidget):
    """詳細面板上方的大圖顯示區（若無圖片則顯示講師雜湊色塊）。"""

    def __init__(self, pixmap: QPixmap | None, instructor: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._instructor = instructor
        self._title = title
        self.setMinimumHeight(270)
        self.setMaximumHeight(340)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 10.0, 10.0)
        painter.setClipPath(path)

        if self._pixmap is not None and not self._pixmap.isNull():
            painter.fillRect(rect, QColor("#14171F"))
            scaled = self._pixmap.scaled(
                rect.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (rect.width() - scaled.width()) / 2.0
            y = (rect.height() - scaled.height()) / 2.0
            painter.drawPixmap(int(x), int(y), scaled)
        else:
            label, bg_hex = get_placeholder_info(self._instructor, self._title)
            painter.fillRect(rect, QColor(bg_hex))
            font = QFont(self.font())
            font.setPointSize(42)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)


def open_course_url_safely(parent: QWidget | None, url: str) -> bool:
    """用系統預設瀏覽器開啟課程頁，嚴格限制僅接受 https:// 網址。"""
    cleaned = url.strip()
    if not is_safe_https_url(cleaned):
        QMessageBox.warning(
            parent,
            S.url_invalid_scheme_title,
            S.url_invalid_scheme_msg,
        )
        return False
    return QDesktopServices.openUrl(QUrl(cleaned))


class CourseDetailDialog(QDialog):
    """雙擊卡片時開啟的詳細資訊面板。"""

    ACTION_NONE = 0
    ACTION_EDIT = 1
    ACTION_DELETE = 2

    def __init__(
        self,
        course: Course,
        image_store: ImageStore,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._course = course
        self._image_store = image_store
        self.requested_action: int = self.ACTION_NONE

        self.setWindowTitle(S.detail_window_title)
        self.setMinimumSize(640, 620)
        self.resize(680, 660)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # 1. 大圖顯示
        pix: QPixmap | None = None
        if self._course.image_filename:
            img_path = self._image_store.get_image_path(self._course.image_filename)
            if img_path is not None:
                loaded = QPixmap(str(img_path))
                if not loaded.isNull():
                    pix = loaded

        banner = _LargeCoverBanner(pix, self._course.instructor, self._course.title, self)
        root.addWidget(banner)

        # 2. 標題與後設資料卡片
        info_card = QFrame(self)
        info_card.setObjectName("DetailHeaderCard")
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(16, 14, 16, 14)
        info_layout.setSpacing(8)

        title_label = QLabel(self._course.title, info_card)
        title_font = QFont(title_label.font())
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setWordWrap(True)
        title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(title_label)

        site_label = extract_site_label(self._course.url) or S.card_no_site
        instructor_str = self._course.instructor.strip() or S.card_no_instructor
        added_str = format_iso_to_local(self._course.created_at)
        updated_str = format_iso_to_local(self._course.updated_at)

        meta_text = (
            f"{S.detail_instructor_label}{instructor_str}    |    "
            f"{S.detail_site_label}{site_label}    |    "
            f"{S.detail_added_date_label}{added_str}    |    "
            f"{S.detail_updated_date_label}{updated_str}"
        )
        meta_label = QLabel(meta_text, info_card)
        meta_label.setObjectName("SecondaryLabel")
        meta_label.setWordWrap(True)
        meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(meta_label)

        tags_str = "  ".join(f"#{t}" for t in self._course.tags) if self._course.tags else S.detail_no_tags
        tags_label = QLabel(f"{S.detail_tags_label}{tags_str}", info_card)
        tags_label.setWordWrap(True)
        tags_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(tags_label)

        url_display = self._course.url.strip() or S.detail_no_url
        url_label = QLabel(f"{S.detail_url_label}{url_display}", info_card)
        url_label.setObjectName("MutedLabel")
        url_label.setWordWrap(True)
        url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(url_label)

        root.addWidget(info_card)

        # 3. 完整筆記（可捲動與選取複製）
        notes_header = QLabel(S.detail_notes_label, self)
        nh_font = QFont(notes_header.font())
        nh_font.setBold(True)
        notes_header.setFont(nh_font)
        root.addWidget(notes_header)

        self.notes_view = QPlainTextEdit(self)
        self.notes_view.setReadOnly(True)
        self.notes_view.setPlainText(
            self._course.notes.strip() if self._course.notes.strip() else S.card_no_notes
        )
        root.addWidget(self.notes_view, stretch=1)

        # 4. 底部操作按鈕列
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_open_url = QPushButton(S.detail_btn_open_url, self)
        self.btn_open_url.setObjectName("PrimaryButton")
        safe_https = is_safe_https_url(self._course.url)
        self.btn_open_url.setEnabled(safe_https)
        if not safe_https:
            self.btn_open_url.setToolTip(S.detail_btn_open_url_disabled_tip)
        self.btn_open_url.clicked.connect(self._on_open_url)
        btn_row.addWidget(self.btn_open_url)

        btn_row.addStretch(1)

        self.btn_edit = QPushButton(S.detail_btn_edit, self)
        self.btn_delete = QPushButton(S.detail_btn_delete, self)
        self.btn_delete.setObjectName("DangerButton")
        self.btn_close = QPushButton(S.detail_btn_close, self)

        self.btn_edit.clicked.connect(self._on_edit)
        self.btn_delete.clicked.connect(self._on_delete)
        self.btn_close.clicked.connect(self.accept)

        btn_row.addWidget(self.btn_edit)
        btn_row.addWidget(self.btn_delete)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def _on_open_url(self) -> None:
        open_course_url_safely(self, self._course.url)

    def _on_edit(self) -> None:
        self.requested_action = self.ACTION_EDIT
        self.accept()

    def _on_delete(self) -> None:
        reply = QMessageBox.question(
            self,
            S.confirm_delete_title,
            S.confirm_delete_msg.format(title=self._course.title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.requested_action = self.ACTION_DELETE
            self.accept()
