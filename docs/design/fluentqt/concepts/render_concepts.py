"""產生 FluentQt 遷移階段 1 的三款概念圖。

用法（需要 Windows 原生視窗系統，離屏模式的中文會變方框）：

    .\\.venv\\Scripts\\python.exe docs\\design\\fluentqt\\concepts\\render_concepts.py [概念代號 ...] [--dark]

輸出到本資料夾的 <概念代號>.png。視窗不會出現在螢幕上（WA_DontShowOnScreen），
不讀取使用者資料、不碰剪貼簿、不連網路。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.pop("QT_QPA_PLATFORM", None)

import fluentqt as f  # noqa: E402

f.prepare_high_dpi_application()

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

WIDTH, HEIGHT = 1440, 900


def _render(build, accent: str, out: Path, dark: bool) -> None:
    f.set_accent_color(QColor(accent))
    f.set_theme(f.Theme.Dark if dark else f.Theme.Light)
    win = build(WIDTH, HEIGHT)
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.resize(WIDTH, HEIGHT)
    win.show()
    app = QApplication.instance()
    for _ in range(6):
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        app.processEvents()
    pixmap = win.grab()
    pixmap.save(str(out))
    print(f"{out.name}: {pixmap.width()}x{pixmap.height()} (dpr {pixmap.devicePixelRatio()})")
    win.close()
    win.deleteLater()
    app.processEvents()


def main(argv: list[str]) -> int:
    app = QApplication(argv[:1])
    app.setApplicationName("CourseShelf concept comps")
    f.initialize_resources()

    import importlib

    concepts = {
        "cover-shelf": "concept_cover_shelf",
        "pipeline-board": "concept_pipeline_board",
        "catalog-ledger": "concept_catalog_ledger",
    }
    dark = "--dark" in argv
    wanted = [a for a in argv[1:] if not a.startswith("--")] or list(concepts)
    for name in wanted:
        module = importlib.import_module(concepts[name])
        suffix = "-dark" if dark else ""
        accent = getattr(module, "ACCENT_DARK", module.ACCENT) if dark else module.ACCENT
        _render(module.build, accent, HERE / f"{name}{suffix}.png", dark)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
