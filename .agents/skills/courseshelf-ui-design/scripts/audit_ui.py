"""用暫存資料擷取 CourseShelf 離屏畫面及介面量測值。"""

import argparse
import json
import os
import sys
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter
from unittest.mock import patch


def contrast(foreground: str, background: str) -> float:
    def luminance(color):
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    low, high = sorted(map(luminance, (foreground, background)))
    return round((high + 0.05) / (low + 0.05), 2)


def audit(args, data: Path, output: Path):
    os.environ.update(
        QT_QPA_PLATFORM="offscreen",
        QT_SCALE_FACTOR=str(args.scale),
        COURSESHELF_DATA_DIR=str(data),
        COURSESHELF_DISABLE_AUTO_WEB_FETCH="1",
    )
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    from PySide6.QtCore import QPoint, QRect, Qt, qVersion
    from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea
    from courseshelf.db import CourseDatabase
    from courseshelf.i18n import set_language
    from courseshelf.image_store import ImageStore
    from courseshelf.models import CourseInput, ThemeMode, ViewMode
    from courseshelf.paths import DataPaths
    from courseshelf.settings_store import SettingsStore
    from courseshelf.ui import dialogs_misc
    from courseshelf.ui.course_form_dialog import CourseFormDialog
    from courseshelf.ui.main_window import MainWindow
    from courseshelf.ui.theme import ThemeManager

    set_language(args.language)
    screen = data / "screen.json"
    screen.write_text(json.dumps({"screens": [{"width": 1920, "height": 1080, "logicalDpi": 96}]}))
    # Qt 以冒號分隔平台參數，設定檔使用相對路徑以避開磁碟機代號。
    with chdir(data):
        app = QApplication(["audit", "-platform", "offscreen:configfile=screen.json"])
    # Windows 離屏外掛可能沒有預設字型，方框字會使所有寬度量測失真。
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for file in ("msjh.ttc", "msjhbd.ttc", "segoeui.ttf", "segoeuib.ttf"):
        if (fonts / file).is_file():
            QFontDatabase.addApplicationFont(str(fonts / file))
    font = QFont("Microsoft JhengHei UI", 9)
    if not all(QFontMetrics(font).inFontUcs4(ord(ch)) for ch in "課程ABC"):
        raise RuntimeError("離屏字型缺字，請確認 Windows 微軟正黑體可用")
    app.setFont(font)
    paths = DataPaths.create(data)
    db = CourseDatabase(paths.db_path)
    theme = ThemeManager(app, initial_mode=ThemeMode(args.theme))
    w = MainWindow(
        paths, db, ImageStore(paths.images_dir), SettingsStore(paths.settings_path),
        theme, enable_startup_update_check=False,
    )
    c = theme.colors
    result = {
        **vars(args), "qt": qVersion(), "screen": app.primaryScreen().size().toTuple(),
        "contrast": {
            "button": contrast(c.accent_fg, c.accent),
            "button_hover": contrast(c.accent_fg, c.accent_hover),
            "muted_card": contrast(c.text_muted, c.bg_card),
        },
    }

    def settle():
        for _ in range(3):
            app.processEvents()

    def in_window(child):
        return QRect(child.mapTo(w, QPoint(0, 0)), child.size())

    def capture(name, widget=w):
        settle()
        image = widget.grab()
        if not image.save(str(output / f"{name}.png")):
            raise OSError(name)
        info = {"size": [widget.width(), widget.height()], "scale": image.devicePixelRatio()}
        result[name] = info
        if widget is w:
            search = w.search_edit
            toolbar = search.parentWidget()
            labels = toolbar.findChildren(QLabel, options=Qt.FindChildOption.FindDirectChildrenOnly)
            sidebar = w.sidebar.findChild(QScrollArea)
            info.update(
                add_right=w.btn_add.mapTo(w, QPoint(w.btn_add.width(), 0)).x(),
                search_overlap=[
                    [label.text(), search.geometry().intersected(label.geometry()).width()]
                    for label in labels
                    if label.isVisible() and search.geometry().intersects(label.geometry())
                ],
                sort_overlap=in_window(search).intersected(in_window(w.sort_combo)).width(),
                sidebar_overflow=sidebar.horizontalScrollBar().maximum(),
                split=w.splitter.sizes(),
                drawer_overflow=w.drawer.scroll.horizontalScrollBar().maximum(),
                rows=w.course_model.rowCount(),
                compressed=[
                    [b.text(), b.width(), b.sizeHint().width()]
                    for b in w.findChildren(QPushButton)
                    if b.isVisible() and b.text() and b.width() < b.sizeHint().width()
                ],
            )
        else:
            info["scroll_overflow"] = [
                s.horizontalScrollBar().maximum() for s in widget.findChildren(QScrollArea)
                if s.isVisible()
            ]

    try:
        w.show()
        capture("empty")
        english = args.language == "en"
        title = ("Studio lighting for portraits and product photography" if english
                 else "攝影棚燈光實作｜從人物肖像到商品攝影的完整打光流程")
        for i in range(501):
            course = db.add_course(CourseInput(
                title=f"{i + 1:03} · {title}", instructor="Alex Chen",
                url=f"https://example.org/course/{i}", tags=["Studio", "Light"],
                price_amount=1280, has_assets=True, purchase_channel="Studio",
                cloud_url=f"https://example.org/resources/{i}",
            ))
        w.refresh_all()
        w.set_view_mode(ViewMode.GRID)
        w.show_course_in_drawer(course.id)
        capture("grid")
        durations = []
        for _ in range(5):
            start = perf_counter()
            w.refresh_courses()
            settle()
            durations.append(round((perf_counter() - start) * 1000, 1))
        result["refresh_ms"] = durations
        w.course_view.setFocus()
        QTest.keyClick(w.course_view, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        settle()
        result["search_focus"] = w.search_edit.hasFocus()
        w.btn_backup.setFocus()
        QTest.keyClick(w.btn_backup, Qt.Key.Key_Tab)
        settle()
        focused = w.btn_settings.grab().toImage()
        result["settings_focus"] = w.btn_settings.hasFocus()
        w.course_view.setFocus()
        settle()
        result["settings_focus_pixels_changed"] = focused != w.btn_settings.grab().toImage()
        w.search_edit.setText("absent-000")
        w.flush_search()
        capture("no-match")
        w.search_edit.clear()
        w.flush_search()
        w.set_view_mode(ViewMode.LIST)
        w.show_course_in_drawer(course.id)
        w.course_view.setFocus()
        QTest.keyClick(w.course_view, Qt.Key.Key_Space)
        result["checked"] = len(w.course_model.checked_ids)
        w.resize(920, 600)
        capture("narrow-batch")
        w.action_clear_checked()
        w.resize(920, 600)
        capture("narrow")
        w.resize(1400, 860)
        capture("wide")
        # 排除本機工具的偵測結果，避免截圖帶入使用者路徑。
        with (
            patch.object(dialogs_misc, "detect_extractors", return_value=[]),
            patch.object(dialogs_misc, "detect_rclone", return_value=""),
        ):
            settings = dialogs_misc.SettingsDialog(Path("Demo"), theme, language=args.language, parent=w)
            settings.show()
            capture("settings", settings)
            settings.hide()
        form = CourseFormDialog(db, w.image_store, parent=w)
        form.show()
        capture("form", form)
        form.hide()
        (output / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    finally:
        w.close()
        settle()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=["zh-TW", "en"], default="zh-TW")
    parser.add_argument("--theme", choices=["light", "dark", "high_contrast"], default="light")
    parser.add_argument("--scale", type=float, choices=[1, 1.25, 1.5, 2], default=1)
    options = parser.parse_args()
    folder = Path(mkdtemp(prefix=f"CourseShelf-UI-{options.language}-{options.theme}-"))
    print(folder, flush=True)
    with TemporaryDirectory(prefix="CourseShelf-data-") as temp:
        audit(options, Path(temp), folder)
