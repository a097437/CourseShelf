"""一到五顆星的評分欄位；FluentQt 的 RatingControl 以半顆星為單位，這裡改成整顆。"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget

from courseshelf.i18n import S
from courseshelf.models import MAX_RATING, normalize_rating


class StarRating(fluent.RatingControl):
    rated = Signal(int)  # 使用者改了評分；0 = 清除

    def __init__(self, parent: QWidget, rating: int = 0) -> None:
        super().__init__(parent)
        self.setMaxRating(MAX_RATING)
        self.setFixedSize(self.sizeHint())
        self.setAccessibleName(S.rating_name)
        self.setToolTip(S.rating_tip)
        self._rating = 0
        self.set_rating(rating)
        self.valueChanged.connect(self._on_value_changed)

    def rating(self) -> int:
        return self._rating

    def set_rating(self, rating: int) -> None:
        """由程式設定，不發出 rated。"""
        self._rating = normalize_rating(rating)
        self.blockSignals(True)
        self.setValue(self._rating or -1)  # RatingControl 用 -1 表示沒有評分
        self.blockSignals(False)
        self.setAccessibleDescription(
            S.rating_value.format(count=self._rating) if self._rating else S.rating_none
        )

    def _choose(self, rating: int) -> None:
        changed = normalize_rating(rating) != self._rating
        self.set_rating(rating)
        if changed:
            self.rated.emit(self._rating)

    def _on_value_changed(self, value: float) -> None:
        self._choose(round(value) if value > 0 else 0)

    def _whole_star(self, event: QMouseEvent) -> QMouseEvent:
        """把滑鼠位置移到那顆星的右半邊，畫面與結果都會是整顆。"""
        star = self.starSize()
        pitch = star + (self.width() - star * MAX_RATING) / (MAX_RATING - 1)
        index = max(0, min(MAX_RATING - 1, int(event.position().x() // pitch)))
        pos = QPointF(index * pitch + star * 0.8, event.position().y())
        return QMouseEvent(
            event.type(), pos, self.mapToGlobal(pos), event.button(), event.buttons(), event.modifiers()
        )

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(self._whole_star(event))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        super().mousePressEvent(self._whole_star(event))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(self._whole_star(event))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        steps = {
            Qt.Key.Key_Right: self._rating + 1, Qt.Key.Key_Up: self._rating + 1,
            Qt.Key.Key_Left: self._rating - 1, Qt.Key.Key_Down: self._rating - 1,
            Qt.Key.Key_Home: 0, Qt.Key.Key_End: MAX_RATING,
            Qt.Key.Key_Delete: 0, Qt.Key.Key_Backspace: 0,
        }
        target = steps.get(event.key())
        if target is None and Qt.Key.Key_0 <= event.key() <= Qt.Key.Key_5:
            target = event.key() - Qt.Key.Key_0
        if target is None:
            super().keyPressEvent(event)
            return
        self._choose(target)
        event.accept()
