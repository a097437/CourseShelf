"""日誌紀錄與全域例外攔截設定模組。"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import traceback
from typing import Callable

LOGGER_NAME = "courseshelf"


def setup_logging(log_path: Path) -> logging.Logger:
    """初始化寫入資料資料夾的循環日誌檔（courseshelf.log）。"""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)

    # 避免重複掛載相同路徑的 Handler
    resolved_target = str(log_path.resolve())
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            if str(Path(handler.baseFilename).resolve()) == resolved_target:
                return logger
            logger.removeHandler(handler)
            handler.close()

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,  # 2 MB
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def install_global_excepthook(
    log_path: Path,
    ui_error_callback: Callable[[str, str, Path], None] | None = None,
) -> None:
    """掛載 sys.excepthook，確保未捕捉例外寫入 log 並彈出友善對話框，不直接當掉。"""
    logger = setup_logging(log_path)

    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error("Uncaught exception:\n%s", tb_text)

        if ui_error_callback is not None:
            try:
                summary = f"{exc_type.__name__}: {exc_value}"
                ui_error_callback(summary, tb_text, log_path)
            except Exception:
                logger.exception("Failed while displaying friendly error dialog")

    sys.excepthook = _handle_exception
