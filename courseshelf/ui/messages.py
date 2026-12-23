"""確認、提示與輸入一行文字的小視窗，統一用 FluentQt 的 ContentDialog。

按鈕文字由呼叫端指定成具體動作（「刪除」「取消」），不用「是／否」。
"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QAbstractButton, QVBoxLayout, QWidget

from courseshelf.i18n import S
from courseshelf.ui import motion
from courseshelf.ui.fluent import MonoText, label, line_edit, text_box

PRIMARY = "primary"
SECONDARY = "secondary"

_WIDTH = 400
_WIDE = 560
_MAX_TEXT_HEIGHT = 320
_Button = fluent.ContentDialog.ContentDialogButton


class MessageDialog(fluent.ContentDialog):
    """`run()` 回傳 PRIMARY、SECONDARY，或空字串（按關閉鈕、按 Esc）。"""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        text: str,
        *,
        primary: str = "",
        secondary: str = "",
        close: str = "",
        default: str = "",
        details: str = "",
    ) -> None:
        # 給了上層，ContentDialog 就會畫在那個視窗裡面：小視窗會切到內容，其他視窗還能操作，
        # 而且外層視窗關掉或沒顯示時 exec() 不會結束。所以固定用獨立視窗，另外記住要置中在誰上面
        super().__init__(None)
        self._owner = parent.window() if parent is not None else None
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowTitle(title)
        self.setTitle(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.text = text
        self._choice = ""

        width = _WIDE if details or len(text) > 240 else _WIDTH
        self.box = QWidget(self)
        self.box.setFixedWidth(width)
        self.rows = QVBoxLayout(self.box)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(12)
        lbl = label(text, self.box, wrap=True, selectable=True)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        height = lbl.heightForWidth(width)
        if height > _MAX_TEXT_HEIGHT:
            # 一次列出很多檔案時改成可捲動，按鈕才不會被擠出螢幕
            lbl.hide()
            long_text = text_box(self.box, read_only=True, lines=(14, 14))
            long_text.setPlainText(text)
            self.rows.addWidget(long_text)
        else:
            lbl.setFixedHeight(height)
            self.rows.addWidget(lbl)
        if details:
            view = MonoText(self.box, read_only=True)
            view.setPlainText(details)
            view.setFixedHeight(160)
            self.rows.addWidget(label(S.error_details_label, self.box, fluent.FontRole.Caption, secondary=True))
            self.rows.addWidget(view)
        self.setContent(self.box)

        self.setPrimaryButtonText(primary)
        self.setSecondaryButtonText(secondary)
        self.setCloseButtonText(close)
        self._default_text = {PRIMARY: primary, SECONDARY: secondary}.get(default, close)
        self.setDefaultButton(
            {PRIMARY: _Button.Primary, SECONDARY: _Button.Secondary}.get(default, _Button.Close)
        )
        self.primaryButtonClicked.connect(lambda: self._choose(PRIMARY))
        self.secondaryButtonClicked.connect(lambda: self._choose(SECONDARY))

    def _choose(self, choice: str) -> None:
        self._choice = choice

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        motion.soften_inside(self)
        self._center_on_owner()
        QTimer.singleShot(0, self, self._focus_default)

    def _center_on_owner(self) -> None:
        owner = self._owner
        if owner is None or not owner.isVisible() or owner.isMinimized():
            return
        area = owner.screen().availableGeometry()
        rect = self.rect()
        rect.moveCenter(owner.frameGeometry().center())
        rect.moveLeft(max(area.left(), min(rect.left(), area.right() - rect.width())))
        rect.moveTop(max(area.top(), min(rect.top(), area.bottom() - rect.height())))
        self.move(rect.topLeft())

    def _focus_default(self) -> None:
        """鍵盤焦點放在預設按鈕上，按 Enter、空白鍵或用螢幕閱讀器都知道目前在哪一個。"""
        for btn in self.findChildren(QAbstractButton):
            if btn.isVisible() and btn.text() == self._default_text:
                btn.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
                return

    def run(self) -> str:
        owner = self._owner.windowHandle() if self._owner is not None else None
        if owner is not None:
            # 設定擁有者：永遠在原視窗上面，也不會在工作列多出一個項目
            self.winId()
            self.windowHandle().setTransientParent(owner)
        self.exec()
        choice = self._choice
        self.deleteLater()
        return choice


def inform(parent: QWidget | None, title: str, text: str) -> None:
    """只需要知道、不用選擇的訊息。"""
    MessageDialog(parent, title, text, close=S.msg_btn_ok).run()


def confirm(parent: QWidget | None, title: str, text: str, action: str, *, safe: bool = False, cancel: str = "") -> bool:
    """`action` 是執行動作的按鈕文字。預設焦點在「取消」；不會損失資料的動作才設 `safe=True`。"""
    choice = MessageDialog(
        parent, title, text, primary=action, close=cancel or S.form_btn_cancel, default=PRIMARY if safe else ""
    ).run()
    return choice == PRIMARY


def choose(
    parent: QWidget | None, title: str, text: str, primary: str, secondary: str = "", close: str = ""
) -> str:
    """兩個以上的後續動作；回傳 PRIMARY、SECONDARY 或空字串。"""
    return MessageDialog(
        parent, title, text, primary=primary, secondary=secondary, close=close or S.msg_btn_close, default=PRIMARY
    ).run()


class _InputDialog(MessageDialog):
    def __init__(self, parent: QWidget | None, title: str, text: str, action: str, value: str) -> None:
        super().__init__(parent, title, text, primary=action, close=S.form_btn_cancel, default=PRIMARY)
        self.edit = line_edit(self.box, value)
        self.edit.setAccessibleName(text)
        self.rows.addWidget(self.edit)

    def _focus_default(self) -> None:
        self.edit.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.edit.selectAll()


def ask_text(parent: QWidget | None, title: str, text: str, action: str, value: str = "") -> str | None:
    """輸入一行文字；取消時回傳 None。"""
    dlg = _InputDialog(parent, title, text, action, value)
    return dlg.edit.text() if dlg.run() == PRIMARY else None
