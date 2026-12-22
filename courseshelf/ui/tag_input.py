"""支援逗號分隔與即時自動完成（Autocomplete）的標籤輸入框元件。"""

from __future__ import annotations

import fluentqt as fluent
from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QCompleter

from courseshelf.db import parse_tags_string
from courseshelf.ui.fluent import setup_line_edit


class CommaTagLineEdit(fluent.LineEdit):
    """允許以半形或全形逗號分隔多個標籤，並針對游標所在標籤提供自動完成選單。"""

    def __init__(self, all_tags: list[str] | None = None, parent=None) -> None:
        super().__init__(parent)
        setup_line_edit(self)
        self._all_tags: list[str] = list(all_tags or [])
        self._model = QStringListModel(self._all_tags, self)

        self._completer = QCompleter(self._model, self)
        self._completer.setWidget(self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.popup().setObjectName("SuggestionList")
        self._completer.activated.connect(self._insert_completion)

        self.textEdited.connect(self._on_text_edited)

    def set_available_tags(self, tags: list[str]) -> None:
        self._all_tags = list(tags)
        self._model.setStringList(self._all_tags)

    def get_tags(self) -> list[str]:
        return parse_tags_string(self.text())

    def set_tags(self, tags: list[str]) -> None:
        self.setText(", ".join(tags))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        popup = self._completer.popup()
        if popup is not None and popup.isVisible():
            if event.key() in (
                Qt.Key.Key_Enter,
                Qt.Key.Key_Return,
                Qt.Key.Key_Escape,
                Qt.Key.Key_Tab,
                Qt.Key.Key_Backtab,
            ):
                event.ignore()
                return
        super().keyPressEvent(event)

    def _current_token_span(self) -> tuple[int, int, str]:
        text = self.text()
        cursor = self.cursorPosition()

        # 往前找最近的半形或全形逗號
        left = 0
        for idx in range(cursor - 1, -1, -1):
            if text[idx] in (",", "，", "、"):
                left = idx + 1
                break

        # 往後找下一個逗號
        right = len(text)
        for idx in range(cursor, len(text)):
            if text[idx] in (",", "，", "、"):
                right = idx
                break

        token = text[left:right].strip().lstrip("#")
        return left, right, token

    def _on_text_edited(self, _text: str) -> None:
        if not self._all_tags:
            return
        _left, _right, token = self._current_token_span()
        if not token:
            popup = self._completer.popup()
            if popup is not None:
                popup.hide()
            return

        # 過濾掉已經輸入在其它位置的標籤
        existing_lower = {t.casefold() for t in self.get_tags() if t.casefold() != token.casefold()}
        candidates = [t for t in self._all_tags if t.casefold() not in existing_lower]
        self._model.setStringList(candidates)

        self._completer.setCompletionPrefix(token)
        popup = self._completer.popup()
        if self._completer.completionCount() > 0 and popup is not None:
            popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
            cr = self.cursorRect()
            cr.setWidth(
                max(
                    180,
                    popup.sizeHintForColumn(0)
                    + popup.verticalScrollBar().sizeHint().width()
                    + 20,
                )
            )
            self._completer.complete(cr)
        elif popup is not None:
            popup.hide()

    def _insert_completion(self, completion: str) -> None:
        text = self.text()
        left, right, _token = self._current_token_span()
        prefix = text[:left]
        if prefix and not prefix.endswith(" "):
            prefix += " "
        suffix = text[right:]
        if suffix.startswith((",", "，", "、")):
            new_text = f"{prefix}{completion}{suffix}"
            new_cursor = len(prefix) + len(completion)
        else:
            new_text = f"{prefix}{completion}, {suffix.lstrip()}"
            new_cursor = len(prefix) + len(completion) + 2

        self.setText(new_text)
        self.setCursorPosition(new_cursor)
