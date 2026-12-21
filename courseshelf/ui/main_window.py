"""主視窗模組：整合搜尋（Debounce）、排序、多選標籤篩選、卡片／清單檢視、快速貼上新增與備份管理。"""

from __future__ import annotations

import base64
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QEvent, QModelIndex, QPoint, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from courseshelf import __version__
from courseshelf.backup import create_auto_safety_backup, export_backup_zip, import_backup_zip
from courseshelf.db import (
    QUICK_VIEW_ALL,
    QUICK_VIEW_WISHLIST,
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
    UpdateCheckResult,
    ViewMode,
)
from courseshelf.paths import DataPaths, get_package_assets_dir
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui.batch_bar import BatchBar
from courseshelf.ui.command_bar import CommandBar, FilterCombo
from courseshelf.ui.course_delegate import (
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
from courseshelf.ui.dialogs_misc import BackupImportModeDialog, SettingsDialog, UpdateDialog
from courseshelf.ui.error_dialog import run_safely
from courseshelf.ui.icons import make_icon
from courseshelf.ui.image_drop import extract_clipboard_image_bytes
from courseshelf.ui.sidebar import SidebarPanel
from courseshelf.ui.theme import ThemeColors, ThemeManager
from courseshelf.ui.thumb_loader import AsyncThumbnailLoader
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


class _ResponsiveCourseListView(QListView):
    """在視窗寬度變動時自動重排清單列寬度或卡片網格；處理勾選框、懸停快捷按鈕與 Enter 編輯。"""

    checkbox_toggled = Signal(int)
    action_triggered = Signal(str, int)
    edit_requested = Signal(int)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.scheduleDelayedItemsLayout()

    def _course_at(self, index: QModelIndex):
        model = self.model()
        return model.course_at(index) if hasattr(model, "course_at") else None

    def _checkbox_index_at(self, pos) -> QModelIndex | None:
        index = self.indexAt(pos)
        if not index.isValid():
            return None
        hit_fn = getattr(self.itemDelegate(), "checkbox_hit_rect", None)
        if hit_fn is None:
            return None
        if hit_fn(self.visualRect(index)).contains(pos):
            return index
        return None

    def _action_at(self, pos) -> tuple[str, int] | None:
        index = self.indexAt(pos)
        if not index.isValid():
            return None
        course = self._course_at(index)
        hit_fn = getattr(self.itemDelegate(), "hover_action_at", None)
        if course is None or course.id is None or hit_fn is None:
            return None
        action = hit_fn(self.visualRect(index), course, pos)
        return (action, int(course.id)) if action else None

    def _toggle_index(self, index: QModelIndex) -> None:
        course = self._course_at(index)
        if course is None or course.id is None:
            return
        self.model().toggle_checked(course.id)
        self.checkbox_toggled.emit(int(course.id))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            index = self._checkbox_index_at(pos)
            if index is not None:
                self._toggle_index(index)
                event.accept()
                return
            hit = self._action_at(pos)
            if hit is not None:
                # 先選取這門課，讓右側面板同步顯示
                self.setCurrentIndex(self.indexAt(pos))
                self.action_triggered.emit(*hit)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            # 快速連點勾選框時不要誤開編輯，視為再切換一次
            index = self._checkbox_index_at(pos)
            if index is not None:
                self._toggle_index(index)
                event.accept()
                return
            if self._action_at(pos) is not None:
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        delegate = self.itemDelegate()
        if hasattr(delegate, "set_hover_pos"):
            pos = event.position().toPoint()
            delegate.set_hover_pos(pos)
            index = self.indexAt(pos)
            if index.isValid():
                self.viewport().update(self.visualRect(index))

    def leaveEvent(self, event) -> None:
        delegate = self.itemDelegate()
        if hasattr(delegate, "set_hover_pos"):
            delegate.set_hover_pos(None)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        mods = event.modifiers()
        if event.key() == Qt.Key.Key_Space and mods == Qt.KeyboardModifier.NoModifier:
            index = self.currentIndex()
            if index.isValid():
                self._toggle_index(index)
                event.accept()
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and mods == Qt.KeyboardModifier.NoModifier:
            course = self._course_at(self.currentIndex())
            if course is not None and course.id is not None:
                self.edit_requested.emit(int(course.id))
                event.accept()
                return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    """課程收藏簿主視窗。"""

    SEARCH_DEBOUNCE_MS = 180
    DEFAULT_DRAWER_WIDTH = 340
    MIN_DRAWER_WIDTH = 280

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
        self._latest_update_result: UpdateCheckResult | None = None
        self._settings: AppSettings = self.settings_store.load()

        self._handle_version_transition_safety_backup()

        self.setWindowTitle(S.app_title)
        self._fit_screen(self.screen().availableGeometry(), 1180, 760)
        self._apply_window_icon()

        # 非同步縮圖載入器與課程資料模型
        self.thumb_loader = AsyncThumbnailLoader(self.image_store, parent=self)
        self.course_model = CourseListModel(self)
        self.course_delegate = CourseItemDelegate(
            self.thumb_loader,
            colors=self.theme_manager.colors,
            parent=self,
        )
        self.thumb_loader.thumbnail_ready.connect(self._on_thumbnail_ready)
        self.theme_manager.theme_changed.connect(self._on_theme_colors_changed)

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
        # 預設焦點放在課程清單區，讓剛開啟程式時直接按 Ctrl+V 即可觸發快速新增
        self.course_view.setFocus()

        if enable_startup_update_check and self._settings.auto_check_updates:
            QTimer.singleShot(800, self, lambda: self.start_update_check(manual=False))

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
        menubar = self.menuBar()

        # 檔案選單
        file_menu = menubar.addMenu(S.menu_file)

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
        edit_menu = menubar.addMenu(S.menu_edit)

        self.act_edit = QAction(S.action_edit_course, self)
        self.act_edit.setShortcut(QKeySequence("Ctrl+E"))
        self.act_edit.triggered.connect(self.action_edit_selected)
        edit_menu.addAction(self.act_edit)

        self.act_delete = QAction(S.action_delete_course, self)
        self.act_delete.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        self.act_delete.triggered.connect(self.action_delete_selected)
        edit_menu.addAction(self.act_delete)

        edit_menu.addSeparator()

        self.act_quick_paste = QAction(S.action_quick_paste, self)
        self.act_quick_paste.triggered.connect(self.action_quick_paste)
        edit_menu.addAction(self.act_quick_paste)

        # 檢視選單
        view_menu = menubar.addMenu(S.menu_view)

        view_group = QActionGroup(self)
        self.act_view_grid = QAction(S.action_view_grid, self, checkable=True)
        self.act_view_list = QAction(S.action_view_list, self, checkable=True)
        self.act_view_grid.setChecked(True)
        view_group.addAction(self.act_view_grid)
        view_group.addAction(self.act_view_list)
        self.act_view_grid.triggered.connect(lambda: self.set_view_mode(ViewMode.GRID))
        self.act_view_list.triggered.connect(lambda: self.set_view_mode(ViewMode.LIST))
        view_menu.addAction(self.act_view_grid)
        view_menu.addAction(self.act_view_list)

        view_menu.addSeparator()

        self.act_toggle_drawer = QAction(S.action_toggle_drawer, self, checkable=True)
        self.act_toggle_drawer.setChecked(True)
        self.act_toggle_drawer.setShortcut(QKeySequence("Ctrl+I"))
        self.act_toggle_drawer.triggered.connect(lambda checked: self.set_drawer_visible(checked))
        view_menu.addAction(self.act_toggle_drawer)

        view_menu.addSeparator()

        self.act_focus_search = QAction(S.action_focus_search, self)
        self.act_focus_search.setShortcut(QKeySequence("Ctrl+F"))
        self.act_focus_search.triggered.connect(self.focus_search_box)
        view_menu.addAction(self.act_focus_search)

        # 工具選單
        tools_menu = menubar.addMenu(S.menu_tools)
        self.act_batch_check = QAction(S.action_batch_check, self)
        self.act_batch_check.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_batch_check.triggered.connect(lambda: self.action_batch_check())
        tools_menu.addAction(self.act_batch_check)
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
        help_menu = menubar.addMenu(S.menu_help)
        self.act_check_update = QAction(S.action_check_update, self)
        self.act_check_update.triggered.connect(lambda: self.start_update_check(manual=True))
        help_menu.addAction(self.act_check_update)
        help_menu.addSeparator()
        self.act_about = QAction(S.action_about, self)
        self.act_about.triggered.connect(self.action_show_about)
        help_menu.addAction(self.act_about)

    def _build_central_ui(self) -> None:
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. 上方工具列
        toolbar = CommandBar(central, padding=8)
        toolbar.setObjectName("TopToolbar")
        tb_layout = toolbar.leading

        self.search_edit = QLineEdit(toolbar)
        self.search_edit.setPlaceholderText(S.search_short_hint)
        self._search_icon = self.search_edit.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self._search_icon.setEnabled(False)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(200)
        self.search_edit.setToolTip(S.search_placeholder)
        self.search_edit.setAccessibleName(S.search_short_hint)
        self.search_edit.installEventFilter(self)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.search_edit.returnPressed.connect(self.flush_search)
        tb_layout.addWidget(self.search_edit, stretch=1)

        sort_lbl = QLabel(S.sort_label, toolbar)
        sort_lbl.setObjectName("SecondaryLabel")
        tb_layout.addWidget(sort_lbl)

        self.sort_combo = QComboBox(toolbar)
        sort_lbl.setBuddy(self.sort_combo)
        self.sort_combo.addItem(S.sort_recent, SortOrder.RECENT.value)
        self.sort_combo.addItem(S.sort_instructor_az, SortOrder.INSTRUCTOR_AZ.value)
        self.sort_combo.addItem(S.sort_title, SortOrder.TITLE.value)
        self.sort_combo.addItem(S.sort_price_desc, SortOrder.PRICE_DESC.value)
        self.sort_combo.addItem(S.sort_price_asc, SortOrder.PRICE_ASC.value)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        tb_layout.addWidget(self.sort_combo)

        # 檢視切換：分段按鈕（卡片｜清單）
        seg = QFrame(toolbar)
        seg.setObjectName("Segmented")
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(1, 1, 1, 1)
        seg_lay.setSpacing(0)
        self.btn_view_grid = QPushButton(S.seg_view_grid, seg)
        self.btn_view_grid.setCheckable(True)
        self.btn_view_grid.setChecked(True)
        self.btn_view_grid.setToolTip(S.tooltip_view_grid)
        self.btn_view_list = QPushButton(S.seg_view_list, seg)
        self.btn_view_list.setCheckable(True)
        self.btn_view_list.setToolTip(S.tooltip_view_list)
        seg_lay.addWidget(self.btn_view_grid)
        seg_lay.addWidget(self.btn_view_list)

        self._view_btn_group = QButtonGroup(self)
        self._view_btn_group.setExclusive(True)
        self._view_btn_group.addButton(self.btn_view_grid)
        self._view_btn_group.addButton(self.btn_view_list)
        self.btn_view_grid.clicked.connect(lambda: self.set_view_mode(ViewMode.GRID))
        self.btn_view_list.clicked.connect(lambda: self.set_view_mode(ViewMode.LIST))
        tb_layout.addWidget(seg)

        tb_layout = toolbar.trailing
        self.btn_batch_check = QPushButton(S.btn_batch_check, toolbar)
        self.btn_batch_check.setToolTip(S.tooltip_batch_check)
        self.btn_batch_check.clicked.connect(lambda: self.action_batch_check())
        tb_layout.addWidget(self.btn_batch_check)

        # 複製清單下拉按鈕（選擇性一鍵複製「網址與標題」或「百度網盤與標題」）
        self.btn_copy_list = QPushButton(S.action_copy_list_btn, toolbar)
        self.btn_copy_list.setToolTip(S.tooltip_copy_list)
        self.btn_copy_list.setProperty("hasMenu", True)
        copy_menu = QMenu(self.btn_copy_list)
        self.toolbar_act_copy_url = copy_menu.addAction(S.action_copy_url_list)
        self.toolbar_act_copy_url.triggered.connect(self.action_copy_url_list)
        self.toolbar_act_copy_cloud = copy_menu.addAction(S.action_copy_cloud_list)
        self.toolbar_act_copy_cloud.triggered.connect(self.action_copy_cloud_list)
        copy_menu.addSeparator()
        self.toolbar_act_open_picker = copy_menu.addAction(S.action_open_copy_picker)
        self.toolbar_act_open_picker.triggered.connect(self.action_open_copy_select_dialog)
        copy_menu.addSeparator()
        copy_menu.addMenu(self._build_copy_image_mode_menu(copy_menu))
        self.btn_copy_list.setMenu(copy_menu)
        tb_layout.addWidget(self.btn_copy_list)

        # 備份下拉按鈕
        self.btn_backup = QPushButton(S.btn_backup_menu, toolbar)
        self.btn_backup.setProperty("hasMenu", True)
        backup_menu = QMenu(self.btn_backup)
        backup_menu.addAction(self.act_export)
        backup_menu.addAction(self.act_import)
        self.btn_backup.setMenu(backup_menu)
        tb_layout.addWidget(self.btn_backup)

        # 設定按鈕
        self.btn_settings = QPushButton(S.btn_settings, toolbar)
        self.btn_settings.clicked.connect(self.action_open_settings)
        tb_layout.addWidget(self.btn_settings)
        for command in (self.btn_batch_check, self.btn_copy_list, self.btn_backup, self.btn_settings):
            command.setProperty("command", True)

        # 右側詳細面板開關
        self.btn_toggle_drawer = QPushButton(toolbar)
        self.btn_toggle_drawer.setObjectName("IconButton")
        self.btn_toggle_drawer.setCheckable(True)
        self.btn_toggle_drawer.setChecked(True)
        self.btn_toggle_drawer.setToolTip(S.tooltip_toggle_drawer)
        self.btn_toggle_drawer.setAccessibleName(S.btn_toggle_drawer)
        self.btn_toggle_drawer.clicked.connect(lambda checked: self.set_drawer_visible(checked))
        tb_layout.addWidget(self.btn_toggle_drawer)
        tb_layout.addStretch(1)

        # 「＋ 新增課程」主要按鈕
        self.btn_add = QPushButton(S.action_add_course, toolbar)
        self.btn_add.setObjectName("PrimaryButton")
        self.btn_add.setToolTip(S.tooltip_add_course)
        self.btn_add.clicked.connect(self.action_add_course)
        tb_layout.addWidget(self.btn_add)

        root_layout.addWidget(toolbar)

        # 1b. 快速狀態與屬性篩選列（下載狀態／觀看進度／字幕與素材）
        filter_bar = CommandBar(central)
        filter_bar.setObjectName("TopToolbar")
        filter_bar.setProperty("filters", True)
        fb_layout = filter_bar.leading

        self.download_filter_combo = FilterCombo(filter_bar)
        self.download_filter_combo.addItem(S.filter_download_all, "all")
        for val, label in download_status_options():
            self.download_filter_combo.addItem(label, val)
        self.download_filter_combo.currentIndexChanged.connect(self._on_quick_filter_changed)
        fb_layout.addWidget(self.download_filter_combo)

        self.watch_filter_combo = FilterCombo(filter_bar)
        self.watch_filter_combo.addItem(S.filter_watch_all, "all")
        for val, label in watch_status_options():
            self.watch_filter_combo.addItem(label, val)
        self.watch_filter_combo.currentIndexChanged.connect(self._on_quick_filter_changed)
        fb_layout.addWidget(self.watch_filter_combo)

        self.attr_filter_combo = FilterCombo(filter_bar)
        self.attr_filter_combo.addItem(S.filter_attr_all, "all")
        self.attr_filter_combo.addItem(S.filter_attr_any_zh, "any_zh")
        self.attr_filter_combo.addItem(S.filter_attr_has_assets, "has_assets")
        self.attr_filter_combo.currentIndexChanged.connect(self._on_quick_filter_changed)
        fb_layout.addWidget(self.attr_filter_combo)
        fb_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        fb_layout = filter_bar.trailing
        self.integrity_filter_combo = FilterCombo(filter_bar)
        self.integrity_filter_combo.addItem(S.filter_integrity_all, "all")
        for val, label in integrity_status_options():
            self.integrity_filter_combo.addItem(label, val)
        self.integrity_filter_combo.currentIndexChanged.connect(self._on_quick_filter_changed)
        fb_layout.addWidget(self.integrity_filter_combo)

        self.channel_filter_combo = FilterCombo(filter_bar)
        self.channel_filter_combo.setMaximumWidth(220)
        self.channel_filter_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.channel_filter_combo.addItem(S.filter_channel_all, None)
        self.channel_filter_combo.currentIndexChanged.connect(self._on_quick_filter_changed)
        self.channel_filter_combo.setVisible(False)
        fb_layout.addWidget(self.channel_filter_combo)

        self.btn_reset_quick_filters = QPushButton(S.sidebar_clear_tags, filter_bar)
        self.btn_reset_quick_filters.setVisible(False)
        self.btn_reset_quick_filters.clicked.connect(self.clear_all_filters)
        fb_layout.addWidget(self.btn_reset_quick_filters)

        fb_layout.addStretch(1)

        self.btn_check_all_visible = QPushButton(S.btn_check_all_visible, filter_bar)
        self.btn_check_all_visible.setToolTip(S.tooltip_check_all_visible)
        self.btn_check_all_visible.clicked.connect(self.action_check_all_visible)
        fb_layout.addWidget(self.btn_check_all_visible)

        root_layout.addWidget(filter_bar)

        # 1b-2. 批次操作列（有勾選時才出現）
        self.batch_bar = BatchBar(download_status_options(), central)
        self.batch_bar.select_all_requested.connect(self.action_check_all_visible)
        self.batch_bar.clear_requested.connect(self.action_clear_checked)
        self.batch_bar.status_requested.connect(self.action_batch_set_status)
        self.batch_bar.add_tags_requested.connect(lambda: self.action_batch_add_tags())
        self.batch_bar.ownership_requested.connect(self.action_batch_set_ownership)
        self.batch_bar.delete_requested.connect(lambda: self.action_batch_delete())
        self.batch_bar.folder_scan_requested.connect(self.action_scan_checked_folders)
        self.batch_bar.folder_rename_requested.connect(lambda: self.action_rename_folders())
        self.batch_bar.folder_upload_requested.connect(lambda: self.action_upload_courses())
        self.batch_bar.folder_rclone_cmd_requested.connect(lambda: self.action_copy_rclone_commands())
        self.lbl_checked_count = self.batch_bar.lbl_count
        self.btn_clear_checked = self.batch_bar.btn_clear
        root_layout.addWidget(self.batch_bar)

        # 1c. 新版本通知橫幅（預設隱藏，背景檢查到新版且未略過時顯示）
        self.update_banner = QFrame(central)
        self.update_banner.setObjectName("UpdateBanner")
        self.update_banner.setVisible(False)
        ub_layout = QHBoxLayout(self.update_banner)
        ub_layout.setContentsMargins(14, 7, 14, 7)
        ub_layout.setSpacing(10)

        self.update_banner_label = QLabel("", self.update_banner)
        self.update_banner_label.setObjectName("UpdateBannerText")
        ub_layout.addWidget(self.update_banner_label, stretch=1)

        self.btn_banner_view_update = QPushButton(S.update_banner_btn_view, self.update_banner)
        self.btn_banner_view_update.setObjectName("PrimaryButton")
        self.btn_banner_view_update.clicked.connect(self._on_banner_view_update_clicked)
        ub_layout.addWidget(self.btn_banner_view_update)

        self.btn_banner_skip_update = QPushButton(S.update_banner_btn_skip, self.update_banner)
        self.btn_banner_skip_update.clicked.connect(self._on_banner_skip_update_clicked)
        ub_layout.addWidget(self.btn_banner_skip_update)

        self.btn_banner_dismiss = QPushButton(S.update_banner_btn_dismiss, self.update_banner)
        self.btn_banner_dismiss.clicked.connect(lambda: self.update_banner.setVisible(False))
        ub_layout.addWidget(self.btn_banner_dismiss)

        root_layout.addWidget(self.update_banner)

        # 2. 下方主體分割區（左側導覽 ＋ 課程內容 ＋ 右側詳細面板）
        self.splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)

        self.sidebar = SidebarPanel(self.theme_manager.colors, self.splitter)
        self.sidebar.quick_view_changed.connect(self._on_nav_filter_changed)
        self.sidebar.media_label_changed.connect(self._on_nav_filter_changed)
        self.sidebar.tags_changed.connect(self._on_tag_selection_changed)
        self.tag_list = self.sidebar.tag_list
        self.btn_clear_tags = self.sidebar.btn_clear_tags
        self.splitter.addWidget(self.sidebar)

        # 中央內容堆疊區（首次空狀態 ／ 篩選無結果 ／ 課程卡片與清單檢視）
        self.content_stack = QStackedWidget(self.splitter)
        self.content_stack.setMinimumWidth(420)

        self.empty_page = self._create_empty_welcome_page()
        self.no_match_page = self._create_no_match_page()
        self.course_view = self._create_course_list_view()

        self.content_stack.addWidget(self.empty_page)
        self.content_stack.addWidget(self.no_match_page)
        self.content_stack.addWidget(self.course_view)
        self.splitter.addWidget(self.content_stack)

        self.drawer = DetailDrawer(self.image_store, self.theme_manager.colors, self.splitter)
        self.drawer.edit_requested.connect(self._on_drawer_edit)
        self.drawer.folder_action_requested.connect(self._on_folder_action)
        self.drawer.delete_requested.connect(self._on_drawer_delete)
        self.drawer.purchase_requested.connect(lambda cid: self.action_mark_purchased(cid))
        self.drawer.collapse_requested.connect(lambda: self.set_drawer_visible(False))
        self.drawer.status_message.connect(lambda msg: self.statusBar().showMessage(msg, 2500))
        self.splitter.addWidget(self.drawer)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self._drawer_width = self.DEFAULT_DRAWER_WIDTH
        self.splitter.setSizes([220, 800, self._drawer_width])

        root_layout.addWidget(self.splitter, stretch=1)
        self.setCentralWidget(central)
        self._apply_toolbar_icons(self.theme_manager.colors)

        # 狀態列
        self.scan_progress = ScanProgressWidget(self)
        self.scan_progress.cancel_requested.connect(self.cancel_folder_scan)
        self.statusBar().addPermanentWidget(self.scan_progress)
        self.upload_status = UploadStatusWidget(self.upload_manager, self)
        self.upload_status.show_log_requested.connect(self.action_show_upload_log)
        self.statusBar().addPermanentWidget(self.upload_status)
        self.status_count_label = QLabel("", self)
        self.statusBar().addPermanentWidget(self.status_count_label)

    def _create_empty_welcome_page(self) -> QWidget:
        page = QWidget(self)
        outer = QVBoxLayout(page)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)

        card = QFrame(page)
        card.setObjectName("CardPanel")
        card.setMaximumWidth(540)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 24, 24, 24)
        card_layout.setSpacing(14)

        self.welcome_icon = QLabel(card)
        card_layout.addWidget(self.welcome_icon, alignment=Qt.AlignmentFlag.AlignCenter)
        title = QLabel(S.empty_welcome_title, card)
        t_font = QFont(title.font())
        t_font.setPointSize(15)
        t_font.setBold(True)
        title.setFont(t_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        card_layout.addWidget(title)

        body = QLabel(S.empty_welcome_body, card)
        body.setObjectName("SecondaryLabel")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(body)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.addStretch(1)

        btn_add = QPushButton(S.empty_btn_add_first, card)
        btn_add.setObjectName("PrimaryButton")
        btn_add.clicked.connect(self.action_add_course)

        btn_import = QPushButton(S.empty_btn_import, card)
        btn_import.clicked.connect(self.action_import_backup)

        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_import)
        btn_row.addStretch(1)
        card_layout.addLayout(btn_row)

        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        return page

    def _create_no_match_page(self) -> QWidget:
        page = QWidget(self)
        outer = QVBoxLayout(page)
        outer.addStretch(1)

        title = QLabel(S.no_match_title, page)
        t_font = QFont(title.font())
        t_font.setPointSize(13)
        t_font.setBold(True)
        title.setFont(t_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(title)

        body = QLabel(S.no_match_body, page)
        body.setObjectName("SecondaryLabel")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(body)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_clear = QPushButton(S.no_match_clear_btn, page)
        btn_clear.clicked.connect(self.clear_all_filters)
        btn_row.addWidget(btn_clear)
        btn_row.addStretch(1)
        outer.addSpacing(8)
        outer.addLayout(btn_row)
        outer.addStretch(1)
        return page

    def _create_course_list_view(self) -> QListView:
        view = _ResponsiveCourseListView(self)
        view.setObjectName("CourseListView")
        view.setModel(self.course_model)
        view.setItemDelegate(self.course_delegate)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setMouseTracking(True)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        view.doubleClicked.connect(self._on_course_double_clicked)
        view.customContextMenuRequested.connect(self._on_course_context_menu)
        view.action_triggered.connect(self._on_hover_action)
        view.edit_requested.connect(self._edit_course_by_id)
        # 用 selectionChanged（currentChanged 會在選取更新前就觸發）
        view.selectionModel().selectionChanged.connect(lambda *_: self._sync_drawer())
        self.course_model.checked_changed.connect(self._on_checked_changed)
        self._apply_list_view_mode(view, ViewMode.GRID)
        return view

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
        self.sidebar.update_media_labels(self.db.list_media_label_counts(), self.db.count_courses())
        self.sidebar.update_tags(self.db.list_tag_counts())
        self._refresh_channel_filter()

    refresh_sidebar = refresh_tags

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
        combo.setToolTip(combo.currentText())
        combo.updateGeometry()
        combo.setVisible(bool(channels))
        if current is not None and idx < 0:
            QTimer.singleShot(0, self, self.refresh_courses)

    @staticmethod
    def _today() -> date:
        return date.today()

    def refresh_courses(self, *, preserve_course_id: int | None = None) -> None:
        if preserve_course_id is None:
            current = self.get_selected_course()
            if current is not None:
                preserve_course_id = current.id

        total_count = self.db.count_courses()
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
            or quick_view != QUICK_VIEW_ALL
            or bool(media_label)
        )

        today = self._today()
        courses = self.db.list_courses(
            search=self.search_edit.text(),
            selected_tags=selected_tags,
            sort_order=self.get_current_sort_order(),
            download_status=None if dl_filter == "all" else dl_filter,
            watch_status=None if watch_filter == "all" else watch_filter,
            subtitle_filter=subtitle_filter,
            has_assets_only=has_assets_only,
            quick_view=quick_view,
            media_label=media_label or None,
            integrity_status=None if integrity_filter == "all" else integrity_filter,
            purchase_channel=channel_filter,
            pin_expiring=True,
            today=today,
        )

        self.course_model.set_courses(courses, today=today)
        if self.course_model.checked_ids:
            all_ids = {c.id for c in self.db.list_courses()}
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
        self.status_count_label.setText(S.fmt_status_separator.join(status_parts))

        if total_count == 0:
            self.content_stack.setCurrentWidget(self.empty_page)
        elif len(courses) == 0:
            self.content_stack.setCurrentWidget(self.no_match_page)
        else:
            self.content_stack.setCurrentWidget(self.course_view)
            if preserve_course_id is not None:
                row = self.course_model.find_row_by_id(preserve_course_id)
                if row >= 0:
                    idx = self.course_model.index(row, 0)
                    self.course_view.setCurrentIndex(idx)
        self._sync_drawer()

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
        ):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
            combo.setToolTip(combo.currentText())
            combo.updateGeometry()
        self.sidebar.set_quick_view(QUICK_VIEW_ALL, emit=False)
        self.sidebar.set_media_label("", emit=False)
        self.clear_tag_selection()

    # ------------------------------------------------------------------
    # 右側詳細面板
    # ------------------------------------------------------------------

    def is_drawer_visible(self) -> bool:
        return not self.drawer.isHidden()

    def set_drawer_visible(self, visible: bool) -> None:
        if visible == self.is_drawer_visible():
            self._sync_drawer_toggle_widgets(visible)
            return
        if not visible:
            sizes = self.splitter.sizes()
            if len(sizes) == 3 and sizes[2] >= self.MIN_DRAWER_WIDTH:
                self._drawer_width = sizes[2]
            self.drawer.hide()
        else:
            self.drawer.show()
            sizes = self.splitter.sizes()
            if len(sizes) == 3:
                width = max(self.MIN_DRAWER_WIDTH, self._drawer_width)
                middle = max(self.content_stack.minimumWidth(), sizes[1] - width)
                self.splitter.setSizes([sizes[0], middle, width])
            self._sync_drawer()
        self._settings.drawer_visible = visible
        self._sync_drawer_toggle_widgets(visible)

    def _sync_drawer_toggle_widgets(self, visible: bool) -> None:
        for widget in (self.btn_toggle_drawer, self.act_toggle_drawer):
            widget.blockSignals(True)
            widget.setChecked(visible)
            widget.blockSignals(False)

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
        self.drawer.set_course(course)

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
        reply = QMessageBox.question(
            self,
            S.confirm_delete_title,
            S.confirm_delete_msg.format(title=course.title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._perform_delete_course(course)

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

    def _apply_toolbar_icons(self, colors: ThemeColors) -> None:
        self.welcome_icon.setPixmap(make_icon("library", colors.accent, 40).pixmap(40, 40))
        self._search_icon.setIcon(make_icon("scan", colors.text_secondary))
        self.btn_view_grid.setIcon(make_icon("grid", colors.text_secondary))
        self.btn_view_list.setIcon(make_icon("list", colors.text_secondary))
        self.btn_batch_check.setIcon(make_icon("checklist", colors.text_secondary))
        self.btn_copy_list.setIcon(make_icon("copy", colors.text_secondary))
        self.btn_backup.setIcon(make_icon("extract", colors.text_secondary))
        self.btn_settings.setIcon(make_icon("settings", colors.text_secondary))
        self.btn_toggle_drawer.setIcon(make_icon("panel", colors.text_secondary, 18))
        self.btn_add.setIcon(make_icon("add", colors.accent_fg))

    def set_view_mode(self, mode: ViewMode) -> None:
        self._settings.view_mode = mode.value
        is_grid = mode == ViewMode.GRID
        self.btn_view_grid.setChecked(is_grid)
        self.btn_view_list.setChecked(not is_grid)
        self.act_view_grid.setChecked(is_grid)
        self.act_view_list.setChecked(not is_grid)

        self.course_delegate.set_view_mode(mode)
        self._apply_list_view_mode(self.course_view, mode)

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
            view.setResizeMode(QListView.ResizeMode.Adjust)
            view.setMovement(QListView.Movement.Static)
            view.setUniformItemSizes(True)
            view.setSpacing(2)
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
    ) -> Course | None:
        initial_ownership = (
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
            parent=self,
        )
        if dlg.exec() != CourseFormDialog.DialogCode.Accepted or dlg.result_input is None:
            return None

        def _do_insert() -> Course:
            created = self.db.add_course(dlg.result_input)  # type: ignore[arg-type]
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

    def edit_course(self, course: Course) -> Course | None:
        fresh = self.db.get_course(course.id)
        if fresh is None:
            self.refresh_all()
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
            self._perform_delete_course(fresh)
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
        reply = QMessageBox.question(
            self,
            S.confirm_delete_title,
            S.confirm_delete_msg.format(title=course.title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._perform_delete_course(course)

    def _perform_delete_course(self, course: Course) -> None:
        def _do_delete() -> None:
            deleted = self.db.delete_course(course.id)
            if deleted is not None and deleted.image_filename:
                self.image_store.delete_image(deleted.image_filename)
                self.thumb_loader.invalidate(deleted.image_filename)
                self.drawer.invalidate_cover(deleted.image_filename)
            self.refresh_all()
            self.statusBar().showMessage(S.status_deleted.format(title=course.title), 4000)

        run_safely(self, self.paths.log_path, _do_delete)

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
            for c in self.db.list_courses(sort_order=self.get_current_sort_order()):
                if c.id in checked and c.id not in seen:
                    result.append(c)
                    seen.add(c.id)
        return result

    def _build_copy_image_mode_menu(self, parent_menu: QMenu) -> QMenu:
        """「複製時附上封面圖片」子選單：三選一，選擇會記住。"""
        menu = QMenu(S.copy_image_mode_menu, parent_menu)
        menu.setToolTipsVisible(True)
        group = QActionGroup(self)
        group.setExclusive(True)
        self.copy_image_mode_actions: dict[CopyImageMode, QAction] = {}
        current = self._settings.get_copy_image_mode()
        for mode, label, tip in (
            (CopyImageMode.NONE, S.copy_image_mode_none, S.copy_image_mode_none_tip),
            (CopyImageMode.EMBED, S.copy_image_mode_embed, S.copy_image_mode_embed_tip),
            (CopyImageMode.FILES, S.copy_image_mode_files, S.copy_image_mode_files_tip),
        ):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(mode == current)
            act.setToolTip(tip)
            act.triggered.connect(lambda _checked=False, m=mode: self.set_copy_image_mode(m))
            group.addAction(act)
            self.copy_image_mode_actions[mode] = act
        return menu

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
        self.batch_bar.set_count(count)
        self.btn_check_all_visible.setVisible(not has)
        if self.course_delegate is not None:
            self.course_delegate.set_check_mode(has)
            if hasattr(self, "course_view"):
                self.course_view.viewport().update()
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
                QMessageBox.information(
                    self,
                    S.folder_drive_offline_title,
                    drive_offline_message(folder, found.volume_label or course.archive_media_label),
                )
            else:
                QMessageBox.warning(
                    self, S.detail_folder_missing_title, S.detail_folder_missing_msg.format(path=folder)
                )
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
                self.action_open_settings()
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
            box = QMessageBox(QMessageBox.Icon.Information, S.rclone_remote_missing_title, S.rclone_remote_missing_msg, parent=self)
            btn_settings = box.addButton(S.rclone_missing_open_settings, QMessageBox.ButtonRole.AcceptRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() is btn_settings:
                self.action_open_settings()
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

    def reveal_course(self, course_id: int) -> None:
        """在主視窗選取指定課程；被篩選條件藏起來時先清除篩選。"""
        if self.db.get_course(course_id) is None:
            return
        if self.course_model.find_row_by_id(course_id) < 0:
            self.clear_all_filters()
            self.statusBar().showMessage(S.batch_check_not_found_in_view, 3000)
        self.show_course_in_drawer(course_id)
        row = self.course_model.find_row_by_id(course_id)
        if row >= 0:
            self.course_view.scrollTo(self.course_model.index(row, 0))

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
        answer = QMessageBox.question(
            self,
            S.upload_quit_title,
            S.upload_quit_msg.format(count=pending),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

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
            text, ok = QInputDialog.getText(
                self,
                S.batch_tags_title,
                S.batch_tags_prompt.format(count=len(ids)),
            )
            if not ok:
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

    def action_batch_delete(self, *, confirm: bool = True) -> int:
        ids = self._checked_id_list()
        if not ids:
            return 0
        if confirm:
            reply = QMessageBox.question(
                self,
                S.batch_delete_title,
                S.batch_delete_msg.format(count=len(ids)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return 0

        def _do() -> int:
            create_auto_safety_backup(
                self.db,
                self.image_store,
                self.paths.backups_dir,
                reason="before-batch-delete",
                version_tag=__version__,
            )
            deleted_count = 0
            for course_id in ids:
                deleted = self.db.delete_course(course_id)
                if deleted is None:
                    continue
                deleted_count += 1
                if deleted.image_filename:
                    self.image_store.delete_image(deleted.image_filename)
                    self.thumb_loader.invalidate(deleted.image_filename)
                    self.drawer.invalidate_cover(deleted.image_filename)
            self.course_model.clear_checked()
            self.refresh_all()
            self.statusBar().showMessage(S.status_batch_deleted.format(count=deleted_count), 4000)
            return deleted_count

        return run_safely(self, self.paths.log_path, _do) or 0

    def action_open_copy_select_dialog(self, *, exec_dialog: bool = True):
        """開啟挑課勾選視窗；候選為全部課程（依目前排序），預先帶入主畫面已勾選。"""
        from courseshelf.ui.copy_select_dialog import CopySelectDialog

        all_courses = self.db.list_courses(sort_order=self.get_current_sort_order())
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
            QMessageBox.information(
                self,
                S.export_success_title,
                S.export_success_msg.format(count=count, path=str(target)),
            )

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
            confirm = QMessageBox.warning(
                self,
                S.import_replace_confirm_title,
                S.import_replace_confirm_msg.format(current_count=current_total),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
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
            QMessageBox.information(self, S.import_success_title, msg)

        run_safely(self, self.paths.log_path, _do_import)

    def action_open_settings(self) -> None:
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
            parent=self,
        )
        dlg.exec()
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
                reply = QMessageBox.warning(
                    self,
                    S.update_check_failed_title,
                    S.update_check_failed_msg.format(error=result.error_message),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl(GITHUB_RELEASES_PAGE_URL))
            return

        if result.has_update:
            self._latest_update_result = result
            self.update_banner_label.setText(
                S.update_banner_text.format(
                    latest=result.latest_version,
                    current=result.current_version,
                )
            )
            if manual:
                self.update_banner.setVisible(True)
                self.open_update_dialog(result)
            elif result.latest_version != self._settings.skipped_update_version:
                self.update_banner.setVisible(True)
        else:
            self.update_banner.setVisible(False)
            if manual:
                QMessageBox.information(
                    self,
                    S.update_up_to_date_title,
                    S.update_up_to_date_msg.format(version=__version__),
                )

    def _on_banner_view_update_clicked(self) -> None:
        if self._latest_update_result is not None:
            self.open_update_dialog(self._latest_update_result)

    def _on_banner_skip_update_clicked(self) -> None:
        if self._latest_update_result is not None:
            self._settings.skipped_update_version = self._latest_update_result.latest_version
            self._save_current_state()
        self.update_banner.setVisible(False)

    def open_update_dialog(self, result: UpdateCheckResult) -> bool:
        """開啟版本更新對話框；若使用者完成一鍵下載安裝，則自動備份、關閉資料庫並啟動安裝檔。"""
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
        return False

    def _apply_downloaded_installer_and_quit(self, installer_path: Path) -> None:
        """在啟動安裝精靈前先完整儲存狀態並關閉 SQLite 連線（WAL 完整落盤），確保更新後零資料遺失。"""
        self._save_current_state()
        self.thumb_loader.shutdown()
        self.db.close()
        self._installer_launch_fn(installer_path)
        self.close()

    def action_show_about(self) -> None:
        QMessageBox.about(
            self,
            S.about_title,
            S.about_body.format(version=__version__),
        )

    # ------------------------------------------------------------------
    # 事件回呼
    # ------------------------------------------------------------------

    def _on_search_text_changed(self, _text: str) -> None:
        self._search_timer.start()

    def _on_sort_changed(self) -> None:
        self._settings.sort_order = self.get_current_sort_order().value
        self.refresh_courses()

    def _on_quick_filter_changed(self) -> None:
        self.refresh_courses()

    def _on_tag_selection_changed(self) -> None:
        self.refresh_courses()

    def _on_nav_filter_changed(self, *_args) -> None:
        self.refresh_courses()

    def _on_thumbnail_ready(self, image_filename: str) -> None:
        self.course_model.notify_thumbnail_loaded(image_filename)

    def _on_theme_colors_changed(self, colors: ThemeColors) -> None:
        self.course_delegate.set_colors(colors)
        self.course_view.viewport().update()
        self.sidebar.set_colors(colors)
        self.drawer.set_colors(colors)
        self._apply_toolbar_icons(colors)

    def _on_course_double_clicked(self, index: QModelIndex) -> None:
        """按兩下＝編輯（單擊只會在右側面板顯示詳細資料）。"""
        course = self.course_model.course_at(index)
        if course is not None and course.id is not None:
            self._edit_course_by_id(int(course.id))

    def _on_course_context_menu(self, pos: QPoint) -> None:
        index = self.course_view.indexAt(pos)
        if not index.isValid():
            return
        course = self.course_model.course_at(index)
        if course is None:
            return

        menu = QMenu(self)
        is_checked = self.course_model.is_checked(course.id)
        act_toggle_check = menu.addAction(
            S.context_uncheck_course if is_checked else S.context_check_course
        )
        menu.addSeparator()
        act_detail = menu.addAction(S.context_open_detail)
        act_open_url = menu.addAction(S.context_open_url)
        act_open_url.setEnabled(is_safe_https_url(course.url))

        act_open_cloud = menu.addAction(S.context_open_cloud)
        act_open_cloud.setEnabled(is_safe_https_url(course.cloud_url))

        act_open_folder = menu.addAction(S.context_open_local_folder)
        act_open_folder.setEnabled(bool(course.local_folder.strip()))
        folder_actions: dict[QAction, str] = {}
        if course.local_folder.strip():
            folder_menu = menu.addMenu(S.context_folder_menu)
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

        act_copy_passcode = None
        if course.cloud_passcode.strip():
            act_copy_passcode = menu.addAction(
                S.context_copy_passcode.format(code=course.cloud_passcode.strip())
            )
        act_copy_archive = None
        if course.archive_password.strip():
            act_copy_archive = menu.addAction(S.context_copy_archive_pwd)

        act_copy_single_url = menu.addAction(S.context_copy_single_url_title)
        act_copy_single_cloud = menu.addAction(S.context_copy_single_cloud_title)

        menu.addSeparator()

        watch_menu = menu.addMenu(S.context_mark_watch)
        watch_actions: dict[QAction, str] = {}
        for val, label in watch_status_options():
            a = watch_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(course.watch_status == val)
            watch_actions[a] = val

        dl_menu = menu.addMenu(S.context_mark_download)
        dl_actions: dict[QAction, str] = {}
        for val, label in download_status_options():
            a = dl_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(course.download_status == val)
            dl_actions[a] = val

        menu.addSeparator()
        act_purchase = menu.addAction(S.action_mark_purchased) if course.is_wishlist else None
        act_edit = menu.addAction(S.context_edit)
        act_del = menu.addAction(S.context_delete)

        chosen = menu.exec(self.course_view.viewport().mapToGlobal(pos))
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

        # 2. 檢視模式
        self.set_view_mode(self._settings.get_view_mode())

        # 3. 三欄寬度（舊版只有左右兩欄）與面板／導覽收合狀態
        saved = self._settings.splitter_sizes or []
        if len(saved) in (2, 3):
            sidebar_w = max(self.sidebar.minimumWidth(), int(saved[0]))
            if len(saved) == 3 and saved[2] >= self.MIN_DRAWER_WIDTH:
                self._drawer_width = int(saved[2])
            middle = max(self.content_stack.minimumWidth(), int(saved[1]) - (self._drawer_width if len(saved) == 2 else 0))
            self.splitter.setSizes([sidebar_w, middle, self._drawer_width])
        self.sidebar.set_collapsed_sections(self._settings.collapsed_nav_sections)
        self.set_drawer_visible(self._settings.drawer_visible)

        # 4. 視窗大小與位置（含螢幕邊界安全檢查）
        if self._settings.window_geometry_b64:
            try:
                raw_bytes = base64.b64decode(self._settings.window_geometry_b64.encode("ascii"))
                self.restoreGeometry(QByteArray(raw_bytes))
                self._ensure_on_visible_screen()
            except Exception:
                pass
        if self._settings.window_maximized:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _fit_screen(self, avail, width: int, height: int) -> None:
        # 以邏輯像素預留原生標題列、邊框，縮放較高時放寬最小高度。
        usable_height = max(420, avail.height() - 64)
        self.setMinimumSize(920, min(600, usable_height))
        self.resize(min(width, avail.width() - 16), min(height, usable_height))

    def _ensure_on_visible_screen(self) -> None:
        if self.isMaximized():
            return
        frame = self.frameGeometry()
        screen = QGuiApplication.screenAt(frame.center()) or self.screen()
        avail = screen.availableGeometry()
        if not avail.intersects(frame):
            self._fit_screen(avail, 1180, 760)
            self.move(avail.center() - self.rect().center())
        else:
            self._fit_screen(avail, self.width(), self.height())
            self.move(
                max(avail.left(), min(self.x(), avail.right() + 1 - self.width() - 16)),
                max(avail.top(), min(self.y(), avail.bottom() + 1 - self.height() - 48)),
            )

    def _save_current_state(self) -> None:
        self._settings.theme_mode = self.theme_manager.mode.value
        self._settings.view_mode = (
            ViewMode.GRID.value if self.btn_view_grid.isChecked() else ViewMode.LIST.value
        )
        self._settings.sort_order = self.get_current_sort_order().value
        self._settings.window_maximized = self.isMaximized()
        if not self.isMaximized():
            geom_bytes = bytes(self.saveGeometry())
            self._settings.window_geometry_b64 = base64.b64encode(geom_bytes).decode("ascii")
        sizes = self.splitter.sizes()
        if self.is_drawer_visible() and len(sizes) == 3 and sizes[2] >= self.MIN_DRAWER_WIDTH:
            self._drawer_width = sizes[2]
        self._settings.splitter_sizes = [sizes[0], sizes[1], self._drawer_width]
        self._settings.drawer_visible = self.is_drawer_visible()
        self._settings.collapsed_nav_sections = self.sidebar.collapsed_sections()
        try:
            self.settings_store.save(self._settings)
        except OSError:
            pass

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.upload_manager.is_busy():
            if not self._confirm_quit_during_upload():
                event.ignore()
                return
            self.upload_manager.kill_now()
        if self._batch_check_dialog is not None:
            self._batch_check_dialog.close()
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.cancel()
            self._scan_worker.wait(3000)
        if self._update_thread is not None and self._update_thread.isRunning():
            try:
                self._update_thread.check_finished.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._update_thread.wait(1200)
        self._save_current_state()
        self.thumb_loader.shutdown()
        self.db.close()
        super().closeEvent(event)
