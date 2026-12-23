"""卡片、清單與看板的排版：不論大小、寬度與語言，文字和圖示都要在卡片裡，而且不可以疊在一起。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from itertools import combinations
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QStyle

from courseshelf.i18n import current_language, set_language
from courseshelf.models import (
    BOARD_SCALE_MAX,
    BOARD_SCALE_MIN,
    CARD_SIZE_MAX,
    CARD_SIZE_MIN,
    MAX_RATING,
    CourseInput,
    ExpiryState,
    ViewMode,
    format_price,
)
from courseshelf.ui import course_delegate, fluent
from courseshelf.ui.board_view import BoardDelegate
from courseshelf.ui.course_delegate import CourseItemDelegate
from courseshelf.ui.course_model import (
    CHECKED_ROLE,
    COURSE_ROLE,
    EXPIRY_ROLE,
    INFO_ROLE,
    SITE_LABEL_ROLE,
    make_info_line,
)

LONG = "光影與色彩敘事：從零開始的數位插畫完整實戰與作品集製作班"
WORD = "Supercalifragilisticexpialidocious_Photoshop_Masterclass_2026"
MARKS = ["#e0a070", "#c06070", "#7060c0", "#306050", "#f0d040"]


class Recorder(QPainter):
    """照常畫圖，另外記下每段文字實際佔的範圍。"""

    def __init__(self, image: QImage) -> None:
        super().__init__(image)
        self.marks: list[tuple[str, QRectF]] = []
        self.cut: list[str] = []

    def drawText(self, rect, flags, text) -> None:  # noqa: N802
        super().drawText(rect, flags, text)
        if not text:
            return
        rect, fm = QRectF(rect), QFontMetrics(self.font())
        width, height = fm.horizontalAdvance(text), fm.ascent()
        if width > rect.width() + 2:
            self.cut.append(text)
        left = rect.left()
        if int(flags) & int(Qt.AlignmentFlag.AlignRight):
            left = rect.right() - width
        elif int(flags) & int(Qt.AlignmentFlag.AlignHCenter):
            left = rect.center().x() - width / 2
        self.marks.append((text, QRectF(left, rect.center().y() - height / 2, width, height)))


class Index:
    def __init__(self, course, expiry, checked: bool) -> None:
        self._values = {
            COURSE_ROLE: course, EXPIRY_ROLE: expiry, CHECKED_ROLE: checked,
            SITE_LABEL_ROLE: "coloso.global", INFO_ROLE: make_info_line(course),
        }
        self._model = SimpleNamespace(facts={})

    def data(self, role):
        return self._values.get(role)

    def row(self) -> int:
        return 0

    def model(self):
        return self._model


@pytest.fixture(params=["zh_TW", "zh_CN", "en"])
def language(request):
    original = current_language()
    set_language(request.param)
    yield request.param
    set_language(original)


@pytest.fixture()
def courses(qapp, db, desktop_font):
    """空白的、一般的，以及每一欄都塞滿的課程。"""
    soon = (date.today() + timedelta(days=3)).isoformat()
    full = {
        "instructor": "一位名字非常非常長的插畫講師與他的工作室", "tags": ["插畫", "色彩學", "光影構圖", "角色設計", "作品集"],
        "price_amount": 1234567.0, "local_folder": rf"D:\課程\{WORD}\{WORD}\第一章", "watch_status": "completed",
        "subtitle_type": "zh_tw", "has_assets": True, "cloud_url": "https://pan.baidu.com/s/1abc", "rating": 5,
        "archive_media_label": "Studio-SSD-Backup-2026", "image_filename": "a.jpg",
    }
    rows = [
        ({"title": "課"}, None),
        ({"title": "Ink", "instructor": "Lee", "price_amount": 3280.0, "download_status": "downloading"}, None),
        ({"title": LONG, "download_status": "dual_backup", **full}, None),
        ({"title": WORD, "download_status": "uploaded_cloud", "integrity_status": "ongoing", **full}, None),
        ({"title": LONG, "download_status": "archived_hdd", "source_expires_on": soon, **full}, ExpiryState.SOON),
        ({"title": LONG, "source_expires_on": "2020-01-01", **full}, ExpiryState.EXPIRED),
        ({"title": LONG, "ownership": "wishlist", **full}, None),
        ({"title": WORD, "integrity_status": "defective", "notes": LONG * 3, "download_status": "pending_upload", **full}, None),
        ({"title": WORD, "integrity_status": "ongoing", "download_status": "downloading", **full, "local_folder": ""}, None),
        ({"title": "水彩", "download_status": "uploaded_cloud", "local_folder": "D:\\水彩", "watch_status": "watching"}, None),
    ]
    made = [(db.add_course(CourseInput(**values)), expiry) for values, expiry in rows]
    scanned = {"folder_scanned_at": "2026-12-01", "folder_size_bytes": 987_654_321_000, "folder_video_count": 1234}
    made.append((replace(made[3][0], notes="", folder_has_archives=True, **scanned), None))
    return made


def _check(delegate, monkeypatch, outer: QRect, course, expiry, *, grid: bool) -> list[str]:
    """畫一張卡片，回傳找到的問題。"""
    image = QImage(outer.width() + 80, outer.height() + 80, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = Recorder(image)

    def region(name, rect):
        painter.marks.append((name, QRectF(rect)))

    for module in (course_delegate, fluent):
        monkeypatch.setattr(module, "draw_icon", lambda _p, name, rect, _c: region(f"<{name}>", rect))
    monkeypatch.setattr(delegate, "paint_cover", lambda *_a, **_k: None)
    monkeypatch.setattr(delegate, "_paint_stars", lambda _p, x, top, _n: region(
        "<stars>", QRectF(x, top, delegate._marks_width(MAX_RATING, delegate.STAR), delegate.STAR)))
    monkeypatch.setattr(delegate, "_paint_swatches", lambda _p, x, top, colors: colors and region(
        "<colors>", QRectF(x, top, delegate._marks_width(len(colors), delegate.SWATCH), delegate.SWATCH)))
    monkeypatch.setattr(delegate, "_paint_checkbox", lambda _p, box, _on: region("<checkbox>", box))
    # 平常會貼上畫好的圖；這裡直接畫，才記得到每段文字的位置
    draw_card = delegate._paint_grid_card if grid else delegate._paint_list_row
    monkeypatch.setattr(delegate, "_paint_cached", lambda p, *args: draw_card(p, *args))
    monkeypatch.setattr(delegate, "_piece", lambda p, rect, _key, draw, _back=None: draw(p, rect))
    monkeypatch.setattr(delegate, "swatches_for", lambda c: [course_delegate.QColor(m) for m in MARKS] if c.image_filename else [])

    pills: list[str] = []
    paint_pill = CourseItemDelegate._paint_pill
    monkeypatch.setattr(delegate, "_paint_pill", lambda p, rect, text, tone: (
        pills.append(text), paint_pill(delegate, p, rect, text, tone)))

    state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_MouseOver
    problems = []
    for hovered in (False, True):
        painter.marks.clear()
        pills.clear()
        option = SimpleNamespace(rect=outer, state=state if hovered else QStyle.StateFlag.State_Enabled)
        try:
            delegate.paint(painter, option, Index(course, expiry, False))
        except BaseException:
            painter.end()  # 畫到一半就中斷，Qt 會直接中止整個程式
            raise
        if not grid:  # 徽章放不下時，一定要寫出還有幾個
            hidden = int(pills.pop()) if pills and pills[-1].startswith("+") else 0
            if len(pills) + hidden != len(course_delegate.attr_badges_for(course)) + len(course.tags):
                problems.append("沒有寫出還有幾個徽章")
        price = format_price(course.price_amount, course.price_currency)
        currency = price.split()[0] if price else "NT$"
        problems += [f"價格被切掉：{name}" for name, _ in painter.marks if name.startswith(currency) and name != price]
        card = (delegate._card_rect(outer) if grid else delegate._row_rect(outer)).adjusted(-1, -1, 1, 1)
        problems += [f"跑出卡片：{name}" for name, rect in painter.marks if not card.contains(rect)]
        problems += [
            f"重疊：{a} / {b}" for (a, ra), (b, rb) in combinations(painter.marks, 2)
            if ra.adjusted(1, 1, -1, -1).intersects(rb.adjusted(1, 1, -1, -1))
        ]
    problems += [f"被切掉：{text}" for text in painter.cut]
    painter.end()
    return problems


def _report(problems: dict[str, set]) -> str:
    return "\n".join(f"{name}  @ {sorted(where)[:6]}（共 {len(where)}）" for name, where in problems.items())


@pytest.mark.parametrize("uploading", [False, True])
def test_grid_cards(monkeypatch, courses, language, uploading) -> None:
    delegate = CourseItemDelegate(None)
    found: dict[str, set] = {}
    for size in range(CARD_SIZE_MIN, CARD_SIZE_MAX + 1, 20):
        delegate.set_card_size(size)
        height = delegate.sizeHint(SimpleNamespace(widget=None), None).height()
        for n, (course, expiry) in enumerate(courses):
            delegate.set_uploads({int(course.id): 100} if uploading else {})
            for problem in _check(delegate, monkeypatch, QRect(0, 0, size, height), course, expiry, grid=True):
                found.setdefault(problem, set()).add((size, n))
    assert not found, _report(found)


@pytest.mark.parametrize("width", [380, 560, 900, 1700])
def test_list_rows(monkeypatch, courses, language, width) -> None:
    delegate = CourseItemDelegate(None)
    delegate.set_view_mode(ViewMode.LIST)
    found: dict[str, set] = {}
    for size in range(CARD_SIZE_MIN, CARD_SIZE_MAX + 1, 20):
        delegate.set_card_size(size)
        outer = QRect(0, 0, width, delegate.list_row_height())
        for n, (course, expiry) in enumerate(courses):
            for problem in _check(delegate, monkeypatch, outer, course, expiry, grid=False):
                found.setdefault(problem, set()).add((size, n))
    assert not found, _report(found)


@pytest.mark.parametrize("uploading", [False, True])
def test_board_cards(monkeypatch, courses, language, uploading) -> None:
    delegate = BoardDelegate(None)
    found: dict[str, set] = {}
    for scale in range(BOARD_SCALE_MIN, BOARD_SCALE_MAX + 1, 10):
        delegate.set_scale(scale)
        for width in (126, 176, 230, 400):
            view = SimpleNamespace(viewport=lambda w=width: SimpleNamespace(width=lambda: w))
            for n, (course, expiry) in enumerate(courses):
                delegate.set_uploads({int(course.id): 100} if uploading else {})
                height = delegate.sizeHint(SimpleNamespace(widget=view), Index(course, expiry, False)).height()
                for problem in _check(delegate, monkeypatch, QRect(0, 0, width, height), course, expiry, grid=True):
                    found.setdefault(problem, set()).add((scale, width, n))
    assert not found, _report(found)
