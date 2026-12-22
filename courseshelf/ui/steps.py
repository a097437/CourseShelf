"""五段保存刻度：下載 → 解壓 → 上傳 → 歸檔 → 雙重備份。課程卡片用細條，詳細面板用附名稱的放大版。"""

from __future__ import annotations

from dataclasses import dataclass

import fluentqt as fluent
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from courseshelf.i18n import S
from courseshelf.models import Course, DownloadStatus
from courseshelf.ui.theme import LIGHT_COLORS, ThemeColors

STEP_COUNT = 5

_DONE_STEPS = {
    DownloadStatus.NOT_DOWNLOADED.value: 0,
    DownloadStatus.DOWNLOADING.value: 0,
    DownloadStatus.PENDING_EXTRACT.value: 1,
    DownloadStatus.PENDING_UPLOAD.value: 2,
    DownloadStatus.UPLOADED_CLOUD.value: 3,
    DownloadStatus.ARCHIVED_HDD.value: 4,
    DownloadStatus.DUAL_BACKUP.value: 5,
}


@dataclass(frozen=True)
class StepState:
    """已完成幾段，以及目前這段的進度（0～1；None 表示沒有進行中的工作）。"""

    done: int = 0
    current: float | None = None


def step_state(course: Course, upload_percent: int | None = None) -> StepState:
    """願望清單整條留空；正在上傳時顯示實際百分比；下載中沒有百分比可用，固定顯示半段。"""
    if course.is_wishlist:
        return StepState()
    done = _DONE_STEPS.get(course.download_status, 0)
    if upload_percent is not None and done < 3:
        return StepState(2, max(0, min(100, upload_percent)) / 100)
    if course.download_status == DownloadStatus.DOWNLOADING.value:
        return StepState(0, 0.5)
    return StepState(done)


def step_names() -> tuple[str, ...]:
    return S.step_download, S.step_extract, S.step_upload, S.step_archive, S.step_dual_backup


def paint_steps(painter: QPainter, rect: QRectF, state: StepState, colors: ThemeColors, *, gap: float = 3) -> None:
    seg = (rect.width() - gap * (STEP_COUNT - 1)) / STEP_COUNT
    radius = rect.height() / 2
    outline = colors.is_high_contrast
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i in range(STEP_COUNT):
        r = QRectF(rect.left() + i * (seg + gap), rect.top(), seg, rect.height())
        if outline:  # 高對比不靠深淺分辨，未完成的段落只畫外框
            painter.setPen(QPen(QColor(colors.text_primary), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.step_rail))
            painter.drawRoundedRect(r, radius, radius)
        part = 1.0 if i < state.done else (state.current or 0.0) if i == state.done else 0.0
        if part > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.accent))
            painter.drawRoundedRect(QRectF(r.left(), r.top(), max(rect.height(), seg * part), r.height()), radius, radius)
    painter.restore()


class StepTrack(QWidget):
    """放大版刻度：目前這一步用強調色粗體標示。"""

    BAR = 6

    def __init__(self, parent: QWidget, colors: ThemeColors = LIGHT_COLORS) -> None:
        super().__init__(parent)
        self._colors = colors
        self._state = StepState()
        self._highlight = True
        self._font = fluent.font_for_role(fluent.FontRole.Caption)
        self._strong = fluent.font_for_role(fluent.FontRole.BodyStrong)
        self._small_strong = QFont(self._font)
        self._small_strong.setWeight(QFont.Weight.DemiBold)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(200, self.BAR + 6 + QFontMetrics(self._strong).height())

    def set_state(self, state: StepState, *, highlight: bool = True) -> None:
        """`highlight` 為否時不標示目前步驟（願望清單還沒開始）。"""
        self._state = state
        self._highlight = highlight
        names = step_names()
        done = min(state.done, STEP_COUNT)
        self.setAccessibleName(S.step_accessible.format(done=done, total=STEP_COUNT, name=names[min(done, STEP_COUNT - 1)]))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = self._colors
        gap = 4.0
        painter = QPainter(self)
        paint_steps(painter, QRectF(0, 0, self.width(), self.BAR), self._state, c, gap=gap)
        seg = (self.width() - gap * (STEP_COUNT - 1)) / STEP_COUNT
        for i, name in enumerate(step_names()):
            current = self._highlight and i == self._state.done
            font = self._font
            if current:
                fits = QFontMetrics(self._strong).horizontalAdvance(name) <= seg
                font = self._strong if fits else self._small_strong
            painter.setFont(font)
            color = c.text_accent if current else c.text_primary if i < self._state.done else c.text_secondary
            painter.setPen(QColor(color))
            area = QRectF(i * (seg + gap), self.BAR + 6, seg, self.height() - self.BAR - 6)
            text = QFontMetrics(font).elidedText(name, Qt.TextElideMode.ElideRight, int(seg) + 1)
            painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, text)
