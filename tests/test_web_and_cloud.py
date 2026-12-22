"""測試百度／Google 雲端分享文拆解、重複雲端連結標準化，以及網頁自動辨識與截圖備援邏輯。"""

from __future__ import annotations

import io
from pathlib import Path
import subprocess
import sys
from PIL import Image
import pytest

from courseshelf.url_parser import (
    detect_cloud_provider_label,
    normalize_cloud_url_for_compare,
    parse_cloud_share_text,
)
from courseshelf import web_fetcher


def _make_png_bytes(width: int = 320, height: int = 180, color=(40, 90, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_parse_baidu_and_gdrive_share_text_and_normalization() -> None:
    raw_baidu = (
        "通过网盘分享的文件：插畫厚塗完整課\n"
        "链接：https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9 提取码：h7k9 "
        "解压密码：coloso2026"
    )
    parsed = parse_cloud_share_text(raw_baidu)
    assert parsed.cloud_url == "https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9"
    assert parsed.normalized_cloud_url == "https://pan.baidu.com/s/1xYzAbCdEfG"
    assert parsed.provider_label == "百度網盤"
    assert parsed.passcode == "h7k9"
    assert parsed.archive_password == "coloso2026"

    # surl= 與 /s/1... 應標準化為同一鍵值
    assert (
        normalize_cloud_url_for_compare("https://pan.baidu.com/share/init?surl=xYzAbCdEfG")
        == "https://pan.baidu.com/s/1xYzAbCdEfG"
    )

    # Google Drive 檔案與資料夾連結標準化
    gd_folder = "https://drive.google.com/drive/u/1/folders/1AbC_dEf-999?usp=drive_link"
    assert normalize_cloud_url_for_compare(gd_folder) == "https://drive.google.com/drive/folders/1AbC_dEf-999"
    assert detect_cloud_provider_label(gd_folder) == "Google 雲端"

    gd_file = "https://drive.google.com/file/d/1FileId_XYZ/view?usp=sharing"
    assert normalize_cloud_url_for_compare(gd_file) == "https://drive.google.com/file/d/1FileId_XYZ"


def test_parse_html_metadata_opengraph_jsonld_and_next_data() -> None:
    html = """
    <!doctype html>
    <html>
      <head>
        <title>厚塗光影角色插畫實戰 | Coloso Global</title>
        <meta property="og:title" content="厚塗光影角色插畫實戰 | Coloso Global" />
        <meta property="og:site_name" content="Coloso" />
        <meta property="og:image" content="/assets/banner-1280.jpg" />
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "Course",
          "name": "厚塗光影角色插畫實戰",
          "instructor": {"@type": "Person", "name": "Kanda Sensei"},
          "offers": {"@type": "Offer", "price": "3280", "priceCurrency": "TWD"}
        }
        </script>
      </head>
      <body><h1>Ignored</h1></body>
    </html>
    """
    meta = web_fetcher.parse_html_metadata(
        html,
        "https://coloso.global/products/illustrator-kanda-us",
    )
    assert meta["title"] == "厚塗光影角色插畫實戰"
    assert meta["instructor"] == "Kanda Sensei"
    assert meta["image_url"] == "https://coloso.global/assets/banner-1280.jpg"
    assert meta["price_amount"] == 3280.0
    assert meta["price_currency"] == "TWD"

    # 測試 __NEXT_DATA__ 內繪師名稱擷取
    next_html = """
    <html>
      <head><title>概念設計世界觀 - Wingfox</title></head>
      <body>
        <script id="__NEXT_DATA__" type="application/json">
          {"props": {"pageProps": {"course": {"instructorName": "林語晴"}}}}
        </script>
      </body>
    </html>
    """
    next_meta = web_fetcher.parse_html_metadata(next_html, "https://www.wingfox.com/c/99999")
    assert next_meta["title"] == "概念設計世界觀"
    assert next_meta["instructor"] == "林語晴"


def test_fetch_course_web_info_dual_mode_og_and_screenshot_fallback(monkeypatch) -> None:
    fake_og_bytes = _make_png_bytes(400, 225, color=(20, 80, 140))
    fake_shot_bytes = _make_png_bytes(1280, 720, color=(90, 40, 120))

    html_with_og = (
        '<meta property="og:title" content="角色配色課 | Coloso">'
        '<meta property="og:image" content="https://cdn.example.com/cover.png">'
    ).encode("utf-8")

    monkeypatch.setattr(
        web_fetcher,
        "_fetch_url_bytes",
        lambda url, **kw: (html_with_og, "utf-8"),
    )
    monkeypatch.setattr(
        web_fetcher,
        "download_valid_image_bytes",
        lambda img_url, **kw: fake_og_bytes,
    )
    monkeypatch.setattr(
        web_fetcher,
        "capture_webpage_screenshot_bytes",
        lambda url, **kw: fake_shot_bytes,
    )

    # 1. 一般平台（非 Coloso）且具備真實課程封面 og:image 時，優先使用有效 og:image
    html_general_og = (
        '<meta property="og:title" content="角色配色課 by Kanda | CLASS101">'
        '<meta property="og:image" content="https://cdn.example.com/cover.png">'
    ).encode("utf-8")
    monkeypatch.setattr(
        web_fetcher,
        "_fetch_url_bytes",
        lambda url, **kw: (html_general_og, "utf-8"),
    )
    res_og = web_fetcher.fetch_course_web_info("https://class101.net/ko/products/color-class")
    assert res_og.title == "角色配色課 by Kanda"
    assert res_og.instructor == "Kanda"
    assert res_og.image_source == "og_image"
    assert res_og.image_bytes == fake_og_bytes

    # 2. Coloso 網址預設優先拍攝乾淨主視覺橫幅截圖（避免官網預設黑底 Logo）
    monkeypatch.setattr(
        web_fetcher,
        "_fetch_url_bytes",
        lambda url, **kw: (html_with_og, "utf-8"),
    )
    res_coloso = web_fetcher.fetch_course_web_info("https://coloso.global/products/illustrator-kanda-us")
    assert res_coloso.title == "角色配色課"
    assert res_coloso.instructor == "Kanda"
    assert res_coloso.image_source == "screenshot"
    assert res_coloso.image_bytes == fake_shot_bytes

    # 3. 強制網頁截圖模式直接回傳 screenshot
    res_forced = web_fetcher.fetch_course_web_info(
        "https://class101.net/ko/products/color-class",
        force_screenshot=True,
    )
    assert res_forced.image_source == "screenshot"
    assert res_forced.image_bytes == fake_shot_bytes

    # 4. 當一般平台 og:image 下載失敗時，智慧模式自動退回本機無頭截圖
    monkeypatch.setattr(
        web_fetcher,
        "_fetch_url_bytes",
        lambda url, **kw: (html_general_og, "utf-8"),
    )
    monkeypatch.setattr(web_fetcher, "download_valid_image_bytes", lambda img_url, **kw: None)
    res_fallback = web_fetcher.fetch_course_web_info("https://class101.net/ko/products/color-class")
    assert res_fallback.image_source == "screenshot"
    assert res_fallback.image_bytes == fake_shot_bytes


def test_non_ascii_image_address_is_encoded(monkeypatch) -> None:
    seen = []

    def fake_open(request, timeout):
        seen.append(request.full_url)
        raise OSError

    monkeypatch.setattr(web_fetcher, "urlopen", fake_open)
    with pytest.raises(OSError):
        web_fetcher._fetch_url_bytes("https://example.com/圖%20片.jpg?a=1&b=%2F", max_bytes=10, timeout=1)
    assert seen == ["https://example.com/%E5%9C%96%20%E7%89%87.jpg?a=1&b=%2F"]


def test_next_browser_is_tried_when_the_first_gives_nothing(monkeypatch) -> None:
    edge, chrome = Path("msedge.exe"), Path("chrome.exe")
    monkeypatch.setattr(web_fetcher, "find_headless_browsers", lambda: [edge, chrome])
    monkeypatch.setattr(web_fetcher, "_dump_dom", lambda b, _u, **_k: "<p>ok</p>" if b == chrome else "")
    monkeypatch.setattr(web_fetcher, "_capture_screenshot_via_cdp", lambda b, _u, **_k: b"png" if b == chrome else None)
    monkeypatch.setattr(web_fetcher, "_capture_screenshot_via_cli", lambda *_a, **_k: None)
    assert web_fetcher.dump_rendered_dom_via_browser("https://example.com/course/1") == "<p>ok</p>"
    assert web_fetcher.capture_webpage_screenshot_bytes("https://example.com/course/1") == b"png"


def test_edge_is_told_not_to_restart_itself(monkeypatch) -> None:
    """Edge 重新啟動自己後就追蹤不到，會留在背景，也拿不到輸出。"""
    started: list[list[str]] = []

    def fake_popen(cmd, **_kwargs):
        started.append(cmd)
        raise OSError

    monkeypatch.setattr(web_fetcher.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(web_fetcher, "find_headless_browsers", lambda: [Path("msedge.exe")])
    web_fetcher.capture_webpage_screenshot_bytes("https://example.com/course/1")
    web_fetcher.dump_rendered_dom_via_browser("https://example.com/course/1")
    assert len(started) == 3
    assert all("--edge-skip-compat-layer-relaunch" in cmd for cmd in started)


def test_browser_that_hangs_is_closed_with_its_children(tmp_path) -> None:
    """逾時要連子程序一起關掉，不可留在背景。"""
    pid_file = tmp_path / "child.txt"
    child = "import time; time.sleep(60)"
    parent = (
        "import subprocess, sys, time;"
        f"p = subprocess.Popen([sys.executable, '-c', {child!r}]);"
        f"open({str(pid_file)!r}, 'w').write(str(p.pid)); time.sleep(60)"
    )
    assert web_fetcher._run_browser([sys.executable, "-c", parent], timeout=2) == b""
    pid = pid_file.read_text()
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True).stdout
    assert pid.encode() not in listed


def test_screenshot_waits_for_title_and_name_only_on_course_pages() -> None:
    assert "intl.product.cover.title" in web_fetcher._HERO_READY_JS
    assert "intl.product.cover.creator-name" in web_fetcher._HERO_READY_JS
    assert web_fetcher._HERO_READY_JS.count("__NEED_CAPTION__") == 1
