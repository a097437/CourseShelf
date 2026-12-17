"""非同步縮圖載入器與記憶體 LRU 快取（確保 500+ 門課程捲動依然流暢不卡頓）。"""

from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage, QPixmap

from courseshelf.image_store import ImageStore


class _ThumbSignals(QObject):
    loaded = Signal(str, QImage)
    failed = Signal(str)


class _ThumbLoadTask(QRunnable):
    """於背景執行緒讀取或產生 480px 縮圖並解碼為 QImage（QImage 可安全跨執行緒）。"""

    def __init__(self, image_store: ImageStore, image_filename: str, signals: _ThumbSignals) -> None:
        super().__init__()
        self._image_store = image_store
        self._filename = image_filename
        self._signals = signals

    def run(self) -> None:
        try:
            thumb_path = self._image_store.ensure_thumbnail(self._filename)
            if thumb_path is None:
                self._signals.failed.emit(self._filename)
                return
            qimg = QImage(str(thumb_path))
            if qimg.isNull():
                self._signals.failed.emit(self._filename)
                return
            self._signals.loaded.emit(self._filename, qimg)
        except Exception:
            try:
                self._signals.failed.emit(self._filename)
            except RuntimeError:
                pass


class AsyncThumbnailLoader(QObject):
    """管理非同步縮圖讀取佇列與 QPixmap LRU 快取。"""

    thumbnail_ready = Signal(str)

    def __init__(
        self,
        image_store: ImageStore,
        *,
        max_cache_items: int = 320,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._image_store = image_store
        self._max_cache_items = max_cache_items
        self._cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._in_flight: set[str] = set()
        self._missing: set[str] = set()
        self._shutting_down = False

        self._signals = _ThumbSignals(self)
        self._signals.loaded.connect(self._on_image_loaded)
        self._signals.failed.connect(self._on_image_failed)

        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)

    def request_pixmap(self, image_filename: str) -> QPixmap | None:
        """若縮圖已在快取中則立即回傳；否則排入背景載入並先回傳 None（UI 先畫色塊不阻塞）。"""
        name = image_filename.strip()
        if not name or self._shutting_down:
            return None

        cached = self._cache.get(name)
        if cached is not None:
            self._cache.move_to_end(name)
            return cached

        if name in self._missing or name in self._in_flight:
            return None

        self._in_flight.add(name)
        task = _ThumbLoadTask(self._image_store, name, self._signals)
        self._pool.start(task)
        return None

    def invalidate(self, image_filename: str) -> None:
        name = image_filename.strip()
        if not name:
            return
        self._cache.pop(name, None)
        self._missing.discard(name)

    def clear(self) -> None:
        self._cache.clear()
        self._missing.clear()

    def shutdown(self) -> None:
        self._shutting_down = True
        self._pool.clear()
        self._pool.waitForDone(1500)

    def _on_image_loaded(self, filename: str, qimage: QImage) -> None:
        self._in_flight.discard(filename)
        if self._shutting_down or qimage.isNull():
            return
        pixmap = QPixmap.fromImage(qimage)
        self._cache[filename] = pixmap
        self._cache.move_to_end(filename)
        while len(self._cache) > self._max_cache_items:
            self._cache.popitem(last=False)
        self.thumbnail_ready.emit(filename)

    def _on_image_failed(self, filename: str) -> None:
        self._in_flight.discard(filename)
        self._missing.add(filename)
