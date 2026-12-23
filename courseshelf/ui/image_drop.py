"""支援選檔、拖放（Drag & Drop）與剪貼簿貼上的圖片預覽與暫存元件。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QImage,
    QImageReader,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.image_store import (
    ImageStore,
    UnsupportedImageError,
    get_placeholder_info,
    image_extension,
    is_supported_image_file,
)
from courseshelf.naming import sanitize_folder_name
from courseshelf.ui.cover import paint_placeholder
from courseshelf.ui import motion
from courseshelf.ui.fluent import Role, button, label, menu, menu_button
from courseshelf.ui.messages import inform
from courseshelf.ui.theme import current_colors


def qimage_to_png_bytes(qimage: QImage) -> bytes:
    """將剪貼簿中的 QImage 轉為記憶體中的 PNG 位元組。"""
    byte_array = QByteArray()
    buffer = QBuffer(byte_array)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    qimage.save(buffer, "PNG")
    buffer.close()
    return bytes(byte_array)


def extract_clipboard_image_bytes() -> bytes | None:
    """從系統剪貼簿擷取圖片位元組（支援直接複製的像素圖，以及在檔案總管複製的圖片檔）。"""
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return None
    mime = clipboard.mimeData()
    if mime is None:
        return None

    # 1. 檢查是否為複製的本機圖片檔案
    if mime.hasUrls():
        for qurl in mime.urls():
            if qurl.isLocalFile():
                local_path = Path(qurl.toLocalFile())
                if local_path.is_file() and is_supported_image_file(local_path):
                    try:
                        return local_path.read_bytes()
                    except OSError:
                        pass

    # 2. 檢查是否為點陣影像（如螢幕截圖或右鍵複製圖片）
    if mime.hasImage():
        qimg = clipboard.image()
        if not qimg.isNull():
            return qimage_to_png_bytes(qimg)

    return None


PREVIEW_SIZE = QSize(240, 137)  # 扣掉外框後是 16:9


def copy_image_to_clipboard(raw: bytes | None) -> bool:
    """把圖片放進剪貼簿，用原本的尺寸；沒有圖片或讀不出來時不動剪貼簿，回傳 False。"""
    clipboard = QGuiApplication.clipboard()
    if not raw or clipboard is None:
        return False
    buffer = QBuffer()
    buffer.setData(QByteArray(raw))
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)  # 手機照片依拍攝方向轉正
    image = reader.read()
    if image.isNull():
        return False
    clipboard.setImage(image)
    return True


class _ImagePreviewCanvas(QWidget):
    """預覽畫布：有圖片時繪製等比例預覽，無圖片時即時顯示講師名稱雜湊色塊與拖放提示。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(200, 84)  # 螢幕較矮時縮小，把位置讓給下面的按鈕與分類
        self.setMaximumHeight(PREVIEW_SIZE.height())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pixmap: QPixmap | None = None
        self._instructor: str = ""
        self._title: str = ""
        self._drag_active: bool = False

    def sizeHint(self) -> QSize:  # noqa: N802
        return PREVIEW_SIZE

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        motion.changing(self)
        self._pixmap = pixmap
        self.update()

    def set_placeholder_context(self, instructor: str, title: str) -> None:
        if self._pixmap is None and (instructor, title) != (self._instructor, self._title):
            motion.blend(self, ms=motion.SWAP)
            self.update()
        self._instructor = instructor
        self._title = title

    def set_drag_active(self, active: bool) -> None:
        self._drag_active = active
        self.update()
        motion.soften(self)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )

        rect = QRectF(self.rect().adjusted(2, 2, -2, -2))
        path = QPainterPath()
        path.addRoundedRect(rect, 8.0, 8.0)

        painter.save()
        painter.setClipPath(path)

        if self._pixmap is not None and not self._pixmap.isNull():
            painter.fillRect(rect, self.palette().window())
            ratio = self.devicePixelRatioF()  # 依螢幕縮放比例取樣，150% 時才不會模糊
            scaled = self._pixmap.scaled(
                (rect.size() * ratio).toSize(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            target = QRectF(0, 0, scaled.width() / ratio, scaled.height() / ratio)
            target.moveCenter(rect.center())
            painter.drawPixmap(target, scaled, QRectF(scaled.rect()))
        else:
            name, bg_hex = get_placeholder_info(self._instructor, self._title)
            hint_height = 32
            paint_placeholder(painter, rect, name, bg_hex, 22, label_area=rect.adjusted(0, 0, 0, -hint_height))

            hint_font = QFont(self.font())
            hint_font.setPointSize(9)
            painter.setFont(hint_font)
            painter.setPen(QColor(255, 255, 255, 220))
            bottom_area = QRectF(rect.left(), rect.bottom() - hint_height, rect.width(), hint_height - 8)
            painter.drawText(bottom_area, Qt.AlignmentFlag.AlignCenter, S.img_drop_hint)

        painter.restore()

        colors = current_colors()
        border_pen = QPen(
            QColor(colors.accent if self._drag_active else colors.border_strong),
            2.5 if self._drag_active else 1.2,
            Qt.PenStyle.DashLine if self._pixmap is None else Qt.PenStyle.SolidLine,
        )
        painter.setPen(border_pen)
        painter.drawPath(path)


class ImagePickerWidget(QWidget):
    """封裝圖片選取、拖放、剪貼簿貼上、網頁截圖與圖片離線 OCR 請求，並支援按下「儲存」時才正式寫入與清除舊檔。"""

    screenshot_requested = Signal()
    ocr_requested = Signal()
    user_image_loaded = Signal(bytes)

    def __init__(
        self,
        image_store: ImageStore,
        *,
        existing_filename: str = "",
        enable_web_screenshot: bool = False,
        enable_image_ocr: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._image_store = image_store
        self._original_filename = existing_filename.strip()
        self._current_existing_filename = self._original_filename
        self._pending_bytes: bytes | None = None
        self._pending_hint_name: str = ""
        self._ocr_busy: bool = False
        self._download_name = ""

        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._canvas = _ImagePreviewCanvas(self)
        layout.addWidget(self._canvas)

        self.btn_screenshot = button(S.img_btn_web_screenshot, self, on_click=self.screenshot_requested.emit)
        layout.addWidget(self.btn_screenshot)

        options = menu(self)
        self.act_choose = options.addAction(S.img_btn_choose)
        self.act_choose.triggered.connect(self.choose_file_dialog)
        self.act_paste = options.addAction(S.img_btn_paste)
        self.act_paste.triggered.connect(self.paste_from_clipboard)
        options.addSeparator()
        self.act_copy = options.addAction(S.action_copy_cover)
        self.act_copy.triggered.connect(self.copy_image)
        self.act_download = options.addAction(S.img_btn_download)
        self.act_download.setToolTip(S.img_btn_download_tip)
        self.act_download.triggered.connect(self.download_image)
        self.act_ocr = options.addAction(S.img_btn_ocr)
        self.act_ocr.triggered.connect(self.ocr_requested.emit)
        options.addSeparator()
        self.act_remove = options.addAction(S.img_btn_remove)
        self.act_remove.triggered.connect(self.clear_image)
        self.btn_options = menu_button(S.img_btn_options, self, options)
        layout.addWidget(self.btn_options)

        self.status_label = label("", self, Role.Caption, secondary=True, wrap=True)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        if not enable_web_screenshot:
            self.btn_screenshot.hide()
        if not enable_image_ocr:
            self.act_ocr.setVisible(False)

        self._refresh_initial_preview()

    def set_screenshot_busy(self, busy: bool) -> None:
        self.btn_screenshot.setEnabled(not busy)
        self.btn_screenshot.setText(S.form_btn_fetch_web_busy if busy else S.img_btn_web_screenshot)

    def set_ocr_busy(self, busy: bool) -> None:
        self._ocr_busy = busy
        self.act_ocr.setText(S.img_btn_ocr_busy if busy else S.img_btn_ocr)
        self._update_buttons()

    def set_status_message(self, message: str) -> None:
        cleaned = (message or "").strip()
        if cleaned:
            self.status_label.setText(cleaned)
            self.status_label.show()
        else:
            self.status_label.clear()
            self.status_label.hide()

    def set_placeholder_context(self, instructor: str, title: str) -> None:
        self._download_name = " - ".join(part.strip() for part in (instructor, title) if part.strip())
        self._canvas.set_placeholder_context(instructor, title)

    def has_image(self) -> bool:
        return self._pending_bytes is not None or bool(self._current_existing_filename)

    def get_current_image_bytes(self) -> bytes | None:
        if self._pending_bytes is not None:
            return self._pending_bytes
        if self._current_existing_filename:
            img_path = self._image_store.get_image_path(self._current_existing_filename)
            if img_path is not None and img_path.is_file():
                try:
                    return img_path.read_bytes()
                except OSError:
                    return None
        return None

    def load_from_bytes(
        self,
        raw_bytes: bytes,
        *,
        hint_name: str = "clipboard.png",
        user_initiated: bool = False,
    ) -> bool:
        qimg = QImage.fromData(raw_bytes)
        if qimg.isNull():
            inform(self, S.error_dialog_title, S.img_unsupported_msg)
            return False
        self._pending_bytes = raw_bytes
        self._pending_hint_name = hint_name
        self._canvas.set_pixmap(QPixmap.fromImage(qimg))
        self.set_status_message("")
        self._update_buttons()
        if user_initiated:
            self.user_image_loaded.emit(raw_bytes)
        return True

    def load_from_file(self, file_path: Path | str, *, user_initiated: bool = False) -> bool:
        path = Path(file_path)
        if not path.is_file() or not is_supported_image_file(path):
            inform(self, S.error_dialog_title, S.img_unsupported_msg)
            return False
        try:
            raw_bytes = path.read_bytes()
        except OSError as exc:
            inform(self, S.error_dialog_title, str(exc))
            return False
        return self.load_from_bytes(raw_bytes, hint_name=path.name, user_initiated=user_initiated)

    def choose_file_dialog(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            S.img_dialog_title,
            "",
            S.img_dialog_filter,
        )
        if selected:
            self.load_from_file(Path(selected), user_initiated=True)

    def paste_from_clipboard(self) -> bool:
        raw = extract_clipboard_image_bytes()
        if raw is None:
            inform(self, S.app_title, S.img_clipboard_empty_msg)
            return False
        return self.load_from_bytes(raw, hint_name="clipboard.png", user_initiated=True)

    def copy_image(self) -> None:
        copied = copy_image_to_clipboard(self.get_current_image_bytes())
        self.set_status_message(S.status_copied_cover if copied else S.status_no_cover)

    def download_image(self) -> None:
        """把目前的封面存到使用者選的位置，檔名預設是「講師 - 標題」。"""
        raw = self.get_current_image_bytes()
        extension = image_extension(raw) if raw else ""
        if not raw or not extension:
            inform(self, S.error_dialog_title, S.img_download_missing)
            return
        name = sanitize_folder_name(self._download_name, fallback=S.placeholder_course_label) + extension
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        selected, _ = QFileDialog.getSaveFileName(
            self, S.img_download_title, str(Path(folder) / name), f"{extension[1:].upper()} (*{extension})"
        )
        if not selected:
            return
        try:
            Path(selected).write_bytes(raw)
        except OSError as exc:
            inform(self, S.error_dialog_title, S.img_download_failed.format(error=exc.strerror or exc))
            return
        self.set_status_message(S.img_download_done.format(path=selected))

    def clear_image(self) -> None:
        self._pending_bytes = None
        self._pending_hint_name = ""
        self._current_existing_filename = ""
        self._canvas.set_pixmap(None)
        self.set_status_message("")
        self._update_buttons()

    def state(self) -> tuple[bytes | None, str]:
        """目前選的圖片；和開啟時不同，就是還沒儲存的修改。"""
        return self._pending_bytes, self._current_existing_filename

    def commit_changes(self) -> tuple[str, str]:
        """於使用者按下對話框「儲存」時呼叫。

        回傳 (最終應寫入資料庫的 image_filename, 已刪除或需從快取清除的舊檔名)。
        """
        deleted_old = ""
        if self._pending_bytes is not None:
            new_filename = self._image_store.save_image_from_bytes(
                self._pending_bytes,
                hint_filename=self._pending_hint_name,
            )
            if self._original_filename and self._original_filename != new_filename:
                self._image_store.delete_image(self._original_filename)
                deleted_old = self._original_filename
            return new_filename, deleted_old

        if not self._current_existing_filename and self._original_filename:
            self._image_store.delete_image(self._original_filename)
            deleted_old = self._original_filename
            return "", deleted_old

        return self._current_existing_filename, ""

    # ------------------------------------------------------------------
    # 拖放事件
    # ------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and (self._extract_dropped_image_path(mime) is not None or mime.hasImage()):
            self._canvas.set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        self._canvas.set_drag_active(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._canvas.set_drag_active(False)
        mime = event.mimeData()
        if mime is None:
            return
        img_path = self._extract_dropped_image_path(mime)
        if img_path is not None:
            if self.load_from_file(img_path, user_initiated=True):
                event.acceptProposedAction()
            return
        if mime.hasImage():
            img_data = mime.imageData()
            if isinstance(img_data, QImage) and not img_data.isNull():
                if self.load_from_bytes(qimage_to_png_bytes(img_data), user_initiated=True):
                    event.acceptProposedAction()

    @staticmethod
    def _extract_dropped_image_path(mime) -> Path | None:
        if mime.hasUrls():
            for qurl in mime.urls():
                if qurl.isLocalFile():
                    candidate = Path(qurl.toLocalFile())
                    if candidate.is_file() and is_supported_image_file(candidate):
                        return candidate
        return None

    def _refresh_initial_preview(self) -> None:
        if self._current_existing_filename:
            img_path = self._image_store.get_image_path(self._current_existing_filename)
            if img_path is not None:
                pix = QPixmap(str(img_path))
                if not pix.isNull():
                    self._canvas.set_pixmap(pix)
                else:
                    self._current_existing_filename = ""
            else:
                self._current_existing_filename = ""
        self._update_buttons()

    def _update_buttons(self) -> None:
        has_img = self.has_image()
        self.act_remove.setEnabled(has_img)
        self.act_copy.setEnabled(has_img)
        self.act_download.setEnabled(has_img)
        self.act_ocr.setEnabled(has_img and not self._ocr_busy)
