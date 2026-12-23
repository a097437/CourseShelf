"""課程清單元件：卡片、清單與看板的每一欄共用的滑鼠、鍵盤與拖曳操作。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QModelIndex, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QListView, QWidget

from courseshelf.ui import motion
from courseshelf.ui.course_drag import MIME_COURSES, dragged_ids
from courseshelf.ui.theme import current_colors


class CourseListView(motion.SoftRows, QListView):
    """在視窗寬度變動時自動重排清單列寬度或卡片網格；處理勾選框、懸停快捷按鈕與 Enter 編輯。"""

    checkbox_toggled = Signal(int)
    action_triggered = Signal(str, int)
    edit_requested = Signal(int)
    drag_started = Signal(object)  # Course
    courses_dropped = Signal(list, int)  # 課程編號, 要放到第幾個位置之前
    zoom_requested = Signal(int)  # Ctrl＋滾輪；正數放大

    SCROLL_EDGE = 48  # 拖到離上下邊緣這麼近時自動捲動

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.can_reorder: Callable[[], bool] = lambda: False
        self._drop_row = -1
        self._drag_at = QPoint()
        self._edge_scroll = motion.EdgeScroll(
            self.verticalScrollBar(), lambda: self._set_drop_row(self.drop_row_at(self._drag_at))
        )
        self._hot: tuple[str, int] | None = None  # 滑鼠移到哪個快捷按鈕上
        self._own_press = False  # 按在勾選框或快捷按鈕上，不可當成拖曳卡片
        self._laying_out = False

    # ---- 拖曳 ----
    def startDrag(self, _actions) -> None:  # noqa: N802
        course = self._course_at(self.currentIndex())
        if course is not None and course.id is not None:
            self.drag_started.emit(course)

    def drop_row_at(self, pos: QPoint) -> int:
        """滑鼠位置對應到第幾個位置之前；沒有對到課程時是最後面。"""
        index = self.indexAt(pos)
        if not index.isValid():
            return self.model().rowCount()
        rect = self.visualRect(index)
        if self.viewMode() == QListView.ViewMode.IconMode:
            return index.row() + (pos.x() > rect.center().x())
        return index.row() + (pos.y() > rect.center().y())

    def _set_drop_row(self, row: int) -> None:
        if row != self._drop_row:
            old, self._drop_row = self._drop_line(), row
            for line in (old, self._drop_line()):
                self.viewport().update(line)
                if not line.isEmpty():
                    motion.soften(self.viewport(), part=line)

    def _drop_line(self) -> QRect:
        """插入位置的指示線：卡片畫在左緣，清單畫在上緣；最後面則畫在前一項的另一側。"""
        count = self.model().rowCount() if self.model() is not None else 0
        if self._drop_row < 0 or not count:
            return QRect()
        last = self._drop_row >= count
        rect = self.visualRect(self.model().index(self._drop_row - last, 0))
        if self.viewMode() == QListView.ViewMode.IconMode:
            return QRect(rect.right() - 2 if last else rect.left(), rect.top() + 8, 3, rect.height() - 16)
        return QRect(rect.left() + 8, rect.bottom() - 2 if last else rect.top(), rect.width() - 16, 3)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(MIME_COURSES) and self.can_reorder():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        pos = self._drag_at = event.position().toPoint()
        self._edge_scroll.push((pos.y() > self.viewport().height() - self.SCROLL_EDGE) - (pos.y() < self.SCROLL_EDGE))
        self._set_drop_row(self.drop_row_at(pos))
        event.acceptProposedAction()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._edge_scroll.push(0)
        self._set_drop_row(-1)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._edge_scroll.push(0)
        row = self.drop_row_at(event.position().toPoint())
        self._set_drop_row(-1)
        event.acceptProposedAction()
        self.courses_dropped.emit(dragged_ids(event.mimeData()), row)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        line = self._drop_line()
        if not line.isEmpty():
            painter = QPainter(self.viewport())
            painter.fillRect(line, QColor(current_colors().accent))
            painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        fixed = self.viewMode() == QListView.ViewMode.ListMode and self.resizeMode() == QListView.ResizeMode.Fixed
        if fixed and event.size().width() == event.oldSize().width():
            return  # 直排清單只變高時，每一列的位置都不變
        self.scheduleDelayedItemsLayout()
        # 馬上排好，拉動視窗時每一步才只畫一次；排版途中捲軸出現會再進來一次，那次照常延後。
        # 第一次顯示時內容區還沒出現，這時 Qt 不會通知捲軸佔掉的寬度，也要照常延後
        if self.viewport().isVisible() and not self._laying_out:
            if self.viewMode() == QListView.ViewMode.ListMode:  # 每一列和清單同寬，全部都要重畫
                self.itemDelegate().sizes_changing()
            self._laying_out = True
            self.executeDelayedItemsLayout()
            self._laying_out = False

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y():
                self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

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
        self._own_press = False
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            index = self._checkbox_index_at(pos)
            if index is not None:
                self._own_press = True
                self._toggle_index(index)
                event.accept()
                return
            hit = self._action_at(pos)
            if hit is not None:
                self._own_press = True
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
        if event.buttons() == Qt.MouseButton.NoButton:
            self._own_press = False
        if not self._own_press:  # 否則 Qt 會從上一次按下的卡片開始拖曳
            super().mouseMoveEvent(event)
        delegate = self.itemDelegate()
        if hasattr(delegate, "set_hover_pos"):
            pos = event.position().toPoint()
            delegate.set_hover_pos(pos)
            hot = self._action_at(pos)
            if hot != self._hot:
                self._hot = hot
                index = self.indexAt(pos)
                if index.isValid():
                    self.viewport().update(self.visualRect(index))
                    self.soften_rows(index)

    def leaveEvent(self, event) -> None:
        delegate = self.itemDelegate()
        if hasattr(delegate, "set_hover_pos"):
            delegate.set_hover_pos(None)
        self._hot = None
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
