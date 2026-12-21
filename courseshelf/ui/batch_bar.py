"""勾選課程後出現的批次操作列（全選／取消、批次改下載狀態、加標籤、移到已購買／願望清單、刪除）。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton

from courseshelf.i18n import S
from courseshelf.models import Ownership


class BatchBar(QFrame):
    select_all_requested = Signal()
    clear_requested = Signal()
    status_requested = Signal(str)
    add_tags_requested = Signal()
    ownership_requested = Signal(str)
    delete_requested = Signal()
    folder_scan_requested = Signal()
    folder_rename_requested = Signal()
    folder_upload_requested = Signal()
    folder_rclone_cmd_requested = Signal()

    def __init__(self, status_options: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("BatchBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.setSpacing(8)

        self.lbl_count = QLabel("", self)
        self.lbl_count.setObjectName("BatchBarCount")
        lay.addWidget(self.lbl_count)

        self.btn_select_all = QPushButton(S.batch_select_all, self)
        self.btn_select_all.clicked.connect(self.select_all_requested.emit)
        lay.addWidget(self.btn_select_all)

        self.btn_clear = QPushButton(S.batch_clear, self)
        self.btn_clear.clicked.connect(self.clear_requested.emit)
        lay.addWidget(self.btn_clear)

        sep = QFrame(self)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setObjectName("MutedLabel")
        lay.addWidget(sep)

        self.btn_status = QPushButton(S.batch_set_status, self)
        self.btn_status.setProperty("hasMenu", True)
        status_menu = QMenu(self.btn_status)
        self.status_actions = {}
        for value, label in status_options:
            act = status_menu.addAction(label)
            act.triggered.connect(lambda _c=False, v=value: self.status_requested.emit(v))
            self.status_actions[value] = act
        self.btn_status.setMenu(status_menu)
        lay.addWidget(self.btn_status)

        self.btn_tags = QPushButton(S.batch_add_tags, self)
        self.btn_tags.clicked.connect(self.add_tags_requested.emit)
        lay.addWidget(self.btn_tags)

        self.btn_move = QPushButton(S.batch_move, self)
        self.btn_move.setProperty("hasMenu", True)
        move_menu = QMenu(self.btn_move)
        self.act_move_owned = move_menu.addAction(S.batch_move_owned)
        self.act_move_owned.triggered.connect(lambda: self.ownership_requested.emit(Ownership.OWNED.value))
        self.act_move_wishlist = move_menu.addAction(S.batch_move_wishlist)
        self.act_move_wishlist.triggered.connect(lambda: self.ownership_requested.emit(Ownership.WISHLIST.value))
        self.btn_move.setMenu(move_menu)
        lay.addWidget(self.btn_move)

        self.btn_folder = QPushButton(S.batch_folder, self)
        self.btn_folder.setProperty("hasMenu", True)
        folder_menu = QMenu(self.btn_folder)
        self.act_folder_scan = folder_menu.addAction(S.context_scan_folder)
        self.act_folder_scan.triggered.connect(self.folder_scan_requested.emit)
        self.act_folder_rename = folder_menu.addAction(S.action_rename_folders)
        self.act_folder_rename.triggered.connect(self.folder_rename_requested.emit)
        folder_menu.addSeparator()
        self.act_folder_upload = folder_menu.addAction(S.action_upload_rclone)
        self.act_folder_upload.triggered.connect(self.folder_upload_requested.emit)
        self.act_folder_rclone_cmd = folder_menu.addAction(S.action_copy_rclone_command)
        self.act_folder_rclone_cmd.triggered.connect(self.folder_rclone_cmd_requested.emit)
        self.btn_folder.setMenu(folder_menu)
        lay.addWidget(self.btn_folder)

        lay.addStretch(1)

        self.btn_delete = QPushButton(S.batch_delete, self)
        self.btn_delete.setObjectName("DangerButton")
        self.btn_delete.clicked.connect(self.delete_requested.emit)
        lay.addWidget(self.btn_delete)

        self.set_count(0)

    def set_count(self, count: int) -> None:
        self.lbl_count.setText(S.status_checked_count.format(count=count))
        self.setVisible(count > 0)
