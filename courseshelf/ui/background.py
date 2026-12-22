"""背景工作：在 daemon 執行緒裡跑，做完用訊號通知主執行緒。"""

from __future__ import annotations

from pathlib import Path
import threading

from PySide6.QtCore import QObject, Signal

from courseshelf.cover_colors import extract_palette
from courseshelf.image_store import ImageStore
from courseshelf.logging_setup import get_logger


class BackgroundTask(QObject):
    """磁碟或網路磁碟沒有回應時，讀取會卡住幾十秒而且無法中斷。

    用 daemon 執行緒，程式仍能正常結束（QThread 還沒跑完就結束程式，Qt 會直接中止）。
    """

    finished = Signal()
    cancelled_error: type[Exception] | tuple[type[Exception], ...] = ()

    def __init__(self) -> None:
        super().__init__(None)
        self._cancel = False
        self._thread = threading.Thread(target=self._run, name=type(self).__name__, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self._cancel = True

    def wait(self, timeout_ms: int) -> bool:
        self._thread.join(timeout_ms / 1000)
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            self.work()
        except self.cancelled_error:
            pass
        except Exception:
            get_logger().exception("%s failed", type(self).__name__)
        try:
            self.finished.emit()
        except RuntimeError:
            pass  # 程式正在結束，接收的物件已經不在了

    def work(self) -> None:
        raise NotImplementedError


class CoverColorTask(BackgroundTask):
    """分析封面主色。優先讀縮圖，比原圖快很多。"""

    BATCH = 60

    done = Signal(object)  # dict[檔名, 主色]

    def __init__(self, image_store: ImageStore, filenames: list[str]) -> None:
        super().__init__()
        self._image_store = image_store
        self._filenames = filenames

    def work(self) -> None:
        result: dict[str, str] = {}
        for name in self._filenames:
            if self._cancel:
                return
            path = self._image_store.get_thumb_path(name) or self._image_store.get_image_path(name)
            if path is None:
                continue  # 檔案暫時不在，下次再試
            result[name] = extract_palette(path)
            if len(result) >= self.BATCH:
                self.done.emit(result)
                result = {}
        if result:
            self.done.emit(result)


def folder_size(folder: Path) -> tuple[int, int]:
    """資料夾內（不含子資料夾）的檔案數與總大小。"""
    count = total = 0
    try:
        for path in folder.iterdir():
            if path.is_file():
                count += 1
                total += path.stat().st_size
    except OSError:
        pass
    return count, total


class StorageSizeTask(BackgroundTask):
    """計算資料庫、封面與備份佔用的空間。"""

    done = Signal(object)  # dict[名稱, (檔案數, 位元組)]

    def __init__(self, db_path: Path, images_dir: Path, backups_dir: Path) -> None:
        super().__init__()
        self._paths = (db_path, images_dir, backups_dir)

    def work(self) -> None:
        db_path, images_dir, backups_dir = self._paths
        # 資料庫另外有 -wal、-shm 兩個同名的附屬檔
        db_files = [p for p in db_path.parent.glob(db_path.name + "*") if p.is_file()]
        images, image_bytes = folder_size(images_dir)
        _thumbs, thumb_bytes = folder_size(images_dir / "thumbs")
        self.done.emit({
            "database": (len(db_files), sum(p.stat().st_size for p in db_files)),
            "covers": (images, image_bytes + thumb_bytes),
            "backups": folder_size(backups_dir),
        })
