"""找課程：各網站的搜尋網址、關鍵字換成當地語言，以及翻譯與收藏用的網址。"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from courseshelf import search_sites as sites
from courseshelf.i18n import LANGUAGE_CHOICES, LANG_EN, LANG_ZH_CN, LANG_ZH_TW, S

LANGUAGES = [code for code, _name in LANGUAGE_CHOICES]


def _site(key: str, language: str = LANG_ZH_TW):
    return next(s for s in sites.search_sites(language) if s.key == key)


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_site_has_a_safe_address_and_keeps_the_keywords(language):
    found = sites.search_sites(language)
    assert len({s.key for s in found}) == len({s.label for s in found}) == len(found) >= 8
    for site in found:
        address = site.address("水彩 & 風景?#")
        parts = urlsplit(address)
        assert parts.scheme == "https" and parts.hostname == site.host
        assert "水彩 & 風景?#" in [v for values in parse_qs(parts.query).values() for v in values]
        assert urlsplit(site.home).hostname == site.host and not sites.is_course_like(site.home)
        assert not sites.is_course_like(address), "搜尋結果不是一門課程"


def test_coloso_opens_in_the_interface_language():
    assert "/en/" in _site("coloso_global", LANG_EN).address("x")
    # Coloso 沒有簡體中文版，會導向錯誤頁面
    assert "/zh-TW/" in _site("coloso_global", LANG_ZH_CN).address("x")


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        ("插畫", sites.KOREAN, "일러스트"),
        ("插画", sites.KOREAN, "일러스트"),
        ("illustration", sites.KOREAN, "일러스트"),
        ("Illustration", sites.JAPANESE, "イラスト"),
        ("일러스트", sites.KOREAN, "일러스트"),
    ],
)
def test_common_words_become_the_language_of_the_site(text, language, expected):
    found = sites.translate_words(text, language)
    assert found.text == expected and not found.missing
    assert found.changed == (text != expected)


def test_unknown_words_are_kept_and_reported():
    found = sites.translate_words("很少見的詞", sites.KOREAN)
    assert found.text == "很少見的詞" and found.missing and not found.changed
    # 英文名字本來就通用，不必提醒
    assert not sites.translate_words("Clip Studio", sites.KOREAN).missing


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_common_word_can_be_used_on_korean_and_japanese_sites(language):
    words = sites.common_words(language)
    assert len(words) == len(set(words)) >= 10
    for word in words:
        for target in (sites.KOREAN, sites.JAPANESE):
            assert not sites.translate_words(word, target).missing, (word, target)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://hahow.in/courses/1", "https://hahow.in/courses/1"),
        ("  hahow.in/courses/1 ", "https://hahow.in/courses/1"),
        ("coloso.global", "https://coloso.global"),
        ("插畫", ""),
        ("three.js", ""),
        ("角色 設計.入門", ""),
        ("", ""),
        ("javascript:alert(1)", ""),
        ("file:///C:/Windows", ""),
    ],
)
def test_only_real_addresses_are_opened_directly(text, expected):
    assert sites.as_address(text) == expected


def test_translated_pages_go_through_google_and_back():
    address = "https://fast-campus.co.kr/dgn_online_x?a=1&b=%EC%9D%BC"
    shown = sites.translated_address(address, LANG_ZH_TW)
    parts = urlsplit(shown)
    assert parts.hostname == "fast--campus-co-kr.translate.goog" and "_x_tr_tl=zh-TW" in parts.query
    assert sites.is_translated(shown) and not sites.is_translated(address)
    assert sites.original_address(shown) == address
    assert "_x_tr_tl=zh-CN" in sites.translated_address(address, LANG_ZH_CN)
    assert "_x_tr_tl=en" in sites.translated_address(address, LANG_EN)


def test_google_itself_and_local_pages_are_not_translated():
    assert not sites.can_translate("https://www.google.com/search?q=x")
    assert not sites.can_translate("about:blank")
    assert sites.can_translate("https://fastcampus.co.kr/x")


@pytest.mark.parametrize(
    ("address", "language", "reason"),
    [
        ("https://coloso.global/zh-TW/search?keyword=x", LANG_ZH_TW, "same"),
        ("https://coloso.global/zh-TW/products/a", LANG_ZH_TW, "same"),
        ("https://hahow.in/courses/1", LANG_ZH_TW, "same"),
        ("https://coloso.global/en/search?keyword=x", LANG_EN, "same"),
        # 同一個網站的其他語言、簡體介面看繁體網站，都還是有用
        ("https://coloso.global/en/products/a", LANG_ZH_TW, ""),
        ("https://coloso.global/zh-TW/products/a", LANG_EN, ""),
        ("https://hahow.in/courses/1", LANG_ZH_CN, ""),
        ("https://hahow.in/search?query=x", LANG_ZH_CN, "search"),
        ("https://coloso.jp/search?keyword=x", LANG_ZH_TW, "search"),
        ("https://coloso.jp/products/a", LANG_ZH_TW, ""),
        ("https://class101.net/ko/search?query=x", LANG_EN, "search"),
        ("https://coloso.co.kr/search?keyword=x", LANG_ZH_TW, ""),
        ("https://fastcampus.co.kr/search?keyword=x", LANG_ZH_TW, ""),
        ("https://example.com/search?q=x", LANG_ZH_TW, ""),
        ("https://coloso.global", LANG_ZH_TW, ""),
        ("", LANG_ZH_TW, ""),
    ],
)
def test_pages_that_come_out_empty_when_translated(address, language, reason):
    """這些網站的搜尋結果經過 Google 翻譯後，會變成「查無搜尋結果」或一片空白。"""
    reasons = {"same": S.browser_translate_same, "search": S.browser_translate_search, "": ""}
    assert sites.no_translation_reason(address, language) == reasons[reason]


@pytest.mark.parametrize("language", LANGUAGES)
def test_search_results_know_their_site(language):
    for site in sites.search_sites(language):
        address = site.address("插畫 入門")
        assert sites.searched_site(address).key == site.key
        assert sites.searched_site(sites.translated_address(address, LANG_ZH_TW)).key == site.key
        assert sites.searched_site(site.home) is None
    for other in ("https://coloso.global/zh-TW/products/a", "https://example.com/search?q=x", "about:blank", ""):
        assert sites.searched_site(other) is None


def test_saved_address_is_the_original_without_tracking():
    shown = sites.translated_address("https://fastcampus.co.kr/dgn_online_x?utm_source=a", LANG_ZH_TW)
    assert sites.course_address(shown) == "https://fastcampus.co.kr/dgn_online_x"
    assert sites.course_address("https://www.udemy.com/course/a/?couponCode=B") == "https://www.udemy.com/course/a/"
    # 不認得的網站，課程代號可能就在後面，要保留
    kept = sites.course_address("https://example.com/watch?id=7&utm_medium=mail&fbclid=1&couponCode=B")
    assert kept == "https://example.com/watch?id=7"


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://coloso.global/zh-TW/products/illustrator-a", True),
        ("https://fastcampus.co.kr/dgn_online_x", True),
        ("https://www.udemy.com/course/drawing/", True),
        ("https://hahow.in/courses/5ed77c009afae6dd114a6a78", True),
        ("https://class101.net/ko/products/61cafe", True),
        ("https://coloso.global/zh-TW", False),
        ("https://coloso.global/zh-TW/category/101", False),
        ("https://fastcampus.co.kr/category_online_incomedrawing", False),
        ("https://www.udemy.com/courses/search/?q=x", False),
        ("https://hahow.in/courses", False),
        ("https://www.google.com/search?q=x", False),
        ("about:blank", False),
        ("", False),
    ],
)
def test_lists_and_home_pages_cannot_be_saved_as_a_course(address, expected):
    assert sites.is_course_like(address) is expected
