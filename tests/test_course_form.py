"""新增／編輯課程視窗：左邊是封面與分類，右邊一次只顯示一頁。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from courseshelf.i18n import S, current_language, set_language
from courseshelf.models import CourseInput, CourseResource
from courseshelf.ui import course_form_dialog
from courseshelf.ui.course_form_dialog import CourseFormDialog

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082"
)


@pytest.fixture
def make_form(qapp, db, image_store):
    forms = []

    def make(course=None, **kwargs) -> CourseFormDialog:
        form = CourseFormDialog(db, image_store, course=course, auto_fetch_web=False, **kwargs)
        form.show()
        qapp.processEvents()
        forms.append(form)
        return form

    yield make
    for form in forms:
        form.deleteLater()
    qapp.processEvents()


@pytest.fixture
def answer(monkeypatch):
    """代替「修改還沒有儲存」視窗；記錄問了幾次。"""

    class Answer:
        leave = False
        asked = 0

    def confirm(*_args, **_kwargs) -> bool:
        Answer.asked += 1
        return Answer.leave

    monkeypatch.setattr(course_form_dialog, "confirm", confirm)
    return Answer


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en"])
def test_each_page_fits_and_hints_are_not_cut(qapp, make_form, language) -> None:
    original = current_language()
    set_language(language)
    try:
        form = make_form()
        form.resize(940, 660)
        assert form.pages.count() == form.nav.count() == 4
        for page in range(form.pages.count()):
            form.nav.set_selected(page)
            QTest.qWait(30)
            assert form.pages.currentIndex() == page
            area = form.pages.currentWidget()
            assert area.widget().minimumSizeHint().width() <= area.viewport().width()
            assert area.widget().minimumSizeHint().height() <= area.viewport().height(), "預設大小下不必捲動"
            for edit in area.findChildren(QLineEdit):
                room = edit.width() - (48 if edit.isClearButtonEnabled() else 24)
                assert edit.fontMetrics().horizontalAdvance(edit.placeholderText()) <= room, edit.placeholderText()
    finally:
        set_language(original)


def test_missing_title_is_explained_beside_the_field(qapp, make_form) -> None:
    form = make_form()
    form.nav.set_selected(3)
    form.btn_save.click()
    assert form.result_input is None and form.isVisible()
    assert form.pages.currentIndex() == 0, "要切回有課程名稱的那一頁"
    assert form.title_error.isVisible() and form.title_error.text() == S.validation_title_required
    assert form.title_edit.accessibleDescription() == S.validation_title_required
    assert form.focusWidget() is form.title_edit

    form.title_edit.setText("課")
    assert not form.title_error.isVisible() and not form.title_edit.accessibleDescription()
    form.btn_save.click()
    assert form.result_input.title == "課"


def test_closing_without_changes_never_asks(make_form, db, answer) -> None:
    course = db.add_course(CourseInput(
        title="課", instructor="師", price_amount=1980, source_expires_on="2027-01-15", rating=4,
        resources=[CourseResource("筆刷", "https://pan.baidu.com/s/1x", "", "")],
    ))
    for form in (make_form(), make_form(course), make_form(initial_url="https://example.com/a")):
        form.btn_cancel.click()
        assert not form.isVisible()
    assert answer.asked == 0


def test_closing_with_changes_asks_first(make_form, db, answer) -> None:
    course = db.add_course(CourseInput(title="課"))
    changes = [
        lambda f: f.title_edit.setText("改過"),
        lambda f: f.syllabus_edit.setPlainText("第 1 章"),
        lambda f: f.rating.set_rating(3),
        lambda f: f.image_picker.load_from_bytes(PNG),
        lambda f: f.resource_table.add_row(CourseResource("筆刷", "https://x.example", "", "")),
    ]
    for count, change in enumerate(changes, start=1):
        form = make_form(course)
        change(form)
        answer.leave = False
        QTest.keyClick(form, Qt.Key.Key_Escape)
        assert form.isVisible() and answer.asked == count * 2 - 1
        answer.leave = True
        form.close()
        assert not form.isVisible() and answer.asked == count * 2


def test_saving_changes_does_not_ask(make_form, db, answer) -> None:
    form = make_form(db.add_course(CourseInput(title="課")))
    form.notes_edit.setPlainText("筆記")
    form.btn_save.click()
    assert form.result_input.notes == "筆記" and answer.asked == 0


def test_duplicate_notice_stays_on_every_page(qapp, make_form, db) -> None:
    db.add_course(CourseInput(title="原本的課", cloud_url="https://pan.baidu.com/s/1abcdEFG"))
    form = make_form()
    form.cloud_url_edit.setText("https://pan.baidu.com/s/1abcdEFG")
    for page in range(form.pages.count()):
        form.nav.set_selected(page)
        qapp.processEvents()
        assert form.dup_notice.isVisible() and "原本的課" in form.dup_notice.text()


def test_empty_resource_table_takes_no_space(make_form) -> None:
    table = make_form().resource_table
    assert table.table.isHidden() and table.btn_remove.isHidden()
    table.add_row(CourseResource("筆刷", "https://x.example", "", ""))
    assert not table.table.isHidden() and not table.btn_remove.isHidden()
    table.table.selectRow(0)
    table.remove_selected()
    assert table.table.isHidden()


def test_cover_menu_follows_the_image(make_form) -> None:
    picker = make_form().image_picker
    needs_image = (picker.act_download, picker.act_ocr, picker.act_remove)
    assert not any(action.isEnabled() for action in needs_image)
    assert picker.act_choose.isEnabled() and picker.act_paste.isEnabled()
    picker.load_from_bytes(PNG)
    assert all(action.isEnabled() for action in needs_image)
    picker.act_remove.trigger()
    assert not picker.has_image()


def test_editing_does_not_start_inside_a_text_field(make_form, db) -> None:
    """一打開就全選課程名稱的話，不小心按到鍵會蓋掉它。"""
    form = make_form(db.add_course(CourseInput(title="課")))
    assert not isinstance(form.focusWidget(), QLineEdit)
    assert make_form().focusWidget() is not None and isinstance(make_form().focusWidget(), QLineEdit)


def test_long_values_start_at_the_beginning(make_form, db) -> None:
    path = "E:\\課程\\" + "很長的資料夾名稱" * 12
    form = make_form(db.add_course(CourseInput(title="課", local_folder=path)))
    assert form.local_folder_edit.cursorPosition() == 0
    assert form.local_folder_edit.toolTip() == path
