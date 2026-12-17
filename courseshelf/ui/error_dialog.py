"""友善錯誤提示對話框與安全操作包裝器。"""

from __future__ import annotations

from pathlib import Path
import traceback
from typing import Callable, TypeVar

from PySide6.QtWidgets import QMessageBox, QWidget

from courseshelf.i18n import S
from courseshelf.logging_setup import get_logger

T = TypeVar("T")


def show_friendly_error(
    parent: QWidget | None,
    summary: str,
    details: str = "",
    log_path: Path | None = None,
) -> None:
    """顯示友善的錯誤提示對話框，並附上紀錄檔位置。"""
    box = QMessageBox(parent)
    box.setWindowTitle(S.error_dialog_title)
    box.setIcon(QMessageBox.Icon.Warning)

    lines = [S.error_generic_header, "", f"{S.error_detail_label}{summary}"]
    if log_path is not None:
        lines.extend(["", S.error_log_hint.format(log_path=str(log_path))])

    box.setText("\n".join(lines))
    if details:
        box.setDetailedText(details)
    box.exec()


def run_safely(
    parent: QWidget | None,
    log_path: Path,
    operation: Callable[[], T],
    *,
    default: T | None = None,
) -> T | None:
    """執行可能拋出例外的 UI 操作；發生錯誤時寫入 log 並提示使用者，不讓程式崩潰。"""
    try:
        return operation()
    except Exception as exc:
        tb_text = traceback.format_exc()
        get_logger().error("Operation error:\n%s", tb_text)
        show_friendly_error(parent, str(exc), tb_text, log_path)
        return default
