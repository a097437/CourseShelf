"""右側可收合的課程詳細面板（取代舊的詳細資訊對話框），以及開啟連結／資料夾等共用工具。"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
    QGuiApplication,
    QImageReader,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from courseshelf.i18n import S
from courseshelf.image_store import ImageStore, get_placeholder_info
from courseshelf.models import (
    Course,
    DownloadStatus,
    ExpiryState,
    IntegrityStatus,
    SubtitleType,
    WatchStatus,
    format_price,
    format_size_bytes,
)
from courseshelf.ui.cover import paint_placeholder
from courseshelf.ui.flow_layout import FlowLayout
from courseshelf.ui.icons import make_icon
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors
from courseshelf.url_parser import detect_cloud_provider_label, extract_site_label, is_safe_https_url

# ----------------------------------------------------------------------
# 共用工具（主視窗與面板都會用到）
# ----------------------------------------------------------------------


def format_iso_to_local(iso_str: str) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


def download_status_label(value: str) -> str:
    mapping = {
        DownloadStatus.NOT_DOWNLOADED.value: S.dl_not_downloaded,
        DownloadStatus.DOWNLOADING.value: S.dl_downloading,
        DownloadStatus.PENDING_EXTRACT.value: S.dl_pending_extract,
        DownloadStatus.PENDING_UPLOAD.value: S.dl_pending_upload,
        DownloadStatus.UPLOADED_CLOUD.value: S.dl_uploaded_cloud,
        DownloadStatus.ARCHIVED_HDD.value: S.dl_archived_hdd,
        DownloadStatus.DUAL_BACKUP.value: S.dl_dual_backup,
    }
    return mapping.get(value, S.dl_not_downloaded)


def watch_status_label(value: str) -> str:
    mapping = {
        WatchStatus.UNWATCHED.value: S.watch_unwatched,
        WatchStatus.WATCHING.value: S.watch_watching,
        WatchStatus.COMPLETED.value: S.watch_completed,
    }
    return mapping.get(value, S.watch_unwatched)


def subtitle_type_label(value: str) -> str:
    mapping = {
        SubtitleType.ZH_TW.value: S.sub_zh_tw,
        SubtitleType.ZH_CN.value: S.sub_zh_cn,
        SubtitleType.MACHINE_ZH.value: S.sub_machine_zh,
        SubtitleType.FOREIGN.value: S.sub_foreign,
        SubtitleType.NONE.value: S.sub_none,
    }
    return mapping.get(value, "")


def integrity_status_label(value: str) -> str:
    mapping = {
        IntegrityStatus.UNKNOWN.value: S.integrity_unknown,
        IntegrityStatus.VERIFIED.value: S.integrity_verified,
        IntegrityStatus.ONGOING.value: S.integrity_ongoing,
        IntegrityStatus.DEFECTIVE.value: S.integrity_defective,
    }
    return mapping.get(value, S.integrity_unknown)


def open_course_url_safely(parent: QWidget | None, url: str) -> bool:
    """用系統預設瀏覽器開啟課程頁或雲端連結，嚴格限制僅接受 https:// 網址。"""
    cleaned = url.strip()
    if not is_safe_https_url(cleaned):
        QMessageBox.warning(parent, S.url_invalid_scheme_title, S.url_invalid_scheme_msg)
        return False
    return QDesktopServices.openUrl(QUrl(cleaned))


FOLDER_ACTION_OPEN = "open"
FOLDER_ACTION_SCAN = "scan"
FOLDER_ACTION_RENAME = "rename"
FOLDER_ACTION_EXTRACT = "extract"
FOLDER_ACTION_TREE = "tree"
FOLDER_ACTION_UPLOAD = "upload"
FOLDER_ACTION_RCLONE_CMD = "rclone_cmd"


def open_local_folder_safely(parent: QWidget | None, folder_path: str) -> bool:
    """開啟本機課程資料夾，若路徑不存在（例如外接硬碟未連接）則顯示友善提醒。"""
    cleaned = folder_path.strip()
    if not cleaned:
        return False
    target = Path(cleaned)
    if not target.is_dir():
        QMessageBox.warning(
            parent,
            S.detail_folder_missing_title,
            S.detail_folder_missing_msg.format(path=cleaned),
        )
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))


def expiry_message(course: Course, today: date | None = None) -> tuple[str, bool]:
    """回傳（提醒文字, 是否為警示）。沒有到期日時回傳空字串。"""
    if not course.source_expires_on:
        return "", False
    today = today or date.today()
    state = course.expiry_state(today)
    exp = course.source_expires_on
    if state == ExpiryState.EXPIRED:
        return S.drawer_expiry_expired.format(date=exp), True
    if state == ExpiryState.SOON:
        days = (date.fromisoformat(exp) - today).days
        if days <= 0:
            return S.drawer_expiry_today.format(date=exp), True
        return S.drawer_expiry_soon.format(date=exp, days=days), True
    return S.drawer_expiry_set.format(date=exp), False


# ----------------------------------------------------------------------
# 面板元件
# ----------------------------------------------------------------------


class _Cover(QWidget):
    """16:9 封面（沒有圖片時顯示講師色塊）；高度由面板依寬度設定。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._label = ""
        self._bg = "#3A4A6B"
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_cover(self, pixmap: QPixmap | None, instructor: str, title: str) -> None:
        self._pixmap = pixmap
        self._label, self._bg = get_placeholder_info(instructor, title)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 10.0, 10.0)
        painter.setClipPath(path)
        pix = self._pixmap
        if pix is not None and not pix.isNull():
            # 等比例填滿並置中裁切
            pw, ph = pix.width(), pix.height()
            target = rect.width() / max(1.0, rect.height())
            if pw / max(1, ph) > target:
                cw = ph * target
                src = QRectF((pw - cw) / 2, 0, cw, ph)
            else:
                ch = pw / target
                src = QRectF(0, (ph - ch) / 2, pw, ch)
            painter.drawPixmap(rect, pix, src)
            return
        paint_placeholder(painter, rect, self._label, self._bg, 30)


def _pill(text: str, parent: QWidget, *, tag: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName("TagPill" if tag else "Pill")
    return lbl


class DetailDrawer(QFrame):
    """主視窗右側的課程詳細面板。"""

    edit_requested = Signal(int)
    delete_requested = Signal(int)
    collapse_requested = Signal()
    status_message = Signal(str)
    folder_action_requested = Signal(str, int)  # FOLDER_ACTION_*, course_id
    purchase_requested = Signal(int)  # 願望清單「轉為已購買」

    COVER_DECODE_WIDTH = 760

    def __init__(self, image_store: ImageStore, colors: ThemeColors = LIGHT_COLORS, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DetailDrawer")
        self.setMinimumWidth(280)
        self._image_store = image_store
        self._colors = colors
        self._course: Course | None = None
        self.cover: _Cover | None = None
        self._cover_cache: tuple[str, QPixmap | None] = ("", None)
        self.today: date | None = None  # 測試時可固定日期

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 標頭：收合按鈕
        header = QHBoxLayout()
        header.setContentsMargins(16, 8, 10, 4)
        heading = QLabel(S.btn_toggle_drawer, self)
        heading.setObjectName("DrawerHeading")
        header.addWidget(heading)
        header.addStretch(1)
        self.btn_collapse = QToolButton(self)
        self.btn_collapse.setObjectName("DrawerCollapse")
        self.btn_collapse.setAccessibleName(S.drawer_collapse_tip)
        self.btn_collapse.setAutoRaise(True)
        self.btn_collapse.setToolTip(S.drawer_collapse_tip)
        self.btn_collapse.clicked.connect(self.collapse_requested.emit)
        header.addWidget(self.btn_collapse)
        root.addLayout(header)

        # 可捲動內容
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("DrawerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._new_body()
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, stretch=1)

        # 底部固定按鈕
        self.footer = QFrame(self)
        self.footer.setObjectName("DrawerFooter")
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(16, 8, 16, 12)
        foot.setSpacing(8)
        self.lbl_added = QLabel("", self.footer)
        self.lbl_added.setObjectName("MutedLabel")
        self.lbl_added.setWordWrap(True)
        foot.addWidget(self.lbl_added, stretch=1)
        self.btn_edit = QPushButton(S.drawer_btn_edit, self.footer)
        self.btn_edit.setObjectName("PrimaryButton")
        self.btn_edit.setToolTip("Ctrl+E")
        self.btn_edit.clicked.connect(self._on_edit)
        foot.addWidget(self.btn_edit)
        self.btn_delete = QPushButton(S.drawer_btn_delete, self.footer)
        self.btn_delete.setObjectName("DangerButton")
        self.btn_delete.clicked.connect(self._on_delete)
        foot.addWidget(self.btn_delete)
        root.addWidget(self.footer)

        self._apply_icons()
        self.set_course(None)

    # ------------------------------------------------------------------
    @property
    def course(self) -> Course | None:
        return self._course

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        self._apply_icons()
        if self._course is not None:
            self.set_course(self._course)

    def _apply_icons(self) -> None:
        self.btn_collapse.setIcon(make_icon("close", self._colors.text_secondary, 14))
        self.btn_edit.setIcon(make_icon("edit", self._colors.accent_fg))

    def _new_body(self) -> None:
        """每次換課程都建立新的內容容器：先在畫面外排好版，再一次換上去，不會閃出重疊畫面。"""
        self.body = QWidget()
        self.body.setObjectName("DrawerBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(16, 4, 16, 12)
        self.body_layout.setSpacing(8)

    def _reset_refs(self) -> None:
        # 舊內容的按鈕屬性先清掉，避免外部拿到即將刪除的元件
        for attr in (
            "btn_open_url",
            "btn_copy_url",
            "btn_open_cloud",
            "btn_copy_passcode",
            "btn_copy_archive_pwd",
            "btn_open_archive",
            "btn_open_folder",
            "btn_scan_folder",
            "btn_rename_folder",
            "btn_extract",
            "btn_view_tree",
            "btn_upload",
            "btn_rclone_cmd",
            "btn_mark_purchased",
            "lbl_expiry",
        ):
            if hasattr(self, attr):
                delattr(self, attr)
        self.cover = None

    def _content_width(self) -> int:
        m = self.body_layout.contentsMargins()
        return max(120, self.scroll.viewport().width() - m.left() - m.right())

    def _fit_cover(self) -> None:
        if self.cover is not None:
            self.cover.setFixedHeight(round(self._content_width() * 9 / 16))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_cover()

    def _load_cover(self, course: Course) -> QPixmap | None:
        name = course.image_filename
        if not name:
            return None
        if self._cover_cache[0] == name:
            return self._cover_cache[1]
        pix: QPixmap | None = None
        path = self._image_store.get_image_path(name) or self._image_store.get_thumb_path(name)
        if path is not None:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and size.width() > self.COVER_DECODE_WIDTH:
                reader.setScaledSize(
                    QSize(self.COVER_DECODE_WIDTH, round(size.height() * self.COVER_DECODE_WIDTH / size.width()))
                )
            img = reader.read()
            if not img.isNull():
                pix = QPixmap.fromImage(img)
        self._cover_cache = (name, pix)
        return pix

    def invalidate_cover(self, image_filename: str = "") -> None:
        if not image_filename or self._cover_cache[0] == image_filename:
            self._cover_cache = ("", None)

    # ------------------------------------------------------------------
    def set_course(self, course: Course | None) -> None:
        self._course = course
        self._reset_refs()
        self._new_body()
        self.footer.setVisible(course is not None)
        if course is None:
            self._build_empty()
            self.scroll.setWidget(self.body)  # 舊內容由 QScrollArea 刪除
            return
        self._build_header(course)
        self._build_links(course)
        self._build_local(course)
        self._build_purchase(course)
        self._build_notes(course)
        self.body_layout.addStretch(1)
        self.lbl_added.setText(S.drawer_added.format(date=format_iso_to_local(course.created_at)[:10]))
        self.scroll.setWidget(self.body)  # 舊內容由 QScrollArea 刪除

    def _build_empty(self) -> None:
        self.body_layout.addStretch(1)
        title = QLabel(S.drawer_empty_title, self.body)
        f = QFont(title.font())
        f.setPointSize(12)
        f.setBold(True)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_layout.addWidget(title)
        body = QLabel(S.drawer_empty_body, self.body)
        body.setObjectName("MutedLabel")
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setWordWrap(True)
        self.body_layout.addWidget(body)
        self.body_layout.addStretch(2)

    def _section_title(self, text: str) -> None:
        lbl = QLabel(text, self.body)
        lbl.setObjectName("DrawerSectionTitle")
        self.body_layout.addWidget(lbl)

    def _value_label(self, text: str, *, muted: bool = False, elide_tip: str = "") -> QLabel:
        lbl = QLabel(text, self.body)
        lbl.setObjectName("MutedLabel" if muted else "DrawerValue")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if elide_tip:
            lbl.setToolTip(elide_tip)
        return lbl

    def _small_button(self, text: str, icon: str = "") -> QPushButton:
        btn = QPushButton(text, self.body)
        btn.setObjectName("DrawerLinkButton")
        if icon:
            btn.setIcon(make_icon(icon, self._colors.text_secondary, 14))
        return btn

    def _copy(self, button: QPushButton, text: str) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        original = button.text()
        button.setText(S.drawer_copied)
        self.status_message.emit(S.status_copied_text)

        def _restore() -> None:
            try:
                button.setText(original)
            except RuntimeError:  # 面板已換成別門課，按鈕已刪除
                pass

        QTimer.singleShot(1300, _restore)

    def _link_row(
        self,
        caption: str,
        url: str,
        *,
        open_attr: str = "",
        copy_attr: str = "",
        always_open_button: bool = False,
    ) -> None:
        """名稱＋網址（可選取）＋「開啟」「複製」按鈕。"""
        cap = QLabel(caption, self.body)
        cap.setObjectName("SecondaryLabel")
        cap.setWordWrap(True)
        self.body_layout.addWidget(cap)
        shown = url if len(url) <= 72 else url[:69] + "…"
        self.body_layout.addWidget(self._value_label(shown, elide_tip=url if shown != url else ""))
        box = QWidget(self.body)
        row = FlowLayout(box, h_spacing=6)
        safe = is_safe_https_url(url)
        if safe or always_open_button:
            btn_open = self._small_button(S.drawer_btn_open, "open")
            btn_open.setEnabled(safe)
            if not safe:
                btn_open.setToolTip(S.drawer_open_url_disabled_tip)
            btn_open.clicked.connect(lambda: open_course_url_safely(self, url))
            row.addWidget(btn_open)
            if open_attr:
                setattr(self, open_attr, btn_open)
        btn_copy = self._small_button(S.drawer_btn_copy, "copy")
        btn_copy.clicked.connect(lambda: self._copy(btn_copy, url))
        row.addWidget(btn_copy)
        if copy_attr:
            setattr(self, copy_attr, btn_copy)
        self.body_layout.addWidget(box)

    def _secret_row(self, passcode: str, archive_pwd: str, *, primary: bool) -> None:
        if not passcode and not archive_pwd:
            return
        box = QWidget(self.body)
        row = FlowLayout(box, h_spacing=6)
        if passcode:
            btn = self._small_button(S.drawer_passcode.format(code=passcode), "copy")
            btn.setToolTip(S.drawer_btn_copy_passcode)
            btn.clicked.connect(lambda: self._copy(btn, passcode))
            row.addWidget(btn)
            if primary:
                self.btn_copy_passcode = btn
        if archive_pwd:
            btn2 = self._small_button(S.drawer_btn_copy_archive_pwd, "copy")
            btn2.clicked.connect(lambda: self._copy(btn2, archive_pwd))
            row.addWidget(btn2)
            if primary:
                self.btn_copy_archive_pwd = btn2
        self.body_layout.addWidget(box)

    # ---- 各區塊 ----
    def _build_header(self, course: Course) -> None:
        self.cover = _Cover(self.body)
        self.cover.set_cover(self._load_cover(course), course.instructor, course.title)
        self._fit_cover()
        self.body_layout.addWidget(self.cover)

        title = QLabel(course.title, self.body)
        title.setObjectName("DrawerTitle")
        tf = QFont(title.font())
        tf.setPointSize(13)
        tf.setBold(True)
        title.setFont(tf)
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body_layout.addWidget(title)
        self.lbl_title = title

        meta_parts = [course.instructor.strip() or S.card_no_instructor]
        site = extract_site_label(course.url)
        if site:
            meta_parts.append(site)
        price = format_price(course.price_amount, course.price_currency)
        if price:
            meta_parts.append(price)
        meta = QLabel("  ·  ".join(meta_parts), self.body)
        meta.setObjectName("SecondaryLabel")
        meta.setWordWrap(True)
        self.body_layout.addWidget(meta)

        # 狀態膠囊
        badges = QWidget(self.body)
        flow = FlowLayout(badges)
        if course.is_wishlist:
            flow.addWidget(_pill(S.ownership_wishlist, badges, tag=True))
        else:
            flow.addWidget(_pill(download_status_label(course.download_status), badges, tag=True))
        flow.addWidget(_pill(watch_status_label(course.watch_status), badges))
        if course.integrity_status != IntegrityStatus.UNKNOWN.value:
            flow.addWidget(_pill(integrity_status_label(course.integrity_status), badges))
        sub = subtitle_type_label(course.subtitle_type)
        if sub:
            flow.addWidget(_pill(sub, badges))
        if course.has_assets:
            flow.addWidget(_pill(S.attr_has_assets, badges))
        self.body_layout.addWidget(badges)

        if course.is_wishlist:
            row = QHBoxLayout()
            row.setContentsMargins(0, 2, 0, 2)
            btn = QPushButton(S.drawer_btn_mark_purchased, self.body)
            btn.setObjectName("PrimaryButton")
            btn.clicked.connect(lambda: self.purchase_requested.emit(int(course.id)))
            row.addWidget(btn)
            row.addStretch(1)
            self.body_layout.addLayout(row)
            self.btn_mark_purchased = btn

        msg, warn = expiry_message(course, self.today)
        if msg:
            lbl = QLabel(msg, self.body)
            lbl.setObjectName("DrawerWarn" if warn else "MutedLabel")
            lbl.setWordWrap(True)
            self.body_layout.addWidget(lbl)
            self.lbl_expiry = lbl

        if course.tags:
            tags = QWidget(self.body)
            tflow = FlowLayout(tags)
            for t in course.tags:
                tflow.addWidget(_pill(f"#{t}", tags, tag=True))
            self.body_layout.addWidget(tags)

    def _build_links(self, course: Course) -> None:
        self._section_title(S.drawer_section_links)
        if course.url.strip():
            self._link_row(
                S.drawer_source_link,
                course.url.strip(),
                open_attr="btn_open_url",
                copy_attr="btn_copy_url",
                always_open_button=True,
            )
        else:
            self.body_layout.addWidget(self._value_label(S.detail_no_url, muted=True))
        if course.cloud_url.strip():
            provider = detect_cloud_provider_label(course.cloud_url)
            self._link_row(S.fmt_paren.format(text=S.drawer_cloud_link, note=provider), course.cloud_url.strip(), open_attr="btn_open_cloud")
        self._secret_row(course.cloud_passcode.strip(), course.archive_password.strip(), primary=True)
        if course.archive_url.strip():
            self._link_row(S.drawer_archive_link, course.archive_url.strip(), open_attr="btn_open_archive")
        for n, res in enumerate(course.resources, start=1):
            caption = res.label.strip() or S.drawer_resource_unnamed.format(n=n)
            if res.url.strip():
                self._link_row(caption, res.url.strip())
            else:
                cap = QLabel(caption, self.body)
                cap.setObjectName("SecondaryLabel")
                self.body_layout.addWidget(cap)
            self._secret_row(res.passcode.strip(), res.archive_password.strip(), primary=False)

    def _build_local(self, course: Course) -> None:
        has_any = any(
            [
                course.local_folder.strip(),
                course.archive_media_label.strip(),
                course.local_volume_label.strip(),
                course.local_volume_serial.strip(),
            ]
        )
        if not has_any:
            return
        self._section_title(S.drawer_section_local)
        if course.local_folder.strip():
            cap = QLabel(S.drawer_folder_label, self.body)
            cap.setObjectName("SecondaryLabel")
            self.body_layout.addWidget(cap)
            self.body_layout.addWidget(self._value_label(course.local_folder.strip()))
            if course.folder_scanned_at:
                info = S.drawer_folder_scan.format(
                    size=format_size_bytes(course.folder_size_bytes),
                    videos=course.folder_video_count or 0,
                )
                info += "  ·  " + S.drawer_scanned_at.format(date=format_iso_to_local(course.folder_scanned_at)[:10])
                self.body_layout.addWidget(self._value_label(info))
                if course.folder_has_archives:
                    warn = QLabel(S.drawer_folder_archives, self.body)
                    warn.setObjectName("DrawerWarn")
                    self.body_layout.addWidget(warn)
            else:
                self.body_layout.addWidget(self._value_label(S.drawer_folder_not_scanned, muted=True))
            box = QWidget(self.body)
            flow = FlowLayout(box, h_spacing=6, v_spacing=6)
            flow.setContentsMargins(0, 0, 0, 0)
            cid = int(course.id or 0)

            def action_button(text: str, icon: str, action: str) -> QPushButton:
                btn = self._small_button(text, icon)
                btn.setParent(box)
                btn.clicked.connect(lambda: self.folder_action_requested.emit(action, cid))
                flow.addWidget(btn)
                return btn

            self.btn_open_folder = action_button(S.drawer_btn_open_folder, "folder", FOLDER_ACTION_OPEN)
            self.btn_scan_folder = action_button(S.drawer_btn_scan, "scan", FOLDER_ACTION_SCAN)
            self.btn_rename_folder = action_button(S.drawer_btn_rename, "edit", FOLDER_ACTION_RENAME)
            self.btn_extract = action_button(S.drawer_btn_extract, "extract", FOLDER_ACTION_EXTRACT)
            if course.folder_scanned_at:
                self.btn_view_tree = action_button(S.drawer_btn_tree, "tree", FOLDER_ACTION_TREE)
            self.btn_upload = action_button(S.drawer_btn_upload, "upload", FOLDER_ACTION_UPLOAD)
            self.btn_rclone_cmd = action_button(S.drawer_btn_rclone_cmd, "terminal", FOLDER_ACTION_RCLONE_CMD)
            self.body_layout.addWidget(box)
        facts: list[str] = []
        if course.archive_media_label.strip():
            facts.append(S.fmt_label_value.format(label=S.drawer_media_label, value=course.archive_media_label.strip()))
        volume_bits = [b for b in (course.local_volume_label.strip(), course.local_volume_serial.strip()) if b]
        if volume_bits:
            text = course.local_volume_label.strip()
            if course.local_volume_serial.strip():
                serial = S.drawer_volume_serial.format(serial=course.local_volume_serial.strip())
                text = S.fmt_paren.format(text=text, note=serial) if text else serial
            facts.append(S.fmt_label_value.format(label=S.drawer_volume, value=text))
        if facts:
            self.body_layout.addWidget(self._value_label("    ".join(facts)))

    def _build_purchase(self, course: Course) -> None:
        facts: list[str] = []
        if course.purchase_channel.strip():
            facts.append(S.fmt_label_value.format(label=S.drawer_channel, value=course.purchase_channel.strip()))
        if course.purchase_date:
            facts.append(S.fmt_label_value.format(label=S.drawer_date, value=course.purchase_date))
        if not facts:
            return
        self._section_title(S.drawer_section_purchase)
        self.body_layout.addWidget(self._value_label("    ".join(facts)))

    def _build_notes(self, course: Course) -> None:
        self._section_title(S.drawer_section_notes)
        notes = course.notes.strip()
        lbl = self._value_label(notes or S.drawer_no_notes, muted=not notes)
        self.body_layout.addWidget(lbl)
        self.lbl_notes = lbl

    # ------------------------------------------------------------------
    def _on_edit(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.edit_requested.emit(int(self._course.id))

    def _on_delete(self) -> None:
        if self._course is not None and self._course.id is not None:
            self.delete_requested.emit(int(self._course.id))
