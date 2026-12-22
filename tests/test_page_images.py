"""挑選網頁圖片：尋找、取最大版本、尺寸門檻、下載與設為封面。"""

from __future__ import annotations

import io
from pathlib import Path
import time

from PIL import Image
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from courseshelf import page_images, web_fetcher
from courseshelf.i18n import S
from courseshelf.page_images import find_image_urls, larger_versions, load_page_images, save_images
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.ui.page_images_dialog import PageImagesDialog
from courseshelf.ui.theme import current_colors

PAGE = "https://example.com/course/1"
CDN = "https://cdn.example.com"


def _picture(width: int, height: int, fmt: str = "JPEG", color: str = "#336699") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, fmt)
    return out.getvalue()


@pytest.fixture
def site(monkeypatch):
    """假的網站：網址對應內容，沒有列出的網址都連不上。"""
    files: dict[str, bytes] = {}
    asked: list[str] = []

    def fetch(url, *, max_bytes, timeout, referer=""):
        asked.append(url)
        if url not in files:
            raise OSError("404")
        return files[url][:max_bytes], "utf-8"

    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", fetch)
    monkeypatch.setattr(web_fetcher, "dump_rendered_dom_via_browser", lambda url, **_k: "")
    files["asked"] = asked  # type: ignore[assignment]
    return files


@pytest.fixture
def course_page(site):
    names = {"cover.webp": (1440, 500, "WEBP"), "tall.jpg": (960, 1440, "JPEG"), "strip.jpg": (1960, 300, "JPEG"),
             "work.png": (480, 720, "PNG"), "icon.png": (48, 48, "PNG")}
    for i, (name, (w, h, fmt)) in enumerate(names.items()):
        site[f"{CDN}/{name}"] = _picture(w, h, fmt, f"#{i * 40:02x}6699")
    site[f"{CDN}/copy.png"] = site[f"{CDN}/work.png"]
    site[f"{CDN}/broken.jpg"] = site[f"{CDN}/tall.jpg"][:400]
    tags = "".join(f'<img src="{CDN}/{n}">' for n in ("work.png", "icon.png", "copy.png", "broken.jpg", "tall.jpg", "strip.jpg", "gone.jpg"))
    site[PAGE] = f'<meta property="og:image" content="{CDN}/cover.webp">{tags}'.encode()
    return site


def _wait(app, condition, seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "等太久"
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture
def dialog(qapp, course_page, tmp_path):
    dlg = PageImagesDialog(PAGE, folder=str(tmp_path))
    dlg.show()
    _wait(qapp, lambda: not dlg._loading)
    yield dlg
    dlg.close()


# ---------------------------------------------------------------- 尋找圖片


def test_finds_images_in_page_order_and_picks_largest_source() -> None:
    html = """
    <meta property="og:image" content="/cover.jpg">
    <img src="small.jpg" srcset="small.jpg 480w, big.jpg 1920w, mid.jpg 960w">
    <img src="data:image/gif;base64,AAAA" data-src="/lazy.webp">
    <a href="/full/photo.png"><img src="/thumb/photo.png"></a>
    <img src="/_next/image?url=https%3A%2F%2Fcdn.example.com%2Forig.png&w=640&q=75">
    <video poster="/poster.jpg"></video>
    <img src="/favicon.png"><img src="/logo.svg"><img src="javascript:alert(1)"><img src="file:///C:/a.png">
    <script>self.x = "{\\"img\\":\\"https:\\/\\/cdn.example.com\\/later.webp?a=1\\u0026b=2\\"}"</script>
    """
    assert find_image_urls(html, PAGE) == [
        "https://example.com/cover.jpg",
        "https://example.com/course/big.jpg",
        "https://example.com/lazy.webp",
        "https://example.com/full/photo.png",
        "https://example.com/thumb/photo.png",
        "https://cdn.example.com/orig.png",
        "https://example.com/poster.jpg",
        "https://cdn.example.com/later.webp?a=1&b=2",
    ]


def test_larger_versions_drop_thumbnail_sizes_but_keep_other_parameters() -> None:
    assert larger_versions(f"{CDN}/a-300x200.jpg?w=300&token=x") == [f"{CDN}/a.jpg?token=x"]
    assert larger_versions(f"{CDN}/a.jpg?token=x") == []


def test_prefers_the_original_and_falls_back_to_the_thumbnail(site) -> None:
    site[f"{CDN}/a-300x200.jpg"] = _picture(300, 200)
    site[f"{CDN}/a.jpg"] = _picture(1920, 1080)
    site[f"{CDN}/b-300x200.jpg"] = _picture(300, 200)
    big = page_images.download_image(f"{CDN}/a-300x200.jpg", 0, PAGE)
    assert (big.width, big.height, big.is_large) == (1920, 1080, True)
    small = page_images.download_image(f"{CDN}/b-300x200.jpg", 0, PAGE)
    assert (small.width, small.is_large) == (300, False)


def test_load_skips_icons_broken_files_and_duplicates(course_page) -> None:
    images = []
    assert load_page_images(PAGE, images.append) is False
    assert sorted((i.width, i.height, i.is_large) for i in images) == [
        (480, 720, False), (960, 1440, True), (1440, 500, True), (1960, 300, False)
    ]


def test_uses_browser_when_page_has_few_images(site, monkeypatch) -> None:
    site[PAGE] = b"<p>app</p>"
    site[f"{CDN}/late.jpg"] = _picture(1600, 900)
    monkeypatch.setattr(web_fetcher, "dump_rendered_dom_via_browser", lambda url, **_k: f'<img src="{CDN}/late.jpg">')
    images = []
    load_page_images(PAGE, images.append)
    assert [i.name for i in images] == ["late"]


def test_cancel_stops_downloading(course_page) -> None:
    images = []
    load_page_images(PAGE, images.append, cancelled=lambda: True)
    assert images == [] and course_page["asked"] == [PAGE]


# ---------------------------------------------------------------- 儲存


def test_save_keeps_original_bytes_and_never_overwrites(site, tmp_path: Path) -> None:
    site[f"{CDN}/a.jpg"] = data = _picture(1440, 500)
    image = page_images.download_image(f"{CDN}/a.jpg", 0, PAGE)
    (tmp_path / "a.jpg").write_text("原本的檔案", "utf-8")
    saved = save_images([image, image], tmp_path)
    assert [p.name for p in saved] == ["a (2).jpg", "a (3).jpg"]
    assert saved[0].read_bytes() == data
    assert (tmp_path / "a.jpg").read_text("utf-8") == "原本的檔案"


@pytest.mark.parametrize(("path", "name"), [("%2e%2e%2f%2e%2e%2fevil.jpg", "evil"), ("CON.jpg", "CON_"), ("a%3Ab%3F.jpg", "a b")])
def test_file_names_from_the_web_are_safe(path, name) -> None:
    assert page_images._name_from_url(f"{CDN}/{path}", 0) == name


def test_extension_follows_real_content(site) -> None:
    site[f"{CDN}/a.jpg"] = _picture(1440, 500, "PNG")
    assert page_images.download_image(f"{CDN}/a.jpg", 0, PAGE).extension == ".png"


# ---------------------------------------------------------------- 視窗


def test_only_large_images_can_be_checked_by_default(dialog) -> None:
    assert [(i.width, i.height) for i in dialog.images()] == [(1440, 500), (960, 1440), (480, 720), (1960, 300)]
    assert dialog.status_label.text() == S.page_images_summary.format(total=4, large=2)
    assert not dialog.btn_download.isEnabled()
    dialog.btn_all.click()
    assert [i.name for i in dialog.checked_images()] == ["cover", "tall"]
    dialog.chk_small.setChecked(True)
    dialog.btn_all.click()
    assert len(dialog.checked_images()) == 4
    dialog.chk_small.setChecked(False)
    assert [i.name for i in dialog.checked_images()] == ["cover", "tall"]


def test_click_or_space_toggles_a_picture(qapp, dialog) -> None:
    index = dialog.model.index(0, 0)
    center = dialog.view.visualRect(index).center()
    QTest.mouseClick(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert [i.name for i in dialog.checked_images()] == ["cover"]
    dialog.view.setCurrentIndex(index)
    QTest.keyClick(dialog.view, Qt.Key.Key_Space)
    assert dialog.checked_images() == []
    small = dialog.view.visualRect(dialog.model.index(2, 0)).center()
    QTest.mouseClick(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=small)
    assert dialog.checked_images() == []


def test_download_reports_result_and_offers_folder(qapp, dialog, tmp_path) -> None:
    target = tmp_path / "圖片"
    target.mkdir()
    dialog.btn_all.click()
    dialog.save_to(target)
    _wait(qapp, lambda: not dialog._saving)
    assert sorted(p.name for p in target.iterdir()) == ["cover.webp", "tall.jpg"]
    assert dialog.notice.text() == S.page_images_saved.format(count=2, path=target)
    assert dialog.btn_open.isVisible() and dialog.btn_download.isEnabled()


def test_download_failure_is_shown(qapp, dialog, tmp_path) -> None:
    dialog.btn_all.click()
    dialog.save_to(tmp_path / "不存在")
    _wait(qapp, lambda: not dialog._saving)
    assert dialog.notice.text().startswith(S.page_images_save_failed.split("{")[0])
    assert not dialog.btn_open.isVisible()


def test_page_without_large_images_explains_why(qapp, site) -> None:
    site[f"{CDN}/a.jpg"] = _picture(960, 640)
    site[PAGE] = f'<img src="{CDN}/a.jpg">'.encode()
    dlg = PageImagesDialog(PAGE)
    _wait(qapp, lambda: not dlg._loading)
    assert dlg.notice.text() == S.page_images_no_large.format(width=960, height=640)
    assert not dlg.btn_all.isEnabled()
    dlg.close()


def test_page_without_any_image(qapp, site) -> None:
    dlg = PageImagesDialog(PAGE)
    _wait(qapp, lambda: not dlg._loading)
    assert dlg.status_label.text() == S.page_images_none
    dlg.close()


def test_form_uses_the_chosen_cover(qapp, course_page, db, image_store, monkeypatch) -> None:
    form = CourseFormDialog(db, image_store, auto_fetch_web=False)
    told = []
    monkeypatch.setattr("courseshelf.ui.course_form_dialog.inform", lambda *a: told.append(a[-1]))
    form.image_picker.btn_page_images.click()
    assert told == [S.page_images_need_url]

    def choose_cover(dlg) -> int:
        _wait(qapp, lambda: not dlg._loading)
        dlg.model.item(0).setCheckState(Qt.CheckState.Checked)
        dlg.btn_cover.click()
        return dlg.result()

    monkeypatch.setattr(PageImagesDialog, "exec", choose_cover)
    form.url_edit.setText(PAGE)
    form.image_picker.btn_page_images.click()
    assert form.image_picker.get_current_image_bytes() == course_page[f"{CDN}/cover.webp"]
    form.close()


def test_checked_box_is_visible(qapp, dialog) -> None:
    """勾選框要填滿強調色，不可被卡片底色蓋掉。"""
    dialog.model.item(0).setCheckState(Qt.CheckState.Checked)
    qapp.processEvents()
    corner = dialog.view.visualRect(dialog.model.index(0, 0)).topLeft()
    image = dialog.view.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    shown = image.pixelColor(round((corner.x() + 22) * ratio), round((corner.y() + 22) * ratio))
    assert shown.name() == QColor(current_colors().accent).name()
