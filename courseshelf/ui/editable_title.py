"""點一下就能改名稱的標題：平常是文字，滑鼠移上去出現鉛筆，點了原地變成輸入框。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from courseshelf.i18n import S
from courseshelf.ui import motion
from courseshelf.ui.fluent import Label, LineEdit, Role, TextRole, setup_line_edit
from courseshelf.ui.icons import draw_icon
from courseshelf.ui.theme import current_colors


class EditableTitle(Label):
    renamed = Signal(str)  # 按 Enter 或點到別處；內容可能是空白，代表恢復預設名稱

    MAX_LENGTH = 40
    PENCIL = 16
    GAP = 8

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent)
        self.setFluentTypography(Role.Title)
        self.setTextColorRole(TextRole.Primary)
        self.setMouseTracking(True)
        self._name: str | None = None
        self._hover = False
        self.editor = LineEdit(parent)
        setup_line_edit(self.editor)
        self.editor.setMaxLength(self.MAX_LENGTH)
        self.editor.setAccessibleName(S.action_rename_title)
        self.editor.hide()
        self.editor.installEventFilter(self)
        self.editor.editingFinished.connect(lambda: self._finish(True))

    def set_name(self, name: str | None) -> None:
        """輸入框裡要改的名稱；None = 這個標題不能改。"""
        if name != self._name:
            self._finish(False)  # 已經換到別的檢視，正在輸入的內容不能套用過去
        self._name = name
        self.setToolTip(S.title_rename_tip if name is not None else "")
        self._set_hover(False)

    def is_editable(self) -> bool:
        return self._name is not None

    def start_edit(self) -> None:
        if self._name is None or not self.editor.isHidden():
            return
        # 標題放進版面後，上層可能和輸入框不同，要換算位置
        host = self.editor.parentWidget()
        pos = self.mapTo(host, QPoint(0, self.height() // 2))
        width = min(420, max(200, self.width() - 8), host.width() - pos.x())
        height = self.editor.sizeHint().height()
        self.editor.setGeometry(pos.x(), pos.y() - height // 2, width, height)
        self.editor.setText(self._name)
        self.editor.show()
        self.editor.raise_()
        self.editor.selectAll()
        self.editor.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update()

    def _finish(self, accept: bool) -> None:
        if self.editor.isHidden():  # 按 Enter 後失去焦點會再通知一次
            return
        name = " ".join(self.editor.text().split())
        self.editor.hide()
        self.update()
        if accept and name != self._name:
            self.renamed.emit(name)

    # ---- 滑鼠 ----
    def _text_width(self) -> int:
        return min(self.width(), self.fontMetrics().horizontalAdvance(self.text()))

    def _over_text(self, x: float) -> bool:
        return self.is_editable() and x <= self._text_width() + self.GAP + self.PENCIL

    def _set_hover(self, hover: bool) -> None:
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.update()
            motion.soften(self)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(self._over_text(event.position().x()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._over_text(event.position().x()):
            event.accept()
            self.start_edit()
            return
        super().mousePressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.editor and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._finish(False)
            return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.editor.isHidden():
            return  # 輸入框是半透明的，底下的標題會透出來
        super().paintEvent(event)
        x = self._text_width() + self.GAP
        if self._hover and x + self.PENCIL <= self.width():
            painter = QPainter(self)
            box = QRectF(x, (self.height() - self.PENCIL) / 2 + 1, self.PENCIL, self.PENCIL)
            draw_icon(painter, "edit", box, QColor(current_colors().text_secondary))
            painter.end()
