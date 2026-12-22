"""課程介紹與大綱：編輯視窗、詳細面板與搜尋開關。"""

from __future__ import annotations

import threading
import time

import fluentqt
import pytest
from PySide6.QtWidgets import QApplication

from courseshelf.i18n import S
from courseshelf.models import CourseInput, CourseSnapshot, ThemeMode, WebPageMetadata
from courseshelf.settings_store import AppSettings, SettingsStore
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.detail_drawer import DetailDrawer
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager

URL = "https://coloso.global/zh-TW/products/illustrator-test-us"
OLD = CourseSnapshot("舊介紹", "舊大綱", URL, "2026-01-02T03:04:05+00:00")
NEW = CourseSnapshot("新介紹", "第 1 章\n  <b>色溫</b>", URL, "2026-12-22T00:00:00+00:00")


def _wait(done, timeout: float = 5.0) -> None:
    end = time.time() + timeout
    while not done():
        assert time.time() < end, "等太久"
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture
def make_form(qapp, db, image_store):
    forms: list[CourseFormDialog] = []

    def make(course=None, **kwargs) -> CourseFormDialog:
        form = CourseFormDialog(db, image_store, course=course, auto_fetch_web=False, **kwargs)
        forms.append(form)
        return form

    yield make
    for form in forms:
        form.close()


@pytest.fixture
def answers(monkeypatch):
    """記下確認視窗問了什麼；`reply` 是要按下的結果。"""
    state = {"asked": [], "reply": True}

    def confirm(_parent, title, *_args, **_kwargs):
        state["asked"].append(title)
        return state["reply"]

    monkeypatch.setattr("courseshelf.ui.course_form_dialog.confirm", confirm)
    return state


def _save(form: CourseFormDialog) -> CourseInput:
    form._on_save_clicked()
    assert form.result_input is not None
    return form.result_input


# ---- 編輯視窗 ----


def test_page_recognition_fills_outline_of_new_course(make_form, db) -> None:
    form = make_form()
    form.url_edit.setText(URL)
    meta = WebPageMetadata(url=URL, title="光影課", description="介紹", syllabus="第 1 章")
    form._on_web_fetch_finished(form._active_fetch_id, False, meta)
    assert form.outline_status.text() == S.outline_done
    saved = db.add_course(_save(form))
    snap = db.get_course_snapshot(saved.id)
    assert (snap.description, snap.syllabus, snap.source_url) == ("介紹", "第 1 章", URL) and snap.captured_at


def test_page_recognition_without_outline_keeps_the_rest_working(make_form) -> None:
    form = make_form()
    form._on_web_fetch_finished(form._active_fetch_id, False, WebPageMetadata(url=URL, title="光影課", instructor="Kim"))
    assert (form.title_edit.text(), form.instructor_edit.text()) == ("光影課", "Kim")
    assert form._outline_texts() == ("", "") and form.outline_status.text() == S.outline_hint
    assert _save(form).snapshot is None


def test_page_recognition_never_replaces_saved_outline(make_form, db) -> None:
    course = db.add_course(CourseInput(title="課", url=URL, snapshot=OLD))
    form = make_form(course)
    assert form.outline_status.text() == S.outline_captured_at.format(date="2026-01-02")
    form._on_web_fetch_finished(form._active_fetch_id, False, WebPageMetadata(url=URL, description="新", syllabus="新"))
    assert form._outline_texts() == ("舊介紹", "舊大綱")
    db.update_course(course.id, _save(form))
    assert db.get_course_snapshot(course.id) == OLD  # 沒改過就連擷取時間都不變


def test_manual_edit_and_clearing(make_form, db) -> None:
    course = db.add_course(CourseInput(title="課", snapshot=OLD))
    form = make_form(course)
    form.syllabus_edit.setPlainText("自己補的一行")
    db.update_course(course.id, _save(form))
    snap = db.get_course_snapshot(course.id)
    assert (snap.syllabus, snap.captured_at) == ("自己補的一行", OLD.captured_at)

    form = make_form(course)
    form.description_edit.clear()
    form.syllabus_edit.clear()
    db.update_course(course.id, _save(form))
    assert db.get_course_snapshot(course.id).is_empty


def test_refetch_runs_in_background_and_fills_old_course(make_form, db, answers) -> None:
    course = db.add_course(CourseInput(title="舊課", url=URL))
    threads = []

    def fetch(url):
        threads.append(threading.current_thread())
        assert url == URL
        return NEW

    form = make_form(course, outline_fetcher_fn=fetch)
    form.btn_fetch_outline.click()
    assert not form.btn_fetch_outline.isEnabled() and form.outline_status.text() == S.outline_loading
    _wait(form.btn_fetch_outline.isEnabled)
    assert threads[0] is not threading.main_thread()
    assert form._outline_texts() == (NEW.description, NEW.syllabus)
    assert answers["asked"] == []  # 原本是空的，不必確認
    db.update_course(course.id, _save(form))
    assert db.get_course_snapshot(course.id).syllabus == NEW.syllabus


@pytest.mark.parametrize("reply", [True, False])
def test_refetch_asks_before_replacing(make_form, db, answers, reply: bool) -> None:
    course = db.add_course(CourseInput(title="課", url=URL, snapshot=OLD))
    form = make_form(course)
    answers["reply"] = reply
    form._on_outline_fetch_finished(form._active_outline_id, NEW)
    assert answers["asked"] == [S.outline_overwrite_title]
    expected = NEW if reply else OLD
    assert form._outline_texts() == (expected.description, expected.syllabus)
    assert form.outline_status.text() == (S.outline_done if reply else S.outline_kept)


def test_failed_refetch_keeps_old_text(make_form, db, answers) -> None:
    course = db.add_course(CourseInput(title="課", url=URL, snapshot=OLD))

    def broken(_url):
        raise OSError("網站擋住了")

    form = make_form(course, outline_fetcher_fn=broken)
    form.start_outline_fetch()
    _wait(form.btn_fetch_outline.isEnabled)
    assert form.outline_status.text() == S.outline_not_found
    assert form._outline_texts() == ("舊介紹", "舊大綱")
    # 只找到介紹時，不可把原本的大綱清掉
    form._on_outline_fetch_finished(form._active_outline_id, CourseSnapshot("新介紹", "", URL, "x"))
    assert form._outline_texts() == ("新介紹", "舊大綱")
    form._on_outline_fetch_finished(form._active_outline_id, CourseSnapshot("新介紹", "舊大綱", URL, "x"))
    assert form.outline_status.text() == S.outline_same
    form.url_edit.clear()
    form.start_outline_fetch()
    assert form.outline_status.text() == S.outline_need_url


def test_result_after_closing_is_ignored(make_form, db) -> None:
    form = make_form(db.add_course(CourseInput(title="課", url=URL)))
    form.reject()
    form._on_outline_fetch_finished(form._active_outline_id, NEW)
    assert form._outline_texts() == ("", "")


# ---- 詳細面板 ----


def test_drawer_shows_outline_and_copies_it(qapp, db, image_store) -> None:
    course = db.add_course(CourseInput(title="課", snapshot=NEW))
    other = db.add_course(CourseInput(title="沒有大綱的課"))
    drawer = DetailDrawer(image_store)
    drawer.load_snapshot = db.get_course_snapshot
    drawer.set_course(course)

    def shown() -> list[str]:
        return [lbl.text() for lbl in drawer.outline_box.findChildren(fluentqt.Label)]

    assert drawer.outline_box.isHidden() and shown() == []
    assert drawer.btn_outline.text() == S.drawer_outline_show
    drawer.btn_outline.click()
    parts = [S.drawer_outline_description, "新介紹", S.drawer_outline_syllabus, "第 1 章\n  <b>色溫</b>"]
    assert not drawer.outline_box.isHidden() and shown() == parts
    assert drawer.btn_outline.accessibleName() == S.drawer_outline_hide_name
    drawer.btn_copy_outline.click()
    assert QApplication.clipboard().text() == "新介紹\n\n第 1 章\n  <b>色溫</b>"
    drawer.btn_outline.click()
    drawer.btn_outline.click()
    assert shown() == parts  # 重複展開不會多出內容

    drawer.set_course(other)
    assert not hasattr(drawer, "outline_box")
    drawer.set_course(course)  # 換課程後記得展開狀態
    assert not drawer.outline_box.isHidden() and shown() == parts
    drawer.deleteLater()


def test_drawer_lists_matching_lines(qapp, db, image_store) -> None:
    lines = "\n".join(f"{i}. Color 練習" for i in range(1, 9))
    course = db.add_course(CourseInput(title="課", snapshot=CourseSnapshot(syllabus=lines)))
    drawer = DetailDrawer(image_store)
    drawer.load_snapshot = db.get_course_snapshot
    drawer.search_text = " color "
    drawer.set_course(course)
    assert drawer.lbl_outline_match.text() == "1. Color 練習\n2. Color 練習\n3. Color 練習"
    drawer.search_text = "color 练习"  # 繁簡互通
    drawer.set_course(course)
    assert drawer.lbl_outline_match.text().startswith("1. Color 練習")
    drawer.search_text = "沒有這個字"
    drawer.set_course(course)
    assert not hasattr(drawer, "lbl_outline_match")
    drawer.deleteLater()


# ---- 搜尋 ----


def test_search_switch(qapp, db, image_store, temp_paths) -> None:
    db.add_course(CourseInput(title="插畫課", snapshot=NEW))
    db.add_course(CourseInput(title="色溫專門課"))
    store = SettingsStore(temp_paths.settings_path)
    win = MainWindow(
        temp_paths, db, image_store, store, ThemeManager(qapp, ThemeMode.LIGHT), enable_startup_update_check=False
    )
    win.show()
    win.resize(1440, 800)
    QApplication.processEvents()
    assert win.chk_search_outlines.isHidden() and win.chk_search_outlines.isChecked()

    win.search_edit.setText("色溫")
    win.flush_search()
    assert win.course_model.rowCount() == 2 and not win.chk_search_outlines.isHidden()
    win.course_view.setCurrentIndex(win.course_model.index(win.course_model.find_row_by_id(1), 0))
    win._sync_drawer()
    assert win.drawer.lbl_outline_match.text() == "<b>色溫</b>"

    win.chk_search_outlines.click()
    assert [c.title for c in db.list_courses(search="色溫", search_outlines=False)] == ["色溫專門課"]
    assert win.course_model.rowCount() == 1
    win.search_edit.clear()
    win.flush_search()
    assert win.chk_search_outlines.isHidden() and win.course_model.rowCount() == 2

    store.save(win._settings)
    assert store.load().search_outlines is False
    assert AppSettings().search_outlines is True
