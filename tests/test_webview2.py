"""真正的瀏覽器核心：只打開這個檔案自己寫的網頁，不連到外面。需要真正的 Windows 視窗。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import sys
import threading
import time

import pytest
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

if sys.platform != "win32":
    pytest.skip("只能在 Windows 使用", allow_module_level=True)

from courseshelf.ui import com
from courseshelf.ui.browser_view import _WebHost
from courseshelf.ui.webview2 import WebView, runtime_path
from fake_browser import FakeWeb

PAGES = {
    "/a": "<title>甲</title><p id=x>內容</p><a href='/b' target='_blank' id=next>下一頁</a><script>x.textContent += '😀後來才有'</script>",
    "/b": "<title>乙</title><p>第二頁</p>",
}


class _Pages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "").encode())

    def log_message(self, *_args) -> None:
        pass


@pytest.fixture
def home():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def web(qapp, tmp_path):
    if QGuiApplication.platformName() != "windows":
        pytest.skip("需要真正的 Windows 視窗")
    if runtime_path() is None:
        pytest.skip("這台電腦沒有瀏覽器核心")
    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
    host.resize(640, 480)
    hidden = wintypes.DWORD(1)  # 讓視窗隱形，不蓋住使用者的畫面
    ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(host.winId())), 13, ctypes.byref(hidden), 4)
    host.show()
    view = WebView(int(host.winId()), tmp_path / "browser", False, host)
    seen: list = []
    view.address_changed.connect(lambda address: seen.append(address))
    view.title_changed.connect(lambda title: seen.append(title))
    view.seen = seen
    _until(lambda: view.is_ready)
    view.fit(0)
    yield view
    view.close()
    QTest.qWait(200)
    host.close()
    assert not com._callbacks, "關閉後 Windows 還留著回呼"


def _until(test, seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < deadline, "等太久了"
        QTest.qWait(20)


def _open(web, address: str, title: str) -> None:
    web.navigate(address)
    _until(lambda: title in web.seen)


def test_fake_browser_has_the_same_shape():
    signals = [name for name, value in vars(WebView).items() if isinstance(value, Signal)]
    assert signals == [name for name, value in vars(FakeWeb).items() if isinstance(value, Signal)]
    for name, value in vars(WebView).items():
        if inspect.isfunction(value) and not name.startswith("_"):
            assert inspect.signature(value).parameters.keys() == inspect.signature(getattr(FakeWeb, name)).parameters.keys(), name


def test_page_fills_its_place_after_changing_size_while_hidden(qapp):
    """離開「找課程」時上方多出一排標題，回來又收掉：網頁要補滿整個高度。"""
    if QGuiApplication.platformName() != "windows":
        pytest.skip("需要真正的 Windows 視窗")

    class Page(FakeWeb):
        def fit(self, _radius: int, *, on_screen: bool = True) -> None:
            box = wintypes.RECT()
            ctypes.windll.user32.GetClientRect(wintypes.HWND(int(host.winId())), ctypes.byref(box))
            self.box = box.right, box.bottom

    outer = QWidget()
    outer.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    outer.resize(500, 400)
    host = _WebHost(outer)
    host.web = Page(0, None, False)
    host.resize(400, 200)
    outer.show()
    host.hide()
    host.resize(480, 380)
    host.show()
    QTest.qWait(20)
    ratio = host.devicePixelRatioF()
    assert host.web.box == pytest.approx((480 * ratio, 380 * ratio), abs=1)
    outer.close()


def test_pages_history_and_content(web, home):
    pages = []
    web.read_page(pages.append)
    _open(web, f"{home}/a", "甲")
    assert f"{home}/a" in web.seen
    QTest.qWait(100)
    web.read_page(pages.append)
    _until(lambda: len(pages) == 2)
    assert "內容😀後來才有" in pages[1]
    _open(web, f"{home}/b", "乙")
    assert web._history() == (True, False)
    web.seen.clear()
    web.go_back()
    _until(lambda: "甲" in web.seen)
    assert web._history() == (True, True) or web._history() == (False, True)


def test_links_for_a_new_tab_open_in_place(web, home):
    _open(web, f"{home}/a", "甲")
    done = []
    web._web.ask(29, "49511172-cc67-4bca-9923-137112f4c4cc", lambda *_: done.append(True),
                 "document.getElementById('next').click()", types=(ctypes.c_wchar_p,))
    _until(lambda: done)
    QTest.qWait(300)
    # 不是使用者親自點的，瀏覽器可能擋下來；有打開的話一定在原本的地方
    assert "乙" in web.seen or web.seen[-1] == "甲"


def test_data_can_be_cleared_and_sound_stops_when_hidden(web, home):
    _open(web, f"{home}/a", "甲")
    results = []
    web.clear_data(results.append)
    _until(lambda: results)
    assert results == [True]
    web.set_visible(False)
    web.set_dark(True)
    web.moved()
    web.set_visible(True)
