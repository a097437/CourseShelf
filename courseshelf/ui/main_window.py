"""主視窗模組：整合搜尋（Debounce）、排序、多選標籤篩選、卡片／清單／看板檢視、快速貼上新增與備份管理。"""

from __future__ import annotations

import base64
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import fluentqt as fluent
from fluentqt.windowing import BackdropEffect, Window
from PySide6.QtCore import QByteArray, QEvent, QMargins, QModelIndex, QPoint, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListView,
    QMenu,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from courseshelf import __version__
from courseshelf.backup import create_auto_safety_backup, export_backup_zip, import_backup_zip
from courseshelf.db import (
    ADDED_MONTH,
    ADDED_TODAY,
    ADDED_WEEK,
    ADDED_YEAR,
    FOLDER_NONE,
    QUICK_VIEW_ALL,
    QUICK_VIEW_BOARD,
    QUICK_VIEW_BROWSER,
    QUICK_VIEW_EXPIRING,
    QUICK_VIEW_TRASH,
    QUICK_VIEW_WISHLIST,
    SIZE_LARGE,
    SIZE_MEDIUM,
    SIZE_SMALL,
    SIZE_UNKNOWN,
    CourseDatabase,
    format_spending_summary,
    parse_tags_string,
    summarize_courses,
)
from courseshelf.i18n import S, language_display_name
from courseshelf.image_store import ImageStore
from courseshelf.clipboard_export import build_clipboard_payload
from courseshelf.models import (
    CopyImageMode,
    CopyListMode,
    Course,
    CourseInput,
    DownloadStatus,
    Ownership,
    SortOrder,
    UNDIRECTED_SORTS,
    UpdateCheckResult,
    ViewMode,
    WindowMaterial,
)
from courseshelf.paths import DataPaths, get_package_assets_dir
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui import motion
from courseshelf.ui.batch_bar import BatchBar
from courseshelf.ui.command_bar import CommandRow, FilterCombo, FlowBar, StatusStrip, ViewRow
from courseshelf.ui.cloud_actions import CloudActions
from courseshelf.ui.board_view import BoardDelegate, BoardView, lane_of
from courseshelf.ui.course_delegate import (
    ACTION_NEXT_STEP,
    ACTION_COPY_CODE,
    ACTION_EDIT,
    ACTION_OPEN_FOLDER,
    ACTION_OPEN_URL,
    CourseItemDelegate,
)
from courseshelf.ui.detail_drawer import (
    FOLDER_ACTION_EXTRACT,
    FOLDER_ACTION_OPEN,
    FOLDER_ACTION_RENAME,
    FOLDER_ACTION_SCAN,
    FOLDER_ACTION_RCLONE_CMD,
    FOLDER_ACTION_TREE,
    FOLDER_ACTION_UPLOAD,
    DetailDrawer,
    open_course_url_safely,
    open_local_folder_safely,
)
from courseshelf.extractors import detect_extractors
from courseshelf.ui.folder_tools import (
    ExtractDialog,
    FolderJob,
    FolderScanWorker,
    FolderTreeDialog,
    RenameDialog,
    ScanProgressWidget,
    drive_offline_message,
)
from courseshelf.volumes import LocateStatus, describe_folder_volume, locate_folder
from courseshelf.rclone import UploadOutcome, copy_command_for, detect_rclone, is_valid_remote
from courseshelf.ui.rclone_upload import (
    RCLONE_MISSING_OPEN_SETTINGS,
    UploadJob,
    UploadLogDialog,
    UploadManager,
    UploadPlanDialog,
    UploadStatusWidget,
    stats_detail,
    show_rclone_missing,
)
from courseshelf.ui.batch_check_dialog import BatchCheckDialog
from courseshelf.ui.course_form_dialog import (
    CourseFormDialog,
    download_status_options,
    integrity_status_options,
    watch_status_options,
)
from courseshelf.ui.purchase_dialog import PurchaseDialog
from courseshelf.ui.course_model import CourseListModel
from courseshelf.ui.editable_title import EditableTitle
from courseshelf.ui.dialogs_misc import BackupImportModeDialog, SettingsDialog, UpdateDialog
from courseshelf.ui.error_dialog import run_safely
from courseshelf.ui.messages import PRIMARY, ask_text, choose, confirm, inform
from courseshelf.ui.fluent import (
    ButtonStyle,
    InfoStrip,
    Role,
    SearchBox,
    SplitButton,
    TabBar,
    button,
    check,
    label,
    menu,
    menu_button,
    submenu,
    tint_icons,
)
from courseshelf.ui.health_dialog import HealthDialog
from courseshelf.ui.filter_picker import ColorFilter, RatingFilter
from courseshelf.ui.icons import make_icon
from courseshelf.ui.image_drop import copy_image_to_clipboard, extract_clipboard_image_bytes
from courseshelf.ui.board_actions import BoardActions
from courseshelf.ui.browser_actions import BrowserActions
from courseshelf.ui.guide_actions import GuideActions
from courseshelf.ui.course_list import CourseListView
from courseshelf.ui.library_actions import LibraryActions
from courseshelf.ui.sidebar import SidebarPanel
from courseshelf.ui.theme import ThemeColors, ThemeManager, set_caption_color, set_window_lit
from courseshelf.ui.thumb_loader import AsyncThumbnailLoader
from courseshelf.ui.title_bar import CIRCLE, EDGE, RoundButton, RoundCaptionButtons, TitleBarContent, TitleBarUnderlay
from courseshelf.ui.window_corners import RoundCorners
from courseshelf.updater import (
    GITHUB_RELEASES_PAGE_URL,
    check_latest_release,
    download_update_installer,
    launch_installer_executable,
)
from courseshelf.url_parser import (
    DOWNLOAD_CLOUD_PROVIDERS,
    detect_cloud_provider,
    is_safe_https_url,
    looks_like_url,
    parse_cloud_share_text,
)


_BACKDROPS = {
    WindowMaterial.SOLID: BackdropEffect.Solid,
    WindowMaterial.MICA: BackdropEffect.Mica,
    WindowMaterial.ACRYLIC: BackdropEffect.Acrylic,
}


VIEW_MODES = (ViewMode.GRID, ViewMode.LIST)  # 和檢視切換的分頁順序相同


class _UpdateCheckThread(QThread):
    """在背景執行緒查詢 GitHub 最新版本，避免網路延遲影響主視窗流暢度。"""

    check_finished = Signal(object, bool)

    def __init__(
        self,
        check_fn: Callable[[], UpdateCheckResult],
        manual: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._check_fn = check_fn
        self._manual = manual

    def run(self) -> None:
        try:
            res = self._check_fn()
        except Exception as exc:
            res = UpdateCheckResult(current_version=__version__, error_message=str(exc))
        self.check_finished.emit(res, self._manual)


class MainWindow(BoardActions, BrowserActions, GuideActions, LibraryActions, CloudActions, Window):
    """課程收藏簿主視窗。

    頂部、左側導覽與中間的封面書架共用視窗底色，右側是課程詳細面板。
    寬度小於 `DOCK_MIN_WIDTH` 時詳細面板改為滑出的抽屜，小於 `COMPACT_BELOW` 或使用者收合時，導覽是圖示窄列。
    """

    SEARCH_DEBOUNCE_MS = 180
    UPDATE_PROMPT_RETRY_MS = 1000
    DEFAULT_DRAWER_WIDTH = 344
    MIN_DRAWER_WIDTH = 300
    DEFAULT_SIDEBAR_WIDTH = 240
    DOCK_MIN_WIDTH = 1100
    SHELF_PADDING = 40  # 內容區左右的留白
    COMPACT_BELOW = 900
    _glass_tint: QColor | None = None  # 玻璃材質時，疊在整個視窗底層的半透明主題色
    MIN_WINDOW_WIDTH = 760
    SUBTLE_PADDING = 11  # 沒有外框的按鈕，文字前的留白；扣掉後文字才會和標題對齊
    GAP = 8  # 導覽、課程與詳細面板之間
    TITLE_BAR_HEIGHT = CIRCLE + 2 * EDGE

    def __init__(
        self,
        paths: DataPaths,
        db: CourseDatabase,
        image_store: ImageStore,
        settings_store: SettingsStore,
        theme_manager: ThemeManager,
        *,
        enable_startup_update_check: bool = False,
        update_check_fn: Callable[[], UpdateCheckResult] = check_latest_release,
        update_download_fn: Callable[..., Path] = download_update_installer,
        installer_launch_fn: Callable[[Path | str], None] = launch_installer_executable,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.corners = RoundCorners(self)
        self.paths = paths
        self.db = db
        self.image_store = image_store
        self.settings_store = settings_store
        self.theme_manager = theme_manager
        self._update_check_fn = update_check_fn
        self._update_download_fn = update_download_fn
        self._installer_launch_fn = installer_launch_fn
        self._update_thread: _UpdateCheckThread | None = None
        self._scan_worker: FolderScanWorker | None = None
        self._scan_stats = {"ok": 0, "relocated": 0, "failed": 0}
        self._scan_quiet = False
        self.upload_manager = UploadManager(self)
        self.upload_manager.job_finished.connect(self._on_upload_job_finished)
        self.upload_manager.idle.connect(self._on_upload_idle)
        self._upload_log_dialog: UploadLogDialog | None = None
        self._batch_check_dialog: BatchCheckDialog | None = None
        self._health_dialog: HealthDialog | None = None
        self._pending_update: UpdateCheckResult | None = None  # 啟動時查到、還沒跳出視窗的新版本
        self._expiring_dismissed = False
        self._shown_once = False
        self._closing = False
        self._settings: AppSettings = self.settings_store.load()

        self._handle_version_transition_safety_backup()
        self._init_library()
        self._init_cloud()
        self._init_guide()

        self.setWindowTitle(S.app_title)
        self._fit_screen(self.screen().availableGeometry(), 1440, 900)
        self._apply_window_icon()

        # 非同步縮圖載入器與課程資料模型
        self.thumb_loader = AsyncThumbnailLoader(self.image_store, parent=self)
        self.course_model = CourseListModel(self)
        self.course_delegate = CourseItemDelegate(
            self.thumb_loader,
            colors=self.theme_manager.colors,
            parent=self,
        )
        self.board_delegate = BoardDelegate(self.thumb_loader, colors=self.theme_manager.colors, parent=self)
        for delegate in (self.course_delegate, self.board_delegate):
            self.course_model.modelReset.connect(delegate.forget_cards)
        self.thumb_loader.thumbnail_ready.connect(self._on_thumbnail_ready)
        self._ready_covers: list[str] = []
        self._cover_timer = QTimer(self)
        self._cover_timer.setSingleShot(True)
        self._cover_timer.setInterval(30)
        self._cover_timer.timeout.connect(self._show_ready_covers)
        self.theme_manager.theme_changed.connect(self._on_theme_colors_changed)
        self.theme_manager.glass_changed.connect(self._apply_glass)
        QGuiApplication.instance().applicationStateChanged.connect(self._sync_glass_lit)

        # 搜尋延遲計時器（Debounce）
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self.refresh_courses)

        self._build_menus_and_actions()
        self._build_central_ui()
        self._setup_shortcuts()
        self._restore_saved_state()

        self.refresh_all()
        self._focus_content()

        if enable_startup_update_check and self._settings.auto_check_updates:
            QTimer.singleShot(800, self, lambda: self.start_update_check(manual=False))

    def _focus_content(self) -> None:
        """焦點放在課程清單，沒有課程時放在歡迎頁；留在搜尋框的話，Ctrl+V 會貼到那裡，不會新增課程。"""
        if self.shows_board():
            self.board.focus_list()
        elif self.content_stack.currentWidget() is self.empty_page:
            self.btn_first_course.setFocus()
        else:
            self.course_view.setFocus()

    def _handle_version_transition_safety_backup(self) -> None:
        """若偵測到程式版本與上次執行不同（已完成升級），自動建立一份資料與圖片快照備份。"""
        prev_ver = self._settings.last_app_version.strip()
        if prev_ver and prev_ver != __version__:
            try:
                create_auto_safety_backup(
                    self.db,
                    self.image_store,
                    self.paths.backups_dir,
                    reason=f"upgraded-from-{prev_ver}-to",
                    version_tag=__version__,
                )
            except Exception:
                pass
        if prev_ver != __version__:
            self._settings.last_app_version = __version__
            self._save_settings_quietly()

    def _save_settings_quietly(self) -> None:
        try:
            self.settings_store.save(self._settings)
        except OSError:
            pass

    def _apply_window_icon(self) -> None:
        assets_dir = get_package_assets_dir()
        for candidate in ("icon.ico", "icon.png", "icon.svg"):
            icon_path = assets_dir / candidate
            if icon_path.is_file():
                self.setWindowIcon(QIcon(str(icon_path)))
                break

    # ------------------------------------------------------------------
    # 介面建構
    # ------------------------------------------------------------------

    def _build_menus_and_actions(self) -> None:
        """所有功能都收在指令列的「更多」選單，常用的另外有按鈕。"""
        self.more_menu = menu(self)

        # 檔案選單
        file_menu = submenu(self.more_menu, S.menu_file)

        self.act_add = QAction(S.action_add_course_menu, self)
        self.act_add.setShortcut(QKeySequence("Ctrl+N"))
        self.act_add.triggered.connect(self.action_add_course)
        file_menu.addAction(self.act_add)

        self.act_copy_url_list = QAction(S.action_copy_url_list_menu, self)
        self.act_copy_url_list.triggered.connect(self.action_copy_url_list)
        file_menu.addAction(self.act_copy_url_list)

        self.act_copy_cloud_list = QAction(S.action_copy_cloud_list_menu, self)
        self.act_copy_cloud_list.triggered.connect(self.action_copy_cloud_list)
        file_menu.addAction(self.act_copy_cloud_list)

        self.act_copy_list = self.act_copy_url_list

        self.act_open_copy_picker = QAction(S.action_open_copy_picker_menu, self)
        self.act_open_copy_picker.triggered.connect(self.action_open_copy_select_dialog)
        file_menu.addAction(self.act_open_copy_picker)

        file_menu.addSeparator()

        self.act_export = QAction(S.action_export_backup, self)
        self.act_export.triggered.connect(self.action_export_backup)
        file_menu.addAction(self.act_export)

        self.act_import = QAction(S.action_import_backup, self)
        self.act_import.triggered.connect(self.action_import_backup)
        file_menu.addAction(self.act_import)

        file_menu.addSeparator()

        self.act_settings = QAction(S.action_settings, self)
        self.act_settings.triggered.connect(self.action_open_settings)
        file_menu.addAction(self.act_settings)

        file_menu.addSeparator()

        self.act_quit = QAction(S.action_quit, self)
        self.act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_quit.triggered.connect(self.close)
        file_menu.addAction(self.act_quit)

        # 編輯選單
        edit_menu = submenu(self.more_menu, S.menu_edit)

        self.act_edit = QAction(S.action_edit_course, self)
        self.act_edit.setShortcut(QKeySequence("Ctrl+E"))
        self.act_edit.triggered.connect(self.action_edit_selected)
        edit_menu.addAction(self.act_edit)

        self.act_delete = QAction(S.action_delete_course, self)
        self.act_delete.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        self.act_delete.triggered.connect(self.action_delete_selected)
        edit_menu.addAction(self.act_delete)

        edit_menu.addSeparator()

        self.act_copy_cover = QAction(S.action_copy_cover, self)
        self.act_copy_cover.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.act_copy_cover.triggered.connect(self.action_copy_cover)
        edit_menu.addAction(self.act_copy_cover)

        self.act_quick_paste = QAction(S.action_quick_paste, self)
        self.act_quick_paste.triggered.connect(self.action_quick_paste)
        edit_menu.addAction(self.act_quick_paste)

        self.act_undo_move = QAction(S.board_undo, self)
        self.act_undo_move.setShortcut(QKeySequence("Ctrl+Z"))
        self.act_undo_move.setEnabled(False)
        self.act_undo_move.triggered.connect(self.undo_board_move)
        edit_menu.addAction(self.act_undo_move)

        edit_menu.addSeparator()
        self.act_add_folder = QAction(S.folder_new, self)
        self.act_add_folder.triggered.connect(lambda: self.action_add_folder())
        edit_menu.addAction(self.act_add_folder)

        # 檢視選單
        view_menu = submenu(self.more_menu, S.menu_view)

        view_group = QActionGroup(self)
        self.act_view_grid = QAction(S.action_view_grid, self, checkable=True)
        self.act_view_list = QAction(S.action_view_list, self, checkable=True)
        self.act_view_board = QAction(S.action_view_board, self, checkable=True)
        self.act_view_browser = QAction(S.action_view_browser, self, checkable=True)
        self.act_view_browser.setShortcut(QKeySequence("Ctrl+L"))
        self.act_view_grid.setChecked(True)
        for act in (self.act_view_grid, self.act_view_list, self.act_view_board, self.act_view_browser):
            view_group.addAction(act)
        self.act_view_board.triggered.connect(lambda: self.sidebar.set_quick_view(QUICK_VIEW_BOARD))
        self.act_view_browser.triggered.connect(lambda: self.open_browser())
        self.act_view_grid.triggered.connect(lambda: self.use_view_mode(ViewMode.GRID))
        self.act_view_list.triggered.connect(lambda: self.use_view_mode(ViewMode.LIST))
        view_menu.addAction(self.act_view_grid)
        view_menu.addAction(self.act_view_list)
        view_menu.addAction(self.act_view_board)
        view_menu.addAction(self.act_view_browser)

        view_menu.addSeparator()

        for text, keys, run in (
            (S.action_cards_larger, ("Ctrl++", "Ctrl+="), lambda: self.step_card_size(1)),
            (S.action_cards_smaller, ("Ctrl+-",), lambda: self.step_card_size(-1)),
            (S.action_cards_reset, ("Ctrl+0",), self.reset_card_size),
        ):
            act = QAction(text, self)
            act.setShortcuts([QKeySequence(k) for k in keys])
            act.triggered.connect(lambda _c=False, run=run: run())
            view_menu.addAction(act)
        self.act_rename_title = QAction(S.action_rename_title, self)
        self.act_rename_title.setShortcut(QKeySequence(Qt.Key.Key_F2))
        self.act_rename_title.triggered.connect(lambda: self.lbl_view_title.start_edit())
        view_menu.addAction(self.act_rename_title)

        view_menu.addSeparator()

        self.act_collapse_sidebar = QAction(S.action_collapse_sidebar, self, checkable=True)
        self.act_collapse_sidebar.setShortcut(QKeySequence("Ctrl+B"))
        self.act_collapse_sidebar.triggered.connect(lambda checked: self.set_sidebar_collapsed(checked))
        view_menu.addAction(self.act_collapse_sidebar)

        self.act_toggle_drawer = QAction(S.action_toggle_drawer, self, checkable=True)
        self.act_toggle_drawer.setChecked(True)
        self.act_toggle_drawer.setShortcut(QKeySequence("Ctrl+I"))
        self.act_toggle_drawer.triggered.connect(lambda checked: self.set_drawer_visible(checked))
        view_menu.addAction(self.act_toggle_drawer)

        view_menu.addSeparator()

        self.act_focus_search = QAction(S.action_focus_search, self)
        self.act_focus_search.setShortcuts([QKeySequence("Ctrl+F"), QKeySequence("Ctrl+K")])
        self.act_focus_search.triggered.connect(self.focus_search_box)
        view_menu.addAction(self.act_focus_search)

        self.act_reload = QAction(S.action_reload, self)
        self.act_reload.setShortcuts([QKeySequence(Qt.Key.Key_F5), QKeySequence("Ctrl+R")])
        self.act_reload.triggered.connect(self.reload_shown)
        view_menu.addAction(self.act_reload)

        self.act_check_all_visible = QAction(S.btn_check_all_visible, self)
        self.act_check_all_visible.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.act_check_all_visible.triggered.connect(self.action_check_all_visible)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_check_all_visible)

        # 工具選單
        tools_menu = submenu(self.more_menu, S.menu_tools)
        self.act_batch_check = QAction(S.action_batch_check, self)
        self.act_batch_check.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_batch_check.triggered.connect(lambda: self.action_batch_check())
        tools_menu.addAction(self.act_batch_check)
        self.act_health_check = QAction(S.action_health_check, self)
        self.act_health_check.triggered.connect(lambda: self.action_health_check())
        tools_menu.addAction(self.act_health_check)
        self.act_stats = QAction(S.action_stats, self)
        self.act_stats.triggered.connect(lambda: self.action_show_stats())
        tools_menu.addAction(self.act_stats)
        tools_menu.addSeparator()
        self.act_scan_all_folders = QAction(S.action_scan_all_folders, self)
        self.act_scan_all_folders.triggered.connect(self.action_scan_all_folders)
        tools_menu.addAction(self.act_scan_all_folders)
        self.act_scan_checked_folders = QAction(S.action_scan_checked_folders, self)
        self.act_scan_checked_folders.triggered.connect(self.action_scan_checked_folders)
        tools_menu.addAction(self.act_scan_checked_folders)
        self.act_relocate_folders = QAction(S.action_relocate_folders, self)
        self.act_relocate_folders.triggered.connect(self.action_relocate_folders)
        tools_menu.addAction(self.act_relocate_folders)
        tools_menu.addSeparator()
        self.act_rename_folders = QAction(S.action_rename_folders, self)
        self.act_rename_folders.triggered.connect(lambda: self.action_rename_folders())
        tools_menu.addAction(self.act_rename_folders)
        self.act_extract_archives = QAction(S.action_extract_archives, self)
        self.act_extract_archives.triggered.connect(self._action_extract_selected)
        tools_menu.addAction(self.act_extract_archives)
        tools_menu.addSeparator()
        self.cloud_upload_menu = submenu(tools_menu, S.cloud_upload_to)
        self.act_upload_rclone = QAction(S.action_upload_rclone, self)
        self.act_upload_rclone.triggered.connect(lambda: self.action_upload_courses())
        tools_menu.addAction(self.act_upload_rclone)
        self.act_copy_rclone_command = QAction(S.action_copy_rclone_command, self)
        self.act_copy_rclone_command.triggered.connect(lambda: self.action_copy_rclone_commands())
        tools_menu.addAction(self.act_copy_rclone_command)
        self.act_show_upload_log = QAction(S.action_show_upload_log, self)
        self.act_show_upload_log.triggered.connect(self.action_show_upload_log)
        tools_menu.addAction(self.act_show_upload_log)

        # 說明選單
        help_menu = submenu(self.more_menu, S.menu_help)
        self.act_help = QAction(S.action_help, self)
        self.act_help.setShortcut(QKeySequence(Qt.Key.Key_F1))
        self.act_help.triggered.connect(lambda: self.action_show_help())
        self.act_tour = QAction(S.action_tour, self)
        self.act_tour.triggered.connect(lambda: self.start_tour())
        self.act_shortcuts = QAction(S.action_shortcuts, self)
        self.act_shortcuts.triggered.connect(lambda: self.action_show_shortcuts())
        help_menu.addActions([self.act_help, self.act_tour, self.act_shortcuts])
        help_menu.addSeparator()
        self.act_check_update = QAction(S.action_check_update, self)
        self.act_check_update.triggered.connect(lambda: self.start_update_check(manual=True))
        help_menu.addAction(self.act_check_update)
        help_menu.addSeparator()
        self.act_about = QAction(S.action_about, self)
        self.act_about.triggered.connect(self.action_show_about)
        help_menu.addAction(self.act_about)

        # 選單沒打開時，快捷鍵要靠掛在視窗上的動作才會生效
        for m in (file_menu, edit_menu, view_menu, tools_menu, help_menu):
            self.addActions([act for act in m.actions() if not act.shortcut().isEmpty()])

    def _build_central_ui(self) -> None:
        self._build_title_bar()

        root = QWidget(self)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, EDGE, EDGE)  # 右邊會隨詳細面板調整，見 _apply_pane_widths
        root_layout.setSpacing(0)

        # 左側導覽 ＋ 課程內容 ＋ 右側詳細面板
        self.splitter = QSplitter(Qt.Orientation.Horizontal, root)
        self.splitter.setObjectName("MainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(self.GAP)
        root_layout.addWidget(self.splitter)

        self.sidebar = SidebarPanel(self.theme_manager.colors, self.splitter)
        self.sidebar.quick_view_changed.connect(self._on_nav_filter_changed)
        self.sidebar.media_label_changed.connect(self._on_side_filter_changed)
        self.sidebar.tags_changed.connect(self._on_tag_selection_changed)
        self.sidebar.collapse_requested.connect(self.set_sidebar_collapsed)
        self.sidebar.settings_requested.connect(self.action_open_settings)
        self.sidebar.stats_requested.connect(lambda: self.action_show_stats())
        self.sidebar.folder_changed.connect(self._on_side_filter_changed)
        self.sidebar.folder_add_requested.connect(lambda: self.action_add_folder())
        self.sidebar.folder_rename_requested.connect(lambda fid: self.action_rename_folder(fid))
        self.sidebar.folder_delete_requested.connect(self.action_delete_folder)
        self.sidebar.folder_move_requested.connect(self.action_move_folder)
        self.sidebar.courses_filed.connect(self.put_in_folder)
        self.sidebar.courses_trashed.connect(self.move_to_trash)
        self._connect_cloud()
        self.tag_list = self.sidebar.tag_list
        self.btn_clear_tags = self.sidebar.btn_clear_tags
        self.btn_settings = self.sidebar.btn_settings
        self.splitter.addWidget(self.sidebar)

        self.shelf = self._build_shelf()
        self.splitter.addWidget(self.shelf)

        self.drawer = DetailDrawer(self.image_store, self.theme_manager.colors, self.splitter)
        self.drawer.load_snapshot = self.db.get_course_snapshot
        self.drawer.load_folders = self._course_folder_names
        self.drawer.load_palette = self._palette_of
        self.drawer.load_thumb = self.thumb_loader.request_pixmap
        self.drawer.color_requested.connect(self.color_filter.set_custom_color)
        self.drawer.rating_changed.connect(lambda cid, value: self.rate_courses([cid], value))
        self.drawer.restore_requested.connect(lambda cid: self.restore_courses([cid]))
        self.drawer.edit_requested.connect(self._on_drawer_edit)
        self.drawer.folder_action_requested.connect(self._on_folder_action)
        self.drawer.delete_requested.connect(self._on_drawer_delete)
        self.drawer.copy_cover_requested.connect(lambda cid: self.copy_cover(self.db.get_course(cid)))
        self.drawer.purchase_requested.connect(lambda cid: self.action_mark_purchased(cid))
        self.drawer.collapse_requested.connect(lambda: self.set_drawer_visible(False))
        self.drawer.status_message.connect(lambda msg: self.statusBar().showMessage(msg, 2500))
        self.splitter.addWidget(self.drawer)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        # 只在使用者拖曳分隔線時記住寬度；視窗縮小時被擠壓的寬度不算
        self.splitter.splitterMoved.connect(lambda _pos, _index: self._remember_pane_widths())
        self._sidebar_width = self.DEFAULT_SIDEBAR_WIDTH
        self._drawer_width = self.DEFAULT_DRAWER_WIDTH
        self.setContentWidget(root)
        motion.animate_flyouts(self)
        motion.stage(self)
        motion.stage(self.shelf)
        motion.stage(self.drawer)

        # 窄視窗：詳細面板改放進從右側滑出的抽屜，不擋住左邊的卡片
        self._docked = True
        self._overlay_open = False
        self._overlay_host = QWidget()
        overlay_layout = QVBoxLayout(self._overlay_host)
        overlay_layout.setContentsMargins(0, 0, 0, 0)
        self.drawer_view = fluent.DrawerView(self)
        self.drawer_view.setEdge(fluent.DrawerView.DrawerEdge.Right)
        self.drawer_view.setModal(False)
        self.drawer_view.setDim(False)
        self.drawer_view.setClosePolicy(fluent.DrawerView.CloseFlag.NoAutoClose)
        self.drawer_view.setDrawerLength(self.DEFAULT_DRAWER_WIDTH + 16)
        self.drawer_view.setAvailableMargins(QMargins(0, self.TITLE_BAR_HEIGHT, 0, 0))
        self.drawer_view.setOwnedContentWidget(self._overlay_host)
        self.corners.stay_above(self.drawer_view)
        self.corners.keep_still(self.sidebar.scroll, self.drawer.scroll, *self.board.lanes)
        self.corners.on_drag = self.board.set_rolling
        self.corners.on_settings = self.theme_manager.recheck_material
        # 等按兩下的時間過了才滑出，否則第二下會點到抽屜而不是課程卡片
        self._overlay_timer = QTimer(self)
        self._overlay_timer.setSingleShot(True)
        self._overlay_timer.setInterval(QApplication.doubleClickInterval())
        self._overlay_timer.timeout.connect(self._open_overlay)
        self._close_overlay_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._close_overlay_shortcut.activated.connect(self._close_overlay)
        self._close_overlay_shortcut.setEnabled(False)

        self.scan_progress = ScanProgressWidget(self)
        self.scan_progress.cancel_requested.connect(self.cancel_folder_scan)
        self.statusBar().addPermanentWidget(self.scan_progress)
        self.upload_status = UploadStatusWidget(self.upload_manager, self)
        self.upload_status.show_log_requested.connect(self.action_show_upload_log)
        self.statusBar().addPermanentWidget(self.upload_status)
        self.upload_manager.queue_changed.connect(self._sync_upload_progress)
        self.upload_manager.job_progress.connect(lambda _job: self._sync_upload_progress())
        self._apply_icons(self.theme_manager.colors)
        self._apply_glass(self.theme_manager.colors)

    def statusBar(self) -> StatusStrip:  # noqa: N802 (沿用 QMainWindow 的名稱)
        return self.status_strip

    def _build_title_bar(self) -> None:
        self.search_edit = SearchBox()
        self.search_edit.setPlaceholderText(S.search_short_hint)
        self.search_edit.setToolTip(S.search_placeholder)
        self.search_edit.setAccessibleName(S.search_short_hint)
        self.search_edit.setClearButtonAccessibleName(S.search_clear)
        for child in self.search_edit.findChildren(fluent.Button):
            if child is not self.search_edit.clearActionButton():
                child.setAccessibleName(S.search_submit)
        self.search_edit.installEventFilter(self)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.search_edit.returnPressed.connect(self.flush_search)
        folder_menu, backup_menu, help_menu = menu(self), menu(self), menu(self)
        folder_menu.addActions([self.act_scan_all_folders, self.act_scan_checked_folders, self.act_relocate_folders])
        folder_menu.addSeparator()
        folder_menu.addActions([self.act_rename_folders, self.act_extract_archives])
        backup_menu.addActions([self.act_export, self.act_import])
        help_menu.addActions([self.act_help, self.act_tour, self.act_shortcuts])
        help_menu.addSeparator()
        help_menu.addActions([self.act_check_update, self.act_about])
        # 對整個資料庫做事的功能放在頂部；全部選項仍在「更多」裡，按鈕收起來時也找得到
        self.btn_folder_tools = self._title_menu_button("scan", S.title_folder_tools, folder_menu)
        self.btn_health = RoundButton("health", S.title_health, self.act_health_check.trigger)
        self.btn_reload = RoundButton("reload", S.title_reload, self.act_reload.trigger)
        self.btn_backup = self._title_menu_button("backup", S.title_backup, backup_menu)
        self.btn_help = self._title_menu_button("help", S.title_help, help_menu)
        self.btn_more = self._title_menu_button("more", S.btn_more, self.more_menu)
        self.title_buttons = [
            self.btn_folder_tools, self.btn_health, self.btn_reload, self.btn_backup, self.btn_help, self.btn_more
        ]
        bar = self.titleBar()
        bar.setTitleBarHeight(self.TITLE_BAR_HEIGHT)
        bar.setContentWidget(TitleBarContent(self.windowIcon(), S.app_title, self.search_edit, self.title_buttons))
        self.title_underlay = TitleBarUnderlay(bar)
        self.caption_buttons = RoundCaptionButtons(self)
        names = (S.btn_window_minimize, S.btn_window_maximize, S.btn_window_close, S.btn_window_restore)
        self.setCaptionButtonToolTips(*names)
        self.setCaptionButtonAccessibleNames(*names)

    @staticmethod
    def _title_menu_button(icon: str, tip: str, options: QMenu) -> RoundButton:
        """按下後在正下方打開選單，右緣對齊按鈕，才不會超出視窗。"""
        btn = RoundButton(
            icon, tip,
            lambda: options.popup(btn.mapToGlobal(QPoint(btn.width() - options.sizeHint().width(), btn.height() + 4))),
        )
        return btn

    def _build_shelf(self) -> QWidget:
        """中間的內容：標題、指令、篩選、提示列、課程卡片與底部訊息；沒有自己的底色，和頂部、導覽連成一片。"""
        shelf = QWidget(self.splitter)
        shelf.setMinimumWidth(420)
        outer = QVBoxLayout(shelf)
        outer.setContentsMargins(0, 4, 0, 0)
        outer.setSpacing(0)

        self.shelf_head = QWidget(shelf)  # 找課程時整塊收起
        top = QVBoxLayout(self.shelf_head)
        top.setContentsMargins(20 - self.SUBTLE_PADDING, 0, 20, 8)
        top.setSpacing(10)
        heading = QVBoxLayout()
        heading.setContentsMargins(self.SUBTLE_PADDING, 0, 0, 0)
        heading.setSpacing(0)
        heading.addWidget(self._build_command_row(shelf))
        heading.addWidget(self.status_count_label)
        top.addLayout(heading)
        top.addWidget(self._build_view_row(shelf))
        notices = QVBoxLayout()
        notices.setContentsMargins(self.SUBTLE_PADDING, 0, 0, 0)
        notices.setSpacing(10)
        top.addLayout(notices)

        # 批次操作列（有勾選時才出現）
        self.batch_bar = BatchBar(download_status_options(), shelf)
        self.batch_bar.select_all_requested.connect(self.action_check_all_visible)
        self.batch_bar.clear_requested.connect(self.action_clear_checked)
        self.batch_bar.status_requested.connect(self.action_batch_set_status)
        self.batch_bar.add_tags_requested.connect(lambda: self.action_batch_add_tags())
        self.batch_bar.ownership_requested.connect(self.action_batch_set_ownership)
        self.batch_bar.delete_requested.connect(lambda: self.action_batch_delete())
        self.batch_bar.rating_requested.connect(lambda value: self.rate_courses(self._checked_id_list(), value))
        self.batch_bar.restore_requested.connect(lambda: self.restore_courses(self._checked_id_list()))
        self.batch_bar.delete_forever_requested.connect(lambda: self.delete_forever(self._checked_id_list()))
        self.batch_bar.folders_menu.aboutToShow.connect(self._refill_batch_folder_menu)
        for cloud_menu in (self.batch_bar.cloud_menu, self.cloud_upload_menu):
            cloud_menu.menuAction().setVisible(self.drive.available)
            cloud_menu.aboutToShow.connect(lambda m=cloud_menu: self._refill_cloud_menu(m))
        self.batch_bar.folder_scan_requested.connect(self.action_scan_checked_folders)
        self.batch_bar.folder_rename_requested.connect(lambda: self.action_rename_folders())
        self.batch_bar.folder_upload_requested.connect(lambda: self.action_upload_courses())
        self.batch_bar.folder_rclone_cmd_requested.connect(lambda: self.action_copy_rclone_commands())
        self.lbl_checked_count = self.batch_bar.lbl_count
        self.btn_clear_checked = self.batch_bar.btn_clear
        notices.addWidget(self.batch_bar)

        # 來源連結快過期的提醒；關掉後這次執行不再出現
        self.expiring_bar = InfoStrip(shelf, S.btn_dismiss)
        self.expiring_bar.setMessage(S.info_expiring_message)
        self.btn_view_expiring = button(
            S.info_expiring_view, self.expiring_bar, small=True,
            on_click=lambda: self.sidebar.set_quick_view(QUICK_VIEW_EXPIRING),
        )
        self.expiring_bar.setActionWidget(self.btn_view_expiring)
        self.expiring_bar.closed.connect(self._on_expiring_bar_closed)
        notices.addWidget(self.expiring_bar)

        # 只在回收桶出現的說明與「清空」按鈕
        self.trash_bar = InfoStrip(shelf, S.btn_dismiss)
        self.trash_bar.set_informational()
        self.trash_bar.setTitle(S.trash_bar_title)
        self.trash_bar.setMessage(S.trash_bar_message)
        self.btn_empty_trash = button(
            S.trash_empty_btn, self.trash_bar, small=True, on_click=lambda: self.action_empty_trash()
        )
        self.trash_bar.setActionWidget(self.btn_empty_trash)
        notices.addWidget(self.trash_bar)
        outer.addWidget(self.shelf_head)

        # 首次空狀態 ／ 篩選無結果 ／ 課程卡片與清單
        self.content_stack = QStackedWidget(shelf)
        # 說明頁的高度不能反過來壓縮上方的指令列與提示列
        self.content_stack.setMinimumHeight(120)
        self.content_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.empty_page = self._create_empty_welcome_page()
        self.no_match_page = self._create_no_match_page()
        self.course_view = self._create_course_list_view()
        self.board = self._create_board_view()
        self.browser = self._create_browser_view()
        self.trash_page = self._message_page(S.trash_page_title, S.trash_page_body, [])
        for page in (
            self.empty_page, self.no_match_page, self.trash_page, self.course_view, self.board, self.browser,
        ):
            self.content_stack.addWidget(page)
        middle = QHBoxLayout()
        # 卡片自己留了外距，這裡扣掉，左緣才會對齊上方的文字與按鈕
        inset = 20 - CourseItemDelegate.CARD_MARGIN
        middle.setContentsMargins(inset, 0, 4, 0)
        middle.addWidget(self.content_stack)
        outer.addLayout(middle, 1)

        self.status_strip = StatusStrip(shelf)
        self.status_strip.setContentsMargins(20, 4, 20, 6)
        outer.addWidget(self.status_strip)
        return shelf

    def _build_command_row(self, parent: QWidget) -> CommandRow:
        """第一排：標題在左，對課程做事的按鈕在右。"""
        self.lbl_view_title = EditableTitle(S.nav_all, parent)
        parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # 點空白處時，標題的輸入框才會結束
        self.lbl_view_title.renamed.connect(self._on_title_renamed)
        self.status_count_label = label("", parent, secondary=True)
        for lbl in (self.lbl_view_title, self.status_count_label):
            lbl.setTextElideMode(Qt.TextElideMode.ElideRight)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar = CommandRow(parent, self.lbl_view_title)
        self.command_row = bar
        subtle = ButtonStyle.Subtle
        self.btn_batch_check = button(
            S.btn_batch_check, bar, icon="checklist", style=subtle, tip=S.tooltip_batch_check,
            on_click=lambda: self.action_batch_check(),
        )
        bar.add_command(self.btn_batch_check)

        # 複製清單（選擇「網址與標題」或「百度網盤與標題」）
        copy_menu = menu(self)
        self.toolbar_act_copy_url = copy_menu.addAction(S.action_copy_url_list)
        self.toolbar_act_copy_url.triggered.connect(self.action_copy_url_list)
        self.toolbar_act_copy_cloud = copy_menu.addAction(S.action_copy_cloud_list)
        self.toolbar_act_copy_cloud.triggered.connect(self.action_copy_cloud_list)
        copy_menu.addSeparator()
        self.toolbar_act_open_picker = copy_menu.addAction(S.action_open_copy_picker)
        self.toolbar_act_open_picker.triggered.connect(self.action_open_copy_select_dialog)
        copy_menu.addSeparator()
        self._build_copy_image_mode_menu(copy_menu)
        self.btn_copy_list = menu_button(
            S.action_copy_list_btn, bar, copy_menu, icon="copy", style=subtle, tip=S.tooltip_copy_list
        )
        bar.add_command(self.btn_copy_list)

        add_menu = menu(self)
        add_menu.addActions([self.act_add, self.act_quick_paste])
        add_menu.addSeparator()
        add_menu.addAction(self.act_import)
        self.btn_add = SplitButton(S.action_add_course, bar)
        self.btn_add.setFluentStyle(ButtonStyle.Accent)
        self.btn_add.setIcon(make_icon("add", self.theme_manager.colors.accent_fg))
        self.btn_add.setFluentLayout(fluent.Button.ButtonLayout.IconBefore)
        self.btn_add.setMenu(add_menu)
        self.btn_add.setToolTip(S.tooltip_add_course)
        self.btn_add.clicked.connect(lambda _checked=False: self.action_add_course())
        bar.add_fixed(self.btn_add)
        return bar

    def _build_view_row(self, parent: QWidget) -> ViewRow:
        """第二排：要看哪些課程（篩選）在左，怎麼看（排序、檢視方式、詳細面板）在右。"""
        row = ViewRow(parent)
        self.view_row = row
        bar = self._build_filter_bar(row)
        row.set_filters(self.btn_filter, bar)

        self.sort_combo = FilterCombo(row, S.sort_name, icon="sort", always=True)
        for text, order in (
            (S.sort_recent, SortOrder.RECENT),
            (S.sort_updated, SortOrder.UPDATED),
            (S.sort_title, SortOrder.TITLE),
            (S.sort_instructor, SortOrder.INSTRUCTOR_AZ),
            (S.sort_rating, SortOrder.RATING),
            (S.sort_price, SortOrder.PRICE_DESC),
            (S.sort_purchased, SortOrder.PURCHASED),
            (S.sort_size, SortOrder.SIZE),
            (S.sort_manual, SortOrder.MANUAL),
            (S.sort_random, SortOrder.RANDOM),
        ):
            self.sort_combo.addItem(text, order.value)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        row.add_fixed(self.sort_combo)
        self.btn_sort_direction = button(
            "", row, icon="descending", style=ButtonStyle.Subtle, tip=S.sort_is_descending,
            on_click=self._on_sort_direction_clicked,
        )
        row.add_fixed(self.btn_sort_direction)

        self.card_slider = fluent.Slider(Qt.Orientation.Horizontal, row)
        self.card_slider.setSingleStep(10)
        self.card_slider.setPageStep(40)
        self.card_slider.setFixedSize(112, self.sort_combo.sizeHint().height())
        self.card_slider.setAccessibleName(S.card_size_name)
        self.card_slider.setToolTip(S.card_size_tip)
        self.card_slider.valueChanged.connect(self._on_card_slider_moved)
        row.add_optional(self.card_slider)

        self.view_selector = TabBar(row)
        self.view_selector.setAccessibleName(S.view_mode_name)
        for text in (S.seg_view_grid, S.seg_view_list):
            self.view_selector.addItem(text)
        self.view_selector.setSelectedIndex(0)
        self.view_selector.setBackgroundVisible(False)
        # SelectorBar 預設要求 520 像素寬，改成剛好放得下兩個項目
        self.view_selector.resize(self.view_selector.sizeHint())
        last = self.view_selector.itemGeometry(self.view_selector.itemCount() - 1)
        self.view_selector.setFixedWidth(last.right() + 9)
        self.view_selector.selectedIndexChanged.connect(lambda index: self.set_view_mode(VIEW_MODES[max(0, index)]))
        # SelectorBar 比按鈕高，往上移到文字和按鈕對齊，底線仍要露出來
        host = self.view_switch = QWidget(row)
        self.view_selector.setParent(host)
        shift = (self.view_selector.sizeHint().height() - self.sort_combo.sizeHint().height()) // 2
        self.view_selector.move(0, -shift)
        host.setFixedSize(self.view_selector.width(), self.sort_combo.sizeHint().height() + 4)
        row.add_fixed(host)

        self.btn_toggle_drawer = button(
            "", row, icon="panel", style=ButtonStyle.Subtle, tip=S.tooltip_toggle_drawer,
            on_click=lambda: self.set_drawer_visible(not self.is_drawer_visible()),
        )
        self.btn_toggle_drawer.setAccessibleName(S.btn_toggle_drawer)
        row.add_fixed(self.btn_toggle_drawer)
        return row

    def _build_filter_bar(self, parent: QWidget) -> FlowBar:
        """平常只有「篩選」按鈕；選了條件才列出來，點它可以改，也可以一次清除。"""
        bar = FlowBar(parent)
        self.filter_bar = bar
        self.filter_menu = menu(self)
        self.btn_filter = menu_button(S.btn_filter, parent, self.filter_menu, icon="filter", style=ButtonStyle.Subtle)

        def combo(name: str, all_text: str, all_value, options) -> FilterCombo:
            box = FilterCombo(bar, name)
            box.addItem(all_text, all_value)
            for value, text in options:
                box.addItem(text, value)
            box.currentIndexChanged.connect(self._on_quick_filter_changed)
            bar.flow.addWidget(box)
            self.filter_menu.addMenu(box.options_menu)
            return box

        self.download_filter_combo = combo(
            S.filter_download_name, S.filter_download_all, "all", download_status_options()
        )
        self.watch_filter_combo = combo(S.filter_watch_name, S.filter_watch_all, "all", watch_status_options())
        self.attr_filter_combo = combo(
            S.filter_attr_name, S.filter_attr_all, "all",
            (("any_zh", S.filter_attr_any_zh), ("has_assets", S.filter_attr_has_assets)),
        )
        self.integrity_filter_combo = combo(
            S.filter_integrity_name, S.filter_integrity_all, "all", integrity_status_options()
        )
        self.rating_filter = RatingFilter(bar, S.rating_name)
        self.color_filter = ColorFilter(bar, S.color_name)
        for box in (self.rating_filter, self.color_filter):
            box.currentIndexChanged.connect(self._on_quick_filter_changed)
            bar.flow.addWidget(box)
            self.filter_menu.addMenu(box.options_menu)
        self.added_filter_combo = combo(
            S.filter_added_name, S.filter_added_all, "all",
            (
                (ADDED_TODAY, S.filter_added_today), (ADDED_WEEK, S.filter_added_week),
                (ADDED_MONTH, S.filter_added_month), (ADDED_YEAR, S.filter_added_year),
            ),
        )
        self.size_filter_combo = combo(
            S.filter_size_name, S.filter_size_all, "all",
            (
                (SIZE_SMALL, S.filter_size_small), (SIZE_MEDIUM, S.filter_size_medium),
                (SIZE_LARGE, S.filter_size_large), (SIZE_UNKNOWN, S.filter_size_unknown),
            ),
        )
        self.channel_filter_combo = combo(S.filter_channel_name, S.filter_channel_all, None, ())
        self.channel_filter_combo.options_menu.menuAction().setVisible(False)

        # 只有搜尋時才用得到，平常不佔位置
        self.chk_search_outlines = check(
            S.filter_search_outlines, bar, self._settings.search_outlines, S.filter_search_outlines_tip
        )
        self.chk_search_outlines.setVisible(False)
        self.chk_search_outlines.toggled.connect(self._on_search_outlines_toggled)
        bar.flow.addWidget(self.chk_search_outlines)

        self.btn_reset_quick_filters = button(
            S.sidebar_clear_tags, bar, icon="close", style=ButtonStyle.Subtle, on_click=self.clear_all_filters
        )
        self.btn_reset_quick_filters.setVisible(False)
        bar.flow.addWidget(self.btn_reset_quick_filters)
        return bar

    def _message_page(self, title: str, body: str, buttons: list[QWidget], icon: QWidget | None = None) -> QWidget:
        """置中的說明頁：圖示、標題、說明與按鈕。"""
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(12)
        lay.addStretch(1)
        if icon is not None:
            lay.addWidget(icon, alignment=Qt.AlignmentFlag.AlignHCenter)
        for text, role, secondary in ((title, Role.Subtitle, False), (body, Role.Body, True)):
            lbl = label(text, page, role, secondary=secondary, wrap=True)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(lbl)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch(1)
        for btn in buttons:
            row.addWidget(btn)
        row.addStretch(1)
        lay.addSpacing(4)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _create_empty_welcome_page(self) -> QWidget:
        self.welcome_icon = QLabel(self)
        self.btn_first_course = button(
            S.empty_btn_add_first, self, style=ButtonStyle.Accent, on_click=self.action_add_course
        )
        return self._message_page(
            S.empty_welcome_title,
            S.empty_welcome_body,
            [
                self.btn_first_course,
                button(S.empty_btn_import, self, on_click=self.action_import_backup),
                button(S.empty_btn_tour, self, on_click=self.start_tour),
            ],
            self.welcome_icon,
        )

    def _create_no_match_page(self) -> QWidget:
        return self._message_page(
            S.no_match_title, S.no_match_body, [button(S.no_match_clear_btn, self, on_click=self.clear_all_filters)]
        )

    def _create_course_list_view(self) -> QListView:
        view = CourseListView(self)
        view.setObjectName("CourseListView")
        view.setModel(self.course_model)
        view.setItemDelegate(self.course_delegate)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setMouseTracking(True)
        view.setDropIndicatorShown(False)
        view.can_reorder = self._can_reorder
        view.courses_dropped.connect(self.reorder_courses)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._connect_course_list(view)
        # 用 selectionChanged（currentChanged 會在選取更新前就觸發）
        view.selectionModel().selectionChanged.connect(lambda *_: self._on_selection_changed())
        self.course_model.checked_changed.connect(self._on_checked_changed)
        self._apply_list_view_mode(view, ViewMode.GRID)
        return view

    def _connect_course_list(self, view: CourseListView) -> None:
        """課程清單與看板每一欄共用的操作。"""
        view.drag_started.connect(self._start_course_drag)
        view.zoom_requested.connect(self.step_card_size)
        view.clicked.connect(lambda _index: self._on_course_clicked())
        view.doubleClicked.connect(self._on_course_double_clicked)
        view.customContextMenuRequested.connect(lambda pos: self._on_course_context_menu(pos, view))
        view.action_triggered.connect(self._on_hover_action)
        view.edit_requested.connect(self._edit_course_by_id)

    def _create_board_view(self) -> BoardView:
        board = BoardView(self.course_model, self.board_delegate, self)
        board.set_colors(self.theme_manager.colors)
        for lane in board.lanes:
            self._connect_course_list(lane.list)
        board.course_selected.connect(self._select_in_model)
        board.move_requested.connect(self.move_to_lane)
        board.lane_menu_requested.connect(self._popup_lane_menu)
        board.undo_requested.connect(self.undo_board_move)
        return board

    def _setup_shortcuts(self) -> None:
        # 主視窗 Ctrl+V 快速新增（當焦點不在搜尋框，或搜尋框聚焦但剪貼簿為圖片時皆可觸發）
        self._paste_shortcut = QShortcut(QKeySequence("Ctrl+V"), self)
        self._paste_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._paste_shortcut.activated.connect(self.action_quick_paste)

    def eventFilter(self, watched, event) -> bool:
        # 當焦點在搜尋框時按下 Ctrl+V：若剪貼簿是圖片，直接開快速新增；若是文字，維持貼入搜尋框
        if watched is self.search_edit and event.type() == QEvent.Type.ShortcutOverride:
            if event.matches(QKeySequence.StandardKey.Paste):
                if extract_clipboard_image_bytes() is not None:
                    event.accept()
                    return False
        return super().eventFilter(watched, event)

    # ------------------------------------------------------------------
    # 資料查詢與畫面更新
    # ------------------------------------------------------------------

    def get_selected_tags(self) -> list[str]:
        return self.sidebar.selected_tags()

    def get_current_sort_order(self) -> SortOrder:
        raw = self.sort_combo.currentData()
        try:
            return SortOrder(raw)
        except ValueError:
            return SortOrder.RECENT

    def get_selected_course(self) -> Course | None:
        indexes = self.course_view.selectedIndexes()
        if not indexes:
            return None
        return self.course_model.course_at(indexes[0])

    def refresh_all(self, *, preserve_course_id: int | None = None) -> None:
        self.refresh_tags()
        self.refresh_courses(preserve_course_id=preserve_course_id)

    def refresh_tags(self) -> None:
        """更新左側導覽：快速檢視數量、歸檔位置與分類標籤。"""
        self.sidebar.update_quick_counts(self.db.count_quick_views(today=self._today()))
        total = self.db.count_courses()
        self.sidebar.update_folders(self.db.list_folders(), total, self.db.count_unfiled())
        self._refresh_cloud()
        self.sidebar.update_media_labels(self.db.list_media_label_counts(), total)
        self.sidebar.update_tags(self.db.list_tag_counts())
        self.sidebar.update_stats(self.db.quick_stats())
        self._sync_palettes()
        self._refresh_channel_filter()

    refresh_sidebar = refresh_tags

    def _sync_heading(self, quick_view: str, media_label: str) -> None:
        """標題跟著左側導覽走；快過期的提醒只在還沒切到該檢視時出現。"""
        title = editable = self.sidebar.quick_name(quick_view)
        if media_label:
            editable = None  # 歸檔位置寫在每門課裡，不在這裡改
            title = media_label if quick_view == QUICK_VIEW_ALL else S.fmt_paren.format(text=title, note=media_label)
        folder_id = self.sidebar.current_folder()
        if folder_id is not None:
            name = self.sidebar.folder_name(folder_id)
            editable = name if folder_id != FOLDER_NONE else None
            plain = quick_view == QUICK_VIEW_ALL and not media_label
            title = name if plain else S.fmt_paren.format(text=name, note=title)
        if cloud_name := self.cloud_folder_name():
            plain = quick_view == QUICK_VIEW_ALL and not media_label and folder_id is None
            title, editable = cloud_name if plain else S.fmt_paren.format(text=cloud_name, note=title), None
        self.lbl_view_title.setText(title)
        self.lbl_view_title.set_name(editable)
        self.act_rename_title.setEnabled(editable is not None)
        expiring = self.sidebar.quick_count(QUICK_VIEW_EXPIRING)
        self.expiring_bar.setTitle(S.info_expiring_title.format(count=expiring))
        in_trash = quick_view == QUICK_VIEW_TRASH
        self.expiring_bar.set_open(
            expiring > 0 and quick_view != QUICK_VIEW_EXPIRING and not in_trash and not self._expiring_dismissed
        )
        self.trash_bar.set_open(in_trash and self.sidebar.quick_count(QUICK_VIEW_TRASH) > 0)
        self.batch_bar.set_trash_mode(in_trash)

    def _on_expiring_bar_closed(self) -> None:
        self._expiring_dismissed = True
        self.expiring_bar.hide()

    def _refresh_channel_filter(self) -> None:
        """購買管道下拉跟著資料更新；目前選的管道已不存在時回到「全部」。只有填過管道才顯示。"""
        combo = self.channel_filter_combo
        current = combo.currentData()
        channels: list[str] = []
        seen: set[str] = set()
        for name in self.db.list_purchase_channels():
            key = name.strip().casefold()
            if key and key not in seen:
                seen.add(key)
                channels.append(name.strip())
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(S.filter_channel_all, None)
        for name in channels:
            combo.addItem(name, name)
        if channels:
            combo.addItem(S.filter_channel_none, "")
        idx = combo.findData(current) if current is not None else 0
        combo.setCurrentIndex(max(0, idx))
        combo.blockSignals(False)
        combo.refresh_width()
        combo.options_menu.menuAction().setVisible(bool(channels))
        if current is not None and idx < 0:
            QTimer.singleShot(0, self, self.refresh_courses)

    @staticmethod
    def _today() -> date:
        return date.today()

    def refresh_courses(self, *, preserve_course_id: int | None = None) -> None:
        self._before_courses_change()
        if preserve_course_id is None:
            current = self.get_selected_course()
            if current is not None:
                preserve_course_id = current.id
        preserve_course_id = self._selection_for_view(preserve_course_id)

        in_trash = self.is_in_trash()
        total_count = self.db.count_courses()
        if in_trash:
            total_count = self.db.count_courses(include_trashed=True) - total_count
        ratings, cover_colors = self.rating_filter.values(), self.color_filter.values()
        added = str(self.added_filter_combo.currentData() or "all")
        size = str(self.size_filter_combo.currentData() or "all")
        folder_id = self.sidebar.current_folder()
        cloud_ids = self.cloud_filter_ids()
        selected_tags = self.get_selected_tags()
        dl_filter = str(self.download_filter_combo.currentData() or "all")
        watch_filter = str(self.watch_filter_combo.currentData() or "all")
        attr_filter = str(self.attr_filter_combo.currentData() or "all")
        integrity_filter = str(self.integrity_filter_combo.currentData() or "all")
        channel_filter = self.channel_filter_combo.currentData()

        subtitle_filter = "any_zh" if attr_filter == "any_zh" else None
        has_assets_only = attr_filter == "has_assets"

        quick_view = self.sidebar.current_quick_view()
        media_label = self.sidebar.current_media_label()
        self.btn_reset_quick_filters.setVisible(
            dl_filter != "all"
            or watch_filter != "all"
            or attr_filter != "all"
            or integrity_filter != "all"
            or channel_filter is not None
            or bool(ratings or cover_colors)
            or added != "all"
            or size != "all"
            or folder_id is not None
            or cloud_ids is not None
            or quick_view not in (QUICK_VIEW_ALL, QUICK_VIEW_BOARD, QUICK_VIEW_BROWSER)
            or bool(media_label)
        )

        today = self._today()
        search_text = self.search_edit.text()
        search_outlines = self.chk_search_outlines.isChecked()
        self.chk_search_outlines.setVisible(bool(search_text.strip()))
        self.drawer.search_text = search_text if search_outlines else ""
        courses = self.db.list_courses(
            search=search_text,
            search_outlines=search_outlines,
            selected_tags=selected_tags,
            **self.sort_args(),
            download_status=None if dl_filter == "all" else dl_filter,
            watch_status=None if watch_filter == "all" else watch_filter,
            subtitle_filter=subtitle_filter,
            has_assets_only=has_assets_only,
            quick_view=quick_view,
            media_label=media_label or None,
            integrity_status=None if integrity_filter == "all" else integrity_filter,
            purchase_channel=channel_filter,
            ratings=ratings,
            cover_colors=cover_colors,
            added=None if added == "all" else added,
            size=None if size == "all" else size,
            folder_id=folder_id,
            only_ids=cloud_ids,
            # 自己排的順序與隨機順序不插隊
            pin_expiring=not in_trash and self.get_current_sort_order() not in UNDIRECTED_SORTS,
            today=today,
        )

        self.course_model.set_courses(courses, today=today)
        if self.course_model.checked_ids:
            # 進出回收桶時，另一邊的勾選一併取消，才不會刪到或還原到畫面外的課程
            all_ids = {c.id for c in self.db.list_courses(quick_view=QUICK_VIEW_TRASH if in_trash else None)}
            self.course_model.prune_valid_ids(all_ids)
        self._on_checked_changed(len(self.course_model.checked_ids))
        summary = summarize_courses(courses)
        status_parts = [S.status_course_count.format(shown=len(courses), total=total_count)]
        downloaded_cnt = int(summary["downloaded_count"])
        if downloaded_cnt > 0:
            status_parts.append(S.status_downloaded_part.format(downloaded=downloaded_cnt))
        spending_str = format_spending_summary(summary["spending_by_currency"])  # type: ignore[arg-type]
        if spending_str:
            status_parts.append(S.status_spending_part.format(spending=spending_str))
        stats = S.fmt_status_separator.join(status_parts)
        self.status_count_label.setText(stats)
        self.status_count_label.setToolTip(stats)
        self._sync_heading(quick_view, media_label)

        self._sync_view_controls()
        self._sync_browser()
        if self.shows_browser():
            self.content_stack.setCurrentWidget(self.browser)
        elif total_count == 0:
            in_use = self.course_view.hasFocus()
            self.content_stack.setCurrentWidget(self.trash_page if in_trash else self.empty_page)
            if in_use and not in_trash:  # 剛刪掉最後一門課程
                self._focus_content()
        elif len(courses) == 0:
            self.content_stack.setCurrentWidget(self.no_match_page)
        else:
            self._show_course_page()
            if preserve_course_id is not None:
                row = self.course_model.find_row_by_id(preserve_course_id)
                if row >= 0:
                    idx = self.course_model.index(row, 0)
                    self.course_view.setCurrentIndex(idx)
        self._sync_board_selection()
        self._sync_drawer()
        self._color_timer.start()

    def flush_search(self) -> None:
        """立即套用目前搜尋字串（測試或按 Enter 時使用）。"""
        if self._search_timer.isActive():
            self._search_timer.stop()
        self.refresh_courses()

    def clear_tag_selection(self) -> None:
        self.sidebar.clear_tags(emit=False)
        self.refresh_courses()

    def clear_all_filters(self) -> None:
        self._search_timer.stop()
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        for combo in (
            self.download_filter_combo,
            self.watch_filter_combo,
            self.attr_filter_combo,
            self.integrity_filter_combo,
            self.channel_filter_combo,
            self.added_filter_combo,
            self.size_filter_combo,
            self.rating_filter,
            self.color_filter,
        ):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
            combo.refresh_width()
        if not self.shows_board():
            self.sidebar.set_quick_view(QUICK_VIEW_ALL, emit=False)
        self.sidebar.set_media_label("", emit=False)
        self.sidebar.set_folder(None, emit=False)
        self.sidebar.set_cloud_folder("", emit=False)
        self.clear_tag_selection()

    # ------------------------------------------------------------------
    # 右側詳細面板
    # ------------------------------------------------------------------

    def is_drawer_visible(self) -> bool:
        return not self.drawer.isHidden() if self._docked else self._overlay_open

    def set_drawer_visible(self, visible: bool) -> None:
        """顯示或收合詳細面板。固定在右側時會記住選擇；抽屜模式關掉只影響這一次。"""
        self._overlay_timer.stop()
        if not self._docked:
            if visible:
                self._settings.drawer_visible = True
                self._open_overlay()
            else:
                self._close_overlay()
            return
        self._settings.drawer_visible = visible
        if visible != self.is_drawer_visible():
            beside_sidebar = self.splitter.rect().adjusted(self.shelf.x(), 0, 0, 0)
            with motion.sliding(self.splitter, motion.right_of(self.shelf), part=beside_sidebar):
                self.drawer.setVisible(visible)
                self._apply_pane_widths()
                if visible:
                    self._sync_drawer()
                self._sync_drawer_toggle_widgets()
        self._sync_drawer_toggle_widgets()

    def _open_overlay(self) -> None:
        if self._docked:
            return
        # DrawerView 的 isOpen() 要等動畫結束才會變，所以自己記錄開關狀態
        self._overlay_open = True
        self.drawer.show()
        self._sync_drawer()  # 先換好內容再滑出
        self.drawer_view.open()
        self._sync_drawer_toggle_widgets()

    def _close_overlay(self) -> None:
        self._overlay_timer.stop()
        self._overlay_open = False
        self.drawer_view.close()
        self._sync_drawer_toggle_widgets()

    def _remember_pane_widths(self) -> None:
        sizes = self.splitter.sizes()
        if not self.sidebar.is_compact() and sizes[0] >= SidebarPanel.MIN_WIDTH:
            self._sidebar_width = sizes[0]
        if self._docked and not self.drawer.isHidden() and len(sizes) == 3 and sizes[2] >= self.MIN_DRAWER_WIDTH:
            self._drawer_width = sizes[2]

    def _apply_pane_widths(self) -> None:
        left = SidebarPanel.COMPACT_WIDTH if self.sidebar.is_compact() else self._sidebar_width
        right = max(self.MIN_DRAWER_WIDTH, self._drawer_width) if self._docked and not self.drawer.isHidden() else 0
        gaps = self.GAP * (2 if right else 1)
        # 右緣對齊頂部最右邊的按鈕：有面板時是面板，沒有時是「新增課程」，課程區自己已經留了一半的 SHELF_PADDING
        edge = EDGE if right else EDGE - self.SHELF_PADDING // 2
        root_layout = self.contentWidget().layout()
        if root_layout.contentsMargins().right() != edge:
            root_layout.setContentsMargins(0, 0, edge, EDGE)
            root_layout.activate()  # 分隔器要先變成新的寬度，下面分配的欄寬才會準
        middle = max(self.shelf.minimumWidth(), self.width() - edge - left - right - gaps)
        self.splitter.setSizes([left, middle, right][: self.splitter.count()])

    def _apply_breakpoints(self) -> None:
        """依視窗寬度決定詳細面板固定或滑出，以及導覽是否收成圖示窄列。"""
        narrow = self.width() < self.COMPACT_BELOW
        compact = narrow or self._settings.sidebar_collapsed
        self.sidebar.set_can_expand(not narrow)
        self.act_collapse_sidebar.setEnabled(not narrow)
        self.act_collapse_sidebar.setChecked(compact)
        docked = self.width() >= (self._board_dock_width() if self.shows_board() else self.DOCK_MIN_WIDTH)
        if docked == self._docked and compact == self.sidebar.is_compact():
            return
        self.sidebar.set_compact(compact)
        if docked != self._docked:
            self._overlay_timer.stop()
            self._docked = docked
            self.drawer.set_overlay(not docked)
            if docked:
                self._close_overlay()
                self.splitter.addWidget(self.drawer)
                self.drawer.setVisible(self._settings.drawer_visible and not self.shows_browser())
            else:
                self._overlay_host.layout().addWidget(self.drawer)
        self._apply_pane_widths()
        self._sync_drawer()
        self._sync_drawer_toggle_widgets()

    def _board_dock_width(self) -> int:
        """視窗至少要這麼寬，看板的五欄和固定的詳細面板才都放得下。

        側欄一律以展開計算：收合是為了讓看板變寬，不可以因此把詳細面板固定進來。
        """
        return self._sidebar_width + BoardView.full_width() + self.SHELF_PADDING + self._drawer_width + 2 * self.GAP + EDGE

    def set_sidebar_collapsed(self, collapsed: bool) -> None:
        self._remember_pane_widths()
        self._settings.sidebar_collapsed = collapsed
        beside_drawer = self.splitter.rect()
        if self._docked and not self.drawer.isHidden():
            beside_drawer.setRight(self.drawer.x() - 1)
        with motion.sliding(self.splitter, motion.left_of(self.shelf), part=beside_drawer):
            self._apply_breakpoints()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "drawer_view"):  # 建構途中也會收到
            self.corners.sync()
            self._apply_breakpoints()
            self._apply_pane_widths()

    def _sync_drawer_toggle_widgets(self) -> None:
        visible = self.is_drawer_visible()
        self.act_toggle_drawer.setChecked(visible)
        self.btn_toggle_drawer.setFluentStyle(ButtonStyle.Standard if visible else ButtonStyle.Subtle)
        self._close_overlay_shortcut.setEnabled(visible and not self._docked)

    def _on_course_clicked(self) -> None:
        """窄視窗點課程時滑出詳細面板；使用者用按鈕關掉面板後（寬視窗的設定），不會自動滑出。"""
        if not self._docked and self._settings.drawer_visible and not self.is_drawer_visible():
            self._overlay_timer.start()

    def _sync_upload_progress(self) -> None:
        """把目前上傳的進度送到課程卡片與詳細面板。"""
        job = self.upload_manager.current
        active = job is not None and not job.dry_run
        uploads = {job.course_id: job.percent} if active else {}
        self.course_delegate.set_uploads(uploads)
        self.board.set_uploads(uploads)
        self.repaint_courses()
        if active:
            detail = " · ".join(t for t in (S.step_upload, stats_detail(job.stats)) if t)
            self.drawer.set_upload(job.course_id, job.percent, detail)
        else:
            self.drawer.set_upload(None)

    def _sync_drawer(self) -> None:
        """讓右側面板顯示目前選取的課程（面板收合時不重建，打開時再補）。"""
        if not self.is_drawer_visible():
            return
        course = self.get_selected_course()
        if course is not None and course.id is not None:
            course = self.course_model.course_by_id(course.id) or course
        current = self.drawer.course
        if course is None and current is None:
            return
        same = course is not None and current is not None and course.id == current.id
        with motion.flow(self.drawer) if same else motion.swap(self.drawer, dy=8, inner=self.drawer.content_rect()):
            self.drawer.set_course(course)
            self._sync_upload_progress()

    def show_course_in_drawer(self, course_id: int) -> None:
        row = self.course_model.find_row_by_id(course_id)
        if row >= 0:
            self.course_view.setCurrentIndex(self.course_model.index(row, 0))
        self.set_drawer_visible(True)
        self._sync_drawer()

    def _on_drawer_edit(self, course_id: int) -> None:
        self._edit_course_by_id(course_id)

    def _on_drawer_delete(self, course_id: int) -> None:
        course = self.db.get_course(course_id)
        if course is None:
            self.refresh_all()
            return
        self._delete_or_trash(course)

    def _edit_course_by_id(self, course_id: int) -> None:
        course = self.db.get_course(course_id)
        if course is None:
            self.refresh_all()
            return
        self.edit_course(course)

    def _on_hover_action(self, action: str, course_id: int) -> None:
        course = self.course_model.course_by_id(course_id) or self.db.get_course(course_id)
        if course is None:
            return
        if action == ACTION_OPEN_URL:
            open_course_url_safely(self, course.url)
        elif action == ACTION_OPEN_FOLDER:
            self.open_course_folder(course)
        elif action == ACTION_COPY_CODE:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.setText(course.cloud_passcode.strip())
            self.statusBar().showMessage(S.status_copied_text, 2500)
        elif action == ACTION_EDIT:
            self.edit_course(course)
        elif action == ACTION_NEXT_STEP:
            self.move_to_next_lane(course)

    def _apply_icons(self, colors: ThemeColors) -> None:
        self.welcome_icon.setPixmap(make_icon("library", colors.accent, 40).pixmap(40, 40))
        tint_icons(self.shelf, colors)
        self.btn_add.setIcon(make_icon("add", colors.accent_fg))

    def set_view_mode(self, mode: ViewMode) -> None:
        motion.changing(self.content_stack)
        self._settings.view_mode = mode.value
        self.view_selector.setSelectedIndex(VIEW_MODES.index(mode))
        self.course_delegate.set_view_mode(mode)
        self._apply_list_view_mode(self.course_view, mode)
        self._sync_view_controls()

    @staticmethod
    def _apply_list_view_mode(view: QListView, mode: ViewMode) -> None:
        if mode == ViewMode.GRID:
            view.setViewMode(QListView.ViewMode.IconMode)
            view.setFlow(QListView.Flow.LeftToRight)
            view.setWrapping(True)
            view.setResizeMode(QListView.ResizeMode.Adjust)
            view.setMovement(QListView.Movement.Static)
            view.setUniformItemSizes(True)
            view.setSpacing(0)
        else:
            view.setViewMode(QListView.ViewMode.ListMode)
            view.setFlow(QListView.Flow.TopToBottom)
            view.setWrapping(False)
            view.setResizeMode(QListView.ResizeMode.Fixed)
            view.setMovement(QListView.Movement.Static)
            view.setUniformItemSizes(True)
            view.setSpacing(2)
        # setMovement(Static) 會連同拖曳與放下一起關掉，每次都要在它後面重新打開
        view.setDragEnabled(True)
        view.viewport().setAcceptDrops(True)
        view.scheduleDelayedItemsLayout()
        view.viewport().update()

    # ------------------------------------------------------------------
    # 使用者操作與指令
    # ------------------------------------------------------------------

    def bring_to_front(self) -> None:
        """再次啟動程式時喚醒已開啟的視窗（還原最小化並移到最前面）。"""
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def focus_search_box(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def action_add_course(
        self,
        *,
        initial_url: str = "",
        initial_cloud_text: str = "",
        initial_image_bytes: bytes | None = None,
        ownership: str = "",
        page_html: str = "",
    ) -> Course | None:
        initial_ownership = ownership or (
            Ownership.WISHLIST.value
            if self.sidebar.current_quick_view() == QUICK_VIEW_WISHLIST
            else Ownership.OWNED.value
        )
        dlg = CourseFormDialog(
            self.db,
            self.image_store,
            initial_url=initial_url,
            initial_cloud_text=initial_cloud_text,
            initial_image_bytes=initial_image_bytes,
            initial_ownership=initial_ownership,
            page_html=page_html,
            parent=self,
        )
        if dlg.exec() != CourseFormDialog.DialogCode.Accepted or dlg.result_input is None:
            return None

        def _do_insert() -> Course:
            created = self.db.add_course(dlg.result_input)  # type: ignore[arg-type]
            folder_id = self.sidebar.current_folder()
            if folder_id not in (None, FOLDER_NONE):
                self.db.add_to_folder(folder_id, [created.id])  # 正在看的資料夾就是要放的地方
            self.leave_trash()
            self.refresh_all(preserve_course_id=created.id)
            if created.local_folder.strip():
                self.start_folder_scan([created], quiet=True)
            self.statusBar().showMessage(S.status_added.format(title=created.title), 4000)
            return created

        return run_safely(self, self.paths.log_path, _do_insert)

    def action_edit_selected(self) -> None:
        course = self.get_selected_course()
        if course is not None:
            self.edit_course(course)

    def action_copy_cover(self) -> None:
        course = self.get_selected_course()
        if course is not None:
            self.copy_cover(course)

    def _cover_path(self, course: Course) -> Path | None:
        return self.image_store.get_image_path(course.image_filename) if course.image_filename else None

    def copy_cover(self, course: Course | None) -> bool:
        """把封面圖片放進剪貼簿，貼到聊天、文件或繪圖軟體都會是圖片。"""
        path = self._cover_path(course) if course is not None else None
        try:
            copied = path is not None and copy_image_to_clipboard(path.read_bytes())
        except OSError:
            copied = False
        self.statusBar().showMessage(S.status_copied_cover if copied else S.status_no_cover, 4000)
        return copied

    def edit_course(self, course: Course) -> Course | None:
        fresh = self.db.get_course(course.id)
        if fresh is None:
            self.refresh_all()
            return None
        if fresh.is_trashed:
            self.statusBar().showMessage(S.status_trash_readonly, 4000)
            return None

        dlg = CourseFormDialog(
            self.db,
            self.image_store,
            course=fresh,
            parent=self,
        )
        if dlg.exec() != CourseFormDialog.DialogCode.Accepted:
            return None

        if dlg.delete_requested:
            self.move_to_trash([int(fresh.id)])
            return None

        if dlg.result_input is None:
            return None

        def _do_update() -> Course:
            if dlg.deleted_old_image:
                self.thumb_loader.invalidate(dlg.deleted_old_image)
                self.drawer.invalidate_cover(dlg.deleted_old_image)
            updated = self.db.update_course(fresh.id, dlg.result_input)  # type: ignore[arg-type]
            if updated.image_filename:
                self.thumb_loader.invalidate(updated.image_filename)
                self.drawer.invalidate_cover(updated.image_filename)
            self.refresh_all(preserve_course_id=updated.id)
            self.statusBar().showMessage(S.status_updated.format(title=updated.title), 4000)
            if updated.local_folder.strip() and updated.local_folder != fresh.local_folder:
                self.start_folder_scan([updated], quiet=True)
            return updated

        return run_safely(self, self.paths.log_path, _do_update)

    def action_delete_selected(self) -> None:
        course = self.get_selected_course()
        if course is None:
            return
        self._delete_or_trash(course)

    def _delete_or_trash(self, course: Course) -> None:
        """在回收桶裡是永久刪除（會先詢問），其他地方是移到回收桶。"""
        if course.is_trashed:
            self.delete_forever([int(course.id)])
        else:
            self.move_to_trash([int(course.id)])

    def _discard_cover(self, image_filename: str) -> None:
        """刪除課程後清掉封面；還有其他課程使用同一張時保留。"""
        if not image_filename or self.db.is_image_used(image_filename):
            return
        self.image_store.delete_image(image_filename)
        self.thumb_loader.invalidate(image_filename)
        self.drawer.invalidate_cover(image_filename)

    def action_quick_paste(self) -> Course | None:
        """主視窗按 Ctrl+V 時：剪貼簿是圖片就開新增對話框並帶入圖片；是網址就帶入網址。"""
        img_bytes = extract_clipboard_image_bytes()
        if img_bytes is not None:
            return self.action_add_course(initial_image_bytes=img_bytes)

        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            mime = clipboard.mimeData()
            candidate_text = ""
            if mime is not None and mime.hasUrls():
                for qurl in mime.urls():
                    if not qurl.isLocalFile():
                        candidate_text = qurl.toString().strip()
                        break
            if not candidate_text:
                candidate_text = clipboard.text().strip()

            if looks_like_url(candidate_text):
                parsed_cloud = parse_cloud_share_text(candidate_text)
                if detect_cloud_provider(parsed_cloud.cloud_url) in DOWNLOAD_CLOUD_PROVIDERS:
                    return self.action_add_course(initial_cloud_text=candidate_text)
                return self.action_add_course(initial_url=candidate_text)

            # 亦支援直接貼上整段含提取碼／解壓密碼的百度或雲端分享文字
            parsed_cloud = parse_cloud_share_text(candidate_text)
            if parsed_cloud.cloud_url:
                return self.action_add_course(initial_cloud_text=candidate_text)

        self.statusBar().showMessage(S.status_quick_paste_nothing, 3500)
        return None

    def _collect_checked_courses(self) -> list[Course]:
        """依目前畫面排序列出已勾選課程，再補上被搜尋／篩選隱藏的已勾選課程。"""
        checked = self.course_model.checked_ids
        if not checked:
            return []
        result = [c for c in self.course_model.courses if c.id in checked]
        seen = {c.id for c in result}
        if len(seen) < len(checked):
            for c in self.db.list_courses(
                **self.sort_args(), quick_view=QUICK_VIEW_TRASH if self.is_in_trash() else None
            ):
                if c.id in checked and c.id not in seen:
                    result.append(c)
                    seen.add(c.id)
        return result

    def _build_copy_image_mode_menu(self, parent_menu: QMenu) -> None:
        """「複製時附上封面圖片」子選單：三選一，選擇會記住。"""
        mode_menu = submenu(parent_menu, S.copy_image_mode_menu)
        group = QActionGroup(self)
        group.setExclusive(True)
        self.copy_image_mode_actions: dict[CopyImageMode, QAction] = {}
        current = self._settings.get_copy_image_mode()
        for mode, text, tip in (
            (CopyImageMode.NONE, S.copy_image_mode_none, S.copy_image_mode_none_tip),
            (CopyImageMode.EMBED, S.copy_image_mode_embed, S.copy_image_mode_embed_tip),
            (CopyImageMode.FILES, S.copy_image_mode_files, S.copy_image_mode_files_tip),
        ):
            act = mode_menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(mode == current)
            act.setToolTip(tip)
            act.triggered.connect(lambda _checked=False, m=mode: self.set_copy_image_mode(m))
            group.addAction(act)
            self.copy_image_mode_actions[mode] = act

    def get_copy_image_mode(self) -> CopyImageMode:
        return self._settings.get_copy_image_mode()

    def set_copy_image_mode(self, mode: CopyImageMode) -> None:
        mode = CopyImageMode(mode)
        act = self.copy_image_mode_actions.get(mode)
        if act is not None and not act.isChecked():
            act.setChecked(True)
        if self._settings.copy_image_mode == mode.value:
            return
        self._settings.copy_image_mode = mode.value
        self._on_checked_changed(len(self.course_model.checked_ids))
        try:
            self.settings_store.save(self._settings)
        except OSError:
            pass

    def _copy_courses_to_clipboard(
        self,
        courses: list[Course],
        mode: CopyListMode,
        image_mode: CopyImageMode | None = None,
    ) -> str:
        if image_mode is None:
            image_mode = self.get_copy_image_mode()
        payload = build_clipboard_payload(courses, mode, image_mode, self.image_store)
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setMimeData(payload.mime)
        msg_tpl = (
            S.status_copied_cloud_list
            if mode == CopyListMode.CLOUD_AND_TITLE
            else S.status_copied_url_list
        )
        msg = msg_tpl.format(count=len(courses))
        if image_mode != CopyImageMode.NONE:
            msg += S.status_copied_images_part.format(count=payload.image_count)
            if payload.missing_image_count:
                msg += S.status_copied_images_missing_part.format(
                    count=payload.missing_image_count
                )
        self.statusBar().showMessage(msg, 5000)
        return payload.text

    def action_copy_list(self, mode: CopyListMode = CopyListMode.URL_AND_TITLE) -> str:
        """依指定模式複製清單：有勾選時只複製勾選的課程，否則複製目前篩選結果。"""
        courses = self._collect_checked_courses() or self.course_model.courses
        if not courses:
            self.statusBar().showMessage(S.status_copy_empty, 3500)
            return ""
        return self._copy_courses_to_clipboard(courses, mode)

    def action_check_all_visible(self) -> None:
        self.course_model.check_all_visible()

    def action_clear_checked(self) -> None:
        self.course_model.clear_checked()

    def _on_checked_changed(self, count: int) -> None:
        has = count > 0
        motion.changing(self.content_stack)
        self.batch_bar.set_count(count)
        self.act_check_all_visible.setEnabled(not has)
        if self.course_delegate is not None:
            for delegate in (self.course_delegate, self.board_delegate):
                delegate.set_check_mode(has)
            if hasattr(self, "board"):
                self.repaint_courses()
        self.btn_copy_list.setText(
            S.action_copy_selected_btn.format(count=count) if has else S.action_copy_list_btn
        )
        if has:
            url_text = S.action_copy_selected_url.format(count=count)
            cloud_text = S.action_copy_selected_cloud.format(count=count)
        else:
            url_text = S.action_copy_all_url
            cloud_text = S.action_copy_all_cloud
        if self.get_copy_image_mode() != CopyImageMode.NONE:
            url_text += S.copy_with_images_suffix
            cloud_text += S.copy_with_images_suffix
        self.toolbar_act_copy_url.setText(url_text)
        self.toolbar_act_copy_cloud.setText(cloud_text)
        self.act_copy_url_list.setText(url_text + "(&C)")
        self.act_copy_cloud_list.setText(cloud_text + "(&B)")

    # ------------------------------------------------------------------
    # 本機資料夾：開啟、掃描、找回位置、改名、解壓、目錄樹
    # ------------------------------------------------------------------
    def resolve_course_folder(self, course: Course, *, warn: bool = True) -> str:
        """回傳課程資料夾目前的路徑；磁碟代號變了會自動更新記錄。找不到時提醒並回傳空字串。"""
        folder = course.local_folder.strip()
        if not folder:
            return ""
        found = locate_folder(
            folder,
            course.local_volume_serial,
            course.local_relative_path,
            volume_label=course.local_volume_label,
        )
        if found.status == LocateStatus.OK:
            return found.path
        if found.status == LocateStatus.RELOCATED:
            self.db.set_folder_location(int(course.id), found.path, volume_label=found.volume_label)
            self.refresh_courses()
            self.statusBar().showMessage(S.scan_relocated_one.format(path=found.path), 5000)
            return found.path
        if warn:
            if found.status == LocateStatus.DRIVE_OFFLINE:
                inform(
                    self,
                    S.folder_drive_offline_title,
                    drive_offline_message(folder, found.volume_label or course.archive_media_label),
                )
            else:
                inform(self, S.detail_folder_missing_title, S.detail_folder_missing_msg.format(path=folder))
        return ""

    def open_course_folder(self, course: Course) -> bool:
        path = self.resolve_course_folder(course)
        return bool(path) and open_local_folder_safely(self, path)

    def _on_folder_action(self, action: str, course_id: int) -> None:
        course = self.db.get_course(course_id)
        if course is None:
            return
        if action == FOLDER_ACTION_OPEN:
            self.open_course_folder(course)
        elif action == FOLDER_ACTION_SCAN:
            self.start_folder_scan([course])
        elif action == FOLDER_ACTION_RENAME:
            self.action_rename_folders([course])
        elif action == FOLDER_ACTION_EXTRACT:
            self.action_extract_course(course)
        elif action == FOLDER_ACTION_TREE:
            FolderTreeDialog(course, self.db.get_folder_snapshot(course_id), self).exec()
        elif action == FOLDER_ACTION_UPLOAD:
            if self.drive.available:
                self._popup_upload_menu(course)
            else:
                self.action_upload_courses([course])
        elif action == FOLDER_ACTION_RCLONE_CMD:
            self.action_copy_rclone_commands([course])

    def _courses_with_folders(self, ids: list[int] | None = None) -> list[Course]:
        if ids is None:
            courses = self.db.list_courses()
        else:
            courses = [c for c in (self.db.get_course(i) for i in ids) if c is not None]
        return [c for c in courses if c.local_folder.strip()]

    def action_scan_all_folders(self) -> None:
        self.start_folder_scan(self._courses_with_folders())

    def action_scan_checked_folders(self) -> None:
        ids = self._checked_id_list()
        if not ids:
            selected = self.get_selected_course()
            ids = [int(selected.id)] if selected is not None else []
        self.start_folder_scan(self._courses_with_folders(ids))

    def action_relocate_folders(self) -> None:
        self.start_folder_scan(self._courses_with_folders(), locate_only=True)

    def start_folder_scan(self, courses: list[Course], *, quiet: bool = False, locate_only: bool = False) -> bool:
        """在背景執行緒掃描資料夾；結果回到主執行緒寫入資料庫。"""
        if self._scan_worker is not None and self._scan_worker.isRunning():
            if not quiet:
                self.statusBar().showMessage(S.scan_busy, 4000)
            return False
        jobs = [FolderJob.from_course(c) for c in courses if c.local_folder.strip()]
        if not jobs:
            if not quiet:
                self.statusBar().showMessage(S.scan_none, 4000)
            return False
        self._scan_stats = {"ok": 0, "relocated": 0, "failed": 0}
        self._scan_quiet = quiet
        worker = FolderScanWorker(jobs, locate_only=locate_only, parent=self)
        worker.progress.connect(self.scan_progress.set_progress)
        worker.relocated.connect(self._on_scan_relocated)
        worker.scanned.connect(self._on_folder_scanned)
        worker.failed.connect(self._on_scan_failed)
        worker.finished.connect(self._on_scan_finished)
        self._scan_worker = worker
        if len(jobs) > 1 or not quiet:
            self.scan_progress.set_progress(0, len(jobs), jobs[0].title)
            self.scan_progress.show()
        worker.start()
        return True

    def cancel_folder_scan(self) -> None:
        if self._scan_worker is not None:
            self._scan_worker.cancel()

    def _on_scan_relocated(self, course_id: int, new_path: str, label: str) -> None:
        self.db.set_folder_location(course_id, new_path, volume_label=label)
        self._scan_stats["relocated"] += 1

    def _on_folder_scanned(self, course_id: int, path: str, result, volume) -> None:
        if self.db.get_course(course_id) is None:
            return  # 掃描期間被刪除
        if result is not None:
            self.db.save_folder_scan(course_id, result)
        if volume is not None:
            serial, label, rel = volume
            self.db.set_folder_location(course_id, path, volume_serial=serial, volume_label=label, relative_path=rel)
        self._scan_stats["ok"] += 1

    def _on_scan_failed(self, course_id: int, status: str, label: str) -> None:
        self._scan_stats["failed"] += 1

    def _on_scan_finished(self) -> None:
        worker = self._scan_worker
        self._scan_worker = None
        self.scan_progress.hide()
        if worker is not None:
            worker.deleteLater()
        self.refresh_courses()
        self.refresh_sidebar()
        if worker is not None and worker.cancelled:
            self.statusBar().showMessage(S.scan_cancelled, 4000)
        elif not self._scan_quiet or self._scan_stats["failed"]:
            self.statusBar().showMessage(S.scan_done.format(**self._scan_stats), 6000)

    def wait_for_folder_scan(self, timeout_ms: int = 10000) -> None:
        """等目前的掃描做完並處理結果（測試用）。"""
        worker = self._scan_worker
        if worker is None:
            return
        worker.wait(timeout_ms)
        QApplication.processEvents()
        QApplication.processEvents()

    def action_rename_folders(self, courses: list[Course] | None = None) -> int:
        if courses is None:
            ids = self._checked_id_list()
            if not ids:
                selected = self.get_selected_course()
                ids = [int(selected.id)] if selected is not None else []
            courses = self._courses_with_folders(ids)
        courses = [c for c in courses if c.local_folder.strip()]
        if not courses:
            self.statusBar().showMessage(S.scan_none, 4000)
            return 0
        # 先找回換了代號的資料夾，預覽才準
        resolved: list[Course] = []
        for c in courses:
            path = self.resolve_course_folder(c, warn=len(courses) == 1)
            if path and path != c.local_folder:
                c = self.db.get_course(int(c.id)) or c
            resolved.append(c)
        dlg = RenameDialog(resolved, self._settings.folder_name_template, self)
        if dlg.exec() != RenameDialog.DialogCode.Accepted:
            return 0
        self._settings.folder_name_template = dlg.template
        for course_id, new_path in dlg.renamed:
            vol = describe_folder_volume(new_path)
            if vol is not None:
                serial, label, rel = vol
                self.db.set_folder_location(course_id, new_path, volume_serial=serial, volume_label=label, relative_path=rel)
            else:
                self.db.set_folder_location(course_id, new_path)
        self.refresh_courses()
        if dlg.renamed:
            self.statusBar().showMessage(S.rename_done.format(count=len(dlg.renamed)), 5000)
            renamed_ids = {cid for cid, _ in dlg.renamed}
            self.start_folder_scan([c for c in (self.db.get_course(i) for i in renamed_ids) if c], quiet=True)
        return len(dlg.renamed)

    def _action_extract_selected(self) -> None:
        course = self.get_selected_course()
        if course is not None:
            self.action_extract_course(course)

    def action_extract_course(self, course: Course) -> ExtractDialog | None:
        folder = self.resolve_course_folder(course)
        if not folder:
            return None
        course = self.db.get_course(int(course.id)) or course
        extractors = detect_extractors(custom_path=self._settings.extractor_path)
        dlg = ExtractDialog(course, folder, extractors, trash_after=self._settings.extract_trash_archives, parent=self)
        dlg.exec()
        self._after_extract(course, dlg)
        return dlg

    def _after_extract(self, course: Course, dlg: ExtractDialog) -> None:
        self._settings.extract_trash_archives = dlg.chk_trash.isChecked()
        if not dlg.ran:
            return
        if dlg.advance_status_requested:
            self.db.batch_update([int(course.id)], download_status=DownloadStatus.PENDING_UPLOAD.value)
            self.refresh_sidebar()
        fresh = self.db.get_course(int(course.id))
        if fresh is not None:
            self.start_folder_scan([fresh], quiet=True)

    # ------------------------------------------------------------------
    # Rclone 上傳
    # ------------------------------------------------------------------
    def _target_courses(self, courses: list[Course] | None) -> list[Course]:
        """沒指定課程時：有勾選就用勾選的，否則用目前選取的那一門。只留下有本機資料夾的。"""
        if courses is None:
            ids = self._checked_id_list()
            if not ids:
                selected = self.get_selected_course()
                ids = [int(selected.id)] if selected is not None else []
            return self._courses_with_folders(ids)
        return [c for c in courses if c.local_folder.strip()]

    def _resolve_upload_targets(self, courses: list[Course]) -> list[tuple[Course, str]]:
        """找回換了代號的資料夾；硬碟沒接上或資料夾不見的略過（只有一門課時才跳提醒）。"""
        targets: list[tuple[Course, str]] = []
        for c in courses:
            path = self.resolve_course_folder(c, warn=len(courses) == 1)
            if path:
                targets.append((self.db.get_course(int(c.id)) or c, path))
        return targets

    def _find_rclone_or_explain(self) -> str:
        exe = detect_rclone(self._settings.rclone_path)
        if not exe:
            if show_rclone_missing(self) == RCLONE_MISSING_OPEN_SETTINGS:
                self.action_open_settings(page=SettingsDialog.PAGE_CLOUD)
            return ""
        return exe

    def action_upload_courses(self, courses: list[Course] | None = None, *, exec_dialog: bool = True):
        """確認後把課程資料夾交給背景 rclone 佇列。回傳確認對話框（exec_dialog=False 時不顯示，測試用）。"""
        courses = self._target_courses(courses)
        if not courses:
            self.statusBar().showMessage(S.scan_none, 4000)
            return None
        courses = [c for c in courses if not self.upload_manager.is_queued_or_running(int(c.id))]
        if not courses:
            self.statusBar().showMessage(S.upload_already_queued, 4000)
            return None
        exe = self._find_rclone_or_explain()
        if not exe:
            return None
        targets = self._resolve_upload_targets(courses)
        if not targets:
            return None
        dlg = UploadPlanDialog(
            targets,
            exe=exe,
            remote=self._settings.rclone_remote,
            extra_args=self._settings.rclone_extra_args,
            backfill=self._settings.rclone_backfill_archive,
            parent=self,
        )
        if exec_dialog:
            if dlg.exec() == UploadPlanDialog.DialogCode.Accepted:
                self.start_uploads_from_dialog(dlg)
        return dlg

    def start_uploads_from_dialog(self, dlg: UploadPlanDialog) -> int:
        jobs = dlg.build_jobs()
        if not jobs:
            return 0
        if is_valid_remote(dlg.remote):
            self._settings.rclone_remote = dlg.remote
        self._settings.rclone_backfill_archive = dlg.backfill
        self._save_current_state()
        return self.enqueue_uploads(jobs)

    def enqueue_uploads(self, jobs: list[UploadJob]) -> int:
        added = self.upload_manager.enqueue(jobs)
        if added:
            self.statusBar().showMessage(S.upload_queued.format(count=added), 4000)
        else:
            self.statusBar().showMessage(S.upload_already_queued, 4000)
        return added

    def action_copy_rclone_commands(self, courses: list[Course] | None = None) -> str:
        """把 rclone copy 指令複製到剪貼簿（一門課一行），讓使用者自己在終端機執行。"""
        courses = self._target_courses(courses)
        if not courses:
            self.statusBar().showMessage(S.scan_none, 4000)
            return ""
        remote = self._settings.rclone_remote.strip()
        if not is_valid_remote(remote):
            title, text = S.rclone_remote_missing_title, S.rclone_remote_missing_msg
            if choose(self, title, text, S.rclone_missing_open_settings) == PRIMARY:
                self.action_open_settings(page=SettingsDialog.PAGE_CLOUD)
            return ""
        exe = detect_rclone(self._settings.rclone_path)
        lines = [
            copy_command_for(exe, folder, remote, self._settings.rclone_extra_args)
            for _course, folder in self._resolve_upload_targets(courses)
        ]
        if not lines:
            return ""
        text = "\n".join(lines)
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self.statusBar().showMessage(S.rclone_command_copied.format(count=len(lines)), 4000)
        return text

    def action_show_upload_log(self) -> UploadLogDialog:
        if self._upload_log_dialog is None:
            self._upload_log_dialog = UploadLogDialog(self.upload_manager, self)
        self._upload_log_dialog.show()
        self._upload_log_dialog.raise_()
        self._upload_log_dialog.activateWindow()
        return self._upload_log_dialog

    # ------------------------------------------------------------------
    # 買前批次查重、願望清單轉為已購買
    # ------------------------------------------------------------------

    def action_batch_check(self, text: str | None = None) -> BatchCheckDialog:
        """開啟（或叫回）批次查重視窗；視窗不強制回應，可以邊看結果邊在主視窗查課程。"""
        if self._batch_check_dialog is None:
            dlg = BatchCheckDialog(self.db.list_courses, self)
            dlg.course_activated.connect(self.reveal_course)
            dlg.status_message.connect(lambda msg: self.statusBar().showMessage(msg, 3000))
            self._batch_check_dialog = dlg
        dlg = self._batch_check_dialog
        if text is not None:
            dlg.set_text(text)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def action_health_check(self) -> HealthDialog:
        """開啟（或叫回）健檢視窗並立即檢查。"""
        if self._health_dialog is None:
            dlg = HealthDialog(
                self.db,
                self.image_store,
                self,
                edit_course=self.edit_course,
                delete_course=lambda course: self.move_to_trash([int(course.id)]),
            )
            dlg.courses_changed.connect(self.refresh_all)
            dlg.folder_bound.connect(self._on_health_folder_bound)
            self._health_dialog = dlg
        dlg = self._health_dialog
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.start_check()
        return dlg

    def _on_health_folder_bound(self, course_id: int) -> None:
        course = self.db.get_course(course_id)
        if course is not None:
            self.start_folder_scan([course], quiet=True)

    def reveal_course(self, course_id: int) -> None:
        """在主視窗選取指定課程；被篩選條件藏起來時先清除篩選。"""
        if self.db.get_course(course_id) is None:
            return
        if self.shows_browser():
            self.leave_browser()
            self.refresh_courses()
        if self.course_model.find_row_by_id(course_id) < 0:
            self.clear_all_filters()
            self.statusBar().showMessage(S.batch_check_not_found_in_view, 3000)
        self.show_course_in_drawer(course_id)
        row = self.course_model.find_row_by_id(course_id)
        if row >= 0:
            self.course_view.scrollTo(self.course_model.index(row, 0))
            self.board.reveal(course_id)

    def action_mark_purchased(self, course_id: int, *, exec_dialog: bool = True) -> PurchaseDialog | None:
        """願望清單 →「轉為已購買」：彈出確認視窗補填價格與雲端連結。exec_dialog=False 供測試取得視窗。"""
        course = self.db.get_course(course_id)
        if course is None or not course.is_wishlist:
            return None
        dlg = PurchaseDialog(course, channels=self.db.list_purchase_channels(), today=self._today(), parent=self)
        if not exec_dialog:
            return dlg
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.apply_purchase(course_id, dlg)
        return dlg

    def apply_purchase(self, course_id: int, dlg: PurchaseDialog) -> Course | None:
        info = dlg.info()
        updated = self.db.mark_purchased(
            course_id,
            price_amount=info.price_amount,
            price_currency=info.price_currency,
            purchase_date=info.purchase_date,
            purchase_channel=info.purchase_channel,
            cloud_url=info.cloud_url,
            cloud_passcode=info.cloud_passcode,
            archive_password=info.archive_password,
        )
        if updated is None:
            return None
        self.refresh_all(preserve_course_id=course_id)
        self.statusBar().showMessage(S.purchase_done.format(title=updated.title), 3000)
        return updated

    def _on_upload_job_finished(self, job: UploadJob) -> None:
        if job.state != UploadOutcome.OK.value or job.dry_run:
            return
        if job.drive is not None:
            self._on_cloud_job_finished(job)
            return
        if not job.update_status and not job.backfill:
            return
        updated = self.db.mark_cloud_uploaded(
            job.course_id,
            archive_url=job.dest if job.backfill else None,
            update_status=job.update_status,
        )
        if updated is not None:
            self.refresh_courses()
            self.refresh_sidebar()

    def _on_upload_idle(self) -> None:
        batch = [j for j in self.upload_manager.batch_jobs if j.finished]
        counts = {
            "ok": sum(1 for j in batch if j.state == UploadOutcome.OK.value),
            "failed": sum(1 for j in batch if j.state == UploadOutcome.FAILED.value),
            "cancelled": sum(1 for j in batch if j.state == UploadOutcome.CANCELLED.value),
        }
        self.statusBar().showMessage(S.upload_all_done.format(**counts), 8000)
        QApplication.alert(self)

    def _confirm_quit_during_upload(self) -> bool:
        pending = sum(1 for j in self.upload_manager.jobs if not j.finished)
        return confirm(
            self,
            S.upload_quit_title,
            S.upload_quit_msg.format(count=pending),
            S.upload_quit_yes,
            cancel=S.upload_quit_no,
        )

    def _checked_id_list(self) -> list[int]:
        return sorted(self.course_model.checked_ids)

    def action_batch_set_status(self, download_status: str) -> int:
        ids = self._checked_id_list()
        if not ids:
            return 0

        def _do() -> int:
            n = self.db.batch_update(ids, download_status=download_status)
            self.refresh_all()
            self.statusBar().showMessage(S.status_batch_updated.format(count=n), 3500)
            return n

        return run_safely(self, self.paths.log_path, _do) or 0

    def action_batch_set_ownership(self, ownership: str) -> int:
        ids = self._checked_id_list()
        if not ids:
            return 0

        def _do() -> int:
            n = self.db.batch_update(ids, ownership=ownership)
            self.refresh_all()
            self.statusBar().showMessage(S.status_batch_updated.format(count=n), 3500)
            return n

        return run_safely(self, self.paths.log_path, _do) or 0

    def action_batch_add_tags(self, tags: list[str] | None = None) -> int:
        ids = self._checked_id_list()
        if not ids:
            return 0
        if tags is None:
            text = ask_text(self, S.batch_tags_title, S.batch_tags_prompt.format(count=len(ids)), S.batch_tags_action)
            if text is None:
                return 0
            tags = parse_tags_string(text)
        if not tags:
            return 0

        def _do() -> int:
            n = self.db.batch_update(ids, add_tags=tags)
            self.refresh_all()
            self.statusBar().showMessage(S.status_batch_updated.format(count=n), 3500)
            return n

        return run_safely(self, self.paths.log_path, _do) or 0

    def action_batch_delete(self, *, ask_first: bool = True) -> int:
        ids = self._checked_id_list()
        if self.is_in_trash():
            return self.delete_forever(ids, ask_first=ask_first)
        text = S.batch_delete_msg.format(count=len(ids))
        if ids and ask_first and not confirm(self, S.batch_delete_title, text, S.batch_delete, safe=True):
            return 0
        return self.move_to_trash(ids)

    def action_open_copy_select_dialog(self, *, exec_dialog: bool = True):
        """開啟挑課勾選視窗；候選為全部課程（依目前排序），預先帶入主畫面已勾選。"""
        from courseshelf.ui.copy_select_dialog import CopySelectDialog

        all_courses = self.db.list_courses(**self.sort_args())
        if not all_courses:
            self.statusBar().showMessage(S.status_copy_empty, 3500)
            return None
        dialog = CopySelectDialog(
            all_courses,
            self.course_model.checked_ids,
            self,
            image_mode=self.get_copy_image_mode(),
        )
        if not exec_dialog:
            return dialog
        dialog.exec()
        return self.apply_copy_select_result(dialog)

    def apply_copy_select_result(self, dialog) -> str:
        """依挑課視窗結果複製並同步主畫面勾選狀態。"""
        if dialog.chosen_mode is None:
            return ""
        self.course_model.set_checked_ids(dialog.checked_ids)
        self.set_copy_image_mode(dialog.chosen_image_mode)
        courses = dialog.checked_courses()
        if not courses:
            return ""
        return self._copy_courses_to_clipboard(
            courses, dialog.chosen_mode, dialog.chosen_image_mode
        )

    def action_copy_url_list(self) -> str:
        """一鍵複製「網址與標題」清單。"""
        return self.action_copy_list(CopyListMode.URL_AND_TITLE)

    def action_copy_cloud_list(self) -> str:
        """一鍵複製「百度網盤與標題」清單。"""
        return self.action_copy_list(CopyListMode.CLOUD_AND_TITLE)

    def action_export_backup(self) -> None:
        today_str = datetime.now().strftime("%Y%m%d")
        default_name = S.export_default_filename.format(date=today_str)
        dest_path, _ = QFileDialog.getSaveFileName(
            self,
            S.export_dialog_title,
            default_name,
            S.export_dialog_filter,
        )
        if not dest_path:
            return

        def _do_export() -> None:
            target = Path(dest_path)
            if target.suffix.lower() != ".zip":
                target = target.with_suffix(".zip")
            count = export_backup_zip(self.db, self.image_store, target)
            inform(self, S.export_success_title, S.export_success_msg.format(count=count, path=str(target)))

        run_safely(self, self.paths.log_path, _do_export)

    def action_import_backup(self) -> None:
        src_path, _ = QFileDialog.getOpenFileName(
            self,
            S.import_dialog_title,
            "",
            S.import_dialog_filter,
        )
        if not src_path:
            return

        zip_file = Path(src_path)
        mode_dlg = BackupImportModeDialog(zip_file.name, parent=self)
        if mode_dlg.exec() != BackupImportModeDialog.DialogCode.Accepted:
            return

        chosen_mode = mode_dlg.selected_mode
        if chosen_mode == "replace":
            # 「全部取代」前必須再確認一次
            current_total = self.db.count_courses()
            text = S.import_replace_confirm_msg.format(current_count=current_total)
            if not confirm(self, S.import_replace_confirm_title, text, S.import_replace_action):
                return

        def _do_import() -> None:
            if chosen_mode == "replace":
                # 「全部取代」會先清空資料；先留一份自動備份，匯入中途失敗也能找回
                create_auto_safety_backup(
                    self.db,
                    self.image_store,
                    self.paths.backups_dir,
                    reason="before-replace-import",
                )
            result = import_backup_zip(
                self.db,
                self.image_store,
                zip_file,
                mode=chosen_mode,
            )
            self.thumb_loader.clear()
            self.refresh_all()
            if result.mode == "merge":
                msg = S.import_merge_success_msg.format(
                    imported=result.imported_count,
                    skipped=result.skipped_count,
                )
            else:
                msg = S.import_replace_success_msg.format(imported=result.imported_count)
            inform(self, S.import_success_title, msg)

        run_safely(self, self.paths.log_path, _do_import)

    def action_open_settings(self, _checked: bool = False, *, page: str = SettingsDialog.PAGE_GENERAL) -> None:
        dlg = SettingsDialog(
            self.paths.base_dir,
            self.theme_manager,
            auto_check_updates=self._settings.auto_check_updates,
            on_check_update_callback=lambda: self.start_update_check(manual=True),
            folder_name_template=self._settings.folder_name_template,
            extractor_path=self._settings.extractor_path,
            rclone_path=self._settings.rclone_path,
            rclone_remote=self._settings.rclone_remote,
            rclone_extra_args=self._settings.rclone_extra_args,
            language=self._settings.language,
            drive=self.drive,
            animation_mode=self._settings.get_animation_mode(),
            page=page,
            parent=self,
        )
        dlg.exec()
        self._settings.animation_mode = dlg.animation_mode.value
        self._settings.theme_mode = self.theme_manager.mode.value
        self._settings.auto_check_updates = dlg.auto_check_updates
        self._settings.folder_name_template = dlg.folder_name_template
        self._settings.extractor_path = dlg.extractor_path
        self._settings.rclone_path = dlg.rclone_path
        self._settings.rclone_remote = dlg.rclone_remote
        self._settings.rclone_extra_args = dlg.rclone_extra_args
        if dlg.language_changed:
            self._settings.language = dlg.language
            self.statusBar().showMessage(
                S.settings_language_changed.format(language=language_display_name(dlg.language)), 8000
            )
        self._save_current_state()

    def start_update_check(self, *, manual: bool = True) -> None:
        """啟動背景執行緒檢查 GitHub Releases 最新版本。"""
        if self._update_thread is not None and self._update_thread.isRunning():
            return
        if manual:
            self.statusBar().showMessage(S.update_checking_status, 5000)
        thread = _UpdateCheckThread(self._update_check_fn, manual=manual, parent=self)
        thread.check_finished.connect(self._on_update_check_finished)
        self._update_thread = thread
        thread.start()

    def _on_update_check_finished(self, result: UpdateCheckResult, manual: bool) -> None:
        if result.error_message:
            if manual:
                text = S.update_check_failed_msg.format(error=result.error_message)
                if confirm(self, S.update_check_failed_title, text, S.update_btn_open_release, safe=True):
                    QDesktopServices.openUrl(QUrl(GITHUB_RELEASES_PAGE_URL))
            return

        if result.has_update:
            if manual:
                self.open_update_dialog(result)
            elif result.latest_version != self._settings.skipped_update_version:
                self._pending_update = result
                self._show_pending_update()
        elif manual:
            inform(self, S.update_up_to_date_title, S.update_up_to_date_msg.format(version=__version__))

    def _show_pending_update(self) -> None:
        """跳出新版本視窗；正在填表單、開著選單或視窗縮到工作列時先等著，不打斷使用者。"""
        if self._pending_update is None:
            return
        busy = QApplication.activeModalWidget() or QApplication.activePopupWidget() or self.tour.is_running()
        if busy or not self.isVisible() or self.isMinimized():
            QTimer.singleShot(self.UPDATE_PROMPT_RETRY_MS, self, self._show_pending_update)
            return
        self.open_update_dialog(self._pending_update)

    def open_update_dialog(self, result: UpdateCheckResult) -> bool:
        """開啟新版本視窗；若使用者完成下載，則自動備份、關閉資料庫並啟動安裝檔。"""
        self._pending_update = None
        dlg = UpdateDialog(
            result,
            pre_update_backup_fn=lambda: create_auto_safety_backup(
                self.db,
                self.image_store,
                self.paths.backups_dir,
                reason="before-update",
                version_tag=f"{__version__}-to-{result.latest_version}",
            ),
            download_fn=self._update_download_fn,
            parent=self,
        )
        if dlg.exec() == UpdateDialog.DialogCode.Accepted and dlg.downloaded_installer_path is not None:
            self._apply_downloaded_installer_and_quit(dlg.downloaded_installer_path)
            return True
        if dlg.skipped:
            self._settings.skipped_update_version = result.latest_version
            self._save_current_state()
            self.statusBar().showMessage(S.update_skipped_status.format(latest=result.latest_version), 8000)
        return False

    def _apply_downloaded_installer_and_quit(self, installer_path: Path) -> None:
        """在啟動安裝精靈前先完整儲存狀態並關閉 SQLite 連線（WAL 完整落盤），確保更新後零資料遺失。"""
        self._save_current_state()
        self.thumb_loader.shutdown()
        self.db.close()
        self._installer_launch_fn(installer_path)
        self.close()

    def action_show_about(self) -> None:
        inform(self, S.about_title, S.about_body.format(version=__version__))

    # ------------------------------------------------------------------
    # 事件回呼
    # ------------------------------------------------------------------

    def _on_search_text_changed(self, text: str) -> None:
        if text.strip():
            self.leave_browser()
        self._search_timer.start()

    def _on_search_outlines_toggled(self, checked: bool) -> None:
        self._settings.search_outlines = checked
        self.flush_search()

    def _on_quick_filter_changed(self) -> None:
        self.refresh_courses()

    def _on_tag_selection_changed(self) -> None:
        self._on_side_filter_changed()

    def _on_nav_filter_changed(self, *_args) -> None:
        self.refresh_courses()

    def _on_side_filter_changed(self, *_args) -> None:
        """在左側選了資料夾、歸檔位置或標籤：正在找課程時，要先回到自己的課程才看得到結果。"""
        self.leave_browser()
        self.refresh_courses()

    def _on_thumbnail_ready(self, image_filename: str) -> None:
        """封面一張一張載入；很接近的幾張一起淡入，不必每張都重畫一次。"""
        self._ready_covers.append(image_filename)
        if not self._cover_timer.isActive():
            self._cover_timer.start()

    def _show_ready_covers(self) -> None:
        if motion.is_arriving(self):  # 視窗還在淡入：封面等它出現後再一起換上，不在途中跳出來
            self._cover_timer.start()
            return
        names, self._ready_covers = self._ready_covers, []
        for name in names:
            self.course_model.notify_thumbnail_loaded(name)

    def _on_theme_colors_changed(self, colors: ThemeColors) -> None:
        for delegate in (self.course_delegate, self.board_delegate):
            delegate.set_colors(colors)
        self.course_view.viewport().update()
        self.board.set_colors(colors)
        self.browser.set_colors(colors)
        self.sidebar.set_colors(colors)
        self.drawer.set_colors(colors)
        self._apply_icons(colors)
        self._apply_glass(colors)

    def _apply_glass(self, colors: ThemeColors) -> None:
        """套用視窗材質；課程卡片與工作視窗維持實色，封面和表單才看得清楚。"""
        self._glass_tint = QColor(colors.glass_window) if colors.is_glass else None
        effect = _BACKDROPS[colors.material]
        if self.backdropEffect() != effect:
            self.setBackdropEffect(effect)
        self.sidebar.set_glass(colors)
        self.drawer.set_glass(colors)
        self.title_underlay.set_tint(self._glass_tint)
        self.corners.set_look(colors)
        self.update()
        self._sync_glass_chrome()

    def _sync_glass_chrome(self) -> None:
        if self._glass_tint is not None and self.isVisible():
            set_caption_color(self, None)
            self._sync_glass_lit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.corners.sync(reframe=True)
        self._sync_glass_chrome()
        if not self._shown_once:
            self._shown_once = True
            motion.soften_bars(self)
            motion.main_window_in(self, self.corners.fade)

    def _sync_glass_lit(self, *_args) -> None:
        """Windows 會把沒在使用的視窗玻璃換成實色；開著自己的視窗（例如設定）時仍要看得到玻璃。"""
        if self.corners.has_plate():
            return  # 自己的玻璃底板不受影響
        if self._glass_tint is not None and self.isVisible() and not self.isActiveWindow():
            set_window_lit(self, QApplication.activeWindow() is not None)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if hasattr(self, "_browser_moved_timer"):
            self._browser_moved_timer.start()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            QTimer.singleShot(0, self, self._sync_glass_lit)
            if self.isActiveWindow():
                motion.recheck()
                self.theme_manager.recheck_material()
                self.drive.refresh(force=False)  # 在網頁上改過的資料夾，切回來就會更新
        elif event.type() == QEvent.Type.WindowStateChange:
            self.corners.sync()
            self.caption_buttons.sync()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._glass_tint is not None:
            painter = QPainter(self)
            painter.fillRect(self.rect(), self._glass_tint)
            painter.end()

    def _on_course_double_clicked(self, index: QModelIndex) -> None:
        """按兩下＝編輯（單擊只會在右側面板顯示詳細資料）。"""
        self._overlay_timer.stop()
        course = index.model().course_at(index) if index.isValid() else None
        if course is not None and course.id is not None:
            self._edit_course_by_id(int(course.id))

    def _on_course_context_menu(self, pos: QPoint, view: QListView | None = None) -> None:
        view = view or self.course_view
        course = view.model().course_at(view.indexAt(pos))
        context = menu(self)
        context.aboutToHide.connect(lambda: QTimer.singleShot(0, context, context.deleteLater))
        where = view.viewport().mapToGlobal(pos)
        if course is None or course.is_trashed:
            if course is not None:
                self._show_trash_menu(context, course)
            else:
                context.addActions([self.act_add, self.act_reload])
            context.exec(where)
            return

        is_checked = self.course_model.is_checked(course.id)
        act_toggle_check = context.addAction(
            S.context_uncheck_course if is_checked else S.context_check_course
        )
        if self.shows_board():
            self._add_lane_actions(context, lane_of(course))
        context.addSeparator()
        act_detail = context.addAction(S.context_open_detail)
        act_open_url = context.addAction(S.context_open_url)
        act_open_url.setEnabled(is_safe_https_url(course.url))

        act_open_cloud = context.addAction(S.context_open_cloud)
        act_open_cloud.setEnabled(is_safe_https_url(course.cloud_url))

        act_open_folder = context.addAction(S.context_open_local_folder)
        act_open_folder.setEnabled(bool(course.local_folder.strip()))
        folder_actions: dict[QAction, str] = {}
        if course.local_folder.strip():
            folder_menu = submenu(context, S.context_folder_menu)
            for text, key in (
                (S.context_scan_folder, FOLDER_ACTION_SCAN),
                (S.action_rename_folders, FOLDER_ACTION_RENAME),
                (S.action_extract_archives, FOLDER_ACTION_EXTRACT),
                (S.action_view_tree, FOLDER_ACTION_TREE),
                ("", ""),
                (S.action_upload_rclone, FOLDER_ACTION_UPLOAD),
                (S.action_copy_rclone_command, FOLDER_ACTION_RCLONE_CMD),
            ):
                if not key:
                    folder_menu.addSeparator()
                    continue
                a = folder_menu.addAction(text)
                if key == FOLDER_ACTION_TREE:
                    a.setEnabled(bool(course.folder_scanned_at))
                elif key == FOLDER_ACTION_UPLOAD:
                    a.setEnabled(not self.upload_manager.is_queued_or_running(int(course.id)))
                folder_actions[a] = key
        if self.drive.available:  # 還沒指定資料夾也能選，會當場請使用者選
            self.fill_cloud_menu(submenu(context, S.cloud_upload_to), self._acting_ids(course))

        act_copy_passcode = None
        if course.cloud_passcode.strip():
            act_copy_passcode = context.addAction(
                S.context_copy_passcode.format(code=course.cloud_passcode.strip())
            )
        act_copy_archive = None
        if course.archive_password.strip():
            act_copy_archive = context.addAction(S.context_copy_archive_pwd)

        act_copy_single_url = context.addAction(S.context_copy_single_url_title)
        act_copy_single_cloud = context.addAction(S.context_copy_single_cloud_title)
        act_copy_cover = context.addAction(S.action_copy_cover)
        act_copy_cover.setEnabled(self._cover_path(course) is not None)
        act_copy_cover.triggered.connect(lambda: self.copy_cover(course))

        context.addSeparator()

        watch_menu = submenu(context, S.context_mark_watch)
        watch_actions: dict[QAction, str] = {}
        for val, text in watch_status_options():
            a = watch_menu.addAction(text)
            a.setCheckable(True)
            a.setChecked(course.watch_status == val)
            watch_actions[a] = val

        dl_menu = submenu(context, S.context_mark_download)
        dl_actions: dict[QAction, str] = {}
        for val, text in download_status_options():
            a = dl_menu.addAction(text)
            a.setCheckable(True)
            a.setChecked(course.download_status == val)
            dl_actions[a] = val

        self._add_rating_menu(context, course)
        ids = self._acting_ids(course)
        self.fill_folder_menu(submenu(context, S.folder_put_in), ids)
        folder_id = self.sidebar.current_folder()
        if folder_id not in (None, FOLDER_NONE):
            name = self.sidebar.folder_name(folder_id).replace("&", "&&")
            context.addAction(S.folder_take_out.format(name=name)).triggered.connect(
                lambda: self.take_out_of_folder(folder_id, ids)
            )
        if self._can_reorder():
            self._add_reorder_menu(context, course)

        context.addSeparator()
        act_purchase = context.addAction(S.action_mark_purchased) if course.is_wishlist else None
        act_edit = context.addAction(S.context_edit)
        act_del = context.addAction(S.context_delete)

        chosen = context.exec(where)
        if chosen is None:
            return
        if chosen == act_toggle_check:
            self.course_model.toggle_checked(course.id)
        elif chosen == act_detail:
            self.show_course_in_drawer(int(course.id))
        elif chosen == act_open_url:
            open_course_url_safely(self, course.url)
        elif chosen == act_open_cloud:
            open_course_url_safely(self, course.cloud_url)
        elif chosen == act_open_folder:
            self.open_course_folder(course)
        elif folder_actions.get(chosen) == FOLDER_ACTION_UPLOAD:
            self.action_upload_courses([course])
        elif chosen in folder_actions:
            self._on_folder_action(folder_actions[chosen], int(course.id))
        elif act_copy_passcode is not None and chosen == act_copy_passcode:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.setText(course.cloud_passcode.strip())
            self.statusBar().showMessage(S.status_copied_text, 2500)
        elif act_copy_archive is not None and chosen == act_copy_archive:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.setText(course.archive_password.strip())
            self.statusBar().showMessage(S.status_copied_text, 2500)
        elif chosen == act_copy_single_url:
            self._copy_courses_to_clipboard([course], CopyListMode.URL_AND_TITLE)
        elif chosen == act_copy_single_cloud:
            self._copy_courses_to_clipboard([course], CopyListMode.CLOUD_AND_TITLE)
        elif chosen in watch_actions:
            self._quick_update_course_status(course, watch_status=watch_actions[chosen])
        elif chosen in dl_actions:
            self._quick_update_course_status(course, download_status=dl_actions[chosen])
        elif act_purchase is not None and chosen == act_purchase:
            self.action_mark_purchased(int(course.id))
        elif chosen == act_edit:
            self.edit_course(course)
        elif chosen == act_del:
            self.action_delete_selected()

    def _quick_update_course_status(
        self,
        course: Course,
        *,
        watch_status: str | None = None,
        download_status: str | None = None,
    ) -> None:
        fresh = self.db.get_course(course.id)
        if fresh is None:
            return
        updated_input = CourseInput(
            title=fresh.title,
            instructor=fresh.instructor,
            url=fresh.url,
            tags=list(fresh.tags),
            notes=fresh.notes,
            image_filename=fresh.image_filename,
            price_amount=fresh.price_amount,
            price_currency=fresh.price_currency,
            cloud_url=fresh.cloud_url,
            cloud_passcode=fresh.cloud_passcode,
            archive_password=fresh.archive_password,
            download_status=download_status if download_status is not None else fresh.download_status,
            local_folder=fresh.local_folder,
            watch_status=watch_status if watch_status is not None else fresh.watch_status,
            subtitle_type=fresh.subtitle_type,
            has_assets=fresh.has_assets,
        )

        def _do_save() -> None:
            self.db.update_course(fresh.id, updated_input)
            self.refresh_all(preserve_course_id=fresh.id)
            self.statusBar().showMessage(S.status_updated.format(title=fresh.title), 3000)

        run_safely(self, self.paths.log_path, _do_save)

    # ------------------------------------------------------------------
    # 視窗幾何與偏好設定還原／儲存
    # ------------------------------------------------------------------

    def _restore_saved_state(self) -> None:
        # 1. 排序選單
        sort_idx = self.sort_combo.findData(self._settings.get_sort_order().value)
        if sort_idx >= 0:
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(sort_idx)
            self.sort_combo.blockSignals(False)
        self._sync_sort_direction()

        # 2. 檢視模式、卡片大小與自己取的檢視名稱
        self.course_delegate.set_card_size(self._settings.card_size)
        self.board.set_scale(self._settings.board_scale)
        self.sidebar.set_quick_names(self._settings.view_names)
        self.set_view_mode(self._settings.get_view_mode())

        # 3. 導覽與詳細面板的寬度（v1.3 只存左右兩欄）、面板與導覽區段的收合狀態
        saved = self._settings.splitter_sizes or []
        if len(saved) in (2, 3):
            self._sidebar_width = max(SidebarPanel.MIN_WIDTH, min(SidebarPanel.MAX_WIDTH, int(saved[0])))
        if len(saved) == 3 and saved[2] >= self.MIN_DRAWER_WIDTH:
            self._drawer_width = int(saved[2])
        self.sidebar.set_collapsed_sections(self._settings.collapsed_nav_sections)
        self.drawer.setVisible(self._settings.drawer_visible)

        # 4. 視窗大小與位置（含螢幕邊界安全檢查）
        if self._settings.window_geometry_b64:
            try:
                raw_bytes = base64.b64decode(self._settings.window_geometry_b64.encode("ascii"))
                self.restoreGeometry(QByteArray(raw_bytes))
                self._ensure_on_visible_screen()
            except Exception:
                pass
        else:
            self.move(self.screen().availableGeometry().center() - self.rect().center())
        if self._settings.window_maximized:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

        # 5. 依實際寬度決定版面
        self._apply_breakpoints()
        self._apply_pane_widths()
        self._sync_drawer_toggle_widgets()

    def _fit_screen(self, avail, width: int, height: int) -> None:
        # 以邏輯像素預留工作列與陰影，縮放較高時放寬最小高度。
        usable_height = max(420, avail.height() - 64)
        self.setMinimumSize(self.MIN_WINDOW_WIDTH, min(600, usable_height))
        self.resize(min(width, avail.width() - 16), min(height, usable_height))

    def _ensure_on_visible_screen(self) -> None:
        if self.isMaximized():
            return
        frame = self.frameGeometry()
        screen = QGuiApplication.screenAt(frame.center()) or self.screen()
        avail = screen.availableGeometry()
        if not avail.intersects(frame):
            self._fit_screen(avail, 1440, 900)
            self.move(avail.center() - self.rect().center())
        else:
            self._fit_screen(avail, self.width(), self.height())
            self.move(
                max(avail.left(), min(self.x(), avail.right() + 1 - self.width() - 16)),
                max(avail.top(), min(self.y(), avail.bottom() + 1 - self.height() - 48)),
            )

    def _save_current_state(self) -> None:
        self._settings.theme_mode = self.theme_manager.mode.value
        self._settings.color_family = self.theme_manager.family.value
        self._settings.window_material = self.theme_manager.material.value
        self._settings.glass_transparency = self.theme_manager.transparency
        self._save_sort()
        self._settings.window_maximized = self.isMaximized()
        if not self.isMaximized():
            geom_bytes = bytes(self.saveGeometry())
            self._settings.window_geometry_b64 = base64.b64encode(geom_bytes).decode("ascii")
        self._settings.splitter_sizes = [self._sidebar_width, self.splitter.sizes()[1], self._drawer_width]
        self._settings.collapsed_nav_sections = self.sidebar.collapsed_sections()
        try:
            self.settings_store.save(self._settings)
        except OSError:
            pass

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing:  # 正在淡出，又收到一次關閉
            event.ignore()
            return
        if self.upload_manager.is_busy():
            if not self._confirm_quit_during_upload():
                event.ignore()
                return
            self.upload_manager.kill_now()
        self._closing = True
        with motion.paused():
            for dialog in (self._batch_check_dialog, self._health_dialog, self._help_dialog):
                if dialog is not None:
                    dialog.close()
        motion.main_window_out(self, self.corners.fade)
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.cancel()
            self._scan_worker.wait(3000)
        if self._update_thread is not None and self._update_thread.isRunning():
            try:
                self._update_thread.check_finished.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._update_thread.wait(1200)
        self._stop_library()
        self.browser.shutdown()
        self.drive.shutdown()
        self._save_current_state()
        self.thumb_loader.shutdown()
        self.db.close()
        self.corners.release()
        super().closeEvent(event)
