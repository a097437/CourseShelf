"""封面區的「下載圖片」：檔名帶講師與標題，內容就是目前的封面。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
import pytest
from PySide6.QtWidgets import QFileDialog

from courseshelf.i18n import S
from courseshelf.ui.course_form_dialog import CourseFormDialog


def _picture(fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1920, 1026), "#336699").save(out, fmt)
    return out.getvalue()


@pytest.fixture
def form(qapp, db, image_store):
    dlg = CourseFormDialog(db, image_store, auto_fetch_web=False)
    yield dlg
    dlg.close()


@pytest.fixture
def save_dialog(monkeypatch, tmp_path):
    """記下建議的檔名；預設存到暫存資料夾，設 `cancel` 就當作按取消。"""
    asked: dict[str, object] = {"cancel": False, "folder": tmp_path}

    def choose(_parent, _title, suggested, _filter):
        asked["name"] = Path(suggested).name
        return ("", "") if asked["cancel"] else (str(Path(asked["folder"]) / Path(suggested).name), "")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    return asked


def test_download_uses_instructor_and_title_as_name(form, save_dialog, tmp_path) -> None:
    picker = form.image_picker
    assert not picker.act_download.isEnabled()
    form.title_edit.setText("光影: 少女插畫?")
    form.instructor_edit.setText("Houkiboshi")
    data = _picture()
    picker.load_from_bytes(data)
    picker.act_download.trigger()
    assert save_dialog["name"] == "Houkiboshi - 光影 少女插畫.png"
    saved = tmp_path / "Houkiboshi - 光影 少女插畫.png"
    assert saved.read_bytes() == data  # 原尺寸，不縮小也不重新壓縮
    assert picker.status_label.text() == S.img_download_done.format(path=saved)


def test_extension_follows_content_and_name_has_fallback(form, save_dialog) -> None:
    form.image_picker.load_from_bytes(_picture("JPEG"), hint_name="web_cover.png")
    form.image_picker.act_download.trigger()
    assert save_dialog["name"] == f"{S.placeholder_course_label}.jpg"


def test_cancel_and_failure(form, save_dialog, tmp_path, monkeypatch) -> None:
    told: list[str] = []
    monkeypatch.setattr("courseshelf.ui.image_drop.inform", lambda *a: told.append(a[-1]))
    form.image_picker.load_from_bytes(_picture())
    save_dialog["cancel"] = True
    form.image_picker.act_download.trigger()
    assert not [p for p in tmp_path.glob("*.png")] and told == []
    save_dialog.update(cancel=False, folder=tmp_path / "不存在")
    form.image_picker.act_download.trigger()
    assert told and told[0].startswith(S.img_download_failed.split("{")[0])
