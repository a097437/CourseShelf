"""新增／編輯課程對話框（含網頁自動辨識標題／繪師／封面與 Edge 截圖、價格幣別、百度／Google 雲端與本機資料夾管理）。"""

from __future__ import annotations

from functools import partial
import os
from typing import Callable

from PySide6.QtCore import QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QDoubleValidator, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QTextEdit, QVBoxLayout, QWidget

from courseshelf.db import CourseDatabase, utc_now_iso
from courseshelf.i18n import S
from courseshelf.image_ocr import recognize_course_info_from_image_bytes
from courseshelf.image_store import ImageStore
from courseshelf.models import (
    Course,
    CourseInput,
    CourseSnapshot,
    CurrencyCode,
    DownloadStatus,
    ImageOcrResult,
    IntegrityStatus,
    Ownership,
    SubtitleType,
    WatchStatus,
    WebPageMetadata,
    format_iso_to_local,
)
from courseshelf.ui.category_pages import CategoryPages
from courseshelf.ui.fluent import (
    ButtonStyle,
    Notice,
    Role,
    button,
    check,
    combo,
    completer,
    label,
    line_edit,
    text_box,
)
from courseshelf.ui.form_widgets import FormCard, OptionalDateField, ResourceTable, half, hbox, vbox
from courseshelf.ui.image_drop import ImagePickerWidget, extract_clipboard_image_bytes
from courseshelf.ui.messages import confirm, inform
from courseshelf.ui.star_rating import StarRating
from courseshelf.ui.tag_input import CommaTagLineEdit
from courseshelf.ui.theme import Tone
from courseshelf.ui.work_dialog import MARGIN, WorkDialog
from courseshelf.url_parser import (
    looks_like_url,
    parse_cloud_share_text,
    parse_course_url,
)
from courseshelf.web_fetcher import fetch_course_outline, fetch_course_web_info

SIDE_WIDTH = 240  # 左邊的封面與分類

WebFetcherFn = Callable[..., WebPageMetadata]
ImageOcrFn = Callable[..., ImageOcrResult]
OutlineFetcherFn = Callable[[str], CourseSnapshot]

# 保留尚未結束的背景抓取／OCR 執行緒參考，避免對話框提前關閉時觸發 Qt 銷毀執行中 QThread 例外
_RUNNING_FETCH_THREADS: set[QThread] = set()


class _WebFetchThread(QThread):
    """背景抓取課程網頁標題、繪師與封面／網頁截圖的執行緒。"""

    fetch_completed = Signal(int, bool, object)

    def __init__(
        self,
        request_id: int,
        url: str,
        *,
        force_screenshot: bool,
        fetcher_fn: WebFetcherFn,
    ) -> None:
        super().__init__(None)
        self._request_id = request_id
        self._url = url
        self._force_screenshot = force_screenshot
        self._fetcher_fn = fetcher_fn

    def run(self) -> None:
        try:
            meta = self._fetcher_fn(self._url, force_screenshot=self._force_screenshot)
        except Exception as exc:  # pragma: no cover
            meta = WebPageMetadata(url=self._url, error_message=str(exc))
        self.fetch_completed.emit(self._request_id, self._force_screenshot, meta)


class _OutlineFetchThread(QThread):
    """背景重新擷取課程介紹與大綱的執行緒。"""

    fetch_completed = Signal(int, object)

    def __init__(self, request_id: int, url: str, *, fetcher_fn: OutlineFetcherFn) -> None:
        super().__init__(None)
        self._request_id = request_id
        self._url = url
        self._fetcher_fn = fetcher_fn

    def run(self) -> None:
        try:
            snapshot = self._fetcher_fn(self._url)
        except Exception:  # 擷取失敗就當成沒找到，不可中斷編輯
            snapshot = CourseSnapshot()
        self.fetch_completed.emit(self._request_id, snapshot)


class _ImageOcrThread(QThread):
    """背景離線辨識封面圖片中文字資訊的執行緒。"""

    ocr_completed = Signal(int, object)

    def __init__(
        self,
        request_id: int,
        image_bytes: bytes,
        *,
        ocr_fn: ImageOcrFn,
    ) -> None:
        super().__init__(None)
        self._request_id = request_id
        self._image_bytes = image_bytes
        self._ocr_fn = ocr_fn

    def run(self) -> None:
        try:
            res = self._ocr_fn(self._image_bytes)
        except Exception as exc:  # pragma: no cover
            res = ImageOcrResult(error_message=str(exc))
        self.ocr_completed.emit(self._request_id, res)


def download_status_options() -> list[tuple[str, str]]:
    return [
        (DownloadStatus.NOT_DOWNLOADED.value, S.dl_not_downloaded),
        (DownloadStatus.DOWNLOADING.value, S.dl_downloading),
        (DownloadStatus.PENDING_EXTRACT.value, S.dl_pending_extract),
        (DownloadStatus.PENDING_UPLOAD.value, S.dl_pending_upload),
        (DownloadStatus.UPLOADED_CLOUD.value, S.dl_uploaded_cloud),
        (DownloadStatus.ARCHIVED_HDD.value, S.dl_archived_hdd),
        (DownloadStatus.DUAL_BACKUP.value, S.dl_dual_backup),
    ]


def watch_status_options() -> list[tuple[str, str]]:
    return [
        (WatchStatus.UNWATCHED.value, S.watch_unwatched),
        (WatchStatus.WATCHING.value, S.watch_watching),
        (WatchStatus.COMPLETED.value, S.watch_completed),
    ]


def subtitle_type_options() -> list[tuple[str, str]]:
    return [
        (SubtitleType.UNSET.value, S.sub_unset),
        (SubtitleType.ZH_TW.value, S.sub_zh_tw),
        (SubtitleType.ZH_CN.value, S.sub_zh_cn),
        (SubtitleType.MACHINE_ZH.value, S.sub_machine_zh),
        (SubtitleType.FOREIGN.value, S.sub_foreign),
        (SubtitleType.NONE.value, S.sub_none),
    ]


def integrity_status_options() -> list[tuple[str, str]]:
    return [
        (IntegrityStatus.UNKNOWN.value, S.integrity_unknown),
        (IntegrityStatus.VERIFIED.value, S.integrity_verified),
        (IntegrityStatus.ONGOING.value, S.integrity_ongoing),
        (IntegrityStatus.DEFECTIVE.value, S.integrity_defective),
    ]


def ownership_options() -> list[tuple[str, str]]:
    return [
        (Ownership.OWNED.value, S.ownership_owned),
        (Ownership.WISHLIST.value, S.ownership_wishlist),
    ]


def currency_options() -> list[tuple[str, str]]:
    return [
        (CurrencyCode.TWD.value, "TWD (NT$)"),
        (CurrencyCode.CNY.value, "CNY (CN¥)"),
        (CurrencyCode.USD.value, "USD (US$)"),
        (CurrencyCode.JPY.value, "JPY (JP¥)"),
        (CurrencyCode.KRW.value, "KRW (₩)"),
    ]


def _options_combo(parent: QWidget, options: list[tuple[str, str]], name: str) -> QComboBox:
    """`options` 是（儲存值, 顯示文字）。"""
    box = combo(parent, [(text, value) for value, text in options])
    box.setAccessibleName(name.rstrip("：: "))
    return box


class CourseFormDialog(WorkDialog):
    """新增或編輯單門課程的對話框。"""

    help_topic = "add"
    AUTO_FETCH_DEBOUNCE_MS = 450
    PAGE_BASIC = "basic"
    PAGE_FILES = "files"
    PAGE_PURCHASE = "purchase"
    PAGE_NOTES = "notes"

    def __init__(
        self,
        db: CourseDatabase,
        image_store: ImageStore,
        *,
        course: Course | None = None,
        initial_url: str = "",
        initial_cloud_text: str = "",
        initial_image_bytes: bytes | None = None,
        web_fetcher_fn: WebFetcherFn | None = None,
        image_ocr_fn: ImageOcrFn | None = None,
        outline_fetcher_fn: OutlineFetcherFn | None = None,
        auto_fetch_web: bool | None = None,
        initial_ownership: str = Ownership.OWNED.value,
        page_html: str = "",
        parent=None,
    ) -> None:
        super().__init__(S.form_edit_title if course is not None else S.form_add_title, parent)
        self._db = db
        self._initial_ownership = initial_ownership
        self._opened_page = (initial_url, page_html)  # 「找課程」已經打開的網頁，不必再下載一次
        self._image_store = image_store
        self._editing_course = course
        self._web_fetcher_fn: WebFetcherFn = web_fetcher_fn or fetch_course_web_info
        self._image_ocr_fn: ImageOcrFn = image_ocr_fn or recognize_course_info_from_image_bytes
        self._outline_fetcher_fn: OutlineFetcherFn = outline_fetcher_fn or fetch_course_outline

        if auto_fetch_web is None:
            env_disabled = os.environ.get("COURSESHELF_DISABLE_AUTO_WEB_FETCH", "").strip() == "1"
            self._auto_fetch_enabled = not env_disabled
        else:
            self._auto_fetch_enabled = auto_fetch_web

        self._last_auto_instructor: str = ""
        self._last_auto_title: str = ""
        self._last_auto_tags: list[str] = []
        self._last_auto_subtitle: str = ""
        self._image_is_auto_fetched: bool = False
        self._last_fetched_url: str = ""
        self._active_fetch_id: int = 0
        self._active_ocr_id: int = 0
        self._active_outline_id: int = 0
        # 開啟視窗時資料庫裡的快照，以及目前文字的來源；儲存時用來判斷有沒有改過
        self._saved_snapshot = db.get_course_snapshot(course.id) if course is not None else CourseSnapshot()
        self._outline_source = self._saved_snapshot
        self._web_status_text: str = ""
        self._cloud_hint_text: str = ""
        self._suppress_cloud_signal: bool = False
        self._closed: bool = False

        self._result_input: CourseInput | None = None
        self._deleted_old_image: str = ""
        self._delete_requested: bool = False

        self._auto_fetch_timer = QTimer(self)
        self._auto_fetch_timer.setSingleShot(True)
        self._auto_fetch_timer.setInterval(self.AUTO_FETCH_DEBOUNCE_MS)
        self._auto_fetch_timer.timeout.connect(self._trigger_auto_fetch_for_current_url)

        usable_height = max(400, self.screen().availableGeometry().height() - 64)
        self.setMinimumHeight(min(520, usable_height))
        self.fit_to_screen(QSize(940, 660))
        self.setAcceptDrops(True)

        self._build_ui()
        self._populate_initial_state(
            course=course,
            initial_url=initial_url,
            initial_cloud_text=initial_cloud_text,
            initial_image_bytes=initial_image_bytes,
        )
        self._opened_with = self._edits()

    @property
    def result_input(self) -> CourseInput | None:
        return self._result_input

    @property
    def deleted_old_image(self) -> str:
        return self._deleted_old_image

    @property
    def delete_requested(self) -> bool:
        return self._delete_requested

    def reject(self) -> None:
        """取消、Esc 與右上角的關閉都會到這裡；改過的內容分散在四頁，先問過再放棄。"""
        if self._edits() != self._opened_with and not confirm(
            self, S.form_discard_title, S.form_discard_msg, S.form_discard_action, cancel=S.form_discard_cancel
        ):
            return
        super().reject()

    def done(self, result: int) -> None:
        self._closed = True
        self._auto_fetch_timer.stop()
        super().done(result)

    def _build_ui(self) -> None:
        """左邊固定顯示封面與分類，右邊一次只顯示一頁；新增課程時要填的都在第一頁。"""
        self.pages = CategoryPages(self, S.form_nav_name)
        self.nav = self.pages.nav
        cards = [
            *self._build_basic_page(),
            self._build_files_page(),
            self._build_purchase_page(),
            self._build_notes_page(),
        ]
        FormCard.align(*cards)

        side = vbox(self._build_image_picker(), spacing=16)
        self.nav.setFixedWidth(SIDE_WIDTH)
        side.addWidget(self.nav)
        side.addStretch(1)
        # 雲端連結和課程網址都可能重複，放在分類外面，切到哪一頁都看得到
        self.dup_notice = Notice(self, Tone.CAUTION)
        notice_row = hbox((self.dup_notice, 1))
        notice_row.setContentsMargins(16, 0, MARGIN, 0)
        main = QVBoxLayout()
        main.setSpacing(12)
        main.addLayout(notice_row)
        main.addWidget(self.pages, 1)

        columns = QHBoxLayout()
        columns.setSpacing(4)
        columns.addLayout(side)
        columns.addLayout(main, 1)
        self.body.setContentsMargins(MARGIN, 16, 0, 0)
        self.body.addLayout(columns)
        # 英文的欄位名稱較長：視窗加寬到不會切到欄位，但不超過螢幕
        needed = MARGIN + SIDE_WIDTH + columns.spacing() + self.pages.content_width()
        if needed > self.width():
            self.fit_to_screen(QSize(needed, self.height()))
        self.setMinimumWidth(min(needed, self.width()))
        self.pages.show_page(self.PAGE_BASIC)

        if self._editing_course is not None:
            self.btn_delete = button(S.form_btn_delete, self, icon="trash", on_click=self._on_delete_clicked)
            self.add_side_action(self.btn_delete)
        self.btn_cancel = button(S.form_btn_cancel, self, on_click=self.reject)
        self.btn_save = button(S.form_btn_save, self, style=ButtonStyle.Accent, on_click=self._on_save_clicked)
        self.add_action(self.btn_cancel)
        self.add_action(self.btn_save, default=True)

        # 事件綁定
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.cloud_url_edit.textChanged.connect(self._on_cloud_url_changed)
        self.instructor_edit.textChanged.connect(self._sync_placeholder_preview)
        self.title_edit.textChanged.connect(self._sync_placeholder_preview)
        self.title_edit.textChanged.connect(lambda: self._show_title_error(""))
        for edit in (self.url_edit, self.cloud_url_edit, self.archive_url_edit, self.local_folder_edit):
            edit.textChanged.connect(edit.setToolTip)  # 太長時看得到完整內容

        paste_img_shortcut = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste_img_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        paste_img_shortcut.activated.connect(self._on_window_paste_shortcut)

    def _page_card(self, page: QWidget, title: str = "") -> FormCard:
        card = FormCard(page, title)
        page.layout().addWidget(card)
        return card

    def _build_basic_page(self) -> tuple[FormCard, FormCard]:
        page = self.pages.add_page(self.PAGE_BASIC, S.form_section_basic, "info")
        card = self._page_card(page)

        # 課程網址＋自動辨識按鈕＋狀態與重複提醒
        self.url_edit = line_edit(card, placeholder=S.form_url_placeholder, clear=True)
        self.url_edit.setAccessibleName(S.form_url_label.rstrip("：: "))
        self.btn_fetch_web = button(
            S.form_btn_fetch_web, card, on_click=lambda: self.start_web_fetch(force_screenshot=False)
        )
        self.url_info_label = label("", card, Role.Caption, secondary=True, wrap=True)
        self.url_info_label.hide()
        url_box = vbox(self.url_info_label)
        url_box.insertLayout(0, hbox((self.url_edit, 1), self.btn_fetch_web))
        card.row(S.form_url_label, url_box)

        self.title_edit = line_edit(card, placeholder=S.form_title_placeholder)
        self.title_error = Notice(card, Tone.CRITICAL)
        card.row(S.form_title_label, vbox(self.title_edit, self.title_error))
        self.title_edit.setAccessibleName(S.form_title_label.rstrip("：: "))

        self.instructor_edit = line_edit(card, placeholder=S.form_instructor_placeholder)
        instructors = self._db.list_all_instructors()
        if instructors:
            self.instructor_edit.setCompleter(completer(instructors, self.instructor_edit))
        card.row(S.form_instructor_label, self.instructor_edit)

        self.price_edit = line_edit(card, placeholder=S.form_price_placeholder)
        self.price_edit.setAccessibleName(S.form_price_label.rstrip("：: "))
        price_validator = QDoubleValidator(0.0, 99999999.0, 2, self.price_edit)
        price_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.price_edit.setValidator(price_validator)
        self.currency_combo = _options_combo(card, currency_options(), S.form_currency_name)
        card.row(S.form_price_label, hbox((self.price_edit, 1), self.currency_combo))

        self.tags_edit = CommaTagLineEdit(self._db.list_all_tag_names(), card)
        self.tags_edit.setPlaceholderText(S.form_tags_placeholder)
        card.row(S.form_tags_label, self.tags_edit)
        page.layout().addSpacing(6)
        cloud = self._build_cloud_card(page)
        page.layout().addStretch(1)
        return card, cloud

    def _build_cloud_card(self, page: QWidget) -> FormCard:
        card = self._page_card(page, S.form_section_cloud)
        # 雲端連結（百度網盤／Google Drive 分享文自動拆解）
        self.cloud_url_edit = line_edit(card, placeholder=S.form_cloud_url_placeholder, clear=True)
        self.cloud_url_edit.setAccessibleName(S.form_cloud_url_label.rstrip("：: "))
        self.cloud_info_label = label("", card, Role.Caption, secondary=True, wrap=True)
        self.cloud_info_label.hide()
        card.row(S.form_cloud_url_label, vbox(self.cloud_url_edit, self.cloud_info_label))

        self.cloud_passcode_edit = line_edit(card, placeholder=S.form_cloud_passcode_placeholder)
        self.cloud_passcode_edit.setAccessibleName(S.form_cloud_passcode_label.rstrip("：: "))
        self.archive_password_edit = line_edit(card, placeholder=S.form_archive_pwd_placeholder)
        self.archive_password_edit.setAccessibleName(S.form_archive_pwd_label.rstrip("：: "))
        card.row(S.form_cloud_passcode_label, half(self.cloud_passcode_edit))
        card.row(S.form_archive_pwd_label, self.archive_password_edit)

        self.expires_field = OptionalDateField(card)
        card.row(S.form_expires_label, half(self.expires_field))
        return card

    def _build_files_page(self) -> FormCard:
        page = self.pages.add_page(self.PAGE_FILES, S.form_section_files, "drive")
        card = self._page_card(page)

        self.local_folder_edit = line_edit(card, placeholder=S.form_local_folder_placeholder, clear=True)
        self.local_folder_edit.setAccessibleName(S.form_local_folder_label.rstrip("：: "))
        self.btn_browse_folder = button(
            S.form_btn_browse_folder, card, icon="folder", on_click=self._on_browse_folder
        )
        card.row(S.form_local_folder_label, hbox((self.local_folder_edit, 1), self.btn_browse_folder))

        labels = [("", None), *((tc.name, None) for tc in self._db.list_media_label_counts())]
        self.media_label_combo = combo(card, labels, editable=True, placeholder=S.form_media_placeholder)
        self.media_label_combo.setAccessibleName(S.form_media_label.rstrip("：: "))
        card.row(S.form_media_label, half(self.media_label_combo))

        # 個人歸檔連結（與賣家來源分開）
        self.archive_url_edit = line_edit(card, placeholder=S.form_archive_url_placeholder, clear=True)
        card.row(S.form_archive_url_label, self.archive_url_edit)

        # 額外資源（筆刷包、字幕補丁、第二個分享連結…）
        self.resource_table = ResourceTable(card)
        hint = label(S.form_resources_hint, card, Role.Caption, secondary=True, wrap=True)
        card.row(S.form_resources_label, vbox(self.resource_table, hint))
        page.layout().addStretch(1)
        return card

    def _build_purchase_page(self) -> FormCard:
        page = self.pages.add_page(self.PAGE_PURCHASE, S.form_section_purchase, "checklist")
        card = self._page_card(page)

        self.ownership_combo = _options_combo(card, ownership_options(), S.form_ownership_label)
        card.row(S.form_ownership_label, half(self.ownership_combo))

        self.channel_edit = line_edit(card, placeholder=S.form_channel_placeholder)
        channels = self._db.list_purchase_channels()
        if channels:
            self.channel_edit.setCompleter(completer(channels, self.channel_edit))
        card.row(S.form_channel_label, self.channel_edit)

        self.purchase_date_field = OptionalDateField(card)
        card.row(S.form_purchase_date_label, half(self.purchase_date_field))

        self.download_status_combo = _options_combo(card, download_status_options(), S.filter_download_name)
        self.watch_status_combo = _options_combo(card, watch_status_options(), S.filter_watch_name)
        card.row(S.form_status_row_label, hbox((self.download_status_combo, 1), (self.watch_status_combo, 1)))

        self.integrity_combo = _options_combo(card, integrity_status_options(), S.form_integrity_label)
        card.row(S.form_integrity_label, half(self.integrity_combo))

        self.subtitle_combo = _options_combo(card, subtitle_type_options(), S.filter_attr_name)
        self.chk_has_assets = check(S.attr_has_assets_full, card)
        attributes = vbox(self.chk_has_assets)
        attributes.insertLayout(0, half(self.subtitle_combo))
        card.row(S.form_attr_row_label, attributes)

        self.rating = StarRating(card, self._editing_course.rating if self._editing_course else 0)
        card.row(S.form_rating_label, hbox(self.rating))
        page.layout().addStretch(1)
        return card

    def _build_image_picker(self) -> ImagePickerWidget:
        """課程封面，附「擷取網頁截圖」與「辨識圖片文字」。"""
        self.image_picker = ImagePickerWidget(
            self._image_store,
            existing_filename=self._editing_course.image_filename if self._editing_course else "",
            enable_web_screenshot=True,
            enable_image_ocr=True,
            parent=self,
        )
        self.image_picker.setFixedWidth(SIDE_WIDTH)
        self.image_picker.setAccessibleName(S.form_image_label.rstrip("：: "))
        self.image_picker.screenshot_requested.connect(lambda: self.start_web_fetch(force_screenshot=True))
        self.image_picker.ocr_requested.connect(self.start_image_ocr)
        self.image_picker.user_image_loaded.connect(self._on_user_image_loaded)
        return self.image_picker

    def _build_notes_page(self) -> FormCard:
        page = self.pages.add_page(self.PAGE_NOTES, S.form_section_notes, "edit")
        card = self._page_card(page)
        self.notes_edit = text_box(card, S.form_notes_placeholder, lines=(3, 6))
        card.row(S.form_notes_label, self.notes_edit)

        self.description_edit = text_box(card, S.form_description_placeholder, lines=(3, 6))
        card.row(S.form_description_label, self.description_edit)
        self.syllabus_edit = text_box(card, S.form_syllabus_placeholder, lines=(4, 10))
        self.btn_fetch_outline = button(
            S.form_btn_fetch_outline, card, tip=S.form_btn_fetch_outline_tip, on_click=self.start_outline_fetch
        )
        self.outline_status = label(S.outline_hint, card, Role.Caption, secondary=True, wrap=True)
        below = vbox(self.syllabus_edit, self.outline_status)
        below.insertLayout(1, hbox(self.btn_fetch_outline))
        card.row(S.form_syllabus_label, below)
        self.syllabus_edit.setAccessibleName(S.form_syllabus_label.rstrip("：: "))
        self.description_edit.setPlainText(self._saved_snapshot.description)
        self.syllabus_edit.setPlainText(self._saved_snapshot.syllabus)
        if self._saved_snapshot.captured_at:
            date_text = format_iso_to_local(self._saved_snapshot.captured_at)[:10]
            self.outline_status.setText(S.outline_captured_at.format(date=date_text))
        page.layout().addStretch(1)
        return card

    @staticmethod
    def _select_combo_data(combo: QComboBox, value: str) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _populate_initial_state(
        self,
        *,
        course: Course | None,
        initial_url: str,
        initial_cloud_text: str,
        initial_image_bytes: bytes | None,
    ) -> None:
        if course is not None:
            self.instructor_edit.setText(course.instructor)
            self.title_edit.setText(course.title)
            if course.price_amount is not None:
                if float(course.price_amount).is_integer():
                    self.price_edit.setText(str(int(course.price_amount)))
                else:
                    self.price_edit.setText(f"{course.price_amount:.2f}".rstrip("0").rstrip("."))
            self._select_combo_data(self.currency_combo, course.price_currency)
            self.tags_edit.set_tags(course.tags)
            self._suppress_cloud_signal = True
            self.cloud_url_edit.setText(course.cloud_url)
            self._suppress_cloud_signal = False
            self.cloud_passcode_edit.setText(course.cloud_passcode)
            self.archive_password_edit.setText(course.archive_password)
            self._select_combo_data(self.download_status_combo, course.download_status)
            self._select_combo_data(self.watch_status_combo, course.watch_status)
            self._select_combo_data(self.subtitle_combo, course.subtitle_type)
            self.chk_has_assets.setChecked(bool(course.has_assets))
            self.local_folder_edit.setText(course.local_folder)
            self.notes_edit.setPlainText(course.notes)
            self.archive_url_edit.setText(course.archive_url)
            self.expires_field.set_iso(course.source_expires_on)
            self.resource_table.set_resources(course.resources)
            self.media_label_combo.setCurrentText(course.archive_media_label)
            self._select_combo_data(self.ownership_combo, course.ownership)
            self.channel_edit.setText(course.purchase_channel)
            self.purchase_date_field.set_iso(course.purchase_date)
            self._select_combo_data(self.integrity_combo, course.integrity_status)
            self._last_fetched_url = course.url.strip()
            self.url_edit.setText(course.url)
            self._refresh_duplicate_banner()
        else:
            self._select_combo_data(self.ownership_combo, self._initial_ownership)
            if initial_url:
                self.url_edit.setText(initial_url)
                if self._auto_fetch_enabled and looks_like_url(initial_url):
                    self._auto_fetch_timer.stop()
                    QTimer.singleShot(0, self, lambda: self.start_web_fetch(force_screenshot=False))
            if initial_cloud_text:
                self.cloud_url_edit.setText(initial_cloud_text)
            if initial_image_bytes is not None:
                self.image_picker.load_from_bytes(initial_image_bytes, hint_name="clipboard.png")
                if self._auto_fetch_enabled and not initial_url:
                    QTimer.singleShot(0, self, self.start_image_ocr)

        self._sync_placeholder_preview()
        for edit in self.findChildren(QLineEdit):
            edit.setCursorPosition(0)  # 網址和路徑太長時，從開頭顯示
        # 編輯時不要停在文字欄位：打開就被全選，不小心按到鍵會蓋掉名稱
        (self.nav if self.title_edit.text().strip() else self.title_edit).setFocus()

    def _on_browse_folder(self) -> None:
        start_dir = self.local_folder_edit.text().strip()
        selected = QFileDialog.getExistingDirectory(self, S.form_btn_browse_folder, start_dir)
        if selected:
            self.local_folder_edit.setText(selected)
            # 若使用者剛綁定本機資料夾且狀態仍在下載前，自動切為「待解壓整理」
            if self.download_status_combo.currentData() in (
                DownloadStatus.NOT_DOWNLOADED.value,
                DownloadStatus.DOWNLOADING.value,
            ):
                self._select_combo_data(
                    self.download_status_combo, DownloadStatus.PENDING_EXTRACT.value
                )

    def _on_url_changed(self, raw_url: str) -> None:
        parsed = parse_course_url(raw_url)
        self._web_status_text = ""

        if parsed.is_coloso and parsed.guessed_instructor:
            current_inst = self.instructor_edit.text().strip()
            if not current_inst or current_inst == self._last_auto_instructor:
                self._last_auto_instructor = parsed.guessed_instructor
                self.instructor_edit.setText(parsed.guessed_instructor)

        self._refresh_url_info_label()
        self._refresh_duplicate_banner()

        # 新增模式貼上或輸入有效網址時，延遲觸發背景自動辨識（編輯既有課程僅手動按鈕觸發）
        cleaned = raw_url.strip()
        if (
            self._editing_course is None
            and self._auto_fetch_enabled
            and looks_like_url(cleaned)
            and cleaned != self._last_fetched_url
        ):
            self._auto_fetch_timer.start()
        else:
            self._auto_fetch_timer.stop()

    def _on_cloud_url_changed(self, raw_text: str) -> None:
        if self._suppress_cloud_signal:
            return
        parsed = parse_cloud_share_text(raw_text)
        self._cloud_hint_text = ""

        if parsed.cloud_url:
            changed_parts = False
            # 若貼入整段含中文說明／提取碼的文字，自動收斂為乾淨雲端連結並拆分密碼
            if parsed.cloud_url != raw_text.strip():
                self._suppress_cloud_signal = True
                try:
                    self.cloud_url_edit.setText(parsed.cloud_url)
                finally:
                    self._suppress_cloud_signal = False
                changed_parts = True

            if parsed.passcode and not self.cloud_passcode_edit.text().strip():
                self.cloud_passcode_edit.setText(parsed.passcode)
                changed_parts = True

            if parsed.archive_password and not self.archive_password_edit.text().strip():
                self.archive_password_edit.setText(parsed.archive_password)
                changed_parts = True

            if changed_parts or parsed.provider_label:
                if changed_parts:
                    self._cloud_hint_text = S.cloud_share_parsed_hint.format(
                        provider=parsed.provider_label or S.cloud_provider_generic
                    )
                else:
                    self._cloud_hint_text = S.cloud_share_source.format(provider=parsed.provider_label)

        if self._cloud_hint_text:
            self.cloud_info_label.setText(self._cloud_hint_text)
            self.cloud_info_label.show()
        else:
            self.cloud_info_label.clear()
            self.cloud_info_label.hide()

        self._refresh_duplicate_banner()

    def _refresh_url_info_label(self) -> None:
        raw_url = self.url_edit.text()
        parsed = parse_course_url(raw_url)
        info_parts: list[str] = []

        if parsed.is_coloso and parsed.guessed_instructor:
            info_parts.append(
                S.url_recognized_coloso_with_instructor.format(
                    site=parsed.site_label,
                    instructor=parsed.guessed_instructor,
                )
            )
        elif parsed.site_label:
            info_parts.append(S.url_recognized_site_only.format(site=parsed.site_label))

        if raw_url.strip() and not parsed.is_https:
            info_parts.append(S.url_non_https_hint)

        if self._web_status_text:
            info_parts.append(self._web_status_text)

        if info_parts:
            self.url_info_label.setText("  ".join(info_parts))
            self.url_info_label.show()
        else:
            self.url_info_label.clear()
            self.url_info_label.hide()

    def _refresh_duplicate_banner(self) -> None:
        exclude_id = self._editing_course.id if self._editing_course is not None else None
        raw_url = self.url_edit.text().strip()
        raw_cloud = self.cloud_url_edit.text().strip()

        url_dups = self._db.find_duplicates_by_url(raw_url, exclude_course_id=exclude_id) if raw_url else []
        cloud_dups = (
            self._db.find_duplicates_by_cloud_url(raw_cloud, exclude_course_id=exclude_id)
            if raw_cloud
            else []
        )

        lines: list[str] = []
        if url_dups:
            lines.append(S.duplicate_url_warning_header)
            for dup in url_dups:
                lines.append(self._format_dup_line(dup))

        seen_ids = {d.id for d in url_dups}
        unique_cloud_dups = [d for d in cloud_dups if d.id not in seen_ids]
        if unique_cloud_dups:
            lines.append(S.duplicate_cloud_warning_header)
            for dup in unique_cloud_dups:
                lines.append(self._format_dup_line(dup))

        self.dup_notice.setText("\n".join(lines))

    @staticmethod
    def _format_dup_line(dup: Course) -> str:
        if dup.instructor.strip():
            return S.duplicate_url_item.format(
                instructor=dup.instructor.strip(),
                title=dup.title,
            )
        return S.duplicate_url_item_no_instructor.format(title=dup.title)

    # ------------------------------------------------------------------
    # 背景網頁自動辨識與截圖
    # ------------------------------------------------------------------

    def _trigger_auto_fetch_for_current_url(self) -> None:
        cleaned = self.url_edit.text().strip()
        if looks_like_url(cleaned) and cleaned != self._last_fetched_url:
            self.start_web_fetch(force_screenshot=False)

    def start_web_fetch(self, *, force_screenshot: bool = False) -> None:
        url = self.url_edit.text().strip()
        if not looks_like_url(url):
            if force_screenshot:
                inform(self, S.app_title, S.url_non_https_hint)
            return

        self._active_fetch_id += 1
        req_id = self._active_fetch_id
        self._last_fetched_url = url
        page_html = self._opened_page[1] if url == self._opened_page[0] else ""

        self.btn_fetch_web.setEnabled(False)
        self.btn_fetch_web.setText(S.form_btn_fetch_web_busy)
        self.image_picker.set_screenshot_busy(True)
        self._web_status_text = (
            S.web_fetch_screenshot_loading if force_screenshot else S.web_fetch_loading
        )
        self._refresh_url_info_label()

        thread = _WebFetchThread(
            req_id,
            url,
            force_screenshot=force_screenshot,
            fetcher_fn=partial(self._web_fetcher_fn, page_html=page_html) if page_html else self._web_fetcher_fn,
        )
        _RUNNING_FETCH_THREADS.add(thread)
        thread.fetch_completed.connect(self._on_web_fetch_finished)
        thread.finished.connect(lambda t=thread: _RUNNING_FETCH_THREADS.discard(t))
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def _on_web_fetch_finished(
        self,
        request_id: int,
        force_screenshot: bool,
        meta: WebPageMetadata,
    ) -> None:
        if self._closed or request_id != self._active_fetch_id:
            return

        self.btn_fetch_web.setEnabled(True)
        self.btn_fetch_web.setText(S.form_btn_fetch_web)
        self.image_picker.set_screenshot_busy(False)

        applied_any = False

        if meta.title:
            cur_title = self.title_edit.text().strip()
            if not cur_title or cur_title == self._last_auto_title:
                self._last_auto_title = meta.title
                self.title_edit.setText(meta.title)
                applied_any = True

        if meta.instructor:
            cur_inst = self.instructor_edit.text().strip()
            if not cur_inst or cur_inst == self._last_auto_instructor:
                self._last_auto_instructor = meta.instructor
                self.instructor_edit.setText(meta.instructor)
                applied_any = True

        if meta.price_amount is not None and not self.price_edit.text().strip():
            if float(meta.price_amount).is_integer():
                self.price_edit.setText(str(int(meta.price_amount)))
            else:
                self.price_edit.setText(f"{meta.price_amount:.2f}".rstrip("0").rstrip("."))
            if meta.price_currency:
                self._select_combo_data(self.currency_combo, meta.price_currency)
            applied_any = True

        if meta.tags:
            cur_tags = self.tags_edit.get_tags()
            if not cur_tags or cur_tags == self._last_auto_tags:
                new_tags = list(meta.tags)
                self._last_auto_tags = new_tags
                self.tags_edit.set_tags(new_tags)
                applied_any = True

        if meta.subtitle_type:
            cur_sub = str(self.subtitle_combo.currentData() or SubtitleType.UNSET.value)
            if cur_sub == SubtitleType.UNSET.value or cur_sub == self._last_auto_subtitle:
                self._last_auto_subtitle = meta.subtitle_type
                self._select_combo_data(self.subtitle_combo, meta.subtitle_type)
                applied_any = True

        if meta.has_assets is True and not self.chk_has_assets.isChecked():
            self.chk_has_assets.setChecked(True)
            applied_any = True

        if self._fill_empty_outline(meta):
            applied_any = True

        if meta.image_bytes:
            if force_screenshot or not self.image_picker.has_image() or self._image_is_auto_fetched:
                if self.image_picker.load_from_bytes(meta.image_bytes, hint_name="web_cover.png"):
                    self._image_is_auto_fetched = True
                    applied_any = True

        if meta.image_bytes and meta.image_source == "screenshot":
            self._web_status_text = S.web_fetch_done_screenshot
        elif meta.image_bytes:
            self._web_status_text = S.web_fetch_done_og
        elif applied_any:
            self._web_status_text = S.web_fetch_done_text_only
        elif meta.is_list_page:
            self._web_status_text = S.web_fetch_list_page
        elif force_screenshot:
            self._web_status_text = S.web_screenshot_failed
        else:
            self._web_status_text = S.web_fetch_failed

        self._refresh_url_info_label()

    # ------------------------------------------------------------------
    # 課程介紹與大綱快照
    # ------------------------------------------------------------------
    def _outline_texts(self) -> tuple[str, str]:
        return self.description_edit.toPlainText().strip(), self.syllabus_edit.toPlainText().strip()

    def _apply_outline(self, description: str, syllabus: str, url: str) -> None:
        """空白代表網頁上沒有找到，保留原本的內容。"""
        if description:
            self.description_edit.setPlainText(description)
        if syllabus:
            self.syllabus_edit.setPlainText(syllabus)
        self._outline_source = CourseSnapshot(source_url=url, captured_at=utc_now_iso())
        self.outline_status.setText(S.outline_done if self._outline_texts()[1] else S.outline_done_no_syllabus)

    def _fill_empty_outline(self, meta: WebPageMetadata) -> bool:
        """自動辨識只填空白的欄位；已有的快照要按「重新從網址擷取」才會更換。"""
        description, syllabus = self._outline_texts()
        found = ("" if description else meta.description, "" if syllabus else meta.syllabus)
        if not any(found):
            return False
        self._apply_outline(*found, meta.url)
        return True

    def start_outline_fetch(self) -> None:
        url = self.url_edit.text().strip()
        if not looks_like_url(url):
            self.outline_status.setText(S.outline_need_url)
            return
        self._active_outline_id += 1
        self.btn_fetch_outline.setEnabled(False)
        self.btn_fetch_outline.setText(S.form_btn_fetch_outline_busy)
        self.outline_status.setText(S.outline_loading)
        thread = _OutlineFetchThread(self._active_outline_id, url, fetcher_fn=self._outline_fetcher_fn)
        _RUNNING_FETCH_THREADS.add(thread)
        thread.fetch_completed.connect(self._on_outline_fetch_finished)
        thread.finished.connect(lambda t=thread: _RUNNING_FETCH_THREADS.discard(t))
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def _on_outline_fetch_finished(self, request_id: int, snapshot: CourseSnapshot) -> None:
        if self._closed or request_id != self._active_outline_id:
            return
        self.btn_fetch_outline.setEnabled(True)
        self.btn_fetch_outline.setText(S.form_btn_fetch_outline)
        if snapshot.is_empty:
            self.outline_status.setText(S.outline_not_found)
            return
        found = (snapshot.description.strip(), snapshot.syllabus.strip())
        changed = [(old, new) for old, new in zip(self._outline_texts(), found) if new and new != old]
        if not changed:
            self.outline_status.setText(S.outline_same)
            return
        if any(old for old, _new in changed) and not confirm(
            self, S.outline_overwrite_title, S.outline_overwrite_msg, S.outline_overwrite_action
        ):
            self.outline_status.setText(S.outline_kept)
            return
        self._apply_outline(*found, snapshot.source_url)

    def _snapshot_to_save(self) -> CourseSnapshot | None:
        """沒有改過就回傳 None，資料庫會保留原本的快照與擷取時間。"""
        texts = self._outline_texts()
        saved = self._saved_snapshot
        if texts == (saved.description, saved.syllabus) and self._outline_source is saved:
            return None
        return CourseSnapshot(*texts, self._outline_source.source_url, self._outline_source.captured_at)

    # ------------------------------------------------------------------
    # 背景圖片離線文字辨識（OCR）
    # ------------------------------------------------------------------

    def _on_user_image_loaded(self, _raw_bytes: bytes) -> None:
        self._image_is_auto_fetched = False
        if (
            self._editing_course is None
            and self._auto_fetch_enabled
            and not self.url_edit.text().strip()
            and not self.title_edit.text().strip()
        ):
            self.start_image_ocr()

    def start_image_ocr(self) -> None:
        raw_bytes = self.image_picker.get_current_image_bytes()
        if not raw_bytes:
            return

        self._active_ocr_id += 1
        req_id = self._active_ocr_id
        self.image_picker.set_ocr_busy(True)
        self.image_picker.set_status_message(S.img_ocr_loading)

        thread = _ImageOcrThread(req_id, raw_bytes, ocr_fn=self._image_ocr_fn)
        _RUNNING_FETCH_THREADS.add(thread)
        thread.ocr_completed.connect(self._on_image_ocr_finished)
        thread.finished.connect(lambda t=thread: _RUNNING_FETCH_THREADS.discard(t))
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def _on_image_ocr_finished(self, request_id: int, res: ImageOcrResult) -> None:
        if self._closed or request_id != self._active_ocr_id:
            return

        self.image_picker.set_ocr_busy(False)
        applied_any = False

        if res.title:
            cur_title = self.title_edit.text().strip()
            if not cur_title or cur_title == self._last_auto_title:
                self._last_auto_title = res.title
                self.title_edit.setText(res.title)
                applied_any = True

        if res.instructor:
            cur_inst = self.instructor_edit.text().strip()
            if not cur_inst or cur_inst == self._last_auto_instructor:
                self._last_auto_instructor = res.instructor
                self.instructor_edit.setText(res.instructor)
                applied_any = True

        if res.tags:
            cur_tags = self.tags_edit.get_tags()
            if not cur_tags or cur_tags == self._last_auto_tags:
                new_tags = list(res.tags)
                self._last_auto_tags = new_tags
                self.tags_edit.set_tags(new_tags)
                applied_any = True

        if res.price_amount is not None and not self.price_edit.text().strip():
            if float(res.price_amount).is_integer():
                self.price_edit.setText(str(int(res.price_amount)))
            else:
                self.price_edit.setText(f"{res.price_amount:.2f}".rstrip("0").rstrip("."))
            if res.price_currency:
                self._select_combo_data(self.currency_combo, res.price_currency)
            applied_any = True

        if res.has_assets is True and not self.chk_has_assets.isChecked():
            self.chk_has_assets.setChecked(True)
            applied_any = True

        if applied_any:
            self.image_picker.set_status_message(S.img_ocr_done)
        elif res.error_message:
            self.image_picker.set_status_message(S.img_ocr_failed)
        else:
            self.image_picker.set_status_message(S.img_ocr_empty)

    def _sync_placeholder_preview(self) -> None:
        self.image_picker.set_placeholder_context(
            self.instructor_edit.text(),
            self.title_edit.text(),
        )

    def _on_window_paste_shortcut(self) -> None:
        focused = self.focusWidget()
        if not isinstance(focused, (QLineEdit, QTextEdit)):
            raw = extract_clipboard_image_bytes()
            if raw is not None:
                self._image_is_auto_fetched = False
                self.image_picker.load_from_bytes(
                    raw,
                    hint_name="clipboard.png",
                    user_initiated=True,
                )

    def _parse_price_input(self) -> float | None:
        raw = self.price_edit.text().strip().replace(",", "")
        if not raw:
            return None
        try:
            val = float(raw)
            return max(0.0, round(val, 2))
        except ValueError:
            return None

    def _on_save_clicked(self) -> None:
        if not self.title_edit.text().strip():
            self.pages.show_page(self.PAGE_BASIC)
            self._show_title_error(S.validation_title_required)
            self.title_edit.setFocus()
            return

        saved_img_name, deleted_old = self.image_picker.commit_changes()
        self._deleted_old_image = deleted_old
        self._result_input = self._current_input(saved_img_name, self._snapshot_to_save())
        self.accept()

    def _show_title_error(self, text: str) -> None:
        self.title_error.setText(text)
        self.title_edit.setAccessibleDescription(text)

    def _edits(self) -> tuple:
        """目前填的所有內容，用來判斷有沒有還沒儲存的修改。"""
        return self._current_input("", None), self._outline_texts(), self.image_picker.state()

    def _current_input(self, image_filename: str, snapshot: CourseSnapshot | None) -> CourseInput:
        return CourseInput(
            title=self.title_edit.text().strip(),
            instructor=self.instructor_edit.text().strip(),
            url=self.url_edit.text().strip(),
            tags=self.tags_edit.get_tags(),
            notes=self.notes_edit.toPlainText().strip(),
            image_filename=image_filename,
            price_amount=self._parse_price_input(),
            price_currency=str(self.currency_combo.currentData() or CurrencyCode.TWD.value),
            cloud_url=self.cloud_url_edit.text().strip(),
            cloud_passcode=self.cloud_passcode_edit.text().strip(),
            archive_password=self.archive_password_edit.text().strip(),
            download_status=str(
                self.download_status_combo.currentData() or DownloadStatus.NOT_DOWNLOADED.value
            ),
            local_folder=self.local_folder_edit.text().strip(),
            watch_status=str(
                self.watch_status_combo.currentData() or WatchStatus.UNWATCHED.value
            ),
            subtitle_type=str(self.subtitle_combo.currentData() or SubtitleType.UNSET.value),
            has_assets=self.chk_has_assets.isChecked(),
            archive_url=self.archive_url_edit.text().strip(),
            source_expires_on=self.expires_field.iso(),
            ownership=str(self.ownership_combo.currentData() or Ownership.OWNED.value),
            purchase_channel=self.channel_edit.text().strip(),
            purchase_date=self.purchase_date_field.iso(),
            integrity_status=str(self.integrity_combo.currentData() or IntegrityStatus.UNKNOWN.value),
            archive_media_label=self.media_label_combo.currentText().strip(),
            resources=self.resource_table.resources(),
            snapshot=snapshot,
            rating=self.rating.rating(),
        )

    def _on_delete_clicked(self) -> None:
        if self._editing_course is None:
            return
        self._delete_requested = True
        self.accept()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        self.image_picker.dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self.image_picker.dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._image_is_auto_fetched = False
        self.image_picker.dropEvent(event)
