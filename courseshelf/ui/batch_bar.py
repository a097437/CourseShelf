"""勾選課程後出現的批次操作列（全選／取消、批次改下載狀態、整理、移到回收桶）。回收桶裡只剩還原與永久刪除。"""

from __future__ import annotations

from PySide6.QtCore import QMargins, Signal

from courseshelf.i18n import S
from courseshelf.models import MAX_RATING, Ownership
from courseshelf.ui.command_bar import FlowBar
from courseshelf.ui.fluent import ButtonStyle, Role, button, label, menu, menu_button, submenu
from courseshelf.ui.filter_picker import rating_text


class BatchBar(FlowBar):
    select_all_requested = Signal()
    clear_requested = Signal()
    status_requested = Signal(str)
    add_tags_requested = Signal()
    ownership_requested = Signal(str)
    delete_requested = Signal()
    rating_requested = Signal(int)
    restore_requested = Signal()
    delete_forever_requested = Signal()
    folder_scan_requested = Signal()
    folder_rename_requested = Signal()
    folder_upload_requested = Signal()
    folder_rclone_cmd_requested = Signal()

    def __init__(self, status_options: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("BatchBar")
        self.flow.setContentsMargins(QMargins(12, 8, 8, 8))
        add = self.flow.addWidget
        subtle = ButtonStyle.Subtle

        self.lbl_count = label("", self, Role.BodyStrong)
        add(self.lbl_count)
        self.btn_select_all = button(S.batch_select_all, self, style=subtle, on_click=self.select_all_requested.emit)
        add(self.btn_select_all)
        self.btn_clear = button(S.batch_clear, self, style=subtle, on_click=self.clear_requested.emit)
        add(self.btn_clear)

        status_menu = menu(self)
        self.status_actions = {}
        for value, text in status_options:
            act = status_menu.addAction(text)
            act.triggered.connect(lambda _c=False, v=value: self.status_requested.emit(v))
            self.status_actions[value] = act
        self.btn_status = menu_button(S.batch_set_status, self, status_menu)
        add(self.btn_status)

        # 不常用的整理動作收在同一個選單，操作列才能維持一排
        organize_menu = menu(self)
        rating_menu = submenu(organize_menu, S.rating_name)
        for value in (*range(MAX_RATING, 0, -1), 0):
            act = rating_menu.addAction(rating_text(value))
            act.triggered.connect(lambda _c=False, v=value: self.rating_requested.emit(v))
        self.folders_menu = submenu(organize_menu, S.folder_put_in)  # 內容由主視窗在打開前填入
        self.act_tags = organize_menu.addAction(S.batch_add_tags)
        self.act_tags.triggered.connect(self.add_tags_requested.emit)
        organize_menu.addSeparator()
        self.act_move_owned = organize_menu.addAction(S.batch_move_owned)
        self.act_move_owned.triggered.connect(lambda: self.ownership_requested.emit(Ownership.OWNED.value))
        self.act_move_wishlist = organize_menu.addAction(S.batch_move_wishlist)
        self.act_move_wishlist.triggered.connect(lambda: self.ownership_requested.emit(Ownership.WISHLIST.value))
        self.btn_organize = menu_button(S.batch_organize, self, organize_menu)
        add(self.btn_organize)

        folder_menu = menu(self)
        self.act_folder_scan = folder_menu.addAction(S.context_scan_folder)
        self.act_folder_scan.triggered.connect(self.folder_scan_requested.emit)
        self.act_folder_rename = folder_menu.addAction(S.action_rename_folders)
        self.act_folder_rename.triggered.connect(self.folder_rename_requested.emit)
        folder_menu.addSeparator()
        self.cloud_menu = submenu(folder_menu, S.cloud_upload_to)  # 內容由主視窗在打開前填入
        self.act_folder_upload = folder_menu.addAction(S.action_upload_rclone)
        self.act_folder_upload.triggered.connect(self.folder_upload_requested.emit)
        self.act_folder_rclone_cmd = folder_menu.addAction(S.action_copy_rclone_command)
        self.act_folder_rclone_cmd.triggered.connect(self.folder_rclone_cmd_requested.emit)
        self.btn_folder = menu_button(S.batch_folder, self, folder_menu)
        add(self.btn_folder)

        self.flow.align_rest_right()
        self.btn_delete = button(S.batch_delete, self, icon="trash", on_click=self.delete_requested.emit)
        self.btn_delete.setCriticalOnHover(True)
        add(self.btn_delete)

        self.btn_restore = button(S.trash_restore, self, icon="restore", on_click=self.restore_requested.emit)
        add(self.btn_restore)
        self.btn_delete_forever = button(
            S.trash_delete_action, self, icon="trash", on_click=self.delete_forever_requested.emit
        )
        self.btn_delete_forever.setCriticalOnHover(True)
        add(self.btn_delete_forever)

        self.set_trash_mode(False)
        self.set_count(0)

    def set_trash_mode(self, trash: bool) -> None:
        for btn in (self.btn_status, self.btn_organize, self.btn_folder, self.btn_delete):
            btn.setVisible(not trash)
        for btn in (self.btn_restore, self.btn_delete_forever):
            btn.setVisible(trash)

    def set_count(self, count: int) -> None:
        self.lbl_count.setText(S.status_checked_count.format(count=count))
        self.setVisible(count > 0)
