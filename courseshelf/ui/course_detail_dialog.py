"""課程詳細資訊面板對話框（顯示大圖、價格、進度、雲端連結與提取碼／解壓密碼一鍵複製、本機資料夾一鍵開啟）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, QTimer, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPixmap,
)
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
from courseshelf.models import (
    Course,
    DownloadStatus,
    SubtitleType,
    WatchStatus,
    format_price,
)
from courseshelf.url_parser import (
    detect_cloud_provider_label,
    extract_site_label,
    is_safe_https_url,
)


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


def download_status_label(value: str) -> str:
    mapping = {
        DownloadStatus.NOT_DOWNLOADED.value: S.dl_not_downloaded,
        DownloadStatus.DOWNLOADING.value: S.dl_downloading,
        DownloadStatus.PENDING_EXTRACT.value: S.dl_pending_extract,
        DownloadStatus.PENDING_UPLOAD.value: S.dl_pending_upload,
        DownloadStatus.UPLOADED_CLOUD.value: S.dl_uploaded_cloud,
        DownloadStatus.ARCHIVED_HDD.value: S.dl_archived_hdd,
        DownloadStatus.DUAL_BACKUP.value: S.dl_dual_backup,
    }
    return mapping.get(value, S.dl_not_downloaded)


def watch_status_label(value: str) -> str:
    mapping = {
        WatchStatus.UNWATCHED.value: S.watch_unwatched,
        WatchStatus.WATCHING.value: S.watch_watching,
        WatchStatus.COMPLETED.value: S.watch_completed,
    }
    return mapping.get(value, S.watch_unwatched)


def subtitle_type_label(value: str) -> str:
    mapping = {
        SubtitleType.ZH_TW.value: S.sub_zh_tw,
        SubtitleType.ZH_CN.value: S.sub_zh_cn,
        SubtitleType.MACHINE_ZH.value: S.sub_machine_zh,
        SubtitleType.FOREIGN.value: S.sub_foreign,
        SubtitleType.NONE.value: S.sub_none,
    }
    return mapping.get(value, "")


class _LargeCoverBanner(QWidget):
    """詳細面板上方的大圖顯示區（若無圖片則顯示講師雜湊色塊）。"""

    def __init__(self, pixmap: QPixmap | None, instructor: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._instructor = instructor
        self._title = title
        self.setMinimumHeight(230)
        self.setMaximumHeight(300)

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
    """用系統預設瀏覽器開啟課程頁或雲端連結，嚴格限制僅接受 https:// 網址。"""
    cleaned = url.strip()
    if not is_safe_https_url(cleaned):
        QMessageBox.warning(
            parent,
            S.url_invalid_scheme_title,
            S.url_invalid_scheme_msg,
        )
        return False
    return QDesktopServices.openUrl(QUrl(cleaned))


def open_local_folder_safely(parent: QWidget | None, folder_path: str) -> bool:
    """開啟本機課程資料夾，若路徑不存在（例如外接硬碟未連接）則顯示友善提醒。"""
    cleaned = folder_path.strip()
    if not cleaned:
        return False
    target = Path(cleaned)
    if not target.is_dir():
        QMessageBox.warning(
            parent,
            S.detail_folder_missing_title,
            S.detail_folder_missing_msg.format(path=cleaned),
        )
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))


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
        self.resize(700, 700)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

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
        info_layout.setContentsMargins(16, 12, 16, 12)
        info_layout.setSpacing(6)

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
        price_str = format_price(self._course.price_amount, self._course.price_currency) or S.detail_price_unset
        dl_str = download_status_label(self._course.download_status)
        watch_str = watch_status_label(self._course.watch_status)

        meta_line1 = (
            f"{S.detail_instructor_label}{instructor_str}    |    "
            f"{S.detail_site_label}{site_label}    |    "
            f"{S.detail_price_label}{price_str}"
        )
        meta_lbl1 = QLabel(meta_line1, info_card)
        meta_lbl1.setObjectName("SecondaryLabel")
        meta_lbl1.setWordWrap(True)
        meta_lbl1.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(meta_lbl1)

        attr_parts: list[str] = []
        sub_lbl = subtitle_type_label(self._course.subtitle_type)
        if sub_lbl:
            attr_parts.append(sub_lbl)
        if self._course.has_assets:
            attr_parts.append(S.attr_has_assets_full)
        attr_text = " · ".join(attr_parts) if attr_parts else S.sub_unset

        added_str = format_iso_to_local(self._course.created_at)
        updated_str = format_iso_to_local(self._course.updated_at)
        meta_line2 = (
            f"{S.detail_download_label}{dl_str}    |    "
            f"{S.detail_watch_label}{watch_str}    |    "
            f"{S.detail_subtitle_label}{attr_text}"
        )
        meta_lbl2 = QLabel(meta_line2, info_card)
        meta_lbl2.setObjectName("SecondaryLabel")
        meta_lbl2.setWordWrap(True)
        meta_lbl2.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(meta_lbl2)

        tags_str = "  ".join(f"#{t}" for t in self._course.tags) if self._course.tags else S.detail_no_tags
        tags_label = QLabel(
            f"{S.detail_tags_label}{tags_str}    |    {S.detail_added_date_label}{added_str}    |    {S.detail_updated_date_label}{updated_str}",
            info_card,
        )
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

        # 3. 雲端下載與本機檔案操作卡（若有任一欄位填寫則顯示）
        has_cloud_or_local = any(
            [
                self._course.cloud_url.strip(),
                self._course.cloud_passcode.strip(),
                self._course.archive_password.strip(),
                self._course.local_folder.strip(),
            ]
        )
        if has_cloud_or_local:
            res_card = QFrame(self)
            res_card.setObjectName("DetailHeaderCard")
            res_layout = QVBoxLayout(res_card)
            res_layout.setContentsMargins(14, 10, 14, 10)
            res_layout.setSpacing(6)

            detail_lines: list[str] = []
            if self._course.cloud_url.strip():
                provider = detect_cloud_provider_label(self._course.cloud_url)
                detail_lines.append(f"{S.detail_cloud_url_label}[{provider}] {self._course.cloud_url.strip()}")
            pwd_parts: list[str] = []
            if self._course.cloud_passcode.strip():
                pwd_parts.append(f"{S.detail_cloud_passcode_label}{self._course.cloud_passcode.strip()}")
            if self._course.archive_password.strip():
                pwd_parts.append(f"{S.detail_archive_pwd_label}{self._course.archive_password.strip()}")
            if pwd_parts:
                detail_lines.append("    |    ".join(pwd_parts))
            if self._course.local_folder.strip():
                detail_lines.append(f"{S.detail_local_folder_label}{self._course.local_folder.strip()}")

            res_text_lbl = QLabel("\n".join(detail_lines), res_card)
            res_text_lbl.setObjectName("SecondaryLabel")
            res_text_lbl.setWordWrap(True)
            res_text_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            res_layout.addWidget(res_text_lbl)

            quick_row = QHBoxLayout()
            quick_row.setContentsMargins(0, 2, 0, 0)
            quick_row.setSpacing(8)

            if self._course.cloud_url.strip():
                self.btn_open_cloud = QPushButton(S.detail_btn_open_cloud, res_card)
                self.btn_open_cloud.setEnabled(is_safe_https_url(self._course.cloud_url))
                self.btn_open_cloud.clicked.connect(
                    lambda: open_course_url_safely(self, self._course.cloud_url)
                )
                quick_row.addWidget(self.btn_open_cloud)

            if self._course.cloud_passcode.strip():
                self.btn_copy_passcode = QPushButton(S.detail_btn_copy_passcode, res_card)
                self.btn_copy_passcode.clicked.connect(
                    lambda: self._copy_with_feedback(
                        self.btn_copy_passcode,
                        S.detail_btn_copy_passcode,
                        self._course.cloud_passcode.strip(),
                    )
                )
                quick_row.addWidget(self.btn_copy_passcode)

            if self._course.archive_password.strip():
                self.btn_copy_archive_pwd = QPushButton(S.detail_btn_copy_archive_pwd, res_card)
                self.btn_copy_archive_pwd.clicked.connect(
                    lambda: self._copy_with_feedback(
                        self.btn_copy_archive_pwd,
                        S.detail_btn_copy_archive_pwd,
                        self._course.archive_password.strip(),
                    )
                )
                quick_row.addWidget(self.btn_copy_archive_pwd)

            if self._course.local_folder.strip():
                self.btn_open_folder = QPushButton(S.detail_btn_open_folder, res_card)
                self.btn_open_folder.clicked.connect(
                    lambda: open_local_folder_safely(self, self._course.local_folder)
                )
                quick_row.addWidget(self.btn_open_folder)

            quick_row.addStretch(1)
            res_layout.addLayout(quick_row)
            root.addWidget(res_card)

        # 4. 完整筆記（可捲動與選取複製）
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

        # 5. 底部操作按鈕列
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

    def _copy_with_feedback(self, button: QPushButton, original_label: str, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        button.setText(S.detail_copied_temp)
        QTimer.singleShot(1400, lambda: button.setText(original_label) if button else None)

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
