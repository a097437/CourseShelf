"""v1.9：排序、評分、封面顏色、我的資料夾、回收桶、資料庫統計與重新載入。"""

from __future__ import annotations

import json
from pathlib import Path
import zipfile

import fluentqt
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest

from courseshelf.backup import export_backup_zip, import_backup_zip
from courseshelf.cover_colors import NAMED_COLORS, color_name, extract_palette, palette_matches, parse_palette
from courseshelf.db import (
    ADDED_TODAY,
    ADDED_WEEK,
    FOLDER_NONE,
    MIGRATIONS,
    QUICK_VIEW_ALL,
    QUICK_VIEW_TRASH,
    SIZE_LARGE,
    SIZE_SMALL,
    SIZE_UNKNOWN,
    CourseDatabase,
)
from courseshelf.i18n import S, current_language, set_language
from courseshelf.image_store import ImageStore
from courseshelf.library_stats import collect_stats
from courseshelf.models import CourseInput, FolderScanResult, SortOrder, ThemeMode, ViewMode
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui import library_actions
from courseshelf.ui.course_drag import course_mime, drag_card
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.filter_picker import ColorDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.star_rating import StarRating
from courseshelf.ui.theme import ThemeManager

GIB = 1024**3


@pytest.fixture()
def add(db):
    def _add(title: str, **fields):
        size = fields.pop("size", None)
        course = db.add_course(CourseInput(title=title, **fields))
        if size is not None:
            db.save_folder_scan(course.id, FolderScanResult(size, 1, 0, "", "2026-12-01T00:00:00+00:00"))
        return course.id

    return _add


@pytest.fixture()
def win(qapp, db, image_store, temp_paths):
    window = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.LIGHT)
    )
    window.resize(1440, 900)
    window.show()
    qapp.processEvents()
    yield window
    window._stop_library()
    window.hide()


def _titles(source, **query) -> list[str]:
    if isinstance(source, MainWindow):
        return [c.title for c in source.course_model.courses]
    return [c.title for c in source.list_courses(**query)]


# ---- 資料庫：遷移 ----


def test_migration_five_can_run_again_without_touching_data(db, add) -> None:
    course = add("課", rating=4)
    folder = db.add_folder("插畫")
    db.add_to_folder(folder.id, [course])
    db.trash_courses([course])
    for _ in range(2):
        MIGRATIONS[4][2](db._conn)
    kept = db.get_course(course)
    assert (kept.rating, kept.is_trashed) == (4, True)
    assert [f.name for f in db.list_folders()] == ["插畫"] and db.folder_membership() == {course: [folder.id]}


# ---- 資料庫：排序 ----


def test_every_sort_puts_missing_values_last_in_both_directions(db, add) -> None:
    add("甲", price_amount=300, purchase_date="2026-01-02", rating=2, size=5 * GIB, instructor="B")
    add("乙", price_amount=100, purchase_date="2026-03-04", rating=5, size=9 * GIB, instructor="A")
    add("空白")
    for order, descending in (
        (SortOrder.PRICE_DESC, ["甲", "乙"]),
        (SortOrder.PURCHASED, ["乙", "甲"]),
        (SortOrder.RATING, ["乙", "甲"]),
        (SortOrder.SIZE, ["乙", "甲"]),
        (SortOrder.INSTRUCTOR_AZ, ["甲", "乙"]),
    ):
        assert _titles(db, sort_order=order, descending=True) == [*descending, "空白"], order
        assert _titles(db, sort_order=order, descending=False) == [*descending[::-1], "空白"], order


def test_default_directions_and_time_order(db, add) -> None:
    first, _second = add("B"), add("A")
    assert _titles(db) == ["A", "B"]  # 新加入的在前
    assert _titles(db, descending=False) == ["B", "A"]
    assert _titles(db, sort_order=SortOrder.TITLE) == ["A", "B"]
    db._conn.execute("UPDATE courses SET updated_at = '2030-01-01T00:00:00+00:00' WHERE id = ?", (first,))
    assert _titles(db, sort_order=SortOrder.UPDATED) == ["B", "A"]


def test_random_order_is_stable_for_one_seed(db, add) -> None:
    for n in range(30):
        add(f"課{n}", rating=n % 6)
    first = _titles(db, sort_order=SortOrder.RANDOM, random_seed=7)
    assert first == _titles(db, sort_order=SortOrder.RANDOM, random_seed=7)
    assert first != _titles(db, sort_order=SortOrder.RANDOM, random_seed=8)
    some = _titles(db, sort_order=SortOrder.RANDOM, random_seed=7, ratings=[4])
    assert some == [t for t in first if t in some]  # 篩選後相對順序不變


def test_manual_order_survives_new_courses_and_trash(db, add) -> None:
    ids = {t: add(t) for t in "ABCD"}
    manual = {"sort_order": SortOrder.MANUAL}
    assert _titles(db, **manual) == ["D", "C", "B", "A"]
    db.move_in_manual_order([ids["A"]], ids["C"])
    assert _titles(db, **manual) == ["D", "A", "C", "B"]
    db.move_in_manual_order([ids["D"]], after_id=ids["C"])
    assert _titles(db, **manual) == ["A", "C", "D", "B"]
    db.move_in_manual_order([ids["A"], ids["C"]])
    assert _titles(db, **manual) == ["D", "B", "A", "C"]
    add("新")
    assert _titles(db, **manual)[0] == "新"
    db.trash_courses([ids["B"]])
    db.move_in_manual_order([ids["C"]], ids["D"])
    db.restore_courses([ids["B"]])
    order = _titles(db, **manual)
    assert order.index("C") < order.index("D") < order.index("B") < order.index("A")


# ---- 資料庫：篩選 ----


def test_rating_size_and_date_filters(db, add) -> None:
    old = add("舊", rating=0, size=30 * GIB)
    add("小", rating=3, size=GIB)
    add("沒掃描", rating=5)
    assert sorted(_titles(db, ratings=[3, 5])) == ["小", "沒掃描"]
    assert _titles(db, ratings=[0]) == ["舊"]
    assert (_titles(db, size=SIZE_LARGE), _titles(db, size=SIZE_SMALL)) == (["舊"], ["小"])
    assert _titles(db, size=SIZE_UNKNOWN) == ["沒掃描"]
    db._conn.execute("UPDATE courses SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (old,))
    assert sorted(_titles(db, added=ADDED_TODAY)) == sorted(_titles(db, added=ADDED_WEEK)) == ["小", "沒掃描"]
    assert db.update_course(old, CourseInput(title="舊")).rating == 0
    assert db.batch_update([old], rating=9) == 1 and db.get_course(old).rating == 5
    assert db.update_course(old, CourseInput(title="舊")).rating == 5  # 沒指定就保留


def test_cover_color_filter(db, add, tmp_path: Path) -> None:
    def cover(name: str, *colors: str) -> None:
        image = Image.new("RGB", (100, 100), colors[0])
        if len(colors) > 1:
            image.paste(colors[1], (0, 0, 40, 100))
        image.save(tmp_path / name)
        add(name, image_filename=name)

    cover("blue.png", "#2f78ea")
    cover("half.png", "#ffffff", "#ff2d2d")
    cover("mono.png", "#ffffff", "#141414")
    assert sorted(db.missing_cover_colors()) == ["blue.png", "half.png", "mono.png"]
    db.save_cover_colors({n: extract_palette(tmp_path / n) for n in db.missing_cover_colors()})
    assert db.missing_cover_colors() == []
    assert _titles(db, cover_colors=["blue"]) == ["blue.png"]
    assert sorted(_titles(db, cover_colors=["red", "blue"])) == ["blue.png", "half.png"]
    assert _titles(db, cover_colors=["mono"]) == ["mono.png"]
    assert _titles(db, cover_colors=["#3070e0"]) == ["blue.png"]
    assert _titles(db, cover_colors=["green"]) == []


def test_named_colors_match_themselves_and_bad_files_are_harmless(tmp_path: Path) -> None:
    for name, code in NAMED_COLORS[1:]:
        assert color_name(tuple(bytes.fromhex(code[1:]))) == name
    broken = tmp_path / "x.png"
    broken.write_bytes(b"not an image")
    assert extract_palette(broken) == extract_palette(tmp_path / "missing.png") == ""
    assert parse_palette("zz,12:3") == [] and not palette_matches([], "blue")


# ---- 資料庫：資料夾與回收桶 ----


def test_folders(db, add) -> None:
    a, b = add("A"), add("B")
    draw, light = db.add_folder("  插畫 "), db.add_folder("光影")
    assert draw.name == "插畫"
    for bad in ("", "  ", "插畫"):
        with pytest.raises(ValueError):
            db.add_folder(bad)
    with pytest.raises(ValueError):
        db.rename_folder(light.id, "插畫")
    db.rename_folder(light.id, "光影構圖")
    assert db.add_to_folder(draw.id, [a, b]) == 2 and db.add_to_folder(draw.id, [a]) == 0
    db.add_to_folder(light.id, [a])
    db.move_folder(light.id, -1)
    assert [(f.name, f.count) for f in db.list_folders()] == [("光影構圖", 1), ("插畫", 2)]
    assert db.folder_membership()[a] == [light.id, draw.id]
    assert _titles(db, folder_id=light.id) == ["A"] and db.count_unfiled() == 0
    db.delete_folder(draw.id)
    assert db.count_courses() == 2 and _titles(db, folder_id=FOLDER_NONE) == ["B"]


def test_trashed_courses_are_hidden_everywhere(db, add) -> None:
    fields = dict(
        url="https://a.example/x", tags=["插畫"], archive_media_label="HDD-01", purchase_channel="官方",
        cloud_url="https://pan.baidu.com/s/1abc",
    )
    gone, kept = add("刪除", **fields), add("留下")
    folder = db.add_folder("資料夾")
    db.add_to_folder(folder.id, [gone])
    assert db.trash_courses([gone, 999]) == 1 and db.trash_courses([gone]) == 0
    assert _titles(db) == _titles(db, search="") == ["留下"] and _titles(db, search="刪除") == []
    assert db.count_courses() == 1 and db.count_courses(include_trashed=True) == 2
    counts = db.count_quick_views()
    assert (counts.all, counts.cloud, counts.trash) == (1, 0, 1)
    assert db.list_tag_counts() == [] and db.list_media_label_counts() == [] and db.list_purchase_channels() == []
    assert db.list_folders()[0].count == 0
    assert db.find_duplicates_by_url(fields["url"]) == []
    assert db.find_duplicates_by_cloud_url(fields["cloud_url"]) == []
    assert _titles(db, quick_view=QUICK_VIEW_TRASH) == ["刪除"]
    assert db.restore_courses([gone, kept]) == 1
    back = db.get_course(gone)
    assert not back.is_trashed and back.tags == ["插畫"] and db.list_folders()[0].count == 1


# ---- 備份 ----


def test_backup_keeps_ratings_folders_order_and_trash(db, add, image_store, tmp_path: Path) -> None:
    ids = {t: add(t, rating=n) for n, t in enumerate("ABC", start=1)}
    db.add_to_folder(db.add_folder("插畫").id, [ids["A"]])
    db.add_folder("空的")
    db.move_in_manual_order([ids["A"]], ids["C"])
    db.trash_courses([ids["B"]])
    path = tmp_path / "b.zip"
    assert export_backup_zip(db, image_store, path) == 2

    fresh = CourseDatabase(tmp_path / "fresh.db")
    result = import_backup_zip(fresh, image_store, path, mode="replace")
    assert result.imported_count == 2
    assert _titles(fresh, sort_order=SortOrder.MANUAL) == ["A", "C"]
    assert _titles(fresh, quick_view=QUICK_VIEW_TRASH) == ["B"]
    assert {c.title: c.rating for c in fresh.list_courses(include_trashed=True)} == {"A": 1, "B": 2, "C": 3}
    assert [(f.name, f.count) for f in fresh.list_folders()] == [("插畫", 1), ("空的", 0)]
    fresh.close()

    merged = CourseDatabase(tmp_path / "merged.db")
    merged.add_folder("插畫")
    import_backup_zip(merged, image_store, path, mode="merge")
    assert sorted(_titles(merged, include_trashed=True)) == ["A", "C"]  # 備份裡的回收桶不帶進來
    assert [(f.name, f.count) for f in merged.list_folders()] == [("插畫", 1), ("空的", 0)]
    merged.close()


def test_v4_backup_without_new_fields_still_imports(db, add, image_store, tmp_path: Path) -> None:
    add("舊格式", rating=4)
    path, old = tmp_path / "b.zip", tmp_path / "old.zip"
    export_backup_zip(db, image_store, path)
    with zipfile.ZipFile(path) as zf:
        data = json.loads(zf.read("data.json"))
    data["version"] = 4
    del data["folders"]
    for course in data["courses"]:
        for key in ("rating", "manual_order", "deleted_at", "folders"):
            del course[key]
    with zipfile.ZipFile(old, "w") as zf:
        zf.writestr("data.json", json.dumps(data))
    import_backup_zip(db, image_store, old, mode="replace")
    course = db.list_courses()[0]
    assert (course.title, course.rating, course.is_trashed) == ("舊格式", 0, False) and db.list_folders() == []


# ---- 統計 ----


def test_statistics(db, add) -> None:
    add("A", instructor="王", rating=4, price_amount=100, purchase_date="2026-01-01", tags=["x"], size=GIB)
    add("B", instructor="王 ", rating=5, price_amount=50, watch_status="completed", tags=["x", "y"])
    add("C", instructor="李", price_amount=9, price_currency="USD", purchase_date="2025-05-05", purchase_channel="官方")
    add("W", ownership="wishlist", price_amount=999)
    db.trash_courses([add("刪除", price_amount=999)])
    s = collect_stats(db.list_courses())
    assert (s.total, s.owned, s.wishlist, s.finished, s.average_rating) == (4, 3, 1, 1, 4.5)
    assert s.instructors == [("王", 2), ("李", 1)] and s.tags == [("x", 2), ("y", 1)]
    assert s.channels == [("官方", 1), ("", 2)]  # 沒填寫的放最後
    assert [(p.currency, p.total, p.by_year) for p in s.spending] == [
        ("TWD", 150, [("2026", 100), ("", 50)]), ("USD", 9, [("2025", 9)]),
    ]
    assert (s.scanned, s.file_bytes, s.videos) == (1, GIB, 1)
    assert collect_stats([]).average_rating is None


# ---- 設定 ----


def test_old_price_sort_setting_becomes_ascending(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"sort_order": "price_asc"}), encoding="utf-8")
    settings = SettingsStore(path).load()
    assert (settings.get_sort_order(), settings.sort_descending) == (SortOrder.PRICE_DESC, False)
    SettingsStore(path).save(settings)
    assert SettingsStore(path).load().sort_descending is False
    assert AppSettings().sort_descending is None


# ---- 主視窗：排序與拖曳 ----


def test_sort_button_and_direction(qapp, win, add) -> None:
    add("A", price_amount=5)
    add("B", price_amount=9)
    win.refresh_all()
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.PRICE_DESC.value))
    assert _titles(win) == ["B", "A"] and win.btn_sort_direction.toolTip() == S.sort_is_descending
    win.btn_sort_direction.click()
    assert _titles(win) == ["A", "B"] and win.btn_sort_direction.toolTip() == S.sort_is_ascending
    assert (win._settings.sort_order, win._settings.sort_descending) == ("price_desc", False)
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.RECENT.value))
    assert win.is_sort_descending() and win._settings.sort_descending is None
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.MANUAL.value))
    assert win.btn_sort_direction.isHidden()
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.RANDOM.value))
    seed = win._shuffle_seed
    win.btn_sort_direction.click()
    assert win._shuffle_seed != seed and win.btn_sort_direction.toolTip() == S.sort_shuffle_again


def _drop(target, pos: QPoint, ids: list[int]) -> bool:
    """依序送出進入、移動、放開事件，回傳放開時有沒有被接受。"""
    mime = course_mime(ids)
    args = (Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    target.dragEnterEvent(QDragEnterEvent(pos, *args))
    target.dragMoveEvent(QDragMoveEvent(pos, *args))
    event = QDropEvent(QPointF(pos), *args)
    event.setAccepted(False)
    target.dropEvent(event)
    return event.isAccepted()


@pytest.mark.parametrize("mode", [ViewMode.GRID, ViewMode.LIST])
def test_drag_to_reorder(qapp, win, add, mode) -> None:
    ids = {t: add(t) for t in "ABCD"}
    win.refresh_all()
    win.set_view_mode(mode)
    qapp.processEvents()
    view = win.course_view
    assert not view.can_reorder()
    win.sort_combo.setCurrentIndex(win.sort_combo.findData(SortOrder.MANUAL.value))
    assert _titles(win) == ["D", "C", "B", "A"] and view.can_reorder()
    qapp.processEvents()
    target = view.visualRect(win.course_model.index(1, 0))
    assert _drop(view, target.topLeft() + QPoint(5, 5), [ids["A"]])
    assert _titles(win) == ["D", "A", "C", "B"]
    qapp.processEvents()
    last = view.visualRect(win.course_model.index(3, 0))
    assert _drop(view, last.bottomRight() - QPoint(5, 5), [ids["D"], ids["A"]])
    assert _titles(win) == ["C", "B", "D", "A"]
    win.reorder_courses([ids["A"]], 0)
    assert _titles(win) == ["A", "C", "B", "D"]


def test_drag_courses_onto_folder_and_trash(qapp, win, add, db) -> None:
    a, b = add("A"), add("B")
    folder = db.add_folder("插畫")
    win.refresh_all()
    qapp.processEvents()
    nav = win.sidebar.folder_list

    def spot(target, key: str) -> QPoint:
        return target.visualRect(target.model().index(target.row_of(key), 0)).center()

    assert not _drop(nav, spot(nav, ""), [a])
    assert not _drop(nav, spot(nav, str(FOLDER_NONE)), [a])
    assert _drop(nav, spot(nav, str(folder.id)), [a, b])
    assert db.list_folders()[0].count == 2
    quick = win.sidebar.quick_list
    assert not _drop(quick, spot(quick, QUICK_VIEW_ALL), [a])
    assert _drop(quick, spot(quick, QUICK_VIEW_TRASH), [a])
    assert _titles(win) == ["B"]


@pytest.mark.parametrize("mode", [ViewMode.GRID, ViewMode.LIST])
def test_holding_a_card_and_moving_starts_a_drag(qapp, win, add, monkeypatch, mode) -> None:
    """用真正的滑鼠事件：Qt 的 setMovement 會關掉拖曳，只呼叫程式自己的函式測不出來。"""
    a, b = add("A"), add("B")
    win.refresh_all()
    win.set_view_mode(mode)
    qapp.processEvents()
    view, sent = win.course_view, []

    def fake_drag(_view, ids, _text, _cover) -> None:
        sent.append((ids, set(win.course_delegate._dragged)))

    monkeypatch.setattr(library_actions, "start_course_drag", fake_drag)

    def hold_and_move(start: QPoint) -> None:
        left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        QTest.mousePress(view.viewport(), left, none, start)
        for step in (2, 12, 24, 36):
            QTest.mouseMove(view.viewport(), start + QPoint(step, step))
        QTest.mouseRelease(view.viewport(), left, none, start + QPoint(36, 36))

    top, second = (view.visualRect(win.course_model.index(row, 0)) for row in (0, 1))
    hold_and_move(top.center())
    assert sent == [([b], {b})] and not win.course_delegate._dragged  # 拖曳時變淡，結束後恢復
    assert view.viewport().acceptDrops()
    # 按勾選框時手滑了一下，不可以拖走上一次按的那張
    hold_and_move(win.course_delegate.checkbox_rect(second).center())
    assert len(sent) == 1 and win.course_model.checked_ids == {a}


def test_drag_card_shows_cover_and_grows_when_stacked(qapp, win) -> None:
    covers = []
    one = drag_card(win, "水彩", lambda _painter, rect: covers.append(rect))
    many = drag_card(win, "水彩", lambda _painter, rect: covers.append(rect), stacked=True)
    long = drag_card(win, "很長的課程名稱" * 20, lambda _painter, rect: covers.append(rect))
    assert len(covers) == 3 and covers[0].width() > 40
    assert many.width() > one.width() and many.height() > one.height()
    assert long.deviceIndependentSize().width() < 280


def test_dragging_a_checked_course_takes_all_checked(win, add, monkeypatch) -> None:
    ids = {t: add(t) for t in "ABC"}
    win.refresh_all()
    sent = []
    monkeypatch.setattr(library_actions, "start_course_drag", lambda _view, moving, text, _cover: sent.append((moving, text)))
    courses = {c.title: c for c in win.course_model.courses}
    win._start_course_drag(courses["A"])
    win.course_model.set_checked_ids([ids["A"], ids["B"]])
    win._start_course_drag(courses["A"])
    win._start_course_drag(courses["C"])
    assert sent == [
        ([ids["A"]], "A"), ([ids["B"], ids["A"]], S.drag_courses.format(count=2)), ([ids["C"]], "C"),
    ]


# ---- 主視窗：篩選 ----


def test_rating_and_color_filters_in_the_window(qapp, win, add, db) -> None:
    add("藍", rating=5, image_filename="blue.png")
    add("紅", rating=4, image_filename="red.png")
    db.save_cover_colors({"blue.png": "2f78ea:100", "red.png": "ff2d2d:100"})
    win.refresh_all()
    rating = win.rating_filter
    assert not rating.isVisible() and not win.btn_reset_quick_filters.isVisible()
    rating._buttons[5].click()
    assert _titles(win) == ["藍"] and rating.isVisible() and rating.currentText() == "★5"
    rating._buttons[4].click()
    assert sorted(_titles(win)) == ["紅", "藍"] and rating.currentText() == S.fmt_list_separator.join(("★4", "★5"))
    colors = win.color_filter
    colors._buttons["red"].click()
    assert _titles(win) == ["紅"] and S.color_red in colors.toolTip()
    colors.set_custom_color("#2F78EA")
    assert sorted(_titles(win)) == ["紅", "藍"] and colors.btn_custom.isChecked()
    colors.btn_custom.click()  # 再點一次取消自訂顏色，不會跳出視窗
    assert colors.custom_color() == "" and not colors.btn_custom.isChecked() and _titles(win) == ["紅"]
    win.clear_all_filters()
    assert len(_titles(win)) == 2 and not rating.isVisible() and not colors.isVisible()


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en"])
def test_color_dialog_is_translated(qapp, language) -> None:
    original = current_language()
    set_language(language)
    try:
        dlg = ColorDialog(None)
        names = {lbl.text() for lbl in dlg.picker.findChildren(fluentqt.Label) if not lbl.isHidden()}
        assert {S.color_label_hex, S.color_label_red, S.color_label_value} <= names
        assert dlg.color() == "#d97757"
        dlg.deleteLater()
    finally:
        set_language(original)


def test_cover_colors_are_analyzed_in_the_background(qapp, win, add, image_store: ImageStore, tmp_path: Path) -> None:
    Image.new("RGB", (200, 120), "#46c68e").save(tmp_path / "g.png")
    add("綠", image_filename=image_store.save_image_from_path(tmp_path / "g.png"))
    win.refresh_all()
    assert win._color_timer.isActive()
    win.color_filter.toggle("green")
    assert _titles(win) == []
    win._analyze_covers()
    assert win._color_task.wait(5000)
    qapp.processEvents()
    assert _titles(win) == ["綠"] and win._color_task is None


# ---- 主視窗：資料夾 ----


def test_folder_actions(qapp, win, add, db, monkeypatch) -> None:
    a, b = add("A"), add("B")
    win.refresh_all()
    messages = []
    monkeypatch.setattr(library_actions, "inform", lambda _p, _t, text: messages.append(text))
    monkeypatch.setattr(library_actions, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(library_actions, "ask_text", lambda *a, **k: "插畫")
    folder_id = win.action_add_folder([a])
    assert win.action_add_folder() is None and "插畫" in messages[0]
    win.sidebar.set_folder(folder_id)
    assert _titles(win) == ["A"] and win.lbl_view_title.text() == "插畫"
    assert win.btn_reset_quick_filters.isVisible()

    from courseshelf.ui.fluent import menu

    def entry(ids: list[int]):
        m = menu(win)
        win.fill_folder_menu(m, ids)
        return next(act for act in m.actions() if act.text() == "插畫"), m

    act, _keep = entry([a, b])
    assert not act.isChecked()
    act.trigger()
    assert sorted(_titles(win)) == ["A", "B"]
    act, _keep = entry([b])
    assert act.isChecked()
    act.trigger()
    assert _titles(win) == ["A"] and win._course_folder_names(a) == ["插畫"]
    win.action_rename_folder(folder_id, name="插圖")
    assert win.lbl_view_title.text() == "插圖"
    win.action_delete_folder(folder_id)
    assert win.sidebar.current_folder() is None and sorted(_titles(win)) == ["A", "B"]


def test_new_course_goes_into_the_open_folder(win, db, monkeypatch) -> None:
    folder = db.add_folder("插畫")
    win.refresh_all()
    win.sidebar.set_folder(folder.id)

    def accept(dlg):
        dlg.title_edit.setText("新課")
        dlg.rating.set_rating(3)
        dlg._on_save_clicked() if hasattr(dlg, "_on_save_clicked") else dlg.btn_save.click()
        return CourseFormDialog.DialogCode.Accepted

    monkeypatch.setattr(CourseFormDialog, "exec", accept)
    created = win.action_add_course()
    assert created.rating == 3 and db.folder_membership() == {created.id: [folder.id]} and _titles(win) == ["新課"]


# ---- 主視窗：評分 ----


def test_star_rating_uses_whole_stars(qapp) -> None:
    stars = StarRating(None, 2)
    stars.show()
    seen = []
    stars.rated.connect(seen.append)
    QTest.mouseClick(stars, Qt.MouseButton.LeftButton, pos=QPoint(48, 12))  # 第三顆的左半邊
    assert seen == [3]
    QTest.mouseClick(stars, Qt.MouseButton.LeftButton, pos=QPoint(48, 12))
    assert seen == [3, 0] and stars.accessibleDescription() == S.rating_none
    QTest.keyClick(stars, Qt.Key.Key_Right)
    QTest.keyClick(stars, Qt.Key.Key_4)
    QTest.keyClick(stars, Qt.Key.Key_Left)
    assert seen[2:] == [1, 4, 3] and stars.rating() == 3
    stars.set_rating(5)
    assert len(seen) == 5
    stars.deleteLater()


def test_rating_from_drawer_and_batch(qapp, win, add, db) -> None:
    a, b = add("A"), add("B")
    win.refresh_all()
    win.show_course_in_drawer(a)
    win.drawer.rating._choose(4)
    qapp.processEvents()
    assert db.get_course(a).rating == 4 and win.drawer.rating.rating() == 4
    average = win.sidebar.stats_summary.values["rating"]
    assert average.text() == "★4.0"  # 左側的統計要馬上跟著變
    win.course_model.set_checked_ids([a, b])
    win.batch_bar.rating_requested.emit(2)
    assert [db.get_course(i).rating for i in (a, b)] == [2, 2] and average.text() == "★2.0"


# ---- 主視窗：回收桶 ----


def test_trash_view(qapp, win, add, db, image_store, tmp_path, monkeypatch) -> None:
    Image.new("RGB", (60, 40), "red").save(tmp_path / "c.png")
    cover = image_store.save_image_from_path(tmp_path / "c.png")
    a, b = add("A", image_filename=cover), add("B")
    win.refresh_all()
    win.show_course_in_drawer(a)
    win.action_delete_selected()  # 可以還原，不用先詢問
    assert _titles(win) == ["B"] and image_store.get_image_path(cover) is not None
    assert not win.trash_bar.isVisible()

    win.course_model.set_checked(b, True)
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)
    qapp.processEvents()
    assert _titles(win) == ["A"] and win.course_model.checked_ids == set()  # 外面的勾選不帶進來
    assert win.trash_bar.isVisible() and win.lbl_view_title.text() == S.nav_trash
    win.course_view.setCurrentIndex(win.course_model.index(0, 0))
    assert win.drawer.btn_restore.isVisible() and not win.drawer.btn_edit.isVisible()
    assert win.edit_course(db.get_course(a)) is None
    assert win.statusBar().currentMessage() == S.status_trash_readonly
    win.course_model.set_checked(a, True)
    bar = win.batch_bar
    assert bar.btn_restore.isVisible() and not bar.btn_delete.isVisible() and not bar.btn_status.isVisible()
    bar.btn_restore.click()
    assert win.content_stack.currentWidget() is win.trash_page and not win.trash_bar.isVisible()
    assert db.count_courses() == 2

    db.trash_courses([a])
    win.refresh_all()
    asked = []
    monkeypatch.setattr(library_actions, "confirm", lambda _p, _t, text, _a, **k: asked.append(text) or len(asked) > 1)
    assert win.action_empty_trash() == 0 and db.count_courses(include_trashed=True) == 2
    win.btn_empty_trash.click()
    assert db.count_courses(include_trashed=True) == 1 and image_store.get_image_path(cover) is None
    assert len(asked) == 2 and list(win.paths.backups_dir.glob("*before-delete*"))
    assert win.delete_forever([b], ask_first=False) == 0  # 不在回收桶裡的不會被永久刪除


def test_whole_library_in_trash_shows_welcome_page(win, add) -> None:
    win.move_to_trash([add("A")])
    assert win.content_stack.currentWidget() is win.empty_page
    win.sidebar.set_quick_view(QUICK_VIEW_TRASH)
    assert win.content_stack.currentWidget() is win.course_view


# ---- 主視窗：重新載入與統計 ----


def test_reload_reads_changes_and_keeps_the_view(win, add, db) -> None:
    a = add("A")
    add("B")
    win.refresh_all()
    win.show_course_in_drawer(a)
    win.course_model.set_checked(a, True)
    db._conn.execute("UPDATE courses SET title = '改過' WHERE id = ?", (a,))
    win.act_reload.trigger()
    assert "改過" in _titles(win)
    assert win.get_selected_course().id == a and win.course_model.checked_ids == {a}
    assert win.statusBar().currentMessage() == S.status_reloaded.format(count=2)


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en"])
def test_stats_dialog(qapp, win, add, language) -> None:
    add("A", instructor="王", rating=4, price_amount=100, purchase_date="2026-01-01", size=GIB)
    original = current_language()
    set_language(language)
    try:
        dlg = win.action_show_stats(exec_dialog=False)
        dlg.show()
        assert dlg._task.wait(5000)
        qapp.processEvents()
        assert dlg.storage["database"][1] > 0
        chart = dlg.charts["watch"]
        assert "instructors" not in dlg.charts  # 只有一項時列出數字，不畫圖
        assert chart.tip(0).endswith(S.fmt_paren.format(text="1", note="100%"))
        for page in range(dlg.pages.count()):
            dlg.tabs.setSelectedIndex(page)
            qapp.processEvents()
            assert dlg.pages.currentIndex() == page
            dlg.grab()  # 每張圖都真的畫一次
        assert chart.row_at(-1) == chart.row_at(9999) == -1
    finally:
        set_language(original)


def test_empty_library_statistics(qapp, win) -> None:
    dlg = win.action_show_stats(exec_dialog=False)
    dlg.show()
    qapp.processEvents()
    assert dlg.charts == {} and dlg.lbl_spent.text() == S.stats_none
    dlg.grab()
