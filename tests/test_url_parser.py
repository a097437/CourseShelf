"""測試網址解析、Coloso 站別與講師推測、重複比對標準化與 HTTPS 安全檢查。"""

from __future__ import annotations

import pytest

from courseshelf.i18n import S
from courseshelf.url_parser import (
    is_safe_https_url,
    looks_like_url,
    normalize_url_for_compare,
    parse_course_url,
)


@pytest.mark.parametrize(
    ("url", "expected_site", "expected_instructor"),
    [
        (
            "https://coloso.global/products/illustrator-kanda-us",
            S.site_coloso_global,
            "Kanda",
        ),
        (
            "https://coloso.co.kr/products/conceptartist-sungmoo02",
            S.site_coloso_kr,
            "Sungmoo",
        ),
        (
            "https://coloso.jp/products/2danimator-tanaka-jp/",
            S.site_coloso_jp,
            "Tanaka",
        ),
        (
            "https://www.coloso.global/en/products/artdirector-rinotuna-2-us?utm_source=ig",
            S.site_coloso_global,
            "Rinotuna",
        ),
        (
            "https://coloso.global/products/webtoon-kim-minsu-zh",
            S.site_coloso_global,
            "Kim Minsu",
        ),
        (
            "https://coloso.co.kr/products/comicartist-lee-03",
            S.site_coloso_kr,
            "Lee",
        ),
        (
            "https://coloso.global/products/asset-studioalpha-us",
            S.site_coloso_global,
            "Studioalpha",
        ),
        (
            "https://coloso.jp/products/dictionary-yamada2-jp",
            S.site_coloso_jp,
            "Yamada",
        ),
    ],
)
def test_coloso_url_auto_recognition(
    url: str,
    expected_site: str,
    expected_instructor: str,
) -> None:
    info = parse_course_url(url)
    assert info.is_coloso is True
    assert info.site_label == expected_site
    assert info.guessed_instructor == expected_instructor
    assert info.is_https is True


def test_other_domains_display_clean_domain_name() -> None:
    udemy = parse_course_url("https://www.udemy.com/course/python-bootcamp/?couponCode=ABC")
    assert udemy.is_coloso is False
    assert udemy.site_label == "udemy.com"
    assert udemy.guessed_instructor == ""

    hahow = parse_course_url("https://hahow.in/courses/5f123456/")
    assert hahow.is_coloso is False
    assert hahow.site_label == "hahow.in"
    assert hahow.guessed_instructor == ""


def test_normalize_url_ignores_query_params_and_trailing_slashes() -> None:
    u1 = "https://coloso.global/products/illustrator-kanda-us"
    u2 = "https://coloso.global/products/illustrator-kanda-us/"
    u3 = "HTTPS://Coloso.Global:443/products/illustrator-kanda-us/?utm_source=fb&ref=123#section"

    n1 = normalize_url_for_compare(u1)
    n2 = normalize_url_for_compare(u2)
    n3 = normalize_url_for_compare(u3)

    assert n1 == "https://coloso.global/products/illustrator-kanda-us"
    assert n1 == n2 == n3
    assert normalize_url_for_compare("   ") == ""


def test_https_only_validation() -> None:
    assert is_safe_https_url("https://example.com/course/1") is True
    assert is_safe_https_url("http://example.com/course/1") is False
    assert is_safe_https_url("file:///C:/Windows/System32/calc.exe") is False
    assert is_safe_https_url("javascript:alert(1)") is False
    assert is_safe_https_url("") is False

    assert looks_like_url("https://example.com/a") is True
    assert looks_like_url("http://example.com/a") is True
    assert looks_like_url("not a url at all") is False
