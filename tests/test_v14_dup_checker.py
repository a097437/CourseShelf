"""v1.4 階段 5：買前批次撞課檢查、願望清單轉為已購買、完整性與購買管道篩選。"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import time

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from courseshelf.db import CourseDatabase, summarize_courses
from courseshelf.dup_checker import (
    MATCH_CLOUD,
    MATCH_NAME,
    MATCH_URL,
    CheckCategory,
    check_text,
    name_similarity,
    normalize_name,
    not_owned_text,
    parse_check_lines,
)
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import Course, CourseInput, CourseResource, ThemeMode
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _course(i: int, title: str, instructor: str = "", **kw) -> Course:
    return Course(
        id=i, title=title, instructor=instructor, url=kw.pop("url", ""), tags=[], notes="",
        image_filename="", created_at="", updated_at="", **kw,
    )


def _window(qapp: QApplication, base: Path) -> MainWindow:
    paths = DataPaths.create(base)
    win = MainWindow(
        paths=paths,
        db=CourseDatabase(paths.db_path),
        image_store=ImageStore(paths.images_dir),
        settings_store=SettingsStore(paths.settings_path),
        theme_manager=ThemeManager(qapp, initial_mode=ThemeMode.LIGHT),
    )
    win.resize(1400, 860)
    return win


# ----------------------------------------------------------------------
# 解析與比對邏輯
# ----------------------------------------------------------------------


def test_parse_check_lines_mixed_seller_list() -> None:
    text = """
1. https://coloso.global/products/kim-paint?utm_source=x
2) 链接: https://pan.baidu.com/s/1abcDEF 提取码: 1234
提取码：abcd
解压密码: www.example.com

- 【韩国】厚涂光影进阶班 全集
• 角色設計基礎課｜Lee
pan.baidu.com/s/1zzz
角色設計基礎課｜Lee
"""
    qs = parse_check_lines(text)
    assert [q.urls for q in qs[:2]] == [
        ("https://coloso.global/products/kim-paint?utm_source=x",),
        ("https://pan.baidu.com/s/1abcDEF",),
    ]
    assert qs[1].name == ""  # 「链接:」與尾端提取碼都去掉了
    assert qs[2].name == "【韩国】厚涂光影进阶班 全集" and qs[2].line.startswith("- ")
    assert qs[3].name == "角色設計基礎課｜Lee"
    assert qs[4].urls == ("https://pan.baidu.com/s/1zzz",)  # 沒有 https:// 的百度連結也認得
    assert len(qs) == 5  # 只有密碼的兩行略過、重複的課名只留一行


def test_normalize_name_and_similarity() -> None:
    # 繁簡、全形、大小寫、標點都不影響
    assert normalize_name("厚塗光影 進階班！") == normalize_name("厚涂光影进阶班")
    assert normalize_name("ＡＢＣ　Course") == "abccourse"
    assert name_similarity(normalize_name("厚塗光影進階班"), normalize_name("厚涂光影进阶班 全集")) >= 0.85
    assert name_similarity(normalize_name("角色設計"), normalize_name("場景設計")) < 0.6
    assert name_similarity("", "abc") == 0.0


def test_check_text_categories_and_not_owned_copy() -> None:
    courses = [
        _course(1, "厚塗光影進階班", "Kim", url="https://coloso.global/products/kim-paint"),
        _course(
            2, "角色設計基礎", "Lee", cloud_url="https://pan.baidu.com/s/1abcDEF?pwd=xx",
            resources=[CourseResource(label="素材", url="https://drive.google.com/file/d/FILE123/view")],
        ),
        _course(3, "背景繪製大全", "Park", ownership="wishlist"),
        _course(4, "Procreate 筆刷教學", "Mio"),
    ]
    text = "\n".join([
        "https://coloso.global/products/kim-paint/?utm=1",  # 官網網址命中
        "https://pan.baidu.com/share/init?surl=abcDEF",  # 百度不同寫法命中
        "https://drive.google.com/open?id=FILE123",  # 額外資源的 Google 連結也命中（不同寫法）
        "厚涂光影进阶班 全集",  # 簡體＋多字 → 疑似撞課
        "Mio procreate筆刷教學",  # 講師＋課名 → 疑似撞課
        "背景绘制大全",  # 只在願望清單
        "完全不同的新課",
    ])
    results = check_text(text, courses)
    cats = [r.category for r in results]
    assert cats == [
        CheckCategory.OWNED, CheckCategory.OWNED, CheckCategory.OWNED, CheckCategory.SIMILAR,
        CheckCategory.SIMILAR, CheckCategory.WISHLIST, CheckCategory.NOT_OWNED,
    ]
    assert (results[0].matches[0].course.id, results[0].matches[0].kind) == (1, MATCH_URL)
    assert (results[1].matches[0].course.id, results[1].matches[0].kind) == (2, MATCH_CLOUD)
    assert results[2].matches[0].course.id == 2
    assert (results[3].matches[0].course.id, results[3].matches[0].kind) == (1, MATCH_NAME)
    assert results[4].matches[0].course.id == 4
    assert results[5].matches[0].course.id == 3

    assert not_owned_text(results) == "背景绘制大全\n完全不同的新課"
    assert not_owned_text(results, include_wishlist=False) == "完全不同的新課"


def test_wishlist_url_hit_still_counts_as_wishlist_not_owned() -> None:
    courses = [_course(1, "想買的課", url="https://example.com/c/1", ownership="wishlist")]
    [r] = check_text("https://example.com/c/1", courses)
    assert r.category == CheckCategory.WISHLIST and r.matches[0].kind == MATCH_URL


def test_check_is_fast_with_many_courses() -> None:
    courses = [_course(i, f"課程 {i} 角色繪畫進階 第{i % 37}季", f"講師{i % 50}") for i in range(1500)]
    text = "\n".join(f"角色绘画进阶 第{i}季 番外{i}" for i in range(300))
    start = time.perf_counter()
    results = check_text(text, courses)
    assert len(results) == 300
    assert time.perf_counter() - start < 5  # 實際約 0.5 秒；放寬避免慢機器誤判


# ----------------------------------------------------------------------
# 資料層
# ----------------------------------------------------------------------


def test_mark_purchased_and_channel_filter(tmp_path: Path) -> None:
    db = CourseDatabase(tmp_path / "c.db")
    try:
        wish = db.add_course(CourseInput(title="想買", ownership="wishlist", price_amount=1000, price_currency="TWD"))
        db.add_course(CourseInput(title="A 店的課", purchase_channel="淘寶 A 店"))
        db.add_course(CourseInput(title="沒填管道"))
        assert summarize_courses(db.list_courses())["spending_by_currency"] == {}  # 願望清單不計花費

        updated = db.mark_purchased(
            wish.id, price_amount=1280.555, price_currency="CNY", purchase_date="2026-12-20",
            purchase_channel=" 淘寶 A 店 ", cloud_url=" https://pan.baidu.com/s/1abc?pwd=x ",
            cloud_passcode="x1y2", archive_password="",
        )
        assert updated is not None and not updated.is_wishlist
        assert (updated.price_amount, updated.price_currency, updated.purchase_date) == (1280.56, "CNY", "2026-12-20")
        assert (updated.purchase_channel, updated.cloud_url, updated.cloud_passcode) == (
            "淘寶 A 店", "https://pan.baidu.com/s/1abc?pwd=x", "x1y2")
        assert db.find_duplicates_by_cloud_url("pan.baidu.com/s/1abc")[0].id == wish.id  # 標準化連結也更新了
        assert summarize_courses(db.list_courses())["spending_by_currency"] == {"CNY": 1280.56}

        keep = db.mark_purchased(wish.id)  # 沒給的欄位保留
        assert keep.price_amount == 1280.56 and keep.cloud_passcode == "x1y2"
        assert db.mark_purchased(99999) is None

        titles = lambda **kw: sorted(c.title for c in db.list_courses(**kw))  # noqa: E731
        assert titles(purchase_channel="淘寶 a 店") == ["A 店的課", "想買"]
        assert titles(purchase_channel="") == ["沒填管道"]
        assert len(titles(purchase_channel=None)) == 3
    finally:
        db.close()


# ----------------------------------------------------------------------
# 介面
# ----------------------------------------------------------------------


def test_batch_check_dialog_runs_in_background_and_copies(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "data")
    clipboard = QGuiApplication.clipboard()
    saved_clip = clipboard.text()
    try:
        db = win.db
        owned = db.add_course(CourseInput(title="厚塗光影進階班", instructor="Kim", url="https://coloso.global/products/kim-paint"))
        db.add_course(CourseInput(title="背景繪製大全", ownership="wishlist"))
        win.refresh_all()
        assert win.btn_batch_check.text() == S.btn_batch_check
        assert win.act_batch_check.shortcut().toString() == "Ctrl+Shift+D"

        dlg = win.action_batch_check("https://coloso.global/products/kim-paint\n厚涂光影进阶班 全集\n背景绘制大全\n新課 A\n新課 B")
        assert win.action_batch_check() is dlg  # 再開一次叫回同一個視窗
        assert dlg.start_check()
        assert dlg.wait_done()
        assert [r.category for r in dlg.results] == [
            CheckCategory.OWNED, CheckCategory.SIMILAR, CheckCategory.WISHLIST,
            CheckCategory.NOT_OWNED, CheckCategory.NOT_OWNED,
        ]
        owned_group, similar_group = dlg.found.item(0), dlg.found.item(1)
        assert dlg.found.rowCount() == 4
        assert owned_group.text() == S.batch_check_cat_count.format(name=S.batch_check_cat_owned, count=1)
        assert owned_group.child(0, 2).text() == S.batch_check_reason_url
        assert similar_group.child(0, 2).text() == S.batch_check_reason_name.format(percent=86)
        assert dlg.btn_run.text() == S.batch_check_run and dlg.btn_copy.isEnabled()

        assert dlg.copy_not_owned() == "背景绘制大全\n新課 A\n新課 B"
        assert clipboard.text() == "背景绘制大全\n新課 A\n新課 B"
        dlg.chk_include_wishlist.setChecked(False)
        assert dlg.copy_not_owned() == "新課 A\n新課 B"

        # 雙擊結果：被篩選藏起來的課也會清除篩選後選取
        win.search_edit.setText("找不到的字")
        win.flush_search()
        assert win.course_model.find_row_by_id(owned.id) < 0
        dlg.tree.doubleClicked.emit(owned_group.child(0, 1).index())
        assert win.get_selected_course().id == owned.id and win.search_edit.text() == ""

        dlg.set_text("提取码: abcd")
        assert not dlg.start_check() and dlg.lbl_summary.text() == S.batch_check_empty
    finally:
        clipboard.setText(saved_clip)
        win.close()


def test_mark_purchased_from_drawer_dialog(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "data")
    try:
        db = win.db
        db.add_course(CourseInput(title="已買", purchase_channel="官方"))
        wish = db.add_course(CourseInput(title="待買的課", ownership="wishlist", price_amount=990))
        win._today = staticmethod(lambda: date(2026, 12, 21))
        win.refresh_all()
        win.show_course_in_drawer(wish.id)
        assert hasattr(win.drawer, "btn_mark_purchased")
        assert win.action_mark_purchased(999) is None

        dlg = win.action_mark_purchased(wish.id, exec_dialog=False)
        assert dlg.price_edit.text() == "990" and dlg.date_field.iso() == "2026-12-21"
        assert [dlg.channel_combo.itemText(i) for i in range(dlg.channel_combo.count())] == ["官方"]
        dlg.price_edit.setText("1,200")
        dlg.channel_combo.setEditText("團購")
        dlg.cloud_edit.setText("链接: https://pan.baidu.com/s/1xyz?pwd=ab12 提取码: ab12 解压密码: pw!9")
        assert dlg.cloud_edit.text() == "https://pan.baidu.com/s/1xyz?pwd=ab12"
        assert (dlg.passcode_edit.text(), dlg.archive_pwd_edit.text()) == ("ab12", "pw!9")
        assert dlg.lbl_cloud_hint.isVisibleTo(dlg)

        updated = win.apply_purchase(wish.id, dlg)
        assert updated is not None and not updated.is_wishlist
        assert (updated.price_amount, updated.purchase_channel, updated.purchase_date) == (1200.0, "團購", "2026-12-21")
        assert (updated.cloud_passcode, updated.archive_password) == ("ab12", "pw!9")
        assert not hasattr(win.drawer, "btn_mark_purchased")  # 面板已重新整理
        assert win.action_mark_purchased(wish.id) is None  # 已購買就不再彈窗
        # 新的購買管道出現在篩選下拉
        combo = win.channel_filter_combo
        assert combo.options_menu.menuAction().isVisible()
        data = [combo.itemData(i) for i in range(combo.count())]
        assert data[0] is None and data[-1] == "" and sorted(data[1:-1]) == sorted(["官方", "團購"])
    finally:
        win.close()


def test_integrity_and_channel_filters(qapp: QApplication, tmp_path: Path) -> None:
    win = _window(qapp, tmp_path / "data")
    try:
        db = win.db
        db.add_course(CourseInput(title="待補", integrity_status="ongoing", purchase_channel="A 店"))
        db.add_course(CourseInput(title="損毀", integrity_status="defective", purchase_channel="B 店"))
        db.add_course(CourseInput(title="完整", integrity_status="verified"))
        win.refresh_all()
        shown = lambda: sorted(win.course_model.course_at(win.course_model.index(r, 0)).title  # noqa: E731
                               for r in range(win.course_model.rowCount()))
        assert win.channel_filter_combo.options_menu.menuAction().isVisible()

        win.integrity_filter_combo.setCurrentIndex(win.integrity_filter_combo.findData("ongoing"))
        assert shown() == ["待補"] and win.btn_reset_quick_filters.isVisibleTo(win)
        win.integrity_filter_combo.setCurrentIndex(0)
        win.channel_filter_combo.setCurrentIndex(win.channel_filter_combo.findData("B 店"))
        assert shown() == ["損毀"]
        win.channel_filter_combo.setCurrentIndex(win.channel_filter_combo.findData(""))
        assert shown() == ["完整"]

        # 選中的管道被刪光後，下拉回到「全部」
        win.channel_filter_combo.setCurrentIndex(win.channel_filter_combo.findData("B 店"))
        db.delete_course(next(c.id for c in db.list_courses() if c.title == "損毀"))
        win.refresh_all()
        qapp.processEvents()
        assert win.channel_filter_combo.currentData() is None and len(shown()) == 2

        win.integrity_filter_combo.setCurrentIndex(win.integrity_filter_combo.findData("verified"))
        win.clear_all_filters()
        assert win.integrity_filter_combo.currentIndex() == 0 and len(shown()) == 2
    finally:
        win.close()
