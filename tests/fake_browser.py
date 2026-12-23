"""假的瀏覽器：介面和 `webview2.WebView` 相同，不會連網，也不會打開真正的網頁。"""

from __future__ import annotations

from PySide6.QtCore import QObject, QSize, Signal


class FakeWeb(QObject):
    ready = Signal()
    failed = Signal()
    address_changed = Signal(str)
    title_changed = Signal(str)
    history_changed = Signal(bool, bool)
    loading_changed = Signal(bool)
    page_shown = Signal()
    crashed = Signal()
    focused = Signal()
    focus_left = Signal(bool)

    made: list["FakeWeb"] = []
    missing = False  # 這台電腦沒有瀏覽器核心

    def __init__(self, hwnd, folder, dark, parent=None) -> None:
        super().__init__(parent)
        if FakeWeb.missing:
            raise OSError("no runtime")
        self.folder, self.dark = folder, dark
        self.on_shortcut = lambda _keys: False
        self.is_ready = False
        self.opened: list[str] = []
        self.did: list[str] = []
        self.visible = True
        self.on_screen = True  # False：過場期間暫時離開螢幕
        self.painted = True  # 新打開的網頁已經畫出內容
        self.closed = False
        self.source: str | None = ""  # None：網頁沒有回應
        self.cleared = True
        FakeWeb.made.append(self)

    # ---- 測試用 ----
    def start(self) -> None:
        self.is_ready = True
        self.ready.emit()

    def show(self, address: str, *, source: str | None = "", back: bool = False, forward: bool = False) -> None:
        """網頁打開了。"""
        self.source = source
        self.loading_changed.emit(True)
        self.address_changed.emit(address)
        self.title_changed.emit("標題")
        self.history_changed.emit(back, forward)
        self.page_shown.emit()
        self.loading_changed.emit(False)

    # ---- 和真正的瀏覽器相同 ----
    def navigate(self, address: str) -> bool:
        self.opened.append(address)
        return True

    def reload(self) -> None:
        self.did.append("reload")

    def go_back(self) -> None:
        self.did.append("back")

    def go_forward(self) -> None:
        self.did.append("forward")

    def stop(self) -> None:
        self.did.append("stop")

    def moved(self) -> None:
        self.did.append("moved")

    def fit(self, radius: int, *, on_screen: bool = True) -> None:
        self.on_screen = on_screen

    def size(self) -> QSize:
        return QSize(640, 480)

    def is_shown(self) -> bool:
        return self.visible

    def leave_behind(self, picture, radius: int) -> None:
        self.did.append("leave behind")

    def has_painted(self, done) -> None:
        done(self.painted)

    def set_visible(self, visible: bool) -> None:
        self.visible = visible

    def set_dark(self, dark: bool) -> None:
        self.dark = dark

    def take_focus(self, where: int = 0) -> None:
        self.did.append(f"focus {where}")

    def read_page(self, done) -> None:
        if self.source is not None:
            done(self.source)

    def clear_data(self, done) -> None:
        self.did.append("clear")
        done(self.cleared)

    def picture(self):
        return None

    def close(self) -> None:
        self.closed = True
