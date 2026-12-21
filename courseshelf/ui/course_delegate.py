"""課程卡片網格與清單檢視的自訂繪製 Delegate。

v1.4 版面：
- 標題下方是「講師 · 平台」，價格靠右。
- 縮圖上最多一個角落徽章（連結過期／快到期 > 願望清單 > 觀看進度）。
- 屬性徽章（處理狀態、完整性、字幕、素材、雲端、硬碟）與 #標籤之間有分隔線。
- 沒有筆記時改顯示本機資料夾資訊，不再顯示「（尚無筆記）」。
- 勾選框只在滑鼠移上、已勾選或批次模式時出現；滑鼠移上時右上角出現快捷按鈕。
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip

from courseshelf.i18n import S
from courseshelf.image_store import get_placeholder_info
from courseshelf.models import (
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
from courseshelf.ui.icons import draw_icon
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors
from courseshelf.ui.thumb_loader import AsyncThumbnailLoader
from courseshelf.url_parser import CLOUD_BAIDU, CLOUD_GDRIVE, detect_cloud_provider, is_safe_https_url

# 快捷按鈕
ACTION_OPEN_URL = "open_url"
ACTION_OPEN_FOLDER = "open_folder"
ACTION_COPY_CODE = "copy_code"
ACTION_EDIT = "edit"
_ACTION_ICONS = {
    ACTION_OPEN_URL: "open",
    ACTION_OPEN_FOLDER: "folder",
    ACTION_COPY_CODE: "copy",
    ACTION_EDIT: "edit",
}

# 處理狀態徽章的色相（淺色主題文字色；底色取同色半透明）
WARN_HUE = "#854B00"
DANGER_HUE = "#A2222C"
SUCCESS_HUE = "#006544"
STATUS_COLORS: dict[str, str] = {
    DownloadStatus.DOWNLOADING.value: WARN_HUE,
    DownloadStatus.PENDING_EXTRACT.value: WARN_HUE,
    DownloadStatus.PENDING_UPLOAD.value: "#154BA6",
    DownloadStatus.UPLOADED_CLOUD.value: SUCCESS_HUE,
    DownloadStatus.ARCHIVED_HDD.value: "#5634AC",
    DownloadStatus.DUAL_BACKUP.value: SUCCESS_HUE,
}

# 徽章種類
_K_ATTR = "attr"
_K_TAG = "tag"


def _wrap_two_lines(text: str, fm: QFontMetrics, max_width: int) -> tuple[str, str]:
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

    # 英文標題優先在單字間折行，連續中文與過長的單字仍可在字元間折行。
    boundary = full_joined[split_idx - 1:split_idx + 1]
    if boundary.isascii() and boundary.isalnum():
        space = full_joined.rfind(" ", 0, split_idx)
        if space > 0:
            split_idx = space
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


def corner_badge_for(course: Course, expiry: ExpiryState | None) -> tuple[str, str] | None:
    """縮圖角落唯一的徽章：（文字, 底色）。"""
    if expiry == ExpiryState.EXPIRED:
        return S.card_expired, DANGER_HUE
    if expiry == ExpiryState.SOON:
        from datetime import date

        try:
            days = (date.fromisoformat(course.source_expires_on) - date.today()).days
        except ValueError:
            days = 0
        text = S.card_expires_today if days <= 0 else S.card_expires_in.format(days=days)
        return text, WARN_HUE
    if course.is_wishlist:
        return S.ownership_wishlist, "#7A4FD1"
    if course.watch_status == WatchStatus.COMPLETED.value:
        return S.watch_completed, SUCCESS_HUE
    if course.watch_status == WatchStatus.WATCHING.value:
        return S.watch_watching, "#2A66DA"
    return None


def attr_badges_for(course: Course) -> list[tuple[str, str]]:
    """屬性徽章（文字, 色相；空字串代表一般灰色）。"""
    badges: list[tuple[str, str]] = []
    if not course.is_wishlist and course.download_status in STATUS_COLORS:
        short = {
            DownloadStatus.DOWNLOADING.value: S.dl_downloading,
            DownloadStatus.PENDING_EXTRACT.value: S.dl_short_pending_extract,
            DownloadStatus.PENDING_UPLOAD.value: S.dl_short_pending_upload,
            DownloadStatus.UPLOADED_CLOUD.value: S.dl_short_uploaded_cloud,
            DownloadStatus.ARCHIVED_HDD.value: S.dl_short_archived_hdd,
            DownloadStatus.DUAL_BACKUP.value: S.dl_short_dual_backup,
        }[course.download_status]
        badges.append((short, STATUS_COLORS[course.download_status]))
    if course.integrity_status == IntegrityStatus.ONGOING.value:
        badges.append((S.integrity_ongoing, WARN_HUE))
    elif course.integrity_status == IntegrityStatus.DEFECTIVE.value:
        badges.append((S.integrity_defective, DANGER_HUE))
    sub_short = {
        SubtitleType.ZH_TW.value: S.badge_sub_zh_tw,
        SubtitleType.ZH_CN.value: S.badge_sub_zh_cn,
        SubtitleType.MACHINE_ZH.value: S.badge_sub_machine_zh,
        SubtitleType.FOREIGN.value: S.badge_sub_foreign,
        SubtitleType.NONE.value: S.badge_sub_none,
    }
    if course.subtitle_type in sub_short:
        badges.append((sub_short[course.subtitle_type], ""))
    if course.has_assets:
        badges.append((S.attr_has_assets, ""))
    if course.cloud_url.strip():
        provider = detect_cloud_provider(course.cloud_url)
        if provider == CLOUD_BAIDU:
            badges.append((S.badge_baidu, ""))
        elif provider == CLOUD_GDRIVE:
            badges.append(("GDrive", ""))
    if course.archive_media_label.strip():
        badges.append((course.archive_media_label.strip(), ""))
    return badges


class CourseItemDelegate(QStyledItemDelegate):
    """在 QListView 中高效繪製「卡片檢視」與「清單檢視」。"""

    CARD_OUTER_WIDTH = 284
    CARD_MIN_WIDTH = 250
    CARD_BODY_HEIGHT = 158
    CARD_MARGIN = 8

    LIST_ROW_HEIGHT = 118
    LIST_MARGIN_X = 10
    LIST_MARGIN_Y = 5

    CHECKBOX_SIZE = 22
    ACTION_SIZE = 28
    ACTION_GAP = 4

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

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors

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
            width = self.CARD_OUTER_WIDTH
            if view is not None:
                # IconMode 在可視區內還會預留捲軸寬度，固定扣除以免捲軸出現時欄數跳動。
                available = view.width() - 2 * view.verticalScrollBar().sizeHint().width()
                columns = max(1, available // self.CARD_MIN_WIDTH)
                width = max(self.CARD_MIN_WIDTH, min(460, available // columns))
            thumb_height = round((width - 2 * self.CARD_MARGIN) * 9 / 16)
            return QSize(width, thumb_height + self.CARD_BODY_HEIGHT + 2 * self.CARD_MARGIN)
        viewport_width = view.viewport().width() if view is not None else 760
        return QSize(max(1, viewport_width - 8), self.LIST_ROW_HEIGHT)

    # ------------------------------------------------------------------
    # 幾何
    # ------------------------------------------------------------------

    def _card_rect(self, outer: QRect) -> QRectF:
        m = self.CARD_MARGIN
        return QRectF(outer.adjusted(m, m, -m, -m))

    def _row_rect(self, outer: QRect) -> QRectF:
        return QRectF(outer.adjusted(self.LIST_MARGIN_X, self.LIST_MARGIN_Y, -self.LIST_MARGIN_X, -self.LIST_MARGIN_Y))

    def thumb_rect(self, outer: QRect) -> QRectF:
        if self._view_mode == ViewMode.GRID:
            card = self._card_rect(outer)
            return QRectF(card.left(), card.top(), card.width(), round(card.width() * 9.0 / 16.0))
        row = self._row_rect(outer)
        pad = 8
        h = row.height() - pad * 2
        width = min(round(h * 16.0 / 9.0), round(row.width() * 0.32))
        return QRectF(row.left() + pad, row.top() + pad, width, h)

    def checkbox_rect(self, outer_rect: QRect) -> QRect:
        """勾選框實際繪製位置（縮圖左上角）。"""
        thumb = self.thumb_rect(outer_rect)
        inset = 7
        return QRect(int(thumb.left()) + inset, int(thumb.top()) + inset, self.CHECKBOX_SIZE, self.CHECKBOX_SIZE)

    def checkbox_hit_rect(self, outer_rect: QRect) -> QRect:
        """滑鼠點擊判定範圍（比繪製範圍稍大，較好點）。"""
        return self.checkbox_rect(outer_rect).adjusted(-6, -6, 6, 6)

    def hover_action_rects(self, outer_rect: QRect, course: Course) -> list[tuple[str, QRect]]:
        actions = hover_actions_for(course)
        s, gap = self.ACTION_SIZE, self.ACTION_GAP
        total = len(actions) * s + (len(actions) - 1) * gap
        if self._view_mode == ViewMode.GRID:
            thumb = self.thumb_rect(outer_rect)
            right = int(thumb.right()) - 7
            top = int(thumb.top()) + 7
        else:
            row = self._row_rect(outer_rect)
            right = int(row.right()) - 12
            top = int(row.bottom()) - 10 - s
        left = right - total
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
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        state = (is_selected, is_hovered, is_checked)

        if self._view_mode == ViewMode.GRID:
            self._paint_grid_card(painter, option.rect, course, site_label, state, expiry, info)
        else:
            self._paint_list_row(painter, option.rect, course, site_label, state, expiry, info)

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

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802
        """快捷按鈕的提示文字。"""
        course: Course | None = index.data(COURSE_ROLE) if index.isValid() else None
        if course is not None and event is not None:
            action = self.hover_action_at(option.rect, course, event.pos())
            if action is not None:
                tips = {
                    ACTION_OPEN_URL: S.qa_open_url,
                    ACTION_OPEN_FOLDER: S.qa_open_folder,
                    ACTION_COPY_CODE: S.qa_copy_code,
                    ACTION_EDIT: S.qa_edit,
                }
                QToolTip.showText(event.globalPos(), tips[action], view)
                return True
        return super().helpEvent(event, view, option, index)

    # ------------------------------------------------------------------
    # 共用元件
    # ------------------------------------------------------------------

    def _frame_colors(self, state: tuple[bool, bool, bool]) -> tuple[QColor, QColor, float]:
        c = self._colors
        is_selected, is_hovered, is_checked = state
        bg = QColor(c.bg_card_selected if is_selected else c.bg_card_hover if is_hovered else c.bg_card)
        border = QColor(c.border_selected if is_selected else c.border_strong if is_hovered else c.border)
        width = 2.0 if is_selected else 1.0
        if is_checked and not is_selected:
            border = QColor(c.border_selected)
            width = 2.0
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
            draw_icon(painter, _ACTION_ICONS[action], r.adjusted(6, 6, -6, -6), icon_color)
        painter.restore()

    def _paint_thumbnail_or_placeholder(self, painter: QPainter, rect: QRectF, course: Course, *, font_pt: int) -> None:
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

    def _paint_corner_badge(self, painter: QPainter, thumb: QRectF, course: Course, expiry) -> None:
        badge = corner_badge_for(course, expiry)
        if badge is None:
            return
        text, hue = badge
        font = QFont(painter.font())
        font.setPointSize(8)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        h = fm.height() + 6
        check_width = 14 if hue == SUCCESS_HUE else 0
        w = min(fm.horizontalAdvance(text) + 14 + check_width, thumb.width() - 12)
        rect = QRectF(thumb.left() + 6, thumb.bottom() - 6 - h, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, 5.0, 5.0)
        painter.fillPath(path, QColor(hue))
        if check_width:
            draw_icon(painter, "check", QRectF(rect.x() + 5, rect.center().y() - 6, 12, 12), QColor("white"))
            rect.adjust(check_width, 0, 0, 0)
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                         fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width() - 8)))

    def _tinted(self, hue: str) -> tuple[QColor, QColor]:
        """依主題把色相轉成（底色, 文字色）。"""
        base = QColor(hue)
        bg = QColor(base)
        if self._colors.is_dark:
            bg.setAlpha(70)
            # 降低飽和度的同時提高亮度，深色底上的藍紫字也能維持可讀性。
            fg = QColor.fromHsl(base.hslHue(), 185, 205)
        else:
            bg.setAlpha(30)
            fg = base
        return bg, fg

    def _paint_badge_row(
        self,
        painter: QPainter,
        base_font: QFont,
        course: Course,
        left: int,
        top: int,
        max_width: int,
    ) -> int:
        """屬性徽章 │ #標籤，空間不夠時以 +N 收尾。回傳下一行的 y。"""
        c = self._colors
        tag_font = QFont(base_font)
        tag_font.setPointSize(8)
        painter.setFont(tag_font)
        fm = QFontMetrics(tag_font)
        pill_h = fm.height() + 5

        items: list[tuple[str, str, str]] = [(t, _K_ATTR, hue) for t, hue in attr_badges_for(course)]
        items += [(f"#{t}", _K_TAG, "") for t in course.tags]
        if not items:
            return top
        x = left
        right_edge = left + max_width
        prev_kind = ""
        for idx, (text, kind, hue) in enumerate(items):
            if prev_kind == _K_ATTR and kind == _K_TAG:
                # 屬性與標籤之間的分隔線
                if x + 9 >= right_edge:
                    break
                painter.setPen(QPen(QColor(c.border_strong), 1.0))
                sx = x + 2
                painter.drawLine(QPointF(sx, top + 3), QPointF(sx, top + pill_h - 3))
                x += 9
            prev_kind = kind
            remaining = len(items) - idx
            pill_w = min(fm.horizontalAdvance(text) + 14, max_width)
            reserve = 34 if remaining > 1 else 0
            if x > left and x + pill_w + reserve > right_edge:
                more = f"+{remaining}"
                more_w = fm.horizontalAdvance(more) + 12
                if x + more_w <= right_edge:
                    r = QRectF(x, top, more_w, pill_h)
                    path = QPainterPath()
                    path.addRoundedRect(r, 4.5, 4.5)
                    painter.fillPath(path, QColor(c.site_bg))
                    painter.setPen(QColor(c.site_fg))
                    painter.drawText(r, Qt.AlignmentFlag.AlignCenter, more)
                break
            draw_w = min(pill_w, right_edge - x)
            r = QRectF(x, top, draw_w, pill_h)
            path = QPainterPath()
            path.addRoundedRect(r, 4.5, 4.5)
            if kind == _K_TAG:
                bg, fg = QColor(c.tag_bg), QColor(c.tag_fg)
            elif hue:
                bg, fg = self._tinted(hue)
            else:
                bg, fg = QColor(c.site_bg), QColor(c.site_fg)
            painter.fillPath(path, bg)
            painter.setPen(fg)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, fm.elidedText(text, Qt.TextElideMode.ElideRight, max(10, int(draw_w - 10))))
            x += int(draw_w) + 5
        return top + pill_h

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
            if top + fm.height() <= bottom_limit + 2:
                painter.drawText(
                    QRect(x, top, avail, fm.height() + 2),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    fm.elidedText(text, elide, avail),
                )
            return
        painter.setPen(QColor(c.text_secondary))
        if max_lines >= 2:
            line1, line2 = _wrap_two_lines("\n".join(lines), fm, avail)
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
        return "  ·  ".join(parts)

    # ------------------------------------------------------------------
    # 卡片檢視
    # ------------------------------------------------------------------

    def _paint_grid_card(self, painter, outer_rect, course, site_label, state, expiry, info) -> None:
        c = self._colors
        card = self._card_rect(outer_rect)
        bg, border, border_w = self._frame_colors(state)
        card_path = QPainterPath()
        card_path.addRoundedRect(card, 8.0, 8.0)
        painter.fillPath(card_path, bg)

        thumb = self.thumb_rect(outer_rect)
        painter.save()
        painter.setClipPath(card_path)
        self._paint_thumbnail_or_placeholder(painter, thumb, course, font_pt=24)
        self._paint_corner_badge(painter, thumb, course, expiry)
        painter.restore()

        painter.setPen(QPen(QColor(c.border), 1.0))
        painter.drawLine(QPointF(card.left(), thumb.bottom()), QPointF(card.right(), thumb.bottom()))
        painter.setPen(QPen(border, border_w))
        painter.drawPath(card_path)

        pad = 14
        left = int(card.left()) + pad
        width = int(card.width()) - pad * 2
        y = int(thumb.bottom()) + 12
        base_font = painter.font()

        # 標題（最多兩行）
        title_font = QFont(base_font)
        title_font.setPointSize(11)
        title_font.setBold(True)
        painter.setFont(title_font)
        tfm = QFontMetrics(title_font)
        painter.setPen(QColor(c.text_primary))
        line1, line2 = _wrap_two_lines(course.title, tfm, width)
        for ln in (line1, line2):
            if ln:
                painter.drawText(QRect(left, y, width, tfm.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ln)
                y += tfm.height()
        y += 6

        # 講師 · 平台（左）＋ 價格（右）
        meta_font = QFont(base_font)
        meta_font.setPointSize(9)
        mfm = QFontMetrics(meta_font)
        price = format_price(course.price_amount, course.price_currency)
        price_w = 0
        if price:
            price_font = QFont(meta_font)
            price_font.setBold(True)
            painter.setFont(price_font)
            pfm = QFontMetrics(price_font)
            price_w = pfm.horizontalAdvance(price) + 4
            painter.setPen(QColor(c.text_muted if course.is_wishlist else c.text_primary))
            painter.drawText(QRect(left + width - price_w, y, price_w, mfm.height() + 2), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, price)
        painter.setFont(meta_font)
        painter.setPen(QColor(c.text_secondary if course.instructor.strip() else c.text_muted))
        meta_w = max(20, width - price_w - (8 if price_w else 0))
        painter.drawText(
            QRect(left, y, meta_w, mfm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            mfm.elidedText(self._meta_text(course, site_label), Qt.TextElideMode.ElideRight, meta_w),
        )
        y += mfm.height() + 11

        y = self._paint_badge_row(painter, base_font, course, left, y, width)
        y += 7
        self._paint_info(painter, base_font, info, left, y, width, int(card.bottom()) - 8, max_lines=2)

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
        self._paint_thumbnail_or_placeholder(painter, thumb, course, font_pt=16)
        self._paint_corner_badge(painter, thumb, course, expiry)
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
        painter.drawText(
            QRect(left, y, width, mfm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            mfm.elidedText(self._meta_text(course, site_label), Qt.TextElideMode.ElideRight, width),
        )
        y += mfm.height() + 6

        # 第三列：徽章；第四列：筆記或資料夾資訊（滑鼠移上時讓出右側快捷按鈕空間）
        y = self._paint_badge_row(painter, base_font, course, left, y, width)
        y += 6
        is_hovered = state[1]
        info_w = width
        if is_hovered:
            rects = self.hover_action_rects(outer_rect, course)
            if rects:
                info_w = max(40, rects[0][1].left() - 10 - left)
        self._paint_info(painter, base_font, info, left, y, info_w, int(row.bottom()) - 6, max_lines=1)
