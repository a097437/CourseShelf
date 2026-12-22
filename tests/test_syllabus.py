"""課程介紹與大綱擷取：各種網頁來源、文字清理與失敗降級。"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.error import URLError

import pytest

from courseshelf import web_fetcher
from courseshelf.syllabus import MAX_TEXT_CHARS, extract_course_outline, html_to_text

COLOSO_HEAD = '<meta property="og:description" content="一句話介紹"/>'


def _tab(name: str) -> str:
    return f'<section class="fc-block fc-layout fc-layout-899"><div class="a11y">{name}</div></section>'


def _block(kind: str, inner: str) -> str:
    return f'<section class="fc-block fc-layout fc-layout-{kind}"><div>{inner}</div></section>'


def _page(body: str, head: str = "") -> str:
    return (
        f"<!doctype html><html><head><title>t</title>{head}</head><body>"
        "<header><nav><a>首頁</a><a>登入</a></nav></header>"
        f"<main>{body}</main><footer>版權所有 客服電話</footer></body></html>"
    )


# ---- Coloso ----

NEW_LAYOUT = (
    _tab("引言")
    + _block("102", "<p>課程主旨</p><p>學會光影<br>與構圖</p>")
    + _tab("精彩片段")
    + _block("204", "<p>亮點一</p><video>播放器不支援</video>")
    + '</main><div hidden id="S:7"><section class="bg"><section><div>你會學到</div></section><p>畫出表情</p></section></div>'
    '<div hidden id="S:8"><section class="catalog-curriculum"><section><div>課程大綱</div></section>'
    '<div class="catalog-curriculum__notice">內容可能調整</div><ul>'
    '<li><div class="curriculum__title"><span>Section<!-- --> <!-- -->01</span><h6>課程介紹</h6></div>'
    '<div class="curriculum__content"><button><span>Previous</span></button><ul>'
    '<li><p class="curriculum__info-desc"><span>01.軟體簡介</span>自我介紹\n- 學習經歷\n\n- 專業經驗</p></li>'
    '<li><p class="curriculum__info-desc"><span>02. 線條</span></p></li></ul></div></li>'
    '<li><div class="curriculum__title"><span>Section 02</span><h6>光影</h6></div>'
    '<p class="curriculum__info-desc"><span>03. 色溫 &amp; 明度</span>- 練習</p></li>'
    "</ul></section></div>"
    '<div hidden id="S:9"><section><p>講師訪談內容</p></section></div>'
)

OLD_LAYOUT = (
    _tab("介紹")
    + _block("104", "<p>為什麼要上這課程？</p><p>適合任何人</p>")
    + _tab("講師")
    + _block("104", "<p>某某講師</p>")
    + _block("802", "<p>講師經歷</p>")
    + _tab("強調")
    + _block("211", "<p>你會學到像素</p>")
    + _block("909", "<p>現在就立即購買吧！</p>")
    + _tab("課程")
    + _block("002", '<h6 class="fc-label-type2">\n   第 01 節. OT\n </h6>')
    + _block("214", '<p class="card__title">1.序</p><ol><li class="card__content">介紹講師 </li><li class="card__content">學什麼</li></ol>')
    + _block("001", "")
    + _block("002", '<h6 class="fc-label-type2">第 02 節：動畫</h6>')
    + _block("214", '<p class="card__title">2. 彈跳</p>')
    + _tab("推薦")
    + _block("204", "<p>別的課程</p>")
)


def test_coloso_new_layout() -> None:
    description, syllabus = extract_course_outline(_page(NEW_LAYOUT, COLOSO_HEAD))
    assert description == "一句話介紹\n\n課程主旨\n學會光影\n與構圖\n\n亮點一\n\n你會學到\n畫出表情"
    assert syllabus == (
        "Section 01 課程介紹\n01.軟體簡介\n  自我介紹\n  - 學習經歷\n  - 專業經驗\n02. 線條\n\n"
        "Section 02 光影\n03. 色溫 & 明度\n  - 練習"
    )


def test_coloso_old_layout() -> None:
    description, syllabus = extract_course_outline(_page(OLD_LAYOUT, COLOSO_HEAD))
    assert description == "一句話介紹\n\n為什麼要上這課程？\n適合任何人\n\n你會學到像素"
    assert syllabus == "第 01 節. OT\n1.序\n  介紹講師\n  學什麼\n\n第 02 節：動畫\n2. 彈跳"


# ---- 結構化資料 ----


def test_json_ld_course() -> None:
    data = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "BreadcrumbList", "itemListElement": [{"name": "首頁"}, {"name": "插畫"}, {"name": "課程"}]},
            {
                "@type": ["Course", "Product"],
                "name": "插畫入門",
                "description": "<p>學會 <b>線條</b></p><p>與上色 &amp; 光影</p>",
                "syllabusSections": [
                    {"@type": "Syllabus", "name": "第 1 章 線條", "description": "握筆\n排線"},
                    {"@type": "Syllabus", "name": "第 2 章 上色"},
                ],
            },
        ],
    }
    head = f'<script type="application/ld+json">{json.dumps(data, ensure_ascii=False)}</script>'
    assert extract_course_outline(_page("<h1>插畫入門</h1>", head)) == (
        "學會 線條\n與上色 & 光影",
        "第 1 章 線條\n  握筆\n  排線\n第 2 章 上色",
    )


def test_next_data_nested_chapters() -> None:
    course = {
        "id": 9,
        "description": "這門課的說明",
        "curriculum": [
            {"title": "第一章", "lessons": [{"title": "1-1 認識工具", "duration": 90}, {"title": "1-2 練習"}]},
            {"title": "第二章", "lessons": [{"title": "2-1 完稿"}]},
        ],
    }
    data = {"props": {"pageProps": {"banner": {"description": "全站活動"}, "course": course}}}
    head = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
    assert extract_course_outline(_page("", head)) == (
        "這門課的說明",
        "第一章\n  1-1 認識工具\n  1-2 練習\n第二章\n  2-1 完稿",
    )


def test_next_data_html_curriculum_and_short_lists_are_handled() -> None:
    def run(props: dict) -> str:
        return extract_course_outline(
            _page("", f'<script id="__NEXT_DATA__">{json.dumps({"props": props})}</script>')
        )[1]

    assert run({"syllabus": "<ol><li>一</li><li>二<br>三</li></ol>"}) == "一\n二\n三"
    assert run({"sections": [{"title": "熱門課程"}]}) == ""  # 只有一兩行不像大綱
    assert run({"curriculum": None, "chapters": 5, "lessons": [1, 2, 3, 4]}) == ""


# ---- 一般網頁 ----


def test_generic_page_uses_headings_and_skips_site_chrome() -> None:
    body = """
      <h1>素描課</h1>
      <h2>課程介紹</h2><p>從零開始　學素描。</p><p>適合新手</p>
      <div class="cookie-banner"><p>我們使用 Cookie</p></div>
      <h2>課程大綱：</h2>
      <h3>第 1 章 透視</h3><ul><li>1.1 一點透視<li>1.2 兩點透視</ul>
      <button>展開全部</button>
      <h3>第 2 章 明暗</h3><p>2.1 球體</p>
      <h2>常見問題</h2><p>可以退費嗎</p>
    """
    assert extract_course_outline(_page(body)) == (
        "從零開始 學素描。\n適合新手",
        "第 1 章 透視\n1.1 一點透視\n1.2 兩點透視\n第 2 章 明暗\n2.1 球體",
    )


def test_generic_page_uses_named_block() -> None:
    body = (
        '<div id="course-curriculum"><h2>Curriculum</h2>'
        "<button>Chapter 1</button><p>Lesson 1</p><p>Lesson 1</p><p>Lesson 2</p><a>Preview</a></div>"
    )
    head = '<meta name="description" content="Learn &amp; draw">'
    assert extract_course_outline(_page(body, head)) == ("Learn & draw", "Chapter 1\nLesson 1\nLesson 2")


def test_text_cleaning() -> None:
    assert html_to_text("純文字\r\n\r\n 第二行\u200b ") == "純文字\n第二行"
    assert html_to_text("<p>a&nbsp;&nbsp;b</p><script>x()</script><p>c</p>") == "a b\nc"
    long_page = "<h2>課程大綱</h2>" + "".join(f"<p>第 {i} 課 內容說明文字</p>" for i in range(9000))
    syllabus = extract_course_outline(_page(long_page))[1]
    assert MAX_TEXT_CHARS - 40 < len(syllabus) <= MAX_TEXT_CHARS
    assert syllabus.endswith("內容說明文字")  # 截斷時不留半行


# ---- 失敗降級 ----


@pytest.mark.parametrize(
    "html",
    [
        "",
        "不是網頁",
        "<html><body><h1>Just a moment...</h1></body></html>",
        "<div>" * 5000,  # 巢狀過深
        '<script type="application/ld+json">{壞掉的 JSON</script>',
        '<script id="__NEXT_DATA__">[1, null, "x"]</script><p>沒有大綱</p>',
        '<section class="catalog-curriculum"></section>',
        "<h2>課程大綱</h2><p>即將公布</p>",
    ],
)
def test_nothing_found_returns_empty_text(html: str) -> None:
    assert extract_course_outline(html) == ("", "")


@pytest.fixture
def offline(monkeypatch):
    """不連網、不開瀏覽器；`pages` 是靜態網頁內容，`rendered` 是瀏覽器渲染後的內容。"""
    state = {"static": "", "rendered": "", "browser_calls": 0}

    def fetch(_url, **_kwargs):
        if not state["static"]:
            raise URLError("blocked")
        return state["static"].encode(), "utf-8"

    def render(_url, **_kwargs):
        state["browser_calls"] += 1
        return state["rendered"]

    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", fetch)
    monkeypatch.setattr(web_fetcher, "dump_rendered_dom_via_browser", render)
    monkeypatch.setattr(web_fetcher, "capture_webpage_screenshot_bytes", lambda *_a, **_k: b"shot")
    return state


URL = "https://coloso.global/zh-TW/products/illustrator-test-us"


def test_web_info_includes_outline_without_extra_browser_run(offline) -> None:
    title = '<h1 data-testid="intl.product.cover.title">光影課</h1>'
    offline["static"] = _page(title + OLD_LAYOUT, COLOSO_HEAD)
    info = web_fetcher.fetch_course_web_info(URL)
    assert info.title == "光影課" and info.image_bytes == b"shot"
    assert info.syllabus.startswith("第 01 節. OT") and info.description.startswith("一句話介紹")
    assert offline["browser_calls"] == 0


def test_broken_outline_never_affects_title_instructor_and_cover(offline, monkeypatch) -> None:
    offline["static"] = _page('<h1 data-testid="intl.product.cover.title">光影課</h1>' + NEW_LAYOUT)

    def boom(_html):
        raise RecursionError

    monkeypatch.setattr("courseshelf.syllabus._parse", boom)
    info = web_fetcher.fetch_course_web_info(URL)
    assert (info.title, info.image_bytes) == ("光影課", b"shot")
    assert info.instructor and (info.description, info.syllabus) == ("", "")


def test_outline_refetch(offline) -> None:
    offline["static"] = _page(OLD_LAYOUT, COLOSO_HEAD)
    snap = web_fetcher.fetch_course_outline(f" {URL} ")
    assert snap.syllabus.startswith("第 01 節") and snap.source_url == URL and snap.captured_at
    assert offline["browser_calls"] == 0

    # 靜態網頁只有介紹時，改用瀏覽器渲染後的內容找大綱
    offline.update(static=_page("", COLOSO_HEAD), rendered=_page(NEW_LAYOUT))
    snap = web_fetcher.fetch_course_outline(URL)
    assert snap.description == "一句話介紹" and snap.syllabus.startswith("Section 01")

    offline.update(static="", rendered="")
    assert web_fetcher.fetch_course_outline(URL).is_empty
    assert web_fetcher.fetch_course_outline("不是網址").is_empty


def test_module_does_not_touch_network_or_ui() -> None:
    source = (Path(web_fetcher.__file__).parent / "syllabus.py").read_text(encoding="utf-8")
    assert "PySide6" not in source and "urllib" not in source
