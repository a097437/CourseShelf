"""課程卡片網格與清單檢視的自訂繪製 Delegate（支援 16:9 縮圖、預設色塊、站別、標籤與兩行筆記）。"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from courseshelf.i18n import S
from courseshelf.image_store import get_placeholder_info
from courseshelf.models import (
    Course,
    DownloadStatus,
    SubtitleType,
    ViewMode,
    WatchStatus,
    format_price,
)
from courseshelf.ui.course_model import CHECKED_ROLE, COURSE_ROLE, SITE_LABEL_ROLE
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors
from courseshelf.ui.thumb_loader import AsyncThumbnailLoader
from courseshelf.url_parser import detect_cloud_provider_label


def _wrap_two_lines(text: str, fm: QFontMetrics, max_width: int) -> tuple[str, str]:
    """將多行文字壓成最多兩行顯示，超出第二行寬度時自動加上省略號。"""
    if max_width <= 10 or not text.strip():
        return ("", "")

    paragraphs = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not paragraphs:
        return ("", "")

    # 若使用者本來就分成多行，優先保留第一行換行結構
    first_para = paragraphs[0]
    if fm.horizontalAdvance(first_para) <= max_width:
        line1 = first_para
        remainder = " ".join(paragraphs[1:])
        line2 = fm.elidedText(remainder, Qt.TextElideMode.ElideRight, max_width) if remainder else ""
        return (line1, line2)

    # 第一段本身超過一行寬度時，按字元切出第一行，剩餘與後續段落合併成第二行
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

    line1 = full_joined[:split_idx].rstrip()
    rest = full_joined[split_idx:].lstrip()
    line2 = fm.elidedText(rest, Qt.TextElideMode.ElideRight, max_width) if rest else ""
    return (line1, line2)


class CourseItemDelegate(QStyledItemDelegate):
    """在 QListView 中高效繪製「卡片檢視」與「清單檢視」。"""

    CARD_OUTER_WIDTH = 284
    CARD_OUTER_HEIGHT = 350
    CARD_MARGIN = 8

    LIST_ROW_HEIGHT = 118
    LIST_MARGIN_X = 10
    LIST_MARGIN_Y = 5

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

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors

    def set_view_mode(self, mode: ViewMode) -> None:
        self._view_mode = mode

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        if self._view_mode == ViewMode.GRID:
            return QSize(self.CARD_OUTER_WIDTH, self.CARD_OUTER_HEIGHT)
        viewport_width = option.widget.viewport().width() if option.widget is not None else 760
        return QSize(max(420, viewport_width - 8), self.LIST_ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        course: Course | None = index.data(COURSE_ROLE)
        if course is None:
            return
        site_label: str = index.data(SITE_LABEL_ROLE) or ""
        is_checked = bool(index.data(CHECKED_ROLE))

        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )

        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if self._view_mode == ViewMode.GRID:
            self._paint_grid_card(
                painter, option.rect, course, site_label, is_selected, is_hovered, is_checked
            )
        else:
            self._paint_list_row(
                painter, option.rect, course, site_label, is_selected, is_hovered, is_checked
            )

        painter.restore()

    # ------------------------------------------------------------------
    # 勾選框
    # ------------------------------------------------------------------

    CHECKBOX_SIZE = 22

    def checkbox_rect(self, outer_rect: QRect) -> QRect:
        """勾選框實際繪製位置。"""
        s = self.CHECKBOX_SIZE
        if self._view_mode == ViewMode.GRID:
            left = outer_rect.left() + self.CARD_MARGIN + 7
            top = outer_rect.top() + self.CARD_MARGIN + 7
        else:
            left = outer_rect.left() + self.LIST_MARGIN_X + 11
            top = outer_rect.center().y() - s // 2
        return QRect(left, top, s, s)

    def checkbox_hit_rect(self, outer_rect: QRect) -> QRect:
        """滑鼠點擊判定範圍（比繪製範圍稍大，較好點）。"""
        box = self.checkbox_rect(outer_rect)
        if self._view_mode == ViewMode.GRID:
            return box.adjusted(-5, -5, 5, 5)
        top = outer_rect.top() + self.LIST_MARGIN_Y
        bottom = outer_rect.bottom() - self.LIST_MARGIN_Y
        left = outer_rect.left() + self.LIST_MARGIN_X
        return QRect(left, top, 38, max(1, bottom - top))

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
            pen = QPen(QColor("#FFFFFF"), 2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            w = rect.width()
            h = rect.height()
            x0 = rect.left()
            y0 = rect.top()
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

    # ------------------------------------------------------------------
    # 卡片檢視繪製
    # ------------------------------------------------------------------

    def _paint_grid_card(
        self,
        painter: QPainter,
        outer_rect: QRect,
        course: Course,
        site_label: str,
        is_selected: bool,
        is_hovered: bool,
        is_checked: bool = False,
    ) -> None:
        c = self._colors
        card_rect = QRectF(
            outer_rect.adjusted(
                self.CARD_MARGIN,
                self.CARD_MARGIN,
                -self.CARD_MARGIN,
                -self.CARD_MARGIN,
            )
        )
        radius = 10.0

        # 卡片底色與邊框
        bg_color = (
            QColor(c.bg_card_selected)
            if is_selected
            else QColor(c.bg_card_hover)
            if is_hovered
            else QColor(c.bg_card)
        )
        border_color = (
            QColor(c.border_selected)
            if is_selected
            else QColor(c.border_strong)
            if is_hovered
            else QColor(c.border)
        )
        border_width = 2.0 if is_selected else 1.0
        if is_checked and not is_selected:
            border_color = QColor(c.border_selected)
            border_width = 2.0

        card_path = QPainterPath()
        card_path.addRoundedRect(card_rect, radius, radius)
        painter.fillPath(card_path, bg_color)

        # 上方 16:9 縮圖區
        thumb_w = card_rect.width()
        thumb_h = round(thumb_w * 9.0 / 16.0)
        thumb_rect = QRectF(card_rect.left(), card_rect.top(), thumb_w, thumb_h)

        painter.save()
        painter.setClipPath(card_path)
        self._paint_thumbnail_or_placeholder(painter, thumb_rect, course, font_pt=24)
        self._paint_thumbnail_overlays(
            painter, thumb_rect, course, show_price=True, left_offset=28.0
        )
        painter.restore()
        self._paint_checkbox(painter, self.checkbox_rect(outer_rect), is_checked)

        # 縮圖下方分隔細線與卡片外框
        painter.setPen(QPen(QColor(c.border), 1.0))
        painter.drawLine(
            QPointF(card_rect.left(), thumb_rect.bottom()),
            QPointF(card_rect.right(), thumb_rect.bottom()),
        )
        painter.setPen(QPen(border_color, border_width))
        painter.drawPath(card_path)

        # 下方文字內容區
        pad_x = 12
        content_left = int(card_rect.left()) + pad_x
        content_width = int(card_rect.width()) - pad_x * 2
        cur_y = int(thumb_rect.bottom()) + 10

        base_font = painter.font()

        # 1. 講師 ＋ 站別標籤
        meta_font = QFont(base_font)
        meta_font.setPointSize(9)
        painter.setFont(meta_font)
        meta_fm = QFontMetrics(meta_font)

        badge_width = 0
        if site_label:
            badge_text_w = meta_fm.horizontalAdvance(site_label)
            badge_width = min(badge_text_w + 14, content_width // 2)
            badge_rect = QRectF(
                content_left + content_width - badge_width,
                cur_y - 1,
                badge_width,
                meta_fm.height() + 4,
            )
            badge_path = QPainterPath()
            badge_path.addRoundedRect(badge_rect, 4.0, 4.0)
            painter.fillPath(badge_path, QColor(c.site_bg))
            painter.setPen(QColor(c.site_fg))
            elided_site = meta_fm.elidedText(site_label, Qt.TextElideMode.ElideRight, int(badge_width - 10))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, elided_site)

        instructor_text = course.instructor.strip() or S.card_no_instructor
        avail_inst_w = content_width - (badge_width + 8 if badge_width else 0)
        painter.setPen(
            QColor(c.text_secondary if course.instructor.strip() else c.text_muted)
        )
        elided_inst = meta_fm.elidedText(instructor_text, Qt.TextElideMode.ElideRight, max(20, avail_inst_w))
        painter.drawText(
            QRect(content_left, cur_y, max(20, avail_inst_w), meta_fm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_inst,
        )
        cur_y += meta_fm.height() + 7

        # 2. 課程名稱（粗體）
        title_font = QFont(base_font)
        title_font.setPointSize(11)
        title_font.setBold(True)
        painter.setFont(title_font)
        title_fm = QFontMetrics(title_font)
        painter.setPen(QColor(c.text_primary))
        elided_title = title_fm.elidedText(course.title, Qt.TextElideMode.ElideRight, content_width)
        painter.drawText(
            QRect(content_left, cur_y, content_width, title_fm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_title,
        )
        cur_y += title_fm.height() + 8

        # 3. 屬性微標籤與分類標籤膠囊列
        cur_y = self._paint_tag_pills(
            painter,
            base_font,
            course.tags,
            content_left,
            cur_y,
            content_width,
            attr_badges=self._build_attr_badges(course),
        )
        cur_y += 6

        # 4. 筆記前兩行
        notes_font = QFont(base_font)
        notes_font.setPointSize(9)
        painter.setFont(notes_font)
        notes_fm = QFontMetrics(notes_font)
        bottom_limit = int(card_rect.bottom()) - 8
        if cur_y + notes_fm.height() <= bottom_limit:
            if course.notes.strip():
                painter.setPen(QColor(c.text_secondary))
                line1, line2 = _wrap_two_lines(course.notes, notes_fm, content_width)
                if line1:
                    painter.drawText(
                        QRect(content_left, cur_y, content_width, notes_fm.height() + 2),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        line1,
                    )
                    cur_y += notes_fm.height() + 2
                if line2 and cur_y + notes_fm.height() <= bottom_limit + 2:
                    painter.drawText(
                        QRect(content_left, cur_y, content_width, notes_fm.height() + 2),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        line2,
                    )
            else:
                painter.setPen(QColor(c.text_muted))
                painter.drawText(
                    QRect(content_left, cur_y, content_width, notes_fm.height() + 2),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    S.card_no_notes,
                )

    # ------------------------------------------------------------------
    # 清單檢視繪製
    # ------------------------------------------------------------------

    def _paint_list_row(
        self,
        painter: QPainter,
        outer_rect: QRect,
        course: Course,
        site_label: str,
        is_selected: bool,
        is_hovered: bool,
        is_checked: bool = False,
    ) -> None:
        c = self._colors
        row_rect = QRectF(
            outer_rect.adjusted(
                self.LIST_MARGIN_X,
                self.LIST_MARGIN_Y,
                -self.LIST_MARGIN_X,
                -self.LIST_MARGIN_Y,
            )
        )
        radius = 8.0

        bg_color = (
            QColor(c.bg_card_selected)
            if is_selected
            else QColor(c.bg_card_hover)
            if is_hovered
            else QColor(c.bg_card)
        )
        border_color = (
            QColor(c.border_selected)
            if is_selected
            else QColor(c.border_strong)
            if is_hovered
            else QColor(c.border)
        )
        border_width = 2.0 if is_selected else 1.0
        if is_checked and not is_selected:
            border_color = QColor(c.border_selected)
            border_width = 2.0

        row_path = QPainterPath()
        row_path.addRoundedRect(row_rect, radius, radius)
        painter.fillPath(row_path, bg_color)

        # 左側 16:9 縮圖
        thumb_pad = 8
        thumb_h = row_rect.height() - thumb_pad * 2
        thumb_w = round(thumb_h * 16.0 / 9.0)
        thumb_rect = QRectF(row_rect.left() + 42, row_rect.top() + thumb_pad, thumb_w, thumb_h)

        thumb_clip = QPainterPath()
        thumb_clip.addRoundedRect(thumb_rect, 6.0, 6.0)
        painter.save()
        painter.setClipPath(thumb_clip)
        self._paint_thumbnail_or_placeholder(painter, thumb_rect, course, font_pt=16)
        self._paint_thumbnail_overlays(painter, thumb_rect, course, show_price=False)
        painter.restore()

        painter.setPen(QPen(border_color, border_width))
        painter.drawPath(row_path)
        self._paint_checkbox(painter, self.checkbox_rect(outer_rect), is_checked)

        # 右側文字區
        text_left = int(thumb_rect.right()) + 14
        text_width = int(row_rect.right()) - text_left - 14
        if text_width <= 40:
            return

        cur_y = int(row_rect.top()) + 10
        base_font = painter.font()

        # 第一列：課程名稱（左） ＋ 講師與站別（右）
        meta_font = QFont(base_font)
        meta_font.setPointSize(9)
        meta_fm = QFontMetrics(meta_font)

        instructor_str = course.instructor.strip() or S.card_no_instructor
        price_str = format_price(course.price_amount, course.price_currency)
        meta_pieces = [instructor_str]
        if site_label:
            meta_pieces.append(site_label)
        if price_str:
            meta_pieces.append(price_str)
        right_meta = "  ·  ".join(meta_pieces)
        meta_w = min(meta_fm.horizontalAdvance(right_meta) + 12, text_width // 2)

        painter.setFont(meta_font)
        painter.setPen(QColor(c.text_secondary))
        painter.drawText(
            QRect(text_left + text_width - meta_w, cur_y + 1, meta_w, meta_fm.height() + 2),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            meta_fm.elidedText(right_meta, Qt.TextElideMode.ElideRight, meta_w),
        )

        title_font = QFont(base_font)
        title_font.setPointSize(11)
        title_font.setBold(True)
        painter.setFont(title_font)
        title_fm = QFontMetrics(title_font)
        painter.setPen(QColor(c.text_primary))
        avail_title_w = max(40, text_width - meta_w - 10)
        painter.drawText(
            QRect(text_left, cur_y, avail_title_w, title_fm.height() + 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title_fm.elidedText(course.title, Qt.TextElideMode.ElideRight, avail_title_w),
        )
        cur_y += title_fm.height() + 6

        # 第二列：屬性微標籤與分類標籤膠囊
        cur_y = self._paint_tag_pills(
            painter,
            base_font,
            course.tags,
            text_left,
            cur_y,
            text_width,
            attr_badges=self._build_attr_badges(course),
        )
        cur_y += 5

        # 第三列：筆記前兩行
        notes_font = QFont(base_font)
        notes_font.setPointSize(9)
        painter.setFont(notes_font)
        notes_fm = QFontMetrics(notes_font)
        bottom_limit = int(row_rect.bottom()) - 6
        if course.notes.strip():
            painter.setPen(QColor(c.text_secondary))
            line1, line2 = _wrap_two_lines(course.notes, notes_fm, text_width)
            if line1 and cur_y + notes_fm.height() <= bottom_limit + 2:
                painter.drawText(
                    QRect(text_left, cur_y, text_width, notes_fm.height() + 2),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    line1,
                )
                cur_y += notes_fm.height() + 1
            if line2 and cur_y + notes_fm.height() <= bottom_limit + 2:
                painter.drawText(
                    QRect(text_left, cur_y, text_width, notes_fm.height() + 2),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    line2,
                )
        else:
            painter.setPen(QColor(c.text_muted))
            painter.drawText(
                QRect(text_left, cur_y, text_width, notes_fm.height() + 2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                S.card_no_notes,
            )

    # ------------------------------------------------------------------
    # 共用元件繪製
    # ------------------------------------------------------------------

    def _paint_thumbnail_or_placeholder(
        self,
        painter: QPainter,
        rect: QRectF,
        course: Course,
        *,
        font_pt: int,
    ) -> None:
        pixmap: QPixmap | None = None
        if course.image_filename:
            pixmap = self._thumb_loader.request_pixmap(course.image_filename)

        if pixmap is not None and not pixmap.isNull():
            # 等比例放大填滿 16:9 區塊並置中裁切（不變形）
            pw = pixmap.width()
            ph = pixmap.height()
            if pw > 0 and ph > 0:
                target_ratio = rect.width() / max(1.0, rect.height())
                src_ratio = pw / ph
                if src_ratio > target_ratio:
                    crop_w = round(ph * target_ratio)
                    crop_x = (pw - crop_w) // 2
                    src_rect = QRectF(crop_x, 0, crop_w, ph)
                else:
                    crop_h = round(pw / target_ratio)
                    crop_y = (ph - crop_h) // 2
                    src_rect = QRectF(0, crop_y, pw, crop_h)
                painter.drawPixmap(rect, pixmap, src_rect)
                return

        # 沒有圖片（或背景載入完成前）：用講師名稱前兩個字與雜湊固定顏色繪製色塊
        label, bg_hex = get_placeholder_info(course.instructor, course.title)
        painter.fillRect(rect, QColor(bg_hex))

        ph_font = QFont(painter.font())
        ph_font.setPointSize(font_pt)
        ph_font.setBold(True)
        painter.setFont(ph_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

    @staticmethod
    def _build_attr_badges(course: Course) -> list[str]:
        badges: list[str] = []
        sub_short = {
            SubtitleType.ZH_TW.value: "繁中",
            SubtitleType.ZH_CN.value: "簡中",
            SubtitleType.MACHINE_ZH.value: "機翻中字",
            SubtitleType.FOREIGN.value: "原文字幕",
            SubtitleType.NONE.value: "無字幕",
        }
        if course.subtitle_type in sub_short:
            badges.append(sub_short[course.subtitle_type])
        if course.has_assets:
            badges.append(S.attr_has_assets)
        if course.cloud_url.strip():
            provider = detect_cloud_provider_label(course.cloud_url)
            if provider == "百度網盤":
                badges.append("百度")
            elif provider == "Google 雲端":
                badges.append("GDrive")
        return badges

    @staticmethod
    def _draw_overlay_pill(
        painter: QPainter,
        rect: QRectF,
        text: str,
        bg_color: QColor,
        fg_color: QColor,
    ) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, 4.5, 4.5)
        painter.fillPath(path, bg_color)
        painter.setPen(fg_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_thumbnail_overlays(
        self,
        painter: QPainter,
        rect: QRectF,
        course: Course,
        *,
        show_price: bool,
        left_offset: float = 0.0,
    ) -> None:
        badge_font = QFont(painter.font())
        badge_font.setPointSize(8)
        badge_font.setBold(True)
        painter.setFont(badge_font)
        fm = QFontMetrics(badge_font)
        pill_h = fm.height() + 5
        pad = 6.0

        # 左上角：下載／歸檔狀態
        # （v1.4 介面骨架階段會改成資訊區的輕量徽章）
        dl_badges: dict[str, tuple[str, QColor]] = {
            DownloadStatus.DOWNLOADING.value: (S.dl_downloading, QColor(186, 114, 24, 220)),
            DownloadStatus.PENDING_EXTRACT.value: (S.dl_short_pending_extract, QColor(186, 114, 24, 220)),
            DownloadStatus.PENDING_UPLOAD.value: (S.dl_short_pending_upload, QColor(42, 102, 218, 220)),
            DownloadStatus.UPLOADED_CLOUD.value: (S.dl_short_uploaded_cloud, QColor(20, 118, 86, 215)),
            DownloadStatus.ARCHIVED_HDD.value: (S.dl_short_archived_hdd, QColor(94, 72, 168, 215)),
            DownloadStatus.DUAL_BACKUP.value: (S.dl_short_dual_backup, QColor(20, 118, 86, 215)),
        }
        dl_badge = dl_badges.get(course.download_status)

        if dl_badge is not None:
            text, bg = dl_badge
            w = fm.horizontalAdvance(text) + 12
            pill_rect = QRectF(rect.left() + pad + left_offset, rect.top() + pad, w, pill_h)
            self._draw_overlay_pill(painter, pill_rect, text, bg, QColor("#FFFFFF"))

        # 右上角：觀看進度
        watch_badge: tuple[str, QColor] | None = None
        if course.watch_status == WatchStatus.COMPLETED.value:
            watch_badge = (f"✓ {S.watch_completed}", QColor(26, 134, 82, 220))
        elif course.watch_status == WatchStatus.WATCHING.value:
            watch_badge = (S.watch_watching, QColor(42, 102, 218, 220))

        if watch_badge is not None:
            text, bg = watch_badge
            w = fm.horizontalAdvance(text) + 12
            pill_rect = QRectF(rect.right() - pad - w, rect.top() + pad, w, pill_h)
            self._draw_overlay_pill(painter, pill_rect, text, bg, QColor("#FFFFFF"))

        # 右下角：購買價格（卡片檢視顯示）
        if show_price:
            price_str = format_price(course.price_amount, course.price_currency)
            if price_str:
                w = fm.horizontalAdvance(price_str) + 12
                pill_rect = QRectF(
                    rect.right() - pad - w,
                    rect.bottom() - pad - pill_h,
                    w,
                    pill_h,
                )
                self._draw_overlay_pill(
                    painter,
                    pill_rect,
                    price_str,
                    QColor(18, 22, 32, 210),
                    QColor("#FFD873"),
                )

    def _paint_tag_pills(
        self,
        painter: QPainter,
        base_font: QFont,
        tags: list[str],
        left: int,
        top: int,
        max_width: int,
        *,
        attr_badges: list[str] | None = None,
    ) -> int:
        tag_font = QFont(base_font)
        tag_font.setPointSize(8)
        painter.setFont(tag_font)
        fm = QFontMetrics(tag_font)
        pill_h = fm.height() + 5

        items: list[tuple[str, bool]] = [(b, True) for b in (attr_badges or [])] + [
            (f"#{t}", False) for t in tags
        ]
        if not items:
            return top + pill_h

        c = self._colors
        x = left
        right_edge = left + max_width

        for idx, (pill_text, is_attr) in enumerate(items):
            remaining = len(items) - idx
            pill_w = min(fm.horizontalAdvance(pill_text) + 14, max_width)

            overflow_reserve = 34 if remaining > 1 else 0
            if x > left and x + pill_w + overflow_reserve > right_edge:
                more_text = f"+{remaining}"
                more_w = fm.horizontalAdvance(more_text) + 12
                if x + more_w <= right_edge:
                    more_rect = QRectF(x, top, more_w, pill_h)
                    more_path = QPainterPath()
                    more_path.addRoundedRect(more_rect, 4.5, 4.5)
                    painter.fillPath(more_path, QColor(c.site_bg))
                    painter.setPen(QColor(c.site_fg))
                    painter.drawText(more_rect, Qt.AlignmentFlag.AlignCenter, more_text)
                break

            draw_w = min(pill_w, right_edge - x)
            pill_rect = QRectF(x, top, draw_w, pill_h)
            pill_path = QPainterPath()
            pill_path.addRoundedRect(pill_rect, 4.5, 4.5)
            painter.fillPath(pill_path, QColor(c.site_bg if is_attr else c.tag_bg))
            painter.setPen(QColor(c.site_fg if is_attr else c.tag_fg))
            elided = fm.elidedText(pill_text, Qt.TextElideMode.ElideRight, max(10, int(draw_w - 10)))
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, elided)
            x += int(draw_w) + 5

        return top + pill_h
