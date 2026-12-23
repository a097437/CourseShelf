"""用「找課程」已經打開的網頁辨識課程：有些網站不讓程式另外下載。網頁內容都是自己編的。"""

from __future__ import annotations

import pytest

from courseshelf import web_fetcher
from courseshelf.web_fetcher import fetch_course_web_info, parse_html_metadata

PAGE = """<html><head><title>{title}</title>
<meta property="og:title" content="{title}"><meta property="og:site_name" content="{site}">
<meta property="og:image" content="https://images.example.com/cover">
<script type="application/ld+json">{{"@type": "Product", "name": "{title}", "author": {{"name": "示範講師"}},
"offers": {{"price": "1200", "priceCurrency": "TWD"}}}}</script></head><body><h1>{title}</h1></body></html>"""
WAITING = "<html><head><title>請稍候...</title></head><body>正在確認你不是機器人</body></html>"


@pytest.fixture
def network(monkeypatch):
    """記下用到哪些會連網的步驟，並換成固定的結果。"""
    used: list[str] = []
    answers = {
        "_fetch_url_bytes": (b"", "utf-8"),
        "dump_rendered_dom_via_browser": "",
        "capture_webpage_screenshot_bytes": b"screenshot",
        "_download_best_cover": b"cover",
    }
    for name in answers:
        def run(*_args, _name=name, **_kwargs):
            used.append(_name)
            return answers[_name]

        monkeypatch.setattr(web_fetcher, name, run)
    return used, answers


def test_opened_page_is_not_downloaded_again(network):
    used, _answers = network
    html = PAGE.format(title="水彩入門", site="示範網站")
    found = fetch_course_web_info("https://example.com/courses/1", page_html=html)
    assert (found.title, found.instructor, found.price_amount, found.price_currency) == ("水彩入門", "示範講師", 1200, "TWD")
    assert found.image_bytes == b"cover" and used == ["_download_best_cover"]


def test_without_an_opened_page_it_is_downloaded(network):
    used, answers = network
    answers["_fetch_url_bytes"] = (PAGE.format(title="水彩入門", site="示範網站").encode(), "utf-8")
    assert fetch_course_web_info("https://example.com/courses/1").title == "水彩入門"
    assert used == ["_fetch_url_bytes", "_download_best_cover"]


def test_waiting_page_is_not_taken_for_a_course(network):
    used, answers = network
    answers["_fetch_url_bytes"] = (WAITING.encode(), "utf-8")
    answers["dump_rendered_dom_via_browser"] = WAITING
    found = fetch_course_web_info("https://example.com/courses/1")
    assert not found.title and found.image_bytes is None
    assert "capture_webpage_screenshot_bytes" not in used, "只會拍到「請稍候」"


@pytest.mark.parametrize(
    ("title", "site", "expected"),
    [
        ("水彩插畫 - 初階課 - 線上教學課程 - Hahow 好學校", "Hahow 好學校 | 示範", "水彩插畫 - 初階課"),
        ("水彩插畫 - Hahow 好學校", "", "水彩插畫"),
        ("水彩插畫 | 示範講師", "CLASS101", "水彩插畫"),
        ("示範講師的水彩插畫", "CLASS101", "示範講師的水彩插畫"),
        ("示範講師", "CLASS101", "示範講師"),
    ],
)
def test_site_and_instructor_are_removed_from_the_title(title, site, expected):
    html = PAGE.format(title=title, site=site)
    assert parse_html_metadata(html, "https://example.com/courses/1")["title"] == expected
