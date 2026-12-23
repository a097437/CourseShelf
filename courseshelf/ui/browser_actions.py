"""主視窗的「找課程」：切換顯示、一鍵加入收藏與查看已收藏的課程。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QTimer

from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_BROWSER
from courseshelf.models import Course
from courseshelf.ui import motion
from courseshelf.ui.browser_view import BrowserView


class BrowserActions:
    """`MainWindow` 的一部分（mixin）。"""

    def _create_browser_view(self) -> BrowserView:
        view = BrowserView(self, self._settings, self.paths.browser_dir, self._saved_course)
        view.set_colors(self.theme_manager.colors)
        view.add_requested.connect(self._add_from_browser)
        view.course_requested.connect(self.reveal_course)
        view.message.connect(lambda text: self.statusBar().showMessage(text, 6000))
        view.choices_changed.connect(self._save_settings_quietly)
        view.shortcuts = {
            "Ctrl+L": self.open_browser,
            "Ctrl+N": self.action_add_course,
            "Ctrl+B": self.act_collapse_sidebar.trigger,
            "F1": self.action_show_help,
        }
        for nav in (self.sidebar.quick_list, self.sidebar.rail_list):
            nav.clicked.connect(lambda *_: view.focus_search() if self.shows_browser() else None)
        self._selected_before_browser: int | None = None
        self._browser_moved_timer = QTimer(self)  # 拖動視窗時會收到很多次，停下來才通知網頁
        self._browser_moved_timer.setSingleShot(True)
        self._browser_moved_timer.setInterval(120)
        self._browser_moved_timer.timeout.connect(view.moved)
        return view

    def shows_browser(self) -> bool:
        return self.sidebar.current_quick_view() == QUICK_VIEW_BROWSER

    def _before_courses_change(self) -> None:
        """課程區馬上要換內容：要在重畫之前一起平順地變過去。"""
        if self.shelf_head.isHidden() == self.shows_browser():
            motion.changing(self.content_stack)
            return
        # 進出找課程時，上方的指令列、右側的詳細面板與底部的訊息列也會一起出現或消失
        root = self.contentWidget()
        left = self.shelf.mapTo(root, QPoint(0, 0)).x()
        motion.changing(self.content_stack, area=root, part=root.rect().adjusted(left, 0, 0, 0), how=motion.swap)

    def open_browser(self) -> None:
        """切到「找課程」並把游標放進搜尋框；已經在看網頁時是網址列。"""
        if not self.shows_browser():
            self.sidebar.set_quick_view(QUICK_VIEW_BROWSER)
        self.browser.focus_input()

    def leave_browser(self) -> None:
        """使用者改用搜尋、資料夾或標籤找自己的課程：先回到全部課程，才看得到結果。"""
        if self.shows_browser():
            self.sidebar.set_quick_view(QUICK_VIEW_ALL, emit=False)

    def _sync_browser(self) -> None:
        """找課程需要整塊空間：收起上方的指令列與右側的詳細面板，離開時恢復。"""
        shown = self.shows_browser()
        if self.shelf_head.isHidden() != shown:
            motion.changing(self.shelf_head)
            self.shelf_head.setHidden(shown)
            policy = self.status_strip.sizePolicy()  # 訊息出現與消失時，網頁不會跟著變高變矮
            policy.setRetainSizeWhenHidden(shown)
            self.status_strip.setSizePolicy(policy)
            self._sync_drawer_for_browser(shown)
        if shown:  # 對看不見的課程做事的快捷鍵先停用
            self.act_check_all_visible.setEnabled(False)
            self.act_rename_title.setEnabled(False)
        self.browser.set_active(shown)

    def _sync_drawer_for_browser(self, shown: bool) -> None:
        self._overlay_timer.stop()
        if shown and not self._docked:
            self._close_overlay()
        if self._docked:
            self.drawer.setVisible(self._settings.drawer_visible and not shown)
            self._apply_pane_widths()
            self._sync_drawer_toggle_widgets()
        self.act_toggle_drawer.setEnabled(not shown)

    def _selection_for_view(self, course_id: int | None) -> int | None:
        """找課程時不選取課程，快捷鍵才不會改到或刪到看不見的課程；離開後再選回來。"""
        if self.shows_browser():
            self._selected_before_browser = course_id or self._selected_before_browser
            return None
        before, self._selected_before_browser = self._selected_before_browser, None
        return course_id or before

    def reload_shown(self) -> None:
        """F5：正在看網頁時重新載入網頁，其他時候重新讀取資料庫。"""
        if self.shows_browser() and self.browser.shows_page():
            self.browser.reload()
        else:
            self.action_reload()

    def _saved_course(self, address: str) -> Course | None:
        found = self.db.find_duplicates_by_url(address)
        return found[0] if found else None

    def _add_from_browser(self, address: str, ownership: str, page_html: str) -> None:
        self.action_add_course(initial_url=address, ownership=ownership, page_html=page_html)
        self.browser.refresh_saved()
