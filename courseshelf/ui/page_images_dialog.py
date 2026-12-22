"""挑選網頁圖片：列出課程網頁裡的圖片，勾選後下載到資料夾，或選一張當封面。"""

from __future__ import annotations

from bisect import bisect
from pathlib import Path
import threading

from PySide6.QtCore import QEvent, QModelIndex, QRect, QRectF, QSize, QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QImage,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import QFileDialog, QListView, QStyle, QStyledItemDelegate

from courseshelf import page_images
from courseshelf.i18n import S
from courseshelf.page_images import PageImage
from courseshelf.ui.course_delegate import paint_checkbox
from courseshelf.ui.fluent import ButtonStyle, Notice, ProgressLine, Role, button, check, label
from courseshelf.ui.form_widgets import hbox
from courseshelf.ui.theme import Tone, current_colors
from courseshelf.ui.work_dialog import WorkDialog

_IMAGE_ROLE = Qt.ItemDataRole.UserRole + 1
_TILE = QSize(212, 190)
_PAD = 6
_PREVIEW_HEIGHT = 128
_CHECKBOX = 22

# 視窗關閉後仍在收尾的執行緒要留住參考，否則 Qt 會銷毀執行中的 QThread 而中止程式
_RUNNING: set[QThread] = set()


def _start(thread: QThread) -> None:
    _RUNNING.add(thread)
    thread.finished.connect(lambda: _RUNNING.discard(thread))
    thread.finished.connect(thread.deleteLater)
    thread.start()


class _LoadThread(QThread):
    found = Signal(int)
    loaded = Signal(object, QImage)
    completed = Signal(bool)

    def __init__(self, url: str) -> None:
        super().__init__(None)
        self._url = url
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        truncated = False
        try:
            truncated = page_images.load_page_images(
                self._url,
                lambda image: self.loaded.emit(image, QImage.fromData(image.thumb_png)),
                self.found.emit,
                self._cancel.is_set,
            )
        finally:
            self.completed.emit(truncated)


class _SaveThread(QThread):
    saved = Signal(int, str)  # 張數、錯誤訊息

    def __init__(self, images: list[PageImage], folder: Path) -> None:
        super().__init__(None)
        self._images = images
        self._folder = folder

    def run(self) -> None:
        try:
            self.saved.emit(len(page_images.save_images(self._images, self._folder)), "")
        except OSError as exc:
            self.saved.emit(0, exc.strerror or str(exc))


class _TileDelegate(QStyledItemDelegate):
    """預覽圖、勾選框、實際尺寸；不能勾選的圖片畫淡一點。"""

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802
        return _TILE

    def paint(self, painter: QPainter, option, index) -> None:
        image = index.data(_IMAGE_ROLE)
        if image is None:
            return
        c = current_colors()
        flags = index.flags()
        enabled = bool(flags & Qt.ItemFlag.ItemIsEnabled)
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        state = option.state
        hovered = enabled and bool(state & QStyle.StateFlag.State_MouseOver)
        focused = bool(state & QStyle.StateFlag.State_HasFocus)

        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        tile = QRectF(option.rect).adjusted(_PAD, _PAD, -_PAD, -_PAD)
        width = 2.0 if checked or focused else 1.0
        painter.setPen(QPen(QColor(c.accent if checked or focused else c.border_control), width))
        painter.setBrush(QColor(c.bg_card_selected if checked else c.bg_card_hover if hovered else c.bg_card))
        painter.drawRoundedRect(tile.adjusted(1, 1, -1, -1), 8, 8)

        preview = QRectF(tile.left() + 6, tile.top() + 6, tile.width() - 12, _PREVIEW_HEIGHT)
        path = QPainterPath()
        path.addRoundedRect(preview, 5, 5)
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(preview, QColor(c.bg_window))
        pixmap = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            size = pixmap.size().scaled(preview.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            spot = QRectF(0, 0, size.width(), size.height())
            spot.moveCenter(preview.center())
            painter.setOpacity(1.0 if enabled else 0.45)
            painter.drawPixmap(spot, pixmap, QRectF(pixmap.rect()))
        painter.restore()

        if enabled:
            box = QRect(int(preview.left()) + 6, int(preview.top()) + 6, _CHECKBOX, _CHECKBOX)
            paint_checkbox(painter, box, checked, c)

        text = QRectF(preview.left() + 2, preview.bottom() + 6, preview.width() - 4, tile.bottom() - preview.bottom() - 12)
        painter.setPen(QColor(c.text_primary if enabled else c.text_secondary))
        size_text = S.page_images_size.format(width=image.width, height=image.height)
        painter.drawText(text, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, size_text)
        if not image.is_large:
            painter.setPen(QColor(c.text_secondary))
            painter.drawText(text, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, S.page_images_small)
        painter.restore()

    def editorEvent(self, event, model, _option, index) -> bool:  # noqa: N802
        """點整張圖就能勾選，不必對準小方框；空白鍵也可以。"""
        clicked = event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
        pressed = event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Select)
        if not (clicked or pressed) or not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return event.type() == QEvent.Type.MouseButtonDblClick
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        state = Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked
        return model.setData(index, state.value, Qt.ItemDataRole.CheckStateRole)


class PageImagesDialog(WorkDialog):
    """按下「設為封面」後，`cover_bytes` 是選到的圖片內容。"""

    def __init__(self, url: str, *, folder: str = "", parent=None) -> None:
        super().__init__(S.page_images_title, parent)
        self.setMinimumSize(600, 460)
        self.fit_to_screen(QSize(940, 720))
        self.cover_bytes: bytes | None = None
        self._folder = folder
        self._saved_to = ""
        self._total = 0
        self._received = 0
        self._loading = True
        self._truncated = False
        self._saving = False
        self._keys: list[tuple[bool, int]] = []

        self.status_label = label(S.page_images_finding, self, secondary=True, wrap=True)
        self.body.addWidget(self.status_label)
        self.progress = ProgressLine(self)
        self.progress.setRange(0, 0)
        self.progress.setAccessibleName(S.page_images_finding)
        self.body.addWidget(self.progress)
        self.notice = Notice(self, Tone.CAUTION)
        self.body.addWidget(self.notice)

        self.chk_small = check(S.page_images_include_small, self, tip=S.page_images_include_small_tip)
        self.chk_small.toggled.connect(self._apply_small_filter)
        self.btn_all = button(S.page_images_check_all, self, on_click=lambda: self._check_all(True))
        self.btn_none = button(
            S.page_images_check_none, self, style=ButtonStyle.Subtle, on_click=lambda: self._check_all(False)
        )
        tools = hbox(self.btn_all, self.btn_none)
        tools.addStretch(1)
        tools.addWidget(self.chk_small)
        self.body.addLayout(tools)

        self.model = QStandardItemModel(self)
        self.model.itemChanged.connect(lambda _item: self._update_actions())
        self.view = QListView(self)
        self.view.setModel(self.model)
        self.view.setItemDelegate(_TileDelegate(self.view))
        self.view.setAccessibleName(S.page_images_title)
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        self.view.setUniformItemSizes(True)
        self.view.setSpacing(0)
        self.view.setMouseTracking(True)
        self.view.setFrameShape(QListView.Shape.NoFrame)
        self.view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.view.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.view.viewport().setBackgroundRole(QPalette.ColorRole.Window)
        self.body.addWidget(self.view, 1)

        self.btn_open = button(S.page_images_open_folder, self, icon="folder", on_click=self._open_folder)
        self.btn_open.hide()
        self.add_side_action(self.btn_open)
        self.btn_cover = button(
            S.page_images_set_cover, self, icon="image", tip=S.page_images_set_cover_tip, on_click=self._use_as_cover
        )
        self.add_action(self.btn_cover)
        self.btn_download = button(
            S.page_images_download, self, icon="download", style=ButtonStyle.Accent, on_click=self.choose_folder_and_save
        )
        self.add_action(self.btn_download, default=True)
        self.add_action(button(S.msg_btn_close, self, on_click=self.reject))
        self._update_actions()

        self._thread = _LoadThread(url)
        self._thread.found.connect(self._on_found)
        self._thread.loaded.connect(self._on_loaded)
        self._thread.completed.connect(self._on_completed)
        self._cancel_loading = self._thread.cancel
        _start(self._thread)

    # ---------------------------------------------------------------- 載入

    def _on_found(self, total: int) -> None:
        self._total = total
        self.progress.setRange(0, max(1, total))
        self._update_status()

    def _on_loaded(self, image: PageImage, thumb: QImage) -> None:
        item = QStandardItem()
        item.setData(image, _IMAGE_ROLE)
        item.setData(QPixmap.fromImage(thumb), Qt.ItemDataRole.DecorationRole)
        name = S.page_images_item_name.format(name=image.name, width=image.width, height=image.height)
        item.setData(name, Qt.ItemDataRole.AccessibleTextRole)
        item.setToolTip(name)
        item.setCheckState(Qt.CheckState.Unchecked)
        self._set_allowed(item, image.is_large or self.chk_small.isChecked())
        # 夠大的排前面，其餘照網頁上的順序；下載完成的先後不影響排列
        key = (not image.is_large, image.order)
        row = bisect(self._keys, key)
        self._keys.insert(row, key)
        self.model.insertRow(row, item)
        self._received += 1
        self.progress.setValue(self._received)
        self._update_status()

    def _on_completed(self, truncated: bool) -> None:
        self._loading = False
        self._truncated = truncated
        self._thread = None
        self.progress.hide()
        images = self.images()
        if images and not any(i.is_large for i in images):
            biggest = max(images, key=lambda i: i.width * i.height)
            self.notice.setText(S.page_images_no_large.format(width=biggest.width, height=biggest.height))
        self._update_status()
        self._update_actions()

    def _update_status(self) -> None:
        if self._loading:
            text = S.page_images_loading.format(done=self._received, total=self._total)
        elif not self._keys:
            text = S.page_images_none
        else:
            large = sum(not small for small, _order in self._keys)
            text = S.page_images_summary.format(total=len(self._keys), large=large)
            if self._truncated:
                text = f"{text} {S.page_images_truncated}"
        self.status_label.setText(text)

    # ---------------------------------------------------------------- 勾選

    def _items(self) -> list[QStandardItem]:
        return [self.model.item(row) for row in range(self.model.rowCount())]

    def images(self) -> list[PageImage]:
        return [item.data(_IMAGE_ROLE) for item in self._items()]

    def checked_images(self) -> list[PageImage]:
        return [i.data(_IMAGE_ROLE) for i in self._items() if i.checkState() == Qt.CheckState.Checked]

    @staticmethod
    def _set_allowed(item: QStandardItem, allowed: bool) -> None:
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            if allowed
            else Qt.ItemFlag.NoItemFlags
        )

    def _apply_small_filter(self, include_small: bool) -> None:
        for item in self._items():
            if not item.data(_IMAGE_ROLE).is_large:
                self._set_allowed(item, include_small)
                if not include_small:
                    item.setCheckState(Qt.CheckState.Unchecked)
        self._update_actions()

    def _check_all(self, checked: bool) -> None:
        for item in self._items():
            if item.isEnabled():
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _update_actions(self) -> None:
        count = len(self.checked_images())
        self.btn_download.setText(S.page_images_download_count.format(count=count) if count else S.page_images_download)
        self.btn_download.setEnabled(count > 0 and not self._saving)
        self.btn_cover.setEnabled(count == 1)
        self.btn_none.setEnabled(count > 0)
        self.btn_all.setEnabled(any(item.isEnabled() for item in self._items()))

    # ---------------------------------------------------------------- 動作

    def _use_as_cover(self) -> None:
        checked = self.checked_images()
        if len(checked) == 1:
            self.cover_bytes = page_images.as_cover_bytes(checked[0])
            self.accept()

    def choose_folder_and_save(self) -> None:
        start = self._saved_to or self._folder
        if not start or not Path(start).is_dir():
            start = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        folder = QFileDialog.getExistingDirectory(self, S.page_images_folder_title, start)
        if folder:
            self.save_to(Path(folder))

    def save_to(self, folder: Path) -> None:
        images = self.checked_images()
        if not images or self._saving:
            return
        self._saving = True
        self._saved_to = str(folder)
        self._update_actions()
        self.btn_open.hide()
        self.notice.set_message(S.page_images_saving, Tone.ACCENT)
        thread = _SaveThread(images, folder)
        thread.saved.connect(self._on_saved)
        _start(thread)

    def _on_saved(self, count: int, error: str) -> None:
        self._saving = False
        if error:
            self.notice.set_message(S.page_images_save_failed.format(error=error), Tone.CRITICAL)
        else:
            self.notice.set_message(S.page_images_saved.format(count=count, path=self._saved_to), Tone.SUCCESS)
            self.btn_open.show()
        self._update_actions()

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._saved_to))

    def done(self, result: int) -> None:
        self._cancel_loading()
        super().done(result)
