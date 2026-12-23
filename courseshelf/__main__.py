"""應用程式啟動進入點：支援 `python -m courseshelf` 直接執行。"""

from __future__ import annotations

import sys

import fluentqt
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from courseshelf import __app_name__, __version__
from courseshelf.db import CourseDatabase
from courseshelf.i18n import LANG_EN, S, install_qt_translation, set_language
from courseshelf.image_store import ImageStore
from courseshelf.logging_setup import get_logger, install_global_excepthook, setup_logging
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.single_instance import SingleInstanceGuard, server_name_for
from courseshelf.ui import motion
from courseshelf.ui.error_dialog import show_friendly_error
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.fluent import apply_language_font
from courseshelf.ui.theme import ThemeManager


def main(argv: list[str] | None = None) -> int:
    # 必須在建立 QApplication 之前呼叫，分數縮放（例如 125%）才不會模糊
    fluentqt.prepare_high_dpi_application()

    paths = DataPaths.create()
    logger = setup_logging(paths.log_path)

    # 介面語言必須在建立任何視窗（含應用程式顯示名稱）之前套用
    settings_store = SettingsStore(paths.settings_path)
    initial_settings = settings_store.load()
    language = set_language(initial_settings.language)

    # 有元件不小心變成獨立的 Windows 視窗時，不要連旁邊的也一起變：按鈕會收不到點擊，網頁會跑到別的位置
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(S.app_title)
    app.setApplicationVersion(__version__)
    if not install_qt_translation(app) and language != LANG_EN:
        logger.warning("Qt %s translation not found; standard buttons will be in English", language)
    apply_language_font(app)

    guard = SingleInstanceGuard(server_name_for(paths.base_dir))
    if not guard.try_acquire():
        logger.info("CourseShelf is already running; activated the existing window")
        return 0

    install_global_excepthook(
        paths.log_path,
        ui_error_callback=lambda summary, details, log_path: show_friendly_error(
            app.activeWindow(),
            summary,
            details,
            log_path,
        ),
    )

    try:
        motion.apply(initial_settings.get_animation_mode())
        theme_manager = ThemeManager(
            app,
            initial_mode=initial_settings.get_theme_mode(),
            initial_family=initial_settings.get_color_family(),
            initial_material=initial_settings.get_window_material(),
            initial_transparency=initial_settings.glass_transparency,
        )

        # 舊資料庫升級結構前，先在 backups 內留一份原檔
        db = CourseDatabase(paths.db_path, pre_migration_backup_dir=paths.backups_dir)
        if db.pre_migration_backup_path is not None:
            logger.info("Backed up database before schema migration: %s", db.pre_migration_backup_path)
        image_store = ImageStore(paths.images_dir)

        window = MainWindow(
            paths=paths,
            db=db,
            image_store=image_store,
            settings_store=settings_store,
            theme_manager=theme_manager,
            enable_startup_update_check=True,
        )
        guard.activation_requested.connect(window.bring_to_front)
        window.show()
        window.offer_guide()
        logger.info("CourseShelf v%s started (data_dir=%s)", __version__, paths.base_dir)
        return app.exec()
    except Exception as exc:
        logger.exception("Fatal startup error")
        show_friendly_error(None, str(exc), "", paths.log_path)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
