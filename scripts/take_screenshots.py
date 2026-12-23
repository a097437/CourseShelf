"""重拍說明頁與網站的截圖；主畫面的樣子改了之後執行一次即可。

只用示範課程與模擬的 Google，不讀取使用者的資料；視窗不會出現在桌面上，也不會動到剪貼簿。
需要 Windows 11，而且螢幕縮放至少 125%，圖片才夠清楚：

    .\\.venv\\Scripts\\python.exe scripts\\take_screenshots.py
"""

from __future__ import annotations

import datetime as dt
from functools import partial
from io import BytesIO
from itertools import cycle
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "docs/design/fluentqt/concepts")]

import fluentqt
from PIL import Image
from PySide6.QtCore import QBuffer, QElapsedTimer, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

from common import cover_pixmap
from courseshelf import db as database, gdrive
from courseshelf.cover_colors import extract_palette
from courseshelf.i18n import S, install_qt_translation, set_language
from courseshelf.image_store import ImageStore
from courseshelf.models import AnimationMode, ColorFamily, CourseInput, FolderScanResult, ThemeMode
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import cloud_actions, cloud_drive, motion
from courseshelf.ui.course_drag import drag_card
from courseshelf.ui.fluent import apply_language_font
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from courseshelf.ui.window_corners import corners_supported
from fixture import COURSES
from tests.fake_google import FakeGoogle

COUNT, REMOVED, UPLOADED = 501, 5, 60  # 課程數、放進回收桶的、前面這麼多門裡已上傳的會有雲端資料夾
CARD_SIZE = 184  # 主畫面剛好排成四欄
GIB = 1024**3
RATINGS = (5, 4, 0, 3, 0, 5, 2, 0, 4, 1)
WATCHED = {"未觀看": "unwatched", "觀看中": "watching", "已看完": "completed"}
SUBTITLES = {"繁中字幕": "zh_tw", "簡中字幕": "zh_cn", "機翻中文": "machine_zh", "外語字幕": "foreign"}
CURRENCIES = {"NT$": "TWD", "US$": "USD", "CN¥": "CNY", "JP¥": "JPY"}


class Shot(NamedTuple):
    theme: str
    files: dict[str, int]  # 存檔位置與圖片寬度
    drag: bool = False
    family: str = "default"


def _site(code: str, theme: str) -> list[Shot]:
    return [
        Shot(theme, {f"site/img/{code}-main-{theme}.webp": 1800}),
        Shot(theme, {f"site/img/{code}-drag-{theme}.webp": 1125}, drag=True),
    ]


def _shots(code: str, readme: str) -> list[Shot]:
    shots = [*_site(code, "light"), *_site(code, "dark")]
    shots[0].files[f"docs/screenshots/{readme}.png"] = 1440
    return shots


SHOTS = {
    "zh_TW": [
        *_shots("tw", "cover-shelf-light"),
        Shot("dark", {"docs/screenshots/cover-shelf-dark.png": 1440}, family="morandi_blue"),
    ],
    "zh_CN": _shots("cn", "cover-shelf-zh-cn"),
    "en": _shots("en", "cover-shelf-en"),
}

# 示範課程原本是繁體中文；這裡是簡體與英文的說法
TRANSLATED = {
    "光影與色彩敘事：數位插畫完整實戰": ("光影与色彩叙事：数字插画完整实战", "Light and Color: Digital Illustration in Practice"),
    "風格化 3D 場景建模與材質貼圖入門": ("风格化 3D 场景建模与材质贴图入门", "Stylized 3D Scenes and Textures"),
    "日系角色線稿與厚塗上色基礎班": ("日系角色线稿与厚涂上色基础班", "Anime Character Line Art and Painting"),
    "風景攝影｜山海之間的構圖": ("风景摄影｜山海之间的构图", "Composing Mountain and Sea Photos"),
    "動態字體與節奏設計": ("动态字体与节奏设计", "Kinetic Typography and Rhythm"),
    "用 Blender 打造微縮世界": ("用 Blender 打造微缩世界", "Miniature Worlds in Blender"),
    "從故事到分鏡的剪輯思維": ("从故事到分镜的剪辑思维", "Film Editing from Story to Storyboard"),
    "角色速寫與造型設計": ("角色速写与造型设计", "Character Sketching and Shape Design"),
    "商業攝影棚燈光全攻略": ("商业摄影棚灯光全攻略", "Studio Lighting for Product Photos"),
    "After Effects 動態圖像入門": ("After Effects 动态图形入门", "Motion Graphics in After Effects"),
    "水彩植物圖鑑繪製": ("水彩植物图鉴绘制", "Botanical Watercolor Painting"),
    "電影感調色：DaVinci Resolve 實務": ("电影感调色：DaVinci Resolve 实战", "Cinematic Grading in DaVinci Resolve"),
    "林語晴": ("林语晴", "Lin Yu-Qing"), "佐藤健太": ("佐藤健太", "Kenta Sato"), "陳柏翰": ("陈柏翰", "Chen Bo-Han"),
    "林禾": ("林禾", "Lin He"), "魏青": ("魏青", "Wei Qing"), "夏夏": ("夏夏", "Xia Xia"), "川島": ("川岛", "Kawashima"),
    "周以安": ("周以安", "Zhou Yi-An"), "王子豪": ("王子豪", "Wang Zi-Hao"), "葉小舟": ("叶小舟", "Ye Xiao-Zhou"),
    "黃以恩": ("黄以恩", "Huang Yi-En"),
    "插畫": ("插画", "Illustration"), "色彩學": ("色彩学", "Color theory"), "光影構圖": ("光影构图", "Lighting"),
    "3D 建模": ("3D 建模", "3D modeling"), "場景設計": ("场景设计", "Scenes"), "角色設計": ("角色设计", "Characters"),
    "厚塗": ("厚涂", "Painting"), "攝影": ("摄影", "Photography"), "構圖": ("构图", "Composition"),
    "動態設計": ("动态设计", "Motion design"), "字體": ("字体", "Typography"), "剪輯": ("剪辑", "Editing"),
    "分鏡": ("分镜", "Storyboards"), "速寫": ("速写", "Sketching"), "燈光": ("灯光", "Studio light"),
    "水彩": ("水彩", "Watercolor"), "植物": ("植物", "Botanical"), "調色": ("调色", "Color grading"),
    "官方網站": ("官方网站", "Official site"), "課程": ("课程", "Courses"),
    "插畫基礎": ("插画基础", "Art basics"), "今年要看完": ("今年要看完", "This year"),
    "攝影與調色": ("摄影与调色", "Photo and color"), "3D 與動畫": ("3D 与动画", "3D and animation"),
    "課程收藏簿": ("课程收藏簿", "CourseShelf"), "舊課程備份": ("旧课程备份", "Old courses"),
}


class Studio:
    """一種語言的示範資料，以及拍照用的主視窗。"""

    def __init__(self, app: QApplication, language: str, base: Path) -> None:
        self._app, self._base = app, base
        self._column = {"zh_CN": 0, "en": 1}.get(language)
        self._themes = ThemeManager(app, ThemeMode.LIGHT)  # 封面上的圖示要先載入字型才畫得出來
        self._paths = DataPaths.create(base)
        self._images = ImageStore(self._paths.images_dir)
        self._google = FakeGoogle()
        self._drive_folders = self._make_drive_folders()
        self._drive_turns = cycle(self._drive_folders.values())
        self._make_library()
        self._sign_in()

    def _say(self, text: str) -> str:
        if self._column is None or not re.search("[\u3040-\u9fff]", text):
            return text
        return TRANSLATED[text][self._column]

    # 示範資料 ----------------------------------------------------------

    def _make_drive_folders(self) -> dict[str, str]:
        add, say = self._google.add_folder, self._say
        self._google.used, self._google.limit = int(6.4 * GIB), 15 * GIB
        add(say("舊課程備份"))
        top = add(say("課程收藏簿"))
        folders = {name: add(say(name), top) for name in ("插畫", "攝影與調色", "3D 與動畫")}
        folders["Blender"] = add("Blender", folders["3D 與動畫"])
        return folders

    def _make_library(self) -> None:
        covers = [self._images.save_image_from_bytes(_png(cover_pixmap(c, 640, 400, 0)), hint_filename="cover.png") for c in COURSES]
        db = database.CourseDatabase(self._paths.db_path)
        now, ids, real_clock = dt.datetime.now(dt.timezone.utc), [], database.utc_now_iso
        for n in reversed(range(COUNT)):
            # 每兩天加入一門，最新的排在最前面
            database.utc_now_iso = lambda n=n: (now - dt.timedelta(days=2 * n)).isoformat()
            ids.append(self._add_course(db, n, covers))
        database.utc_now_iso = real_clock
        ids.reverse()
        for name, members in (("插畫基礎", ids[:20]), ("今年要看完", ids[:9]), ("攝影與調色", ids[460:494])):
            db.add_to_folder(db.add_folder(self._say(name)).id, members)
        db.trash_courses(ids[-REMOVED - 30:-30])
        db.save_cover_colors({name: extract_palette(self._paths.images_dir / name) for name in covers})
        db.close()

    def _add_course(self, db: database.CourseDatabase, n: int, covers: list[str]) -> int:
        demo = COURSES[n % len(COURSES)]
        again = n // len(COURSES)
        currency, amount = demo.price.split(" ")
        folder = f"E:\\{self._say('課程')}\\{demo.key}-{n}" if demo.volume else ""
        course_id = db.add_course(
            CourseInput(
                title=self._say(demo.title) + (f" {again + 1}" if again else ""),
                instructor=self._say(demo.instructor),
                url=f"https://{demo.domain}/{demo.key}{n}",
                price_amount=float(amount.replace(",", "")),
                price_currency=CURRENCIES[currency],
                tags=[self._say(tag) for tag in demo.tags],
                download_status=demo.stage,
                watch_status=WATCHED[demo.watch],
                subtitle_type=SUBTITLES[demo.subtitle],
                ownership="owned" if demo.owned else "wishlist",
                purchase_channel=self._say(demo.channel) if demo.owned else "",
                purchase_date=demo.bought if demo.owned else "",
                archive_media_label=demo.volume,
                local_folder=folder,
                image_filename=covers[n % len(COURSES)] if n < len(COURSES) or n % 5 else "",
                rating=RATINGS[n % len(RATINGS)],
            )
        ).id
        if n % 3 == 0:
            db.save_folder_scan(course_id, FolderScanResult(int((n % 29 + 1) * 1.3 * GIB), 40 + n % 30, 0, ""))
        if n < UPLOADED and demo.stage in ("uploaded_cloud", "dual_backup"):
            copy = self._google.add_folder(f"course-{n}", next(self._drive_turns), "course")
            db.record_drive_copy(course_id, gdrive.folder_link(copy), S.cloud_resource_label)
        return course_id

    def _sign_in(self) -> None:
        client, google = gdrive.OAuthClient("demo"), self._google
        folders = gdrive.DriveApi(client, "refresh-1", google.endpoints).list_folders()
        session = gdrive.DriveSession("refresh-1", google.email, google.used, google.limit, folders)
        gdrive.SessionStore(self._base / "google_drive.bin").save(session)
        cloud_actions.load_client = lambda: client
        cloud_actions.DriveController = partial(cloud_drive.DriveController, endpoints=google.endpoints)

    # 拍照 --------------------------------------------------------------

    def _wait(self, milliseconds: int) -> None:
        clock = QElapsedTimer()
        clock.start()
        while clock.elapsed() < milliseconds:
            self._app.processEvents()

    def take(self, shot: Shot) -> None:
        self._themes.set_theme_mode(ThemeMode(shot.theme))
        self._themes.set_color_family(ColorFamily(shot.family))
        db, settings = database.CourseDatabase(self._paths.db_path), SettingsStore(self._paths.settings_path)
        window = MainWindow(self._paths, db, self._images, settings, self._themes)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.resize(*((900, 720) if shot.drag else (1440, 900)))
        window.show()
        window.set_card_size(CARD_SIZE)
        view = window.course_view
        view.setFocus()
        view.setCurrentIndex(window.course_model.index(0, 0))
        if shot.drag:
            window.sidebar.show_cloud()
        self._wait(1500)
        picture = self._with_drag(window) if shot.drag else window.grab()
        window.close()
        window.deleteLater()
        self._wait(100)
        image = Image.open(BytesIO(_png(picture)))
        for name, width in shot.files.items():
            _save(image, ROOT / name, width)

    def _with_drag(self, window: MainWindow) -> QPixmap:
        """滑鼠與跟著走的小卡片不在視窗裡，拍好之後再照程式的位置畫上去。"""
        course = window.course_model.courses[0]
        folders = window.sidebar.cloud_list
        row = folders.row_of(self._drive_folders["插畫"])
        window.course_delegate.set_dragged([course.id])
        folders._set_drop_row(row)
        self._wait(200)
        picture = window.grab()
        card = drag_card(window, course.title, partial(window.course_delegate.paint_cover, course=course, font_pt=8))
        box = folders.visualRect(folders.model().index(row, 0))
        pointer = folders.viewport().mapTo(window, QPoint(box.left() + box.width() * 2 // 5, box.center().y()))
        painter = QPainter(picture)
        painter.drawPixmap(pointer + QPoint(12, 8), card)
        _draw_pointer(painter, pointer)
        painter.end()
        return picture

    def close(self) -> None:
        self._google.close()


def _draw_pointer(painter: QPainter, tip: QPoint) -> None:
    outline = ((0, 0), (0, 16.5), (3.8, 13), (6.3, 18.8), (8.7, 17.8), (6.2, 12.1), (11.4, 12.1))
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#1b1b1b"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(QColor("#ffffff"))
    painter.drawPolygon(QPolygonF([QPointF(tip.x() + x, tip.y() + y) for x, y in outline]))


def _png(pixmap: QPixmap) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())


def _save(image: Image.Image, path: Path, width: int) -> None:
    """四角是透明的，說明頁與網站不論深淺色，圓角外面都是頁面自己的底色。"""
    if image.width != width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
    if path.suffix == ".webp":
        image.save(path, quality=82, method=6)
    else:
        image.save(path, optimize=True)
    print(f"{path.relative_to(ROOT).as_posix()}  {image.width}x{image.height}  {path.stat().st_size // 1024} KB", flush=True)


def take_language(language: str) -> None:
    fluentqt.prepare_high_dpi_application()
    set_language(language)
    app = QApplication(sys.argv[:1])
    install_qt_translation(app)
    apply_language_font(app)
    motion.apply(AnimationMode.OFF)
    if not corners_supported() or app.primaryScreen().devicePixelRatio() < 1.25:
        sys.exit("需要 Windows 11，而且螢幕縮放至少 125%")
    with tempfile.TemporaryDirectory(prefix="courseshelf-shots-", ignore_cleanup_errors=True) as folder:
        studio = Studio(app, language, Path(folder))
        for shot in SHOTS[language]:
            studio.take(shot)
        studio.close()


def main() -> int:
    if len(sys.argv) > 1:
        take_language(sys.argv[1])
        return 0
    # 字型與介面文字在程式啟動時決定，所以每種語言各開一個程式
    runs = [subprocess.Popen([sys.executable, __file__, language]) for language in SHOTS]
    return max(run.wait() for run in runs)


if __name__ == "__main__":
    raise SystemExit(main())
