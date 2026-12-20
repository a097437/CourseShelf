"""Pytest 共用 Fixture 設定。"""

from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

# 避免一般介面測試在背景發送真實網路請求或啟動無頭瀏覽器
os.environ.setdefault("COURSESHELF_DISABLE_AUTO_WEB_FETCH", "1")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

from courseshelf.db import CourseDatabase
from courseshelf.image_store import ImageStore
from courseshelf.paths import DataPaths


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app  # type: ignore[misc]
    # offscreen 平台在結束時若剪貼簿仍持有 QMimeData 會崩潰（真正的 Windows 剪貼簿不會），
    # 測試結束前先清空
    clipboard = app.clipboard()
    if clipboard is not None:
        clipboard.clear()


@pytest.fixture()
def temp_paths(tmp_path: Path) -> DataPaths:
    return DataPaths.create(tmp_path / "CourseShelfData")


@pytest.fixture()
def db(temp_paths: DataPaths) -> CourseDatabase:
    database = CourseDatabase(temp_paths.db_path)
    yield database
    database.close()


@pytest.fixture()
def image_store(temp_paths: DataPaths) -> ImageStore:
    return ImageStore(temp_paths.images_dir)
