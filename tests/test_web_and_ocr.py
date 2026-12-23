"""測試課程網頁深度解析（Coloso / Next.js / 防官網預設 Logo）與離線圖片 OCR 文字辨識。"""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from courseshelf.db import CourseDatabase
from courseshelf.image_ocr import normalize_ocr_line_text, parse_ocr_lines_to_course_info
from courseshelf.image_store import ImageStore
from courseshelf.models import ImageOcrResult, SubtitleType, WebPageMetadata
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.web_fetcher import (
    extract_artist_from_text,
    is_generic_logo_image_url,
    parse_html_metadata,
)


def test_generic_logo_url_filter_and_artist_extraction() -> None:
    assert is_generic_logo_image_url("https://cdn.coloso.global/asia/coloso-opengraph.png") is True
    assert is_generic_logo_image_url("https://example.com/assets/default-og.jpg") is True
    assert is_generic_logo_image_url("https://example.com/images/site-logo.png") is True
    assert (
        is_generic_logo_image_url(
            "https://cdn.day1company.io/prod/uploads/202612/133952-2006/cover-m-illustrator-houkiboshi-jp.webp"
        )
        is False
    )

    # 確保中文職稱緊接英文名字再接中文動詞時，不會把「學習如何創作精美」黏進繪師欄位
    desc = "跟著插畫家Houkiboshi學習如何創作精美的動漫角色插畫，掌握細膩的線條與光影。"
    assert extract_artist_from_text(desc) == "Houkiboshi"
    assert extract_artist_from_text("Illustrator, Houkiboshi") == "Houkiboshi"
    assert extract_artist_from_text("Illustrator Houkiboshi") == "Houkiboshi"
    assert extract_artist_from_text("概念藝術家 Krenz 親授透視結構") == "Krenz"


def test_coloso_deep_html_metadata_parsing() -> None:
    next_f_payload = json.dumps(
        '72:{"course":{"publicTitle":"以光影與色彩豐富畫面, 繪製細膩通透的少女插畫",'
        '"publicDescription":"Illustrator, Houkiboshi",'
        '"keywords":"線稿表現,動態構圖,表情塑造,色稿規劃",'
        '"extras":{"captions":"En,ZhTw,Th","assets":"En"},'
        '"mobileCoverImage":"https://cdn.day1company.io/prod/uploads/202612/cover-m-houkiboshi.webp",'
        '"creators":[{"id":13400,"publicName":"Houkiboshi","job":"Illustrator"}]}}'
    )
    sample_html = f"""<!doctype html>
    <html>
    <head>
      <title>掌握光影色彩，豐富你的插畫 | Coloso.</title>
      <meta property="og:title" content="掌握光影色彩，豐富你的插畫" />
      <meta property="og:description" content="跟著插畫家Houkiboshi學習如何創作精美的動漫角色插畫。" />
      <meta property="og:image" content="https://cdn.coloso.global/asia/coloso-opengraph.png" />
      <script type="application/ld+json">
        {{"@context":"https://schema.org","@type":"Product","brand":"Coloso.",
          "offers":[{{"@type":"Offer","priceCurrency":"USD","price":180}}]}}
      </script>
    </head>
    <body>
      <header><h1>Coloso.</h1></header>
      <main>
        <figure class="catalog-cover">
          <h3 class="catalog-cover__caption-title" data-testid="intl.product.cover.title">
            以光影與色彩豐富畫面, 繪製細膩通透的少女插畫
          </h3>
          <div>
            <span>Illustrator</span>
            <span data-testid="intl.product.cover.creator-name">Houkiboshi</span>
          </div>
          <nav class="catalog-category">
            <a href="/zh-TW/category/78">插畫</a>
            <a href="/zh-TW/category/80">角色設計</a>
          </nav>
        </figure>
        <div>提供PSD檔案及其他資料</div>
      </main>
      <script>self.__next_f.push([1,{next_f_payload}])</script>
    </body>
    </html>
    """

    parsed = parse_html_metadata(
        sample_html,
        "https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
    )
    assert parsed["title"] == "以光影與色彩豐富畫面, 繪製細膩通透的少女插畫"
    assert parsed["instructor"] == "Houkiboshi"
    assert parsed["image_url"] == "https://cdn.day1company.io/prod/uploads/202612/cover-m-houkiboshi.webp"
    assert parsed["tags"] == ("插畫", "角色設計")
    assert parsed["price_amount"] == 180.0
    assert parsed["price_currency"] == "USD"
    assert parsed["subtitle_type"] == SubtitleType.MACHINE_ZH.value
    assert parsed["has_assets"] is True

    # 若為 -tw 繁中正式版網址，相同 ZhTw 字幕應判為繁中字幕
    parsed_tw = parse_html_metadata(
        sample_html,
        "https://coloso.global/zh-TW/products/illustrator-houkiboshi-tw",
    )
    assert parsed_tw["subtitle_type"] == SubtitleType.ZH_TW.value


def test_ocr_lines_to_course_info_coloso_banner() -> None:
    assert (
        normalize_ocr_line_text("以 光 影 與 色 彩 豐 富 畫 面 , 繪 製 細 膩 通 透 的 少 女")
        == "以光影與色彩豐富畫面，繪製細膩通透的少女"
    )

    ocr_map = {
        "zh-Hant-TW": [
            {"text": "• 登 入 中 文", "y": 27.0, "h": 19.0},
            {"text": "1212 聖 誕 狂 歡", "y": 94.0, "h": 22.0},
            {"text": "插 畫 > 角 色 設 計", "y": 523.0, "h": 21.0},
            {"text": "以 光 影 與 色 彩 豐 富 畫 面 , 繪 製 細 膩 通 透 的 少 女", "y": 595.0, "h": 49.0},
            {"text": "插 畫", "y": 670.0, "h": 47.0},
            {"text": "lllustrator Houkiboshi", "y": 770.0, "h": 22.0},
            {"text": "無限次觀看", "y": 946.0, "h": 19.0},
        ],
        "en-US": [
            {"text": "LINE", "y": 103.0, "h": 16.0},
            {"text": "Illustrator Houkiboshi", "y": 770.0, "h": 22.0},
            {"text": "httpsvccloso.qlo&V2h-TW/catalog/best", "y": 978.0, "h": 18.0},
        ],
    }

    res = parse_ocr_lines_to_course_info(ocr_map, image_height=998)
    assert res.title == "以光影與色彩豐富畫面，繪製細膩通透的少女插畫"
    assert res.instructor == "Houkiboshi"
    assert res.tags == ("角色設計", "插畫")


def test_form_dialog_deep_web_fields_and_image_ocr(
    qapp: QApplication,
    db: CourseDatabase,
    image_store: ImageStore,
) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (400, 225), color=(45, 95, 165)).save(buf, format="PNG")
    img_bytes = buf.getvalue()

    def _mock_web_fetcher(url: str, *, force_screenshot: bool = False) -> WebPageMetadata:
        return WebPageMetadata(
            url=url,
            title="以光影與色彩豐富畫面，繪製細膩通透的少女插畫",
            instructor="Houkiboshi",
            image_bytes=img_bytes,
            image_source="screenshot",
            price_amount=180.0,
            price_currency="USD",
            tags=("插畫", "角色設計"),
            subtitle_type=SubtitleType.MACHINE_ZH.value,
            has_assets=True,
        )

    dlg_web = CourseFormDialog(
        db,
        image_store,
        initial_url="https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
        web_fetcher_fn=_mock_web_fetcher,
        auto_fetch_web=True,
    )
    dlg_web.show()
    for _ in range(40):
        qapp.processEvents()
        if dlg_web.tags_edit.get_tags() == ["插畫", "角色設計"] and dlg_web.image_picker.has_image():
            break
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()

    assert dlg_web.title_edit.text() == "以光影與色彩豐富畫面，繪製細膩通透的少女插畫"
    assert dlg_web.instructor_edit.text() == "Houkiboshi"
    assert dlg_web.tags_edit.get_tags() == ["插畫", "角色設計"]
    assert dlg_web.price_edit.text() == "180"
    assert dlg_web.currency_combo.currentData() == "USD"
    assert dlg_web.subtitle_combo.currentData() == SubtitleType.MACHINE_ZH.value
    assert dlg_web.chk_has_assets.isChecked() is True
    dlg_web.done(0)  # 不詢問要不要放棄修改

    # 測試貼入純圖片時自動觸發離線圖片 OCR 並回填欄位
    def _mock_ocr(_raw: bytes) -> ImageOcrResult:
        return ImageOcrResult(
            title="Blender 風格化角色建模全攻略",
            instructor="陳大衛",
            tags=("角色設計", "Blender"),
            price_amount=2680.0,
            price_currency="TWD",
            has_assets=True,
            raw_text="Blender 風格化角色建模全攻略\n講師 陳大衛",
        )

    dlg_ocr = CourseFormDialog(
        db,
        image_store,
        initial_image_bytes=img_bytes,
        image_ocr_fn=_mock_ocr,
        auto_fetch_web=True,
    )
    dlg_ocr.show()
    for _ in range(40):
        qapp.processEvents()
        if dlg_ocr.title_edit.text() == "Blender 風格化角色建模全攻略":
            break
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()

    assert dlg_ocr.title_edit.text() == "Blender 風格化角色建模全攻略"
    assert dlg_ocr.instructor_edit.text() == "陳大衛"
    assert dlg_ocr.tags_edit.get_tags() == ["角色設計", "Blender"]
    assert dlg_ocr.price_edit.text() == "2680"
    assert dlg_ocr.chk_has_assets.isChecked() is True
    dlg_ocr.done(0)
