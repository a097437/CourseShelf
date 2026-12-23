"""課程卡片網格與清單檢視的自訂繪製 Delegate。

卡片（封面書架）：
- 16:10 封面、最多兩行課名、「講師 · 平台」、五顆星與封面顏色、價格與狀態膠囊，最下方是五段保存刻度。
- 狀態膠囊只顯示最需要注意的一項（連結到期 > 上傳中 > 檔案異常 > 願望清單 > 保存狀態）。
- 字幕、素材、標籤與筆記放在滑鼠停留的提示與右側詳細面板。

清單：
- 屬性徽章（處理狀態、完整性、字幕、素材、雲端、硬碟）與 #標籤之間有分隔線。
- 沒有筆記時改顯示本機資料夾資訊。

共用：
- 勾選框只在滑鼠移上、已勾選或批次模式時出現；滑鼠移上時封面右上角出現快捷按鈕。
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
import html
import math

import fluentqt as fluent
from PySide6.QtCore import QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip

from courseshelf.cover_colors import parse_palette
from courseshelf.i18n import S
from courseshelf.image_store import get_placeholder_info
from courseshelf.models import (
    CARD_SIZE_DEFAULT,
    CARD_SIZE_MIN,
    MAX_RATING,
    Course,
    DownloadStatus,
    ExpiryState,
    IntegrityStatus,
    SubtitleType,
    ViewMode,
    WatchStatus,
    format_price,
)
from courseshelf.ui.cover import paint_placeholder
from courseshelf.ui.course_model import (
    CHECKED_ROLE,
    COURSE_ROLE,
    EXPIRY_ROLE,
    INFO_FOLDER,
    INFO_ROLE,
    SITE_LABEL_ROLE,
)
from courseshelf.ui.fluent import paint_chip
from courseshelf.ui.icons import draw_icon, nearest_pixel, outline_and_filled
from courseshelf.ui.steps import paint_steps, step_state
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors, Tone
from courseshelf.ui.thumb_loader import AsyncThumbnailLoader
from courseshelf.url_parser import CLOUD_BAIDU, CLOUD_GDRIVE, detect_cloud_provider, is_safe_https_url

# 快捷按鈕
ACTION_OPEN_URL = "open_url"
ACTION_OPEN_FOLDER = "open_folder"
ACTION_COPY_CODE = "copy_code"
ACTION_EDIT = "edit"
ACTION_NEXT_STEP = "next_step"  # 只有看板有
_ACTION_ICONS = {
    ACTION_OPEN_URL: "open",
    ACTION_OPEN_FOLDER: "folder",
    ACTION_COPY_CODE: "copy",
    ACTION_EDIT: "edit",
    ACTION_NEXT_STEP: "next",
}

# 處理狀態徽章的語意：處理中用強調色，需要動手用警示色，已歸檔用成功色
STATUS_TONES: dict[str, Tone] = {
    DownloadStatus.DOWNLOADING.value: Tone.ACCENT,
    DownloadStatus.PENDING_EXTRACT.value: Tone.CAUTION,
    DownloadStatus.PENDING_UPLOAD.value: Tone.ACCENT,
    DownloadStatus.UPLOADED_CLOUD.value: Tone.ACCENT,
    DownloadStatus.ARCHIVED_HDD.value: Tone.SUCCESS,
    DownloadStatus.DUAL_BACKUP.value: Tone.SUCCESS,
}

# 徽章種類
_K_ATTR = "attr"
_K_TAG = "tag"


_NOT_AT_LINE_START = frozenset("：，。、；！？）」』】》〉…:,.;!?)")


def wrap_two_lines(text: str, fm: QFontMetrics, max_width: int) -> tuple[str, str]:
    """將多行文字壓成最多兩行顯示，超出第二行寬度時自動加上省略號。"""
    if max_width <= 10 or not text.strip():
        return ("", "")

    paragraphs = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not paragraphs:
        return ("", "")

    first_para = paragraphs[0]
    if fm.horizontalAdvance(first_para) <= max_width:
        line1 = first_para
        remainder = " ".join(paragraphs[1:])
        line2 = fm.elidedText(remainder, Qt.TextElideMode.ElideRight, max_width) if remainder else ""
        return (line1, line2)

    full_joined = " ".join(paragraphs)
    split_idx = 1
    lo, hi = 1, len(full_joined)
    while lo <= hi:
        mid = (lo + hi) // 2
        if fm.horizontalAdvance(full_joined[:mid]) <= max_width:
            split_idx = mid
            lo = mid + 1
        else:
            hi = mid - 1

    # 標點不放在行首，前一個字一起移到下一行
    if split_idx > 1 and full_joined[split_idx : split_idx + 1] in _NOT_AT_LINE_START:
        split_idx -= 1
    # 英文單字不拆開，連續中文與過長的單字仍可在字元間折行
    boundary = full_joined[split_idx - 1:split_idx + 1]
    if boundary.isascii() and boundary.isalnum():
        start = split_idx
        while start > 0 and full_joined[start - 1].isascii() and full_joined[start - 1].isalnum():
            start -= 1
        if start > 0:
            split_idx = start
    line1 = full_joined[:split_idx].rstrip()
    rest = full_joined[split_idx:].lstrip()
    line2 = fm.elidedText(rest, Qt.TextElideMode.ElideRight, max_width) if rest else ""
    return (line1, line2)


def hover_actions_for(course: Course) -> list[str]:
    actions: list[str] = []
    if is_safe_https_url(course.url):
        actions.append(ACTION_OPEN_URL)
    if course.local_folder.strip():
        actions.append(ACTION_OPEN_FOLDER)
    if course.cloud_passcode.strip():
        actions.append(ACTION_COPY_CODE)
    actions.append(ACTION_EDIT)
    return actions


def expiry_badge_for(course: Course, expiry: ExpiryState | None) -> tuple[str, Tone] | None:
    """來源連結已過期或快到期時的徽章。"""
    if expiry == ExpiryState.EXPIRED:
        return S.card_expired, Tone.CRITICAL
    if expiry == ExpiryState.SOON:
        from datetime import date

        try:
            days = (date.fromisoformat(course.source_expires_on) - date.today()).days
        except ValueError:
            days = 0
        text = S.card_expires_today if days <= 0 else S.card_expires_in.format(days=days)
        return text, Tone.CAUTION
    return None


def watch_badge_for(course: Course) -> tuple[str, Tone] | None:
    if course.watch_status == WatchStatus.COMPLETED.value:
        return S.watch_completed, Tone.SUCCESS
    if course.watch_status == WatchStatus.WATCHING.value:
        return S.watch_watching, Tone.ACCENT
    return None


def corner_badge_for(course: Course, expiry: ExpiryState | None) -> tuple[str, Tone] | None:
    """清單縮圖角落唯一的徽章：（文字, 語意）。"""
    badge = expiry_badge_for(course, expiry)
    if badge is None and course.is_wishlist:
        badge = S.ownership_wishlist, Tone.NEUTRAL
    return badge or watch_badge_for(course)


def status_badge_for(course: Course) -> tuple[str, Tone]:
    short = {
        DownloadStatus.DOWNLOADING.value: S.dl_downloading,
        DownloadStatus.PENDING_EXTRACT.value: S.dl_short_pending_extract,
        DownloadStatus.PENDING_UPLOAD.value: S.dl_short_pending_upload,
        DownloadStatus.UPLOADED_CLOUD.value: S.dl_short_uploaded_cloud,
        DownloadStatus.ARCHIVED_HDD.value: S.dl_short_archived_hdd,
        DownloadStatus.DUAL_BACKUP.value: S.dl_short_dual_backup,
    }.get(course.download_status, S.dl_not_downloaded)
    return short, STATUS_TONES.get(course.download_status, Tone.NEUTRAL)


def attention_pill_for(
    course: Course, expiry: ExpiryState | None, upload_percent: int | None = None
) -> tuple[str, Tone, str] | None:
    """比下載狀態更需要注意的事：（文字, 語意, 圖示）。"""
    badge = expiry_badge_for(course, expiry)
    if badge is not None:
        return badge[0], badge[1], "clock"
    if upload_percent is not None:
        return S.card_uploading.format(percent=upload_percent), Tone.ACCENT, ""
    if course.integrity_status == IntegrityStatus.DEFECTIVE.value:
        return S.integrity_defective, Tone.CRITICAL, ""
    if course.is_wishlist:
        return S.ownership_wishlist, Tone.NEUTRAL, "heart"
    if course.integrity_status == IntegrityStatus.ONGOING.value:
        return S.integrity_ongoing, Tone.CAUTION, ""
    return None


def card_pill_for(
    course: Course, expiry: ExpiryState | None, upload_percent: int | None = None
) -> tuple[str, Tone, str]:
    """卡片上唯一的狀態膠囊：（文字, 語意, 圖示）。"""
    return attention_pill_for(course, expiry, upload_percent) or (*status_badge_for(course), "")


def attr_badges_for(course: Course) -> list[tuple[str, Tone]]:
    """屬性徽章（文字, 語意）。"""
    badges: list[tuple[str, Tone]] = []
    if not course.is_wishlist and course.download_status in STATUS_TONES:
        badges.append(status_badge_for(course))
    if course.integrity_status == IntegrityStatus.ONGOING.value:
        badges.append((S.integrity_ongoing, Tone.CAUTION))
    elif course.integrity_status == IntegrityStatus.DEFECTIVE.value:
        badges.append((S.integrity_defective, Tone.CRITICAL))
    sub_short = {
        SubtitleType.ZH_TW.value: S.badge_sub_zh_tw,
        SubtitleType.ZH_CN.value: S.badge_sub_zh_cn,
        SubtitleType.MACHINE_ZH.value: S.badge_sub_machine_zh,
        SubtitleType.FOREIGN.value: S.badge_sub_foreign,
        SubtitleType.NONE.value: S.badge_sub_none,
    }
    if course.subtitle_type in sub_short:
        badges.append((sub_short[course.subtitle_type], Tone.NEUTRAL))
    if course.has_assets:
        badges.append((S.attr_has_assets, Tone.NEUTRAL))
    if course.cloud_url.strip():
        provider = detect_cloud_provider(course.cloud_url)
        if provider == CLOUD_BAIDU:
            badges.append((S.badge_baidu, Tone.NEUTRAL))
        elif provider == CLOUD_GDRIVE:
            badges.append(("GDrive", Tone.NEUTRAL))
    if course.archive_media_label.strip():
        badges.append((course.archive_media_label.strip(), Tone.NEUTRAL))
    return badges


def card_tooltip(course: Course, info: tuple[str, list[str], bool] | None) -> str:
    """卡片放不下的內容：完整課名、屬性、標籤，以及筆記或資料夾資訊。"""
    lines = [course.title]
    if badges := attr_badges_for(course):
        lines.append(" · ".join(text for text, _tone in badges))
    if course.tags:
        lines.append(" ".join(f"#{t}" for t in course.tags))
    if info:
        lines.extend(info[1])
    # 提示支援 HTML，課名或筆記裡的符號要先跳脫，才不會被當成標籤
    return "<br>".join(html.escape(line) for line in lines)


_ALIGN_LINE = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


class PictureCache:
    """畫好的圖，太多時先丟掉最久沒用到的。"""

    def __init__(self, megabytes: int) -> None:
        self._limit = megabytes * 1024 * 1024
        self._items: OrderedDict[tuple, tuple[object, QPixmap]] = OrderedDict()
        self._bytes = 0

    def __len__(self) -> int:
        return len(self._items)

    @staticmethod
    def _weight(pixmap: QPixmap) -> int:
        return pixmap.width() * pixmap.height() * 4

    def get(self, key: tuple) -> QPixmap | None:
        found = self._items.get(key)
        if found is None:
            return None
        self._items.move_to_end(key)
        return found[1]

    def put(self, key: tuple, pixmap: QPixmap, owner: object = None) -> None:
        """key 裡有 id() 時要給 owner，那個物件才不會被回收、讓別的物件拿到同一個編號。"""
        self._items[key] = owner, pixmap
        self._bytes += self._weight(pixmap)
        while self._bytes > self._limit and len(self._items) > 1:
            _key, (_owner, oldest) = self._items.popitem(last=False)
            self._bytes -= self._weight(oldest)

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0


def _blit(painter: QPainter, x: float, y: float, pixmap: QPixmap) -> None:
    """把畫好的圖原樣貼上，不縮放；x、y 是螢幕上的像素。"""
    from_world, _ok = (painter.worldTransform().inverted()[0] * painter.deviceTransform()).inverted()
    painter.save()
    painter.setWorldTransform(QTransform.fromTranslate(x, y) * from_world)
    painter.drawPixmap(0, 0, pixmap)
    painter.restore()


class CourseItemDelegate(QStyledItemDelegate):
    """在 QListView 中高效繪製「卡片檢視」與「清單檢視」。"""

    CARD_MARGIN = 6
    CARD_PAD = 8

    LIST_ROW_HEIGHT = 118
    LIST_ROW_MIN = 96  # 再矮就放不下徽章
    STAR = 13
    SWATCH = 11
    MARK_GAP = 3
    MAX_SWATCHES = 5
    LIST_MARGIN_X = 4
    LIST_MARGIN_Y = 5

    CHECKBOX_SIZE = 22
    ACTION_SIZE = 24
    ACTION_GAP = 2

    def __init__(
        self,
        thumb_loader: AsyncThumbnailLoader,
        colors: ThemeColors = LIGHT_COLORS,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._thumb_loader = thumb_loader
        self._colors = colors
        self._view_mode = ViewMode.GRID
        self._check_mode = False
        self._hover_pos: QPoint | None = None
        self._uploads: dict[int, int] = {}
        self._dragged: frozenset[int] = frozenset()
        self._palettes: dict[str, str] = {}
        self._swatches: dict[str, list[QColor]] = {}
        self._cards = PictureCache(48)  # 4K 螢幕整面都是卡片大約要 33 MB
        self._pieces = PictureCache(12)
        self._widths: dict[tuple[str, bool], int] = {}
        self._changing = QTimer(self)
        self._changing.setSingleShot(True)
        self._changing.setInterval(200)
        self._once: set[tuple] = set()  # 這段時間直接畫過一次的卡片
        self._changing.timeout.connect(self._once.clear)
        self._card_size = CARD_SIZE_DEFAULT
        role = fluent.FontRole
        self._title_font = fluent.font_for_role(role.BodyStrong)
        self._caption_font = fluent.font_for_role(role.Caption)
        self._title_fm = QFontMetrics(self._title_font)
        self._caption_fm = QFontMetrics(self._caption_font)

    def set_uploads(self, uploads: dict[int, int]) -> None:
        """正在上傳的課程與百分比。"""
        self._uploads = dict(uploads)

    def uploading_ids(self) -> set[int]:
        return set(self._uploads)

    def set_dragged(self, ids: list[int]) -> None:
        """正在拖曳的課程會畫淡一點。"""
        self._dragged = frozenset(ids)

    def set_palettes(self, palettes: dict[str, str]) -> None:
        """每張封面的顏色；畫到那門課時才換算。"""
        self._palettes = palettes
        self._swatches = {}
        self.forget_cards()

    def forget_cards(self) -> None:
        """課程資料、配色或封面顏色改變後呼叫；封面圖載入完成會自動重畫。"""
        self._cards.clear()
        self._pieces.clear()
        self._widths.clear()

    def swatches_for(self, course: Course) -> list[QColor]:
        name = course.image_filename
        if name not in self._swatches:
            palette = parse_palette(self._palettes.get(name, ""))[: self.MAX_SWATCHES]
            self._swatches[name] = [QColor(*rgb) for rgb, _share in palette]
        return self._swatches[name]

    def sizes_changing(self) -> None:
        """大小正在連續變化：每種大小只出現一次，這段時間直接畫，不把整張卡片另外存起來。"""
        self._changing.start()

    def set_card_size(self, size: int) -> None:
        if size != self._card_size:
            self.sizes_changing()
        self._card_size = size

    def list_row_height(self) -> int:
        """拉桿的每一段都會改變列高，最小時剛好放得下徽章。"""
        if self._card_size >= CARD_SIZE_DEFAULT:
            return round(self.LIST_ROW_HEIGHT * self._card_size / CARD_SIZE_DEFAULT)
        part = (self._card_size - CARD_SIZE_MIN) / (CARD_SIZE_DEFAULT - CARD_SIZE_MIN)
        return round(self.LIST_ROW_MIN + (self.LIST_ROW_HEIGHT - self.LIST_ROW_MIN) * part)

    def upload_percent(self, course: Course) -> int | None:
        return self._uploads.get(int(course.id)) if course.id is not None else None

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        self.forget_cards()

    def set_view_mode(self, mode: ViewMode) -> None:
        self._view_mode = mode

    def set_check_mode(self, enabled: bool) -> None:
        """批次模式：有任何課程被勾選時，所有勾選框都顯示。"""
        self._check_mode = enabled

    def set_hover_pos(self, pos: QPoint | None) -> None:
        self._hover_pos = pos

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        view = option.widget
        if self._view_mode == ViewMode.GRID:
            # 卡片就是拉桿設定的寬度，不撐滿整排，拖動時才會漸漸變大變小；剩下的空間平均留在卡片之間
            card = cell = self._card_size
            if view is not None:
                # IconMode 在可視區內還會預留捲軸寬度，固定扣除以免捲軸出現時欄數跳動。
                available = view.width() - 2 * view.verticalScrollBar().sizeHint().width()
                card = min(card, available)
                cell = available // (available // card)
            inset = self.CARD_MARGIN + self.CARD_PAD
            return QSize(cell, round((card - 2 * inset) * 10 / 16) + self._card_body_height() + 2 * inset)
        viewport_width = view.viewport().width() if view is not None else 760
        return QSize(max(1, viewport_width - 8), self.list_row_height())

    # ------------------------------------------------------------------
    # 幾何
    # ------------------------------------------------------------------

    def _card_body_height(self) -> int:
        """封面以下的高度：兩行課名、講師、星星與顏色、價格與膠囊、保存刻度。"""
        return 8 + 2 * self._title_fm.height() + 4 + self._caption_fm.height() + 5 + self.STAR + 7 + self._pill_height() + 9 + 4

    def _pill_height(self) -> int:
        return self._caption_fm.height() + 6

    def _card_width(self, outer: QRect) -> int:
        """卡片（含外距）的寬度；格子比卡片寬時，右邊留白。"""
        return min(self._card_size, outer.width())

    def _card_rect(self, outer: QRect) -> QRectF:
        m = self.CARD_MARGIN
        return QRectF(QRect(outer.left(), outer.top(), self._card_width(outer), outer.height()).adjusted(m, m, -m, -m))

    def _row_rect(self, outer: QRect) -> QRectF:
        return QRectF(outer.adjusted(self.LIST_MARGIN_X, self.LIST_MARGIN_Y, -self.LIST_MARGIN_X, -self.LIST_MARGIN_Y))

    def thumb_rect(self, outer: QRect) -> QRectF:
        if self._view_mode == ViewMode.GRID:
            pad = self.CARD_PAD
            cover = self._card_rect(outer).adjusted(pad, pad, -pad, -pad)
            return QRectF(cover.left(), cover.top(), cover.width(), round(cover.width() * 10 / 16))
        row = self._row_rect(outer)
        pad = 8
        h = row.height() - pad * 2
        width = min(round(h * 16.0 / 9.0), round(row.width() * 0.32))
        return QRectF(row.left() + pad, row.top() + pad, width, h)

    def checkbox_rect(self, outer_rect: QRect) -> QRect:
        """勾選框實際繪製位置（縮圖左上角）。"""
        thumb = self.thumb_rect(outer_rect)
        inset = 5
        return QRect(int(thumb.left()) + inset, int(thumb.top()) + inset, self.CHECKBOX_SIZE, self.CHECKBOX_SIZE)

    def checkbox_hit_rect(self, outer_rect: QRect) -> QRect:
        """滑鼠點擊判定範圍（比繪製範圍稍大，較好點）。"""
        return self.checkbox_rect(outer_rect).adjusted(-6, -6, 6, 6)

    def actions_for(self, course: Course) -> list[str]:
        return hover_actions_for(course)

    def action_tip(self, action: str, _course: Course) -> str:
        return {
            ACTION_OPEN_URL: S.qa_open_url,
            ACTION_OPEN_FOLDER: S.qa_open_folder,
            ACTION_COPY_CODE: S.qa_copy_code,
            ACTION_EDIT: S.qa_edit,
        }[action]

    def _actions_origin(self, outer: QRect) -> tuple[int, int]:
        """快捷按鈕的（右緣, 上緣）。"""
        if self._view_mode == ViewMode.GRID:
            thumb = self.thumb_rect(outer)
            return int(thumb.right()) - 5, int(thumb.top()) + 5
        row = self._row_rect(outer)
        return int(row.right()) - 12, int(row.bottom()) - 10 - self.ACTION_SIZE

    def hover_action_rects(self, outer_rect: QRect, course: Course) -> list[tuple[str, QRect]]:
        actions = self.actions_for(course)
        s, gap = self.ACTION_SIZE, self.ACTION_GAP
        right, top = self._actions_origin(outer_rect)
        left = right - (len(actions) * s + (len(actions) - 1) * gap)
        return [(a, QRect(left + i * (s + gap), top, s, s)) for i, a in enumerate(actions)]

    def hover_action_at(self, outer_rect: QRect, course: Course, pos: QPoint) -> str | None:
        for action, rect in self.hover_action_rects(outer_rect, course):
            if rect.adjusted(-2, -2, 2, 2).contains(pos):
                return action
        return None

    # ------------------------------------------------------------------
    # 繪製入口
    # ------------------------------------------------------------------

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        course: Course | None = index.data(COURSE_ROLE)
        if course is None:
            return
        site_label: str = index.data(SITE_LABEL_ROLE) or ""
        is_checked = bool(index.data(CHECKED_ROLE))
        expiry = index.data(EXPIRY_ROLE)
        info = index.data(INFO_ROLE) or ("", [], False)

        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_dragged = course.id in self._dragged
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver) and not is_dragged
        if is_dragged:
            painter.setOpacity(0.45)
        state = (is_selected, is_hovered, is_checked)
        self._paint_cached(painter, option.rect, course, site_label, state, expiry, info)

        if option.state & QStyle.StateFlag.State_HasFocus:
            rect = self._card_rect(option.rect) if self._view_mode == ViewMode.GRID else self._row_rect(option.rect)
            painter.setPen(QPen(QColor(self._colors.text_primary), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 11, 11)
        if is_checked or is_hovered or self._check_mode:
            self._paint_checkbox(painter, self.checkbox_rect(option.rect), is_checked)
        if is_hovered:
            self._paint_hover_actions(painter, option.rect, course)
        painter.restore()

    def _layout_key(self) -> tuple:
        """除了格子大小以外，會改變卡片排版的設定。"""
        return self._view_mode, self._card_size

    @staticmethod
    def _picture(painter: QPainter, width: float, height: float, back: QColor, draw: Callable[[QPainter], None]) -> QPixmap:
        """照 painter 的字型與螢幕縮放另外畫一張圖。"""
        ratio = painter.device().devicePixelRatioF()
        pixmap = QPixmap(max(1, math.ceil(width * ratio)), max(1, math.ceil(height * ratio)))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(back)
        inner = QPainter(pixmap)
        try:
            inner.setRenderHints(painter.renderHints())
            inner.setFont(painter.font())
            draw(inner)
        finally:
            inner.end()
        pixmap.setDevicePixelRatio(1.0)
        return pixmap

    def _piece(
        self, painter: QPainter, rect: QRectF, key: tuple, draw: Callable[[QPainter, QRectF], None],
        back: QColor = QColor(0, 0, 0, 0),  # noqa: B008
    ) -> None:
        """卡片上的一小塊（文字、膠囊、星星）。內容不變就重複使用同一張小圖，拖動大小拉桿時才不必每一格重畫文字。

        文字要給後面的底色 back，邊緣才會和直接畫在卡片上一樣清楚。
        """
        key = (*key, rect.width(), rect.height(), painter.device().devicePixelRatioF(), back.rgba())
        pixmap = self._pieces.get(key)
        if pixmap is None:
            local = QRectF(0, 0, rect.width(), rect.height())
            pixmap = self._picture(painter, rect.width(), rect.height(), back, lambda p: draw(p, local))
            self._pieces.put(key, pixmap)
        at = painter.deviceTransform().map(rect.topLeft())
        _blit(painter, nearest_pixel(at.x()), nearest_pixel(at.y()), pixmap)

    def _advance(self, text: str, *, title: bool = False) -> int:
        """文字的寬度；量一次之後記著。"""
        key = text, title
        if key not in self._widths:
            if len(self._widths) > 5000:
                self._widths.clear()
            self._widths[key] = (self._title_fm if title else self._caption_fm).horizontalAdvance(text)
        return self._widths[key]

    def _text(
        self, painter: QPainter, left: int, top: int, width: int, text: str, color: str, back: QColor,
        *, title: bool = False, height: int = 0,
    ) -> None:
        """靠左的一行文字；寬度只取文字需要的，卡片大小改變時小圖才能繼續用。"""
        if not text:
            return
        font, fm = (self._title_font, self._title_fm) if title else (self._caption_font, self._caption_fm)
        box = QRectF(left, top, min(width, self._advance(text, title=title) + 2), height or fm.height())

        def draw(p: QPainter, r: QRectF) -> None:
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(r, _ALIGN_LINE, text)

        self._piece(painter, box, ("text", text, title, color), draw, back)

    def _pill(self, painter: QPainter, rect: QRectF, text: str, tone: Tone, icon: str) -> None:
        def draw(p: QPainter, r: QRectF) -> None:
            p.setFont(self._caption_font)
            paint_chip(p, r, text, self._colors, tone, icon)

        self._piece(painter, rect, ("pill", text, tone, icon), draw)

    def _paint_cached(self, painter: QPainter, rect: QRect, course, site_label, state, expiry, info) -> None:
        """貼上畫好的卡片，沒有才畫；之後 painter 的原點會對齊螢幕像素，疊在上面的按鈕才對得準。"""
        cover = self._thumb_loader.request_pixmap(course.image_filename) if course.image_filename else None
        grid = self._view_mode == ViewMode.GRID
        # 卡片右邊的留白不算在內，拉動視窗時同一張圖才能繼續用
        size = QSize(self._card_width(rect) if grid else rect.width(), rect.height())
        key = (
            id(course), size.width(), size.height(), painter.device().devicePixelRatioF(), *self._layout_key(), state,
            expiry, self.upload_percent(course), cover.cacheKey() if cover is not None else 0,
        )
        # 縮放 125% 時格子會落在半個像素上，對齊整數位置文字才不會變糊
        to_device = painter.deviceTransform()
        at = to_device.map(QPointF(rect.topLeft()))
        x, y = nearest_pixel(at.x()), nearest_pixel(at.y())
        shift = to_device.inverted()[0].map(QPointF(x, y)) - QPointF(rect.topLeft())
        draw = self._paint_grid_card if grid else self._paint_list_row
        pixmap = self._cards.get(key)
        if pixmap is None and self._changing.isActive() and key not in self._once:
            self._once.add(key)  # 同樣大小又出現一次，才值得另外存起來
            painter.translate(shift)
            painter.save()
            draw(painter, QRect(rect.topLeft(), size), course, site_label, state, expiry, info)
            painter.restore()
            return
        if pixmap is None:
            pixmap = self._picture(
                painter, size.width(), size.height(), QColor(0, 0, 0, 0),
                lambda p: draw(p, QRect(QPoint(0, 0), size), course, site_label, state, expiry, info),
            )
            self._cards.put(key, pixmap, course)
        _blit(painter, x, y, pixmap)
        painter.translate(shift)

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802
        """快捷按鈕的提示文字。"""
        course: Course | None = index.data(COURSE_ROLE) if index.isValid() else None
        if course is not None and event is not None:
            action = self.hover_action_at(option.rect, course, event.pos())
            if action is not None:
                QToolTip.showText(event.globalPos(), self.action_tip(action, course), view)
                return True
            if self._view_mode == ViewMode.GRID:
                QToolTip.showText(event.globalPos(), card_tooltip(course, index.data(INFO_ROLE)), view, option.rect)
                return True
        return super().helpEvent(event, view, option, index)

    # ------------------------------------------------------------------
    # 共用元件
    # ------------------------------------------------------------------

    def _frame_colors(self, state: tuple[bool, bool, bool]) -> tuple[QColor, QColor, float]:
        c = self._colors
        is_selected, is_hovered, is_checked = state
        bg = QColor(c.bg_card_selected if is_selected else c.bg_card_hover if is_hovered else c.bg_card)
        border = QColor(c.accent if is_selected else c.border_strong if is_hovered else c.border)
        width = 2.0 if is_selected else 1.0
        if is_checked and not is_selected:
            # 粗外框只代表「選取中」；已勾選的課程用淡色底和勾選框表示
            bg = QColor(c.bg_card_selected)
            border = QColor(c.accent)
        return bg, border, width

    def _paint_checkbox(self, painter: QPainter, box: QRect, is_checked: bool) -> None:
        c = self._colors
        rect = QRectF(box)
        path = QPainterPath()
        path.addRoundedRect(rect, 5.0, 5.0)
        painter.save()
        if is_checked:
            painter.fillPath(path, QColor(c.accent))
            painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
            painter.drawPath(path)
            pen = QPen(QColor(c.accent_fg), 2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            w, h, x0, y0 = rect.width(), rect.height(), rect.left(), rect.top()
            painter.drawPolyline(
                [
                    QPointF(x0 + w * 0.24, y0 + h * 0.52),
                    QPointF(x0 + w * 0.43, y0 + h * 0.70),
                    QPointF(x0 + w * 0.77, y0 + h * 0.32),
                ]
            )
        else:
            painter.fillPath(path, QColor(18, 22, 32, 150))
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1.6))
            painter.drawPath(path)
        painter.restore()

    def _paint_hover_actions(self, painter: QPainter, outer_rect: QRect, course: Course) -> None:
        c = self._colors
        on_image = self._view_mode == ViewMode.GRID
        painter.save()
        for action, rect in self.hover_action_rects(outer_rect, course):
            hot = self._hover_pos is not None and rect.adjusted(-2, -2, 2, 2).contains(self._hover_pos)
            r = QRectF(rect)
            path = QPainterPath()
            path.addRoundedRect(r, 7.0, 7.0)
            if hot:
                painter.fillPath(path, QColor(c.accent))
                icon_color = QColor(c.accent_fg)
            elif on_image:
                painter.fillPath(path, QColor(18, 22, 32, 185))
                icon_color = QColor("#FFFFFF")
            else:
                painter.fillPath(path, QColor(c.bg_surface))
                painter.setPen(QPen(QColor(c.border_strong), 1.0))
                painter.drawPath(path)
                icon_color = QColor(c.text_secondary)
            draw_icon(painter, _ACTION_ICONS[action], r.adjusted(5, 5, -5, -5), icon_color)
        painter.restore()

    def paint_cover(self, painter: QPainter, rect: QRectF, course: Course, *, font_pt: int) -> None:
        pixmap: QPixmap | None = None
        if course.image_filename:
            pixmap = self._thumb_loader.request_pixmap(course.image_filename)

        if pixmap is not None and not pixmap.isNull():
            pw, ph = pixmap.width(), pixmap.height()
            if pw > 0 and ph > 0:
                target_ratio = rect.width() / max(1.0, rect.height())
                if pw / ph > target_ratio:
                    crop_w = round(ph * target_ratio)
                    src_rect = QRectF((pw - crop_w) // 2, 0, crop_w, ph)
                else:
                    crop_h = round(pw / target_ratio)
                    src_rect = QRectF(0, (ph - crop_h) // 2, pw, crop_h)
                painter.drawPixmap(rect, pixmap, src_rect)
                return

        label, bg_hex = get_placeholder_info(course.instructor, course.title)
        paint_placeholder(painter, rect, label, bg_hex, font_pt)

    def _paint_corner_badge(self, painter: QPainter, thumb: QRectF, badge: tuple[str, Tone] | None) -> None:
        if badge is None:
            return
        text, tone = badge
        bg, fg = self._colors.solid_tone(tone)
        font = QFont(painter.font())
        font.setPointSize(8)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        h = fm.height() + 6
        check_width = 14 if tone == Tone.SUCCESS else 0
        w = min(fm.horizontalAdvance(text) + 14 + check_width, thumb.width() - 12)
        rect = QRectF(thumb.left() + 6, thumb.bottom() - 6 - h, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, 5.0, 5.0)
        painter.fillPath(path, QColor(bg))
        if tone == Tone.NEUTRAL:  # 中性底色可能和封面圖接近，加外框分開
            painter.setPen(QPen(QColor(self._colors.border_strong), 1.0))
            painter.drawPath(path)
        if check_width:
            draw_icon(painter, "check", QRectF(rect.x() + 5, rect.center().y() - 6, 12, 12), QColor(fg))
            rect.adjust(check_width, 0, 0, 0)
        painter.setPen(QColor(fg))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                         fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width() - 8)))

    def _paint_pill(self, painter: QPainter, rect: QRectF, text: str, tone: Tone) -> None:
        bg, fg = (QColor(color) for color in self._colors.tone(tone))
        path = QPainterPath()
        path.addRoundedRect(rect, 4.5, 4.5)
        painter.fillPath(path, bg)
        painter.setPen(fg)
        if self._colors.is_high_contrast:  # 高對比的膠囊和卡片同為黑底，靠外框分辨
            painter.drawPath(path)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_badge_row(
        self,
        painter: QPainter,
        base_font: QFont,
        course: Course,
        left: int,
        top: int,
        max_width: int,
    ) -> tuple[int, int]:
        """屬性徽章 │ #標籤，空間不夠時以 +N 收尾。回傳（右緣, 下緣）；沒有徽章時就是（left, top）。"""
        c = self._colors
        tag_font = QFont(base_font)
        tag_font.setPointSize(8)
        painter.setFont(tag_font)
        fm = QFontMetrics(tag_font)
        pill_h = fm.height() + 5

        items: list[tuple[str, str, Tone]] = [(t, _K_ATTR, tone) for t, tone in attr_badges_for(course)]
        items += [(f"#{t}", _K_TAG, Tone.NEUTRAL) for t in course.tags]
        if not items:
            return left, top
        x = left
        right_edge = left + max_width
        for idx, (text, kind, tone) in enumerate(items):
            remaining = len(items) - idx
            # 屬性與標籤之間有分隔線；後面還有東西時，先留好「+N」的位置
            gap = 9 if idx and items[idx - 1][1] != kind else 0
            reserve = 39 if remaining > 1 else 0
            pill_w = fm.horizontalAdvance(text) + 14
            if idx and x + gap + pill_w + reserve > right_edge:
                more = f"+{remaining}"
                more_w = fm.horizontalAdvance(more) + 12
                self._paint_pill(painter, QRectF(x, top, more_w, pill_h), more, Tone.NEUTRAL)
                x += more_w + 5
                break
            if gap:
                painter.setPen(QPen(QColor(c.border_strong), 1.0))
                painter.drawLine(QPointF(x + 2, top + 3), QPointF(x + 2, top + pill_h - 3))
                x += gap
            draw_w = max(24, min(pill_w, right_edge - x - reserve))
            shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, draw_w - 10)
            self._paint_pill(painter, QRectF(x, top, draw_w, pill_h), shown, tone)
            x += draw_w + 5
        return x, top + pill_h

    def _paint_info(
        self,
        painter: QPainter,
        base_font: QFont,
        info: tuple[str, list[str], bool],
        left: int,
        top: int,
        width: int,
        bottom_limit: int,
        *,
        max_lines: int,
    ) -> None:
        kind, lines, warn = info
        if not lines:
            return
        c = self._colors
        font = QFont(base_font)
        font.setPointSize(9)
        painter.setFont(font)
        fm = QFontMetrics(font)
        if top + fm.height() > bottom_limit + 2:  # 放不下就整行不畫，圖示也不可以畫到卡片外面
            return
        x = left
        avail = width
        if kind == INFO_FOLDER:
            icon_rect = QRectF(left, top + (fm.height() - 13) / 2 + 1, 13, 13)
            draw_icon(painter, "folder", icon_rect, QColor(c.text_muted))
            x += 18
            avail -= 18
            painter.setPen(QColor(c.warn_fg if warn else c.text_muted))
            text = lines[0]
            elide = Qt.TextElideMode.ElideMiddle if not warn and ("\\" in text or "/" in text) else Qt.TextElideMode.ElideRight
            painter.drawText(
                QRect(x, top, avail, fm.height() + 2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                fm.elidedText(text, elide, avail),
            )
            return
        painter.setPen(QColor(c.text_secondary))
        if max_lines >= 2:
            line1, line2 = wrap_two_lines("\n".join(lines), fm, avail)
            draw = [ln for ln in (line1, line2) if ln]
        else:
            draw = [fm.elidedText(" ".join(lines), Qt.TextElideMode.ElideRight, avail)]
        y = top
        for ln in draw:
            if y + fm.height() > bottom_limit + 2:
                break
            painter.drawText(QRect(x, y, avail, fm.height() + 2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ln)
            y += fm.height() + 1

    def _meta_text(self, course: Course, site_label: str) -> str:
        parts = [course.instructor.strip() or S.card_no_instructor]
        if site_label:
            parts.append(site_label)
        return " · ".join(parts)

    @classmethod
    def _marks_width(cls, count: int, side: int) -> int:
        return max(0, count * (side + cls.MARK_GAP) - cls.MARK_GAP)

    def _paint_stars(self, painter: QPainter, x: float, top: float, rating: int) -> None:
        """五顆星：評分幾顆就填滿幾顆，其餘只有外框。"""
        outline, filled = outline_and_filled("star")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for n in range(MAX_RATING):
            painter.save()
            painter.translate(x + n * (self.STAR + self.MARK_GAP), top)
            painter.scale(self.STAR, self.STAR)
            full = n < rating
            painter.fillPath(filled if full else outline, QColor(self._colors.accent if full else self._colors.text_muted))
            painter.restore()
        painter.restore()

    def _paint_swatches(self, painter: QPainter, x: float, top: float, colors: list[QColor]) -> None:
        border, step = QColor(self._colors.border_control), self.SWATCH + self.MARK_GAP

        def draw(p: QPainter, r: QRectF) -> None:
            p.setPen(QPen(border, 1))
            for n, color in enumerate(colors):
                p.setBrush(color)
                p.drawEllipse(QRectF(r.left() + 1 + n * step, r.top() + 1, self.SWATCH, self.SWATCH))

        box = QRectF(x - 1, top - 1, len(colors) * step - self.MARK_GAP + 2, self.SWATCH + 2)
        self._piece(painter, box, ("dots", border.rgba(), *(c.rgba() for c in colors)), draw)

    # ------------------------------------------------------------------
    # 卡片檢視
    # ------------------------------------------------------------------

    def _paint_card_frame(self, painter: QPainter, card: QRectF, state: tuple[bool, bool, bool]) -> None:
        bg, border, border_w = self._frame_colors(state)
        painter.setPen(QPen(border, border_w))
        painter.setBrush(bg)
        edge = border_w / 2
        painter.drawRoundedRect(card.adjusted(edge, edge, -edge, -edge), 8.0, 8.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_rounded_cover(
        self, painter: QPainter, thumb: QRectF, course: Course, *, radius: float, font_pt: int,
        badge: tuple[str, Tone] | None = None,
    ) -> None:
        path = QPainterPath()
        path.addRoundedRect(thumb, radius, radius)
        painter.save()
        painter.setClipPath(path)
        self.paint_cover(painter, thumb, course, font_pt=font_pt)
        self._paint_corner_badge(painter, thumb, badge)
        painter.restore()

    def _paint_grid_card(self, painter, outer_rect, course, site_label, state, expiry, _info) -> None:
        c = self._colors
        back = self._frame_colors(state)[0]
        self._paint_card_frame(painter, self._card_rect(outer_rect), state)
        thumb = self.thumb_rect(outer_rect)
        self._paint_rounded_cover(painter, thumb, course, radius=6, font_pt=20, badge=watch_badge_for(course))

        left, width = int(thumb.left()), int(thumb.width())
        y = int(thumb.bottom()) + 8

        # 課名固定佔兩行，同一列卡片的資訊才會對齊
        tfm, cfm = self._title_fm, self._caption_fm
        for n, line in enumerate(wrap_two_lines(course.title, tfm, width)):
            self._text(painter, left, y + n * tfm.height(), width, line, c.text_primary, back, title=True)
        y += 2 * tfm.height() + 4

        meta = cfm.elidedText(self._meta_text(course, site_label), Qt.TextElideMode.ElideRight, width)
        self._text(painter, left, y, width, meta, c.text_secondary, back)
        y += cfm.height() + 5

        # 星星（左）＋ 封面顏色（右）；卡片很窄時少畫幾個顏色
        stars = QRectF(left, y, self._marks_width(MAX_RATING, self.STAR), self.STAR)
        self._piece(painter, stars, ("stars", course.rating), lambda p, r: self._paint_stars(p, r.x(), r.y(), course.rating))
        room = width - self._marks_width(MAX_RATING, self.STAR) - 8
        colors = self.swatches_for(course)[: max(0, (room + self.MARK_GAP) // (self.SWATCH + self.MARK_GAP))]
        colors_w = self._marks_width(len(colors), self.SWATCH)
        self._paint_swatches(painter, left + width - colors_w, y + (self.STAR - self.SWATCH) / 2, colors)
        y += self.STAR + 7

        # 價格（左）＋ 狀態膠囊（右）；放不下時先拿掉圖示，再不行就不顯示價格（切掉一半的數字會看錯）
        percent = self.upload_percent(course)
        text, tone, icon = card_pill_for(course, expiry, percent)
        pill_h = self._pill_height()
        price = format_price(course.price_amount, course.price_currency)
        text_w, price_w = self._advance(text), self._advance(price)
        if icon and price_w > width - text_w - 40:
            icon = ""
        pill_w = min(width, text_w + (34 if icon else 18))
        self._pill(painter, QRectF(left + width - pill_w, y, pill_w, pill_h), text, tone, icon)
        if price_w <= width - pill_w - 6:
            color = c.text_secondary if course.is_wishlist else c.text_primary
            self._text(painter, left, y, width, price, color, back, height=pill_h)
        y += pill_h + 9
        steps = step_state(course, percent)
        self._piece(painter, QRectF(left, y, width, 4), ("steps", steps), lambda p, r: paint_steps(p, r, steps, c))

    # ------------------------------------------------------------------
    # 清單檢視
    # ------------------------------------------------------------------

    def _paint_list_row(self, painter, outer_rect, course, site_label, state, expiry, info) -> None:
        c = self._colors
        row = self._row_rect(outer_rect)
        bg, border, border_w = self._frame_colors(state)
        row_path = QPainterPath()
        row_path.addRoundedRect(row, 8.0, 8.0)
        painter.fillPath(row_path, bg)

        thumb = self.thumb_rect(outer_rect)
        clip = QPainterPath()
        clip.addRoundedRect(thumb, 6.0, 6.0)
        painter.save()
        painter.setClipPath(clip)
        self.paint_cover(painter, thumb, course, font_pt=16)
        self._paint_corner_badge(painter, thumb, corner_badge_for(course, expiry))
        painter.restore()
        painter.setPen(QPen(border, border_w))
        painter.drawPath(row_path)

        left = int(thumb.right()) + 14
        width = int(row.right()) - left - 14
        if width <= 40:
            return
        y = int(row.top()) + 9
        base_font = painter.font()

        # 第一列：標題（左）＋ 價格（右）
        title_font = QFont(base_font)
        title_font.setPointSize(11)
        title_font.setBold(True)
        tfm = QFontMetrics(title_font)
        price = format_price(course.price_amount, course.price_currency)
        price_w = 0
        if price:
            price_font = QFont(base_font)
            price_font.setPointSize(10)
            price_font.setBold(True)
            painter.setFont(price_font)
            pfm = QFontMetrics(price_font)
            price_w = pfm.horizontalAdvance(price) + 4
            painter.setPen(QColor(c.text_muted if course.is_wishlist else c.text_primary))
            painter.drawText(QRect(left + width - price_w, y, price_w, tfm.height() + 2), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, price)
        painter.setFont(title_font)
        painter.setPen(QColor(c.text_primary))
        title_w = max(40, width - price_w - (12 if price_w else 0))
        painter.drawText(
            QRect(left, y, title_w, tfm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            tfm.elidedText(course.title, Qt.TextElideMode.ElideRight, title_w),
        )
        y += tfm.height() + 3

        # 第二列：講師 · 平台
        meta_font = QFont(base_font)
        meta_font.setPointSize(9)
        mfm = QFontMetrics(meta_font)
        painter.setFont(meta_font)
        painter.setPen(QColor(c.text_secondary if course.instructor.strip() else c.text_muted))
        # 星星與封面顏色接在文字後面；放不下時縮短文字
        colors = self.swatches_for(course)
        stars_w = self._marks_width(MAX_RATING, self.STAR) + 12
        colors_w = self._marks_width(len(colors), self.SWATCH) + 12 if colors else 0
        room = max(0, width - stars_w - colors_w)
        meta = mfm.elidedText(self._meta_text(course, site_label), Qt.TextElideMode.ElideRight, room)
        line = QRect(left, y, room, mfm.height() + 2)
        painter.drawText(line, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, meta)
        x, middle = left + mfm.horizontalAdvance(meta) + 12, y + line.height() / 2
        self._paint_stars(painter, x, middle - self.STAR / 2, course.rating)
        self._paint_swatches(painter, x + stars_w, middle - self.SWATCH / 2, colors)
        y += mfm.height() + 6

        # 第三列：徽章；第四列：筆記或資料夾資訊（滑鼠移上時讓出右側快捷按鈕的空間）
        is_hovered = state[1]
        badge_w = info_w = width
        actions_top = int(row.bottom())
        if is_hovered:
            rects = self.hover_action_rects(outer_rect, course)
            if rects:
                info_w = max(40, rects[0][1].left() - 10 - left)
                actions_top = rects[0][1].top()
        bottom = int(row.bottom()) - 6
        # meta_font 和筆記、資料夾資訊同樣大小；徽章的高度見 _paint_badge_row
        badge_font = QFont(base_font)
        badge_font.setPointSize(8)
        badge_h = QFontMetrics(badge_font).height() + 5
        if y + badge_h > actions_top:  # 列高較小時，徽章也要讓開快捷按鈕
            badge_w = info_w
        if not info[1] or y + badge_h + 6 + mfm.height() <= bottom:
            _x, y = self._paint_badge_row(painter, base_font, course, left, y, badge_w)
            self._paint_info(painter, base_font, info, left, y + 6, info_w, bottom, max_lines=1)
            return
        # 列高縮小、放不下第四列時，把資訊接在徽章後面
        x, _y = self._paint_badge_row(painter, base_font, course, left, y, round(info_w * 0.6))
        x += 6 if x > left else 0
        if left + info_w - x > 60:
            self._paint_info(
                painter, base_font, info, x, y + (badge_h - mfm.height()) // 2, left + info_w - x, bottom, max_lines=1
            )
