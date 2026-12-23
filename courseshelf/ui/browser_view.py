"""「找課程」的畫面：搜尋頁、網址列，以及由 Windows 內建瀏覽器顯示的網頁。"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
from pathlib import Path
import shutil
import threading
import time

import fluentqt as fluent
from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QActionGroup, QColor, QDesktopServices, QGuiApplication, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget
import shiboken6

from courseshelf.i18n import S, current_language
from courseshelf.logging_setup import get_logger
from courseshelf.models import Course, Ownership
from courseshelf.search_sites import (
    CHINESE,
    SearchSite,
    as_address,
    can_translate,
    common_words,
    course_address,
    is_course_like,
    is_translated,
    language_name,
    no_translation_reason,
    original_address,
    search_sites,
    searched_site,
    translate_words,
    translated_address,
)
from courseshelf.settings_store import AppSettings
from courseshelf.ui import motion
from courseshelf.ui.command_bar import FlowBar
from courseshelf.ui.fluent import (
    ICON_PROPERTY,
    ButtonStyle,
    ClearScroll,
    InfoStrip,
    LineEdit,
    Pages,
    ProgressLine,
    Role,
    SplitButton,
    ToggleButton,
    button,
    label,
    menu,
    menu_button,
    setup_button,
    setup_line_edit,
    tint_icons,
)
from courseshelf.ui.icons import make_icon
from courseshelf.ui.messages import confirm
from courseshelf.ui.theme import ThemeColors
from courseshelf.ui.webview2 import FOCUS_FIRST, FOCUS_HERE, FOCUS_LAST, WebView


class _AddressBox(LineEdit):
    """點進來就全選，直接打字就能換關鍵字；按 Esc 恢復成目前的網址。"""

    address = ""

    def show_address(self, address: str) -> None:
        self.address = QUrl(address).toString(QUrl.ComponentFormattingOption.PrettyDecoded)
        if not self.hasFocus():
            self.setText(self.address)
            self.setCursorPosition(0)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        QTimer.singleShot(0, self, self.selectAll)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.setCursorPosition(0)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.setText(self.address)
            self.selectAll()
            return
        super().keyPressEvent(event)


class _WindowPos(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("after", wintypes.HWND), *[(name, ctypes.c_int) for name in ("x", "y", "cx", "cy")],
        ("flags", wintypes.UINT),
    ]


class _WebHost(QWidget):
    """放網頁的地方。整個程式只有這一塊由 Windows 自己畫，所以其他元件不能蓋在它上面。

    一定要是上層元件唯一的子元件：Qt 會把旁邊的元件也都變成獨立的 Windows 元件，畫面會明顯變慢。

    網頁一出現、消失或移動，螢幕上馬上就變了，不會等 Qt 把其他地方畫好，中間會閃一下。所以在那之前先離開螢幕、
    原處留下一模一樣的圖，等過場播完再回來（見 `motion.drawn_outside`）。
    """

    RADIUS = 6
    SCROLL_BAR = 15  # 網頁捲軸的寬度
    LONGEST_BLANK = 1500  # 毫秒；網頁一直沒有內容時，等這麼久就直接顯示
    LAYOUT = 80  # 毫秒；大小改變後，網頁重新排版大約要這麼久

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(S.browser_page)
        self.web: WebView | None = None
        self.fill = QColor(Qt.GlobalColor.transparent)  # 網頁還沒有內容時的底色，和視窗相同才不會多出一個方塊
        self._aside = False  # 暫時離開螢幕
        self._still: QImage | None = None  # 最後一次拍到的網頁
        self._taken = 0.0
        self._unseen = False  # 新打開的網頁，還沒有顯示過
        self._blank_until = 0.0  # 正在等新網頁畫出內容，最多等到這個時間
        motion.drawn_outside(self)

    # ---- 過場 ----
    def picture(self) -> QImage | None:
        """網頁目前的畫面，四個角和螢幕上一樣是圓的；離開螢幕時是離開前的畫面，配合現在的大小。"""
        if not self._aside:
            self._take()
        if self._still is None or self.web is None:
            return None
        ratio = self.devicePixelRatioF()
        rounded = QImage(self.web.size(), QImage.Format.Format_ARGB32_Premultiplied)
        rounded.fill(Qt.GlobalColor.transparent)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(rounded.rect()), self.RADIUS * ratio, self.RADIUS * ratio)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(shape)
        self._draw_still(painter, rounded.width(), rounded.height(), round(self.SCROLL_BAR * ratio))
        painter.end()
        return rounded

    def _draw_still(self, painter: QPainter, width: int, height: int, bar: int) -> None:
        """大小和拍的時候不同時，捲軸靠著右邊，中間多出來的用旁邊的顏色延伸；網頁重新排版後就會換成真正的樣子。"""
        still = self._still
        tall, body, old_body = still.height(), width - bar, still.width() - bar
        same = min(body, old_body)
        columns = [(0, same, 0, same), (body, bar, old_body, bar), (old_body, body - old_body, old_body - 1, 1)]
        for top, rows, old_top, old_rows in ((0, tall, 0, tall), (tall, height - tall, tall - 1, 1)):
            for left, wide, old_left, old_wide in columns:
                if wide > 0 and rows > 0:
                    source = QRect(old_left, old_top, old_wide, old_rows)
                    painter.drawImage(QRect(left, top, wide, rows), still, source)

    def _take(self) -> None:
        self._still = self.web.picture() if self.web is not None else None
        self._taken = time.perf_counter()

    def expect_page(self) -> None:
        """打開了別的網頁：之前拍到的不能再用，第一次顯示時要等它畫出內容，才不會先閃過一片白色或黑色。"""
        self._still = None
        self._unseen = True

    def is_aside(self) -> bool:
        return self._aside

    def step_aside(self) -> None:
        """離開螢幕，原處看起來沒有任何變化。"""
        if self._aside or self.web is None:
            return
        if self.web.is_shown():
            if self._still is None or time.perf_counter() - self._taken > 0.3:
                self._take()
            if self._still is not None:
                self.web.leave_behind(self._still, self._radius())
        self._aside = True
        self.fit()
        self._return_at_last()

    def _return_at_last(self) -> None:
        """不管發生什麼事，例如網頁沒有回應，最後都要回來。"""
        QTimer.singleShot(self.LONGEST_BLANK + 100, self, lambda: motion.let_back(self.window()))

    def come_back(self) -> None:
        """回到螢幕上；新打開的網頁還沒有內容時，畫出來才回來。"""
        if not self._aside or self.web is None or time.perf_counter() < self._blank_until:
            return
        if self.web.is_shown():
            if self._still is None:  # 第一次出現
                blank = QImage(self.web.size(), QImage.Format.Format_ARGB32_Premultiplied)
                blank.fill(QColor(self.fill.rgb()))
                motion.fade_over(self, blank)
            elif self._still.size() != self.web.size():
                if not motion.enabled():  # 沒有過場可以等，先看著 paintEvent 畫的圖
                    self._still = self.picture()
                    QTimer.singleShot(self.LAYOUT, self, lambda: motion.let_back(self.window()))
                    return
                motion.fade_over(self, self.picture())  # 網頁已經照新的大小重新排版
        self._aside = False
        self.fit()

    def _wait_for_content(self) -> None:
        def answer(painted: bool) -> None:
            if not shiboken6.isValid(self):
                return
            if painted:
                self._blank_until = 0.0
                motion.let_back(self.window())
            elif time.perf_counter() < self._blank_until:
                QTimer.singleShot(30, self, self._wait_for_content)

        if self.web is not None:  # 等的時候網頁可能突然中斷
            self.web.has_painted(answer)

    def _before_change(self, flags: int) -> None:
        """馬上要出現、消失、移動或改變大小。"""
        shows, hides, same_place = flags & 0x40, flags & 0x80, flags & 0x03 == 0x03
        if shows and self._unseen:
            self._unseen = False
            self._blank_until = time.perf_counter() + self.LONGEST_BLANK / 1000
            QTimer.singleShot(0, self, self._wait_for_content)
            self._return_at_last()  # 網頁可能早就離開了，那時排的已經過期
        waiting = time.perf_counter() < self._blank_until
        if hides or shows and waiting or motion.is_changing(self.window()) and (shows or not same_place):
            self.step_aside()
        elif shows:
            self.come_back()

    def _radius(self) -> int:
        return round(self.RADIUS * self.devicePixelRatioF())

    def fit(self) -> None:
        if self.web is not None:
            self.web.fit(self._radius(), on_screen=not self._aside)

    def nativeEvent(self, _kind, message):  # noqa: N802
        # 藏著的時候改變大小，Qt 會先發 resizeEvent，等到顯示時才真的改，所以要聽 Windows 的
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0005:  # WM_SIZE
            self.fit()
        elif msg.message == 0x0046:  # WM_WINDOWPOSCHANGING
            self._before_change(_WindowPos.from_address(msg.lParam).flags)
        return False, 0

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        if self.web is not None:
            ends = {Qt.FocusReason.TabFocusReason: FOCUS_FIRST, Qt.FocusReason.BacktabFocusReason: FOCUS_LAST}
            self.web.take_focus(ends.get(event.reason(), FOCUS_HERE))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)  # 玻璃是半透明的，不能疊兩層
        painter.fillRect(self.rect(), self.fill)
        # 關閉動畫時沒有過場可以遮住，離開的期間自己畫上網頁的圖，才會和其他地方一起出現
        still = self.picture() if self._aside and not motion.enabled() else None
        if still is not None:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.drawImage(QRectF(self.rect()), still)
        painter.end()


class BrowserView(QWidget):
    add_requested = Signal(str, str, str)  # 網址, 擁有狀態, 網頁原始碼（讀不到時是空白）
    course_requested = Signal(int)  # 查看已經收藏的課程
    message = Signal(str)
    choices_changed = Signal()  # 選的網站、要翻譯的網站，要存進設定

    MIN_ADDRESS = 180
    READ_TIMEOUT = 1500  # 毫秒；網頁沒有回應時，改成只用網址加入
    COLUMN = 760

    def __init__(
        self, parent: QWidget, settings: AppSettings, folder: Path, find_course: Callable[[str], Course | None]
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._folder = folder
        self._find_course = find_course
        self._sites = {site.key: site for site in search_sites(current_language())}
        self._colors: ThemeColors | None = None
        self._host: _WebHost | None = None
        self._web_page: QWidget | None = None
        self._web: WebView | None = None
        self._pending = ""  # 瀏覽器準備好以後要開的網址
        self._address = ""  # 目前的網址；翻譯時是翻譯版本的網址
        self._words = ""
        self._loading = False
        self._active = False
        self._saved: Course | None = None
        self._adding: object | None = None
        self.shortcuts: dict[str, Callable[[], None]] = {}  # 焦點在網頁裡時也要有用的快捷鍵

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.toolbar = self._build_toolbar()
        root.addWidget(self.toolbar)
        self.progress = ProgressLine(self)
        self.progress.setFixedHeight(4)
        self.progress.setIsIndeterminate(True)
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # 開始與結束載入時，網頁不會上下跳
        self.progress.setSizePolicy(policy)
        self.progress.hide()
        root.addWidget(self.progress)
        self.hint = InfoStrip(self, S.btn_dismiss)
        self.hint.closed.connect(lambda *_: self.hint.set_open(False))
        root.addWidget(self.hint)
        self.pages = Pages(self, vertical=True)
        self.start_page = self._build_start_page()
        self.crash_page = self._build_crash_page()
        self.pages.addWidget(self.start_page)
        self.pages.addWidget(self.crash_page)
        root.addWidget(self.pages, 1)
        self._mark_site()
        self._sync_page()

    # ---- 搜尋頁 ----
    def _build_start_page(self) -> QWidget:
        scroll = ClearScroll(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget(scroll)
        page.setMinimumSize(1, 1)  # 高度照實際換行後的內容算，不照最窄時的高度
        column = QWidget(page)
        column.setMaximumWidth(self.COLUMN)
        outer = QHBoxLayout(page)
        outer.setContentsMargins(24, 8, 24, 24)
        outer.addStretch(1)
        outer.addWidget(column, 100)
        outer.addStretch(1)
        lay = QVBoxLayout(column)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.btn_resume = button(
            S.browser_resume, column, icon="next", style=ButtonStyle.Subtle, small=True, on_click=self._resume
        )
        lay.addWidget(self.btn_resume, alignment=Qt.AlignmentFlag.AlignRight)
        lay.addStretch(2)
        lay.addWidget(label(S.browser_title, column, Role.Title))
        lay.addSpacing(4)
        lay.addWidget(label(S.browser_intro, column, secondary=True, wrap=True))
        lay.addSpacing(20)

        self.search_box = LineEdit(column)
        setup_line_edit(self.search_box, S.browser_search_hint, clear=True)
        self.search_box.setAccessibleName(S.browser_search_hint)
        self.search_box.setFixedHeight(40)
        self.search_box.returnPressed.connect(lambda: self.search(self.search_box.text()))
        self.btn_search = button(
            S.browser_search, column, style=ButtonStyle.Accent, on_click=lambda: self.search(self.search_box.text())
        )
        self.btn_search.setFixedHeight(40)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.search_box, 1)
        row.addWidget(self.btn_search)
        lay.addLayout(row)
        lay.addSpacing(24)

        lay.addWidget(label(S.browser_sites, column, Role.BodyStrong))
        lay.addSpacing(8)
        sites = FlowBar(column)
        self._site_group = QButtonGroup(self)
        self.site_buttons: dict[str, ToggleButton] = {}
        for site in self._sites.values():
            btn = ToggleButton(site.label, sites)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, key=site.key: self._pick_site(key))
            self._site_group.addButton(btn)
            self.site_buttons[site.key] = btn
            sites.flow.addWidget(btn)
        lay.addWidget(sites)
        lay.addSpacing(24)

        lay.addWidget(label(S.browser_words, column, Role.BodyStrong))
        lay.addSpacing(8)
        words = FlowBar(column)
        self.word_buttons = []
        for word in common_words(current_language()):
            btn = button(
                word, words, tip=S.browser_word_tip.format(word=word), on_click=lambda word=word: self._use_word(word)
            )
            self.word_buttons.append(btn)
            words.flow.addWidget(btn)
        lay.addWidget(words)
        lay.addSpacing(28)

        note = QHBoxLayout()
        note.setSpacing(4)
        note.addWidget(label(S.browser_local_note, column, Role.Caption, secondary=True))
        note.addWidget(button(S.browser_clear, column, style=ButtonStyle.Subtle, small=True, on_click=self.clear_data))
        note.addStretch(1)
        lay.addLayout(note)
        lay.addStretch(3)
        scroll.setWidget(page)
        return scroll

    def _use_word(self, word: str) -> None:
        self.search_box.setText(word)
        self.search(word)

    # ---- 看網頁時上方的一排 ----
    def _build_toolbar(self) -> QWidget:
        bar = QWidget(self)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 4, 16, 4)
        lay.setSpacing(4)
        subtle = ButtonStyle.Subtle
        self.btn_home = button("", bar, icon="browse", style=subtle, tip=S.browser_home, on_click=self.show_start)
        self.btn_back = button("", bar, icon="back", style=subtle, tip=S.browser_back, on_click=self._go_back)
        self.btn_forward = button("", bar, icon="next", style=subtle, tip=S.browser_forward, on_click=self._go_forward)
        self.btn_reload = button("", bar, icon="reload", style=subtle, tip=S.browser_reload, on_click=self._reload_or_stop)
        self.btn_back.setEnabled(False)
        self.btn_forward.setEnabled(False)
        for btn in (self.btn_home, self.btn_back, self.btn_forward, self.btn_reload):
            lay.addWidget(btn)
        self.address_box = _AddressBox(bar)
        setup_line_edit(self.address_box, S.browser_search_hint)
        self.address_box.setAccessibleName(S.browser_address)
        self.address_box.returnPressed.connect(self._on_address_entered)
        lay.addSpacing(4)
        lay.addWidget(self.address_box, 1)
        lay.addSpacing(4)

        site_menu = menu(self, S.browser_sites)
        group = QActionGroup(site_menu)
        self.site_actions = {}
        for site in self._sites.values():
            act = site_menu.addAction(site.label)
            act.setCheckable(True)
            act.triggered.connect(lambda _checked=False, key=site.key: self._switch_site(key))
            group.addAction(act)
            self.site_actions[site.key] = act
        self.btn_site = menu_button("", bar, site_menu, style=subtle, tip=S.browser_site_tip)
        lay.addWidget(self.btn_site)
        self.btn_translate = ToggleButton(S.browser_translate, bar)
        self.btn_translate.setCheckable(True)
        setup_button(self.btn_translate, "translate", tip=S.browser_translate_tip)
        self.btn_translate.setAccessibleName(S.browser_translate)
        self.btn_translate.clicked.connect(lambda _checked=False: self._toggle_translation())
        lay.addWidget(self.btn_translate)

        add_menu = menu(self)
        self.act_wishlist = add_menu.addAction(S.browser_add_wishlist)
        self.act_wishlist.triggered.connect(lambda: self._add(Ownership.WISHLIST))
        self.btn_add = SplitButton(S.browser_add, bar)
        self.btn_add.setFluentStyle(ButtonStyle.Accent)
        self.btn_add.setIconSize(QSize(16, 16))
        self.btn_add.setFluentLayout(fluent.Button.ButtonLayout.IconBefore)
        self.btn_add.setMenu(add_menu)
        self.btn_add.clicked.connect(lambda _checked=False: self._add(Ownership.OWNED))
        lay.addWidget(self.btn_add)
        self.btn_saved = button(S.browser_saved, bar, icon="check", on_click=self._show_saved)
        self.btn_saved.hide()
        lay.addWidget(self.btn_saved)

        more = menu(self)
        more.addAction(S.browser_open_outside).triggered.connect(lambda: self._open_outside(self.page_address()))
        more.addAction(S.browser_copy_address).triggered.connect(self._copy_address)
        more.addSeparator()
        more.addAction(S.browser_clear).triggered.connect(self.clear_data)
        self.btn_more = button(
            "", bar, icon="more", style=subtle, tip=S.browser_more,
            on_click=lambda: more.popup(
                self.btn_more.mapToGlobal(QPoint(self.btn_more.width() - more.sizeHint().width(), self.btn_more.height()))
            ),
        )
        lay.addWidget(self.btn_more)
        return bar

    def _build_crash_page(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setSpacing(12)
        lay.addStretch(1)
        for text, role, secondary in (
            (S.browser_crashed, Role.Subtitle, False), (S.browser_crashed_body, Role.Body, True)
        ):
            line = label(text, page, role, secondary=secondary, wrap=True)
            line.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(line)
        lay.addWidget(
            button(S.browser_retry, page, style=ButtonStyle.Accent, on_click=self._recover),
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        lay.addStretch(1)
        return page

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_toolbar()

    def _fit_toolbar(self) -> None:
        """放不下時先把「翻譯」縮成圖示，再收起網站選單（回到搜尋頁也能換）。"""
        only_icon, with_icon = fluent.Button.ButtonLayout.IconOnly, fluent.Button.ButtonLayout.IconBefore
        lay = self.toolbar.layout()
        margins = lay.contentsMargins()
        full = self.btn_translate.fontMetrics().horizontalAdvance(S.browser_translate) + 48
        fixed = [
            self.btn_home, self.btn_back, self.btn_forward, self.btn_reload, self.btn_more,
            self.btn_add if self._saved is None else self.btn_saved,
        ]
        used = sum(w.sizeHint().width() + lay.spacing() for w in fixed) + margins.left() + margins.right() + 8
        free = self.width() - used - self.MIN_ADDRESS
        site = self.btn_site.sizeHint().width() + lay.spacing()
        wide_translate, show_site = free >= full + site, free >= 40 + site
        text = S.browser_translate if wide_translate else ""
        if self.btn_translate.text() != text:
            self.btn_translate.setText(text)
            self.btn_translate.setFluentLayout(with_icon if wide_translate else only_icon)
        if self.btn_site.isHidden() == show_site:
            self.btn_site.setVisible(show_site)

    # ---- 顯示與外觀 ----
    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        tint_icons(self, colors)
        self._tint_add()
        if self._web is not None:
            self._web.set_dark(colors.is_dark)
            self._fill_host()

    def _fill_host(self) -> None:
        if self._colors is not None:
            self._host.fill = QColor(self._colors.glass_window if self._colors.is_glass else self._colors.bg_window)
            self._host.update()

    def _tint_add(self) -> None:
        if self._colors is not None:
            usable = self.btn_add.isEnabled()
            self.btn_add.setIcon(make_icon("add", self._colors.accent_fg if usable else self._colors.text_disabled))

    def set_active(self, active: bool) -> None:
        """切到別的檢視時，網頁停止更新與播放聲音。"""
        if active != self._active:
            self._active = active
            self._sync_visibility()
            if active:
                self.refresh_saved()

    def shows_page(self) -> bool:
        return self._web_page is not None and self.pages.currentWidget() is self._web_page

    def _sync_visibility(self) -> None:
        if self._web is not None:
            visible = self._active and self.shows_page()
            if not visible:
                self._host.step_aside()  # 網頁一停止更新就會變成空白，要先離開螢幕
            self._web.set_visible(visible)

    def _show(self, page: QWidget) -> None:
        before, focused = self.pages.currentWidget(), QApplication.focusWidget()
        if before is page:
            self._sync_page()
            return
        later = self.pages.indexOf(page) > self.pages.indexOf(before)
        with motion.swap(self, dy=12 if later else -12):  # 網址列也一起出現或消失
            typing_here = focused is not None and before.isAncestorOf(focused)
            if typing_here:
                focused.clearFocus()  # 否則 Qt 會自己挑下一個元件
            self.pages.setCurrentIndex(self.pages.indexOf(page))
            if typing_here:
                self._focus_page()
            self._sync_page()

    def _focus_page(self) -> None:
        """把鍵盤交給網頁，馬上就能用方向鍵捲動。"""
        if self.shows_page():
            self._host.setFocus(Qt.FocusReason.OtherFocusReason)

    def _sync_page(self) -> None:
        """依目前是搜尋頁還是網頁，決定上方要不要顯示網址列。"""
        on_start = self.pages.currentWidget() is self.start_page
        if self.toolbar.isHidden() != on_start:
            self.toolbar.setHidden(on_start)
        self.btn_resume.setHidden(not self._address)
        self._sync_visibility()
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        address = self.page_address()
        translated = is_translated(self._address)
        useless = "" if translated else no_translation_reason(address, current_language())
        self.btn_translate.setChecked(translated)
        self.btn_translate.setEnabled(translated or can_translate(address) and not useless)
        self.btn_translate.setToolTip(S.browser_original_tip if translated else useless or S.browser_translate_tip)
        is_course = is_course_like(address)
        if self.btn_add.isEnabled() != is_course:
            self.btn_add.setEnabled(is_course)
            self._tint_add()
        self.btn_add.setToolTip(S.browser_add_tip if is_course else S.browser_add_list_tip)
        self.refresh_saved()

    def refresh_saved(self) -> None:
        """這一頁的課程是不是已經在收藏簿裡；新增或刪除課程後也要重看一次。"""
        address = self.page_address()
        self._saved = self._find_course(course_address(address)) if address and is_course_like(address) else None
        if self._saved is not None:
            self.btn_saved.setToolTip(S.browser_saved_tip.format(title=self._saved.title))
        if self.btn_saved.isHidden() == (self._saved is not None):
            self.btn_saved.setVisible(self._saved is not None)
            self.btn_add.setVisible(self._saved is None)
        self._fit_toolbar()

    def _set_loading(self, loading: bool) -> None:
        if loading != self._loading:
            self._loading = loading
            self.progress.setVisible(loading)
            self.btn_reload.setProperty(ICON_PROPERTY, "close" if loading else "reload")
            self.btn_reload.setToolTip(S.browser_stop if loading else S.browser_reload)
            self.btn_reload.setAccessibleName(self.btn_reload.toolTip())
            if self._colors is not None:
                tint_icons(self.toolbar, self._colors)

    # ---- 選網站與搜尋 ----
    def site(self) -> SearchSite:
        return self._sites.get(self._settings.browser_site) or next(iter(self._sites.values()))

    def _mark_site(self) -> None:
        site = self.site()
        self.site_buttons[site.key].setChecked(True)
        self.site_actions[site.key].setChecked(True)
        self.btn_site.setText(site.label)
        self._fit_toolbar()

    def _pick_site(self, key: str) -> None:
        self._settings.browser_site = key
        self._mark_site()
        self.choices_changed.emit()

    def _switch_site(self, key: str) -> None:
        """看網頁時換網站：馬上用同樣的關鍵字搜尋，還沒搜尋過就打開首頁。"""
        self._pick_site(key)
        if self._words:
            self._search_words()
        else:
            self.open(self.site().home)

    def _on_address_entered(self) -> None:
        text = self.address_box.text().strip()
        if text == self.address_box.address:
            self.reload()
        else:
            self.search(text)
        self.address_box.clearFocus()
        self._focus_page()

    def search(self, text: str) -> None:
        """輸入的是網址就直接打開，是關鍵字就到選好的網站搜尋。"""
        address = as_address(text)
        if address:
            self.hint.set_open(False)
            self.open(address)
        elif text.strip():
            self._words = text.strip()
            self._search_words()

    def _search_words(self) -> None:
        site = self.site()
        words = translate_words(self._words, site.language)
        language = language_name(site.language)
        unknown = words.missing and not words.changed
        if unknown:
            self.hint.setMessage(S.browser_word_missing.format(site=site.label, language=language))
        self.hint.set_open(unknown)
        if words.changed and site.language != CHINESE:
            self.message.emit(S.browser_word_changed.format(language=language, words=words.text))
        self.open(site.address(words.text))

    # ---- 網頁 ----
    def page_address(self) -> str:
        """目前網頁原本的網址，不是翻譯版本。"""
        return original_address(self._address) if self._address else ""

    def open(self, address: str) -> None:
        host = QUrl(address).host()
        language = current_language()
        wanted = host in self._settings.browser_translated and can_translate(address)
        if wanted and not no_translation_reason(address, language):
            address = translated_address(address, language)
        self._navigate(address)

    def _navigate(self, address: str) -> None:
        if self._web is None and not self._start_web():
            self._open_outside(original_address(address))
            self.message.emit(S.browser_unavailable)
            return
        self._set_loading(True)
        if self._web.is_ready:
            self._pending = ""
            if not self._web.navigate(address):
                self._set_loading(False)
        else:
            self._pending = address

    def _start_web(self) -> bool:
        """第一次開網頁時才建立瀏覽器，沒用到就不會占用記憶體。"""
        page = QWidget(self.pages)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        host = _WebHost(page)
        lay.addWidget(host)
        self.pages.addWidget(page)
        try:
            dark = self._colors.is_dark if self._colors is not None else False
            web = WebView(int(host.winId()), self._folder, dark, self)
        except OSError as exc:
            get_logger().warning("Embedded browser is unavailable: %s", exc)
            self.pages.removeWidget(page)
            page.deleteLater()
            return False
        self._web_page, self._web, host.web = page, web, web
        self._host = host
        self._fill_host()
        web.on_shortcut = self._on_shortcut
        web.ready.connect(self._on_ready)
        web.failed.connect(self._on_failed)
        web.address_changed.connect(self._on_address_changed)
        web.title_changed.connect(lambda title: self.address_box.setToolTip(title))
        web.history_changed.connect(self._on_history_changed)
        web.loading_changed.connect(self._set_loading)
        web.page_shown.connect(self._on_page_shown)
        web.crashed.connect(self._on_crashed)
        web.focused.connect(self._on_web_focused)
        web.focus_left.connect(self._on_focus_left)
        return True

    def _drop_web(self) -> None:
        web, page, self._web, self._web_page = self._web, self._web_page, None, None
        if web is not None:
            self._host.web = self._host = None
            web.close()
            web.deleteLater()
        if page is not None:
            self.pages.removeWidget(page)
            page.deleteLater()

    def _on_ready(self) -> None:
        self._host.fit()
        self._sync_visibility()
        if self._pending:
            address, self._pending = self._pending, ""
            self._web.navigate(address)

    def _on_failed(self) -> None:
        address, self._pending = self._pending, ""
        self._drop_web()
        self._set_loading(False)
        self._show(self.start_page)
        if address:
            self._open_outside(original_address(address))
        self.message.emit(S.browser_unavailable)

    def _on_address_changed(self, address: str) -> None:
        self._address = "" if address == "about:blank" else address
        site = searched_site(self._address)
        if site is not None and site.key != self.site().key:  # 例如按上一頁，回到剛才那個網站的搜尋結果
            self._pick_site(site.key)
        self.address_box.show_address(self.page_address())
        self._sync_buttons()

    def _on_history_changed(self, back: bool, forward: bool) -> None:
        self.btn_back.setEnabled(back)
        self.btn_forward.setEnabled(forward)

    def _on_page_shown(self) -> None:
        """網頁開始有內容了才切過去，之前都留在搜尋頁。"""
        if self._address and self._web_page is not None:
            if not self.shows_page():
                self._host.expect_page()
            self._show(self._web_page)

    def _on_crashed(self) -> None:
        QTimer.singleShot(0, self, self._show_crash)  # 等這個通知結束，才能關掉瀏覽器

    def _show_crash(self) -> None:
        self._set_loading(False)
        self._show(self.crash_page)
        self._drop_web()

    def _recover(self) -> None:
        self._navigate(self._address or self.site().home)

    def _on_shortcut(self, keys: str) -> bool:
        run = self.shortcuts.get(keys)
        if run is None:
            return False
        QTimer.singleShot(0, self, run)
        return True

    def _on_web_focused(self) -> None:
        """讓 Qt 知道焦點離開了；否則點回同一個輸入框時，打的字還是會送到網頁。"""
        focused = QApplication.focusWidget()
        if focused is not None:
            focused.clearFocus()

    def _on_focus_left(self, forward: bool) -> None:
        target = self.btn_home if forward else self.btn_more
        target.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)

    # ---- 按鈕 ----
    def show_start(self) -> None:
        self.hint.set_open(False)
        self._show(self.start_page)
        self.focus_input()

    def _resume(self) -> None:
        if self._web_page is not None:
            self._show(self._web_page)
        else:
            self._recover()

    def focus_search(self) -> None:
        """用滑鼠切到這裡時，游標直接放進搜尋框；正在看網頁時不動。"""
        if self.pages.currentWidget() is self.start_page:
            self.search_box.setFocus(Qt.FocusReason.OtherFocusReason)

    def focus_input(self) -> None:
        """把游標放進搜尋框；正在看網頁時是網址列。"""
        box = self.search_box if self.pages.currentWidget() is self.start_page else self.address_box
        box.setFocus(Qt.FocusReason.ShortcutFocusReason)
        box.selectAll()

    def _go_back(self) -> None:
        if self._web is not None:
            self._web.go_back()

    def _go_forward(self) -> None:
        if self._web is not None:
            self._web.go_forward()

    def reload(self) -> None:
        if self._web is None:
            self._recover()
        else:
            self._web.reload()

    def _reload_or_stop(self) -> None:
        if self._web is not None and self._loading:
            self._web.stop()
            self._set_loading(False)
        else:
            self.reload()

    def _toggle_translation(self) -> None:
        """切換翻譯，並記住這個網站的選擇。"""
        address = self.page_address()
        host = QUrl(address).host()
        chosen = [h for h in self._settings.browser_translated if h != host]
        turn_on = not is_translated(self._address)
        self._settings.browser_translated = [*chosen, host] if turn_on else chosen
        self.choices_changed.emit()
        self.open(address)

    def _add(self, ownership: Ownership) -> None:
        """讀出這一頁的內容再加入：有些網站不讓程式另外下載，只有這裡讀得到。"""
        address = self.page_address()
        if not is_course_like(address):
            return
        request = self._adding = object()

        def finish(source: str) -> None:
            if self._adding is request:  # 太晚回來的不用了
                self._adding = None
                add = (course_address(address), ownership.value, source)
                QTimer.singleShot(0, self, lambda: self.add_requested.emit(*add))  # 先讓瀏覽器做完這件事

        if self._web is None or is_translated(self._address):  # 翻譯過的頁面，課名與講師都不是原文
            finish("")
            return
        QTimer.singleShot(self.READ_TIMEOUT, self, lambda: finish(""))
        self._web.read_page(finish)

    def _show_saved(self) -> None:
        if self._saved is not None:
            self.course_requested.emit(int(self._saved.id))

    @staticmethod
    def _open_outside(address: str) -> None:
        if address:
            QDesktopServices.openUrl(QUrl(address))

    def _copy_address(self) -> None:
        QGuiApplication.clipboard().setText(self.page_address())
        self.message.emit(S.browser_address_copied)

    # ---- 瀏覽資料 ----
    def clear_data(self) -> None:
        if not confirm(self.window(), S.browser_clear_title, S.browser_clear_body, S.browser_clear_btn):
            return
        if self._web is not None and self._web.is_ready:
            self._web.clear_data(self._on_cleared)
        else:  # 瀏覽器還沒打開，直接刪掉存放的資料夾
            worker = threading.Thread(target=self._delete_folder, args=(self._folder,), daemon=True)
            worker.start()
            worker.join(5)
            self._on_cleared(not self._folder.exists())

    @staticmethod
    def _delete_folder(folder: Path) -> None:
        shutil.rmtree(folder, ignore_errors=True)

    def _on_cleared(self, done: bool) -> None:
        self.message.emit(S.browser_cleared if done else S.browser_clear_failed)
        if done and self.shows_page():
            self._web.reload()

    def moved(self) -> None:
        if self._web is not None and self.shows_page():
            self._web.moved()

    def shutdown(self) -> None:
        self._drop_web()
