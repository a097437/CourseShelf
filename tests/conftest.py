"""Pytest 共用 Fixture 設定。"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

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
    return app  # type: ignore[return-value]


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
