"""主視窗的使用說明與新手導覽，以及「帶我去」要指的位置。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from courseshelf.db import (
    QUICK_VIEW_ALL,
    QUICK_VIEW_BOARD,
    QUICK_VIEW_BROWSER,
    QUICK_VIEW_CLOUD,
    QUICK_VIEW_EXPIRING,
    QUICK_VIEW_NEEDS_REFILL,
    QUICK_VIEW_PENDING_WORK,
    QUICK_VIEW_TRASH,
    QUICK_VIEW_WISHLIST,
)
from courseshelf.help_topics import KEYS, OPEN, TOUR, Section, plain, with_names
from courseshelf.i18n import S
from courseshelf.ui import motion
from courseshelf.ui.help_dialog import HelpDialog, ShortcutGroup
from courseshelf.ui.tour import Card, Side, Spot, Stop, Tour

_ROWS = {
    "browser": QUICK_VIEW_BROWSER,
    "board": QUICK_VIEW_BOARD,
    "wishlist": QUICK_VIEW_WISHLIST,
    "expiring": QUICK_VIEW_EXPIRING,
    "trash": QUICK_VIEW_TRASH,
}
# 在這些畫面按 F1，直接翻到有關的主題
_TOPICS = {
    QUICK_VIEW_BROWSER: "add",
    QUICK_VIEW_WISHLIST: "add",
    QUICK_VIEW_BOARD: "steps",
    QUICK_VIEW_EXPIRING: "steps",
    QUICK_VIEW_PENDING_WORK: "steps",
    QUICK_VIEW_NEEDS_REFILL: "find",
    QUICK_VIEW_CLOUD: "cloud",
    QUICK_VIEW_TRASH: "safe",
}


class GuideActions:
    """`MainWindow` 的一部分（mixin）。"""

    GUIDE_DELAY_MS = 900

    def _init_guide(self) -> None:
        self.tour = Tour(self, self.corners.stay_above)
        self._help_dialog: HelpDialog | None = None

    # ---- 使用說明 ----

    def action_show_help(self) -> None:
        self.open_help(_TOPICS.get(self.sidebar.current_quick_view(), ""))

    def action_show_shortcuts(self) -> None:
        self.open_help(KEYS)

    def open_help(self, topic: str = "", over: QWidget | None = None) -> HelpDialog:
        """打開（或叫回）使用說明。`over` 是正在使用的工作視窗，說明要開在它上面才按得到。"""
        cloud = self.drive.available
        if over is not None:
            dlg = next((d for d in over.findChildren(HelpDialog) if d.isVisible()), None)
            if dlg is None:
                dlg = HelpDialog(over, cloud=cloud, shortcuts=self.shortcut_groups())
                dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                over.finished.connect(dlg.close)
        else:
            if self._help_dialog is None:
                self._help_dialog = HelpDialog(
                    self, cloud=cloud, shortcuts=self.shortcut_groups(), show_me=self.show_from_help
                )
            dlg = self._help_dialog
        if topic:
            dlg.show_topic(topic)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def shortcut_groups(self) -> list[ShortcutGroup]:
        """直接讀選單上的快捷鍵，說明才不會和實際的不同。"""
        groups: list[ShortcutGroup] = []
        for entry in self.more_menu.actions():
            submenu = entry.menu()
            rows = [
                (plain(act.text()), " / ".join(key.toString() for key in act.shortcuts()))
                for act in (submenu.actions() if submenu is not None else [])
                if act.shortcuts()
            ]
            if rows:
                groups.append((plain(entry.text()), rows))
        groups.append((S.help_keys_other, [
            (S.help_key_double_does, S.help_key_double),
            (S.help_key_wheel_does, S.help_key_wheel),
            (plain(S.action_quick_paste), "Ctrl+V"),
        ]))
        return groups

    def show_from_help(self, section: Section) -> None:
        self._help_dialog.accept()
        self.activateWindow()
        if section.show == TOUR:
            self.start_tour()
        elif section.show.startswith(OPEN):
            self.action_open_settings(page=section.show.removeprefix(OPEN))
        else:
            self._point_at(section)

    def _point_at(self, section: Section) -> None:
        self._prepare_for_guide()
        if self.spot(section.show) is None:  # 看板與回收桶沒有篩選、排序這些按鈕
            self._show_all_courses()
        text = section.body
        if self.spot(section.show) is None:
            text += "\n" + with_names(S.help_in_more)
        self.tour.start(
            [Stop(section.title, text, lambda: self._spot_or_more(section.show), self._side_of(section.show))],
            extra=(S.help_back, lambda: self.open_help(section.topic)),
            blocked=self._guide_blocked,
        )

    # ---- 導覽 ----

    def start_tour(self) -> None:
        self._prepare_for_guide()
        stops = [
            Stop(title, with_names(text), lambda key=key: self.spot(key), self._side_of(key))
            for key, title, text in (
                ("add", S.tour_add_title, S.tour_add_text),
                ("browser", S.tour_browser_title, S.tour_browser_text),
                ("quick", S.tour_side_title, S.tour_side_text),
                ("search", S.tour_search_title, S.tour_search_text),
                ("panel", S.tour_drawer_title, S.tour_drawer_text),
                ("help", S.tour_help_title, S.tour_help_text),
            )
            if self.spot(key) is not None
        ]
        self.tour.start(stops, blocked=self._guide_blocked)

    def offer_guide(self) -> None:
        """第一次打開時自動開始導覽；已經有課程的人，只提醒一次說明在哪裡。"""
        if not self._settings.guide_seen:
            QTimer.singleShot(self.GUIDE_DELAY_MS, self, self._offer_guide)

    def _offer_guide(self) -> None:
        if self._closing or self._settings.guide_seen or self.tour.is_running():
            return
        if self.isMinimized() or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            QTimer.singleShot(self.GUIDE_DELAY_MS, self, self._offer_guide)
            return
        self._settings.guide_seen = True
        self._save_settings_quietly()
        if self.db.count_courses(include_trashed=True) == 0:
            self.start_tour()
            return
        self.tour.start(
            [Stop(S.guide_tip_title, S.guide_tip_text, lambda: self._spot_or_more("help"))],
            extra=(S.tour_start, self.start_tour),
            blocked=self._guide_blocked,
        )

    def _guide_blocked(self) -> bool:
        """網頁由 Windows 自己畫，會蓋住小卡。"""
        return self._closing or (self.shows_browser() and self.browser.shows_page())

    def _show_all_courses(self) -> None:
        self.sidebar.set_quick_view(QUICK_VIEW_ALL)
        motion.settle(self)  # 排版好才知道哪些按鈕放得下

    def _prepare_for_guide(self) -> None:
        if self.shows_browser():
            self._show_all_courses()
        self._overlay_timer.stop()
        if not self._docked:
            self._close_overlay()
        if not self.sidebar.is_compact():
            self.sidebar.section_quick.set_expanded(True)

    # ---- 畫面上的位置 ----

    def _spot_or_more(self, key: str) -> Spot:
        """視窗比較窄時，放不下的按鈕會收進「更多」。"""
        return self.spot(key) or Spot(self.btn_more)

    def _course_spot(self) -> Spot:
        """第一門完整看得到的課程；沒有的話就是整個課程區。"""
        view = self.course_view
        if view.isVisible():
            seen = view.viewport().rect()
            for y in range(20, seen.height(), 40):
                index = view.indexAt(QPoint(60, y))
                if index.isValid() and seen.contains(view.visualRect(index)):
                    return Spot(view.viewport(), view.visualRect(index))
        return Spot(self.content_stack)

    def _side_of(self, key: str) -> Side:
        if key in _ROWS or key in ("quick", "folders", "cloud", "stats"):
            return Side.Right
        if key == "cards":  # 上下通常放不下，會蓋住要說明的卡片
            room = self.width() - self.spot(key).rect_in(self).right()
            return Side.Right if room > Card.WIDTH + 40 else Side.Auto
        return Side.Left if key in ("panel", "drawer") else Side.Auto

    def spot(self, key: str) -> Spot | None:
        """現在看不到的位置回傳 None。"""
        bar = self.sidebar
        compact = bar.is_compact()
        nav = bar.rail_list if compact else bar.quick_list
        if key in _ROWS:
            index = nav.model().index(nav.row_of(_ROWS[key]), 0)
            spot = Spot(nav.viewport(), nav.visualRect(index))
        elif key == "cards":
            spot = self._course_spot()
        elif key == "drawer" and not self.drawer.isVisible():
            spot = Spot(self.btn_toggle_drawer)
        else:
            spot = Spot({
                "add": self.btn_add,
                "batch": self.btn_batch_check,
                "copy": self.btn_copy_list,
                "title": self.lbl_view_title,
                "search": self.search_edit,
                "filter": self.btn_filter,
                "sort": self.sort_combo,
                "size": self.card_slider,
                "backup": self.btn_backup,
                "health": self.btn_health,
                "folder_tools": self.btn_folder_tools,
                "help": self.btn_help,
                "drawer": self.drawer,
                "panel": self.drawer,
                "quick": nav,
                "folders": bar.rail_folders if compact else bar.section_folders,
                "cloud": bar.rail_cloud if compact else bar.section_cloud,
                "stats": bar.rail_stats if compact else bar.section_stats,
            }[key])
        return spot if spot.widget.isVisible() else None
