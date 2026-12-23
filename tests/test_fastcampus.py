"""Fast Campus 課程網址的自動辨識。網頁都是仿照網站格式自己編的，不連網，也不使用真實課程的內容。"""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image, features
from PySide6.QtGui import QImage
import pytest

from courseshelf import fastcampus, web_fetcher
from courseshelf.i18n import S, set_language
from courseshelf.models import SubtitleType, WebPageMetadata
from courseshelf.syllabus import extract_course_outline
from courseshelf.ui.course_form_dialog import CourseFormDialog
from courseshelf.url_parser import extract_site_label, normalize_url_for_compare

URL = "https://fastcampus.co.kr/dgn_online_sample"
LIST_URL = "https://fastcampus.co.kr/category_online_drawing?sort=RECENT"
CDN = "https://cdn.example.com/"

COURSE = {
    "publicTitle": "홍길동의  빛과 색 드로잉",
    "publicDescription": "빛을 그리는 법을 배웁니다.",
    "publicClassDescription": "수업 목표\n- 색을 고르는 <b>기준</b>\n\n강의 요약\n- 실습 12가지",
    "publicTeacherDescription": "홍길동 강사님\n현) 예시 스튜디오 대표",
    "category": {"title": "디자인"},
    "subCategory": {"title": "드로잉/일러스트"},
    "desktopCoverAsset": CDN + "banner.webp",
    "desktopCardAsset": CDN + "card.png",
    "mobileCoverAsset": None,
}
DETAIL = {
    "caption": True,
    "courseAssets": True,
    "curriculum": [
        {
            "type": "PART",
            "title": "Part 1. 기초",
            "time": "01:02:03",
            "child": [
                {
                    "type": "CHAPTER",
                    "title": "Ch 1. 빛",
                    "time": "00:12:34",
                    "child": [
                        {"type": "CLIP", "title": "01. 소개", "time": "00:04:05", "child": []},
                        {"type": "CLIP", "title": "02. 준비물", "time": "00:00:00"},
                    ],
                }
            ],
        },
        {"type": "CHAPTER", "title": "부록", "time": None, "child": [{"type": "CLIP", "title": "브러시 받기"}]},
    ],
}
PRODUCTS = [
    {"currency": "KRW", "listPrice": 500000, "salePrice": 260000, "isPurchasable": True},
    {"currency": "KRW", "listPrice": 500000, "salePrice": 210000, "isPurchasable": True},
    {"currency": "KRW", "listPrice": 500000, "salePrice": 99000, "isPurchasable": False},
]


def _query(name: str, data: object) -> dict:
    return {"queryKey": ["course", name, {"id": 1}], "state": {"data": data}}


def _page(course=None, *, detail=DETAIL, products=PRODUCTS, blocks=(), head="", long_texts=True, chunk=97) -> str:
    """仿照網站：資料拆成很多段寫在內嵌程式碼裡，長文字另外存放，重複的資料只留代號。"""
    course = COURSE | (course or {})
    texts = ""
    if long_texts:
        for number, key in enumerate(("publicClassDescription", "publicTeacherDescription"), 0x3D):
            if course[key]:
                texts += f"{number:x}:T{len(course[key].encode()):x},{course[key]}"
                course[key] = f"${number:x}"
    first = [_query("getPublicCourseById", "$5:2:props:state"), _query("getNotice", None), "unexpected"]
    second = [
        _query("getPublicCourseById", course),
        _query("getCourseDetailById", detail),
        _query("getCourseProducts", products),
    ]
    rows = [
        '1:"$Sreact.fragment"\n',
        texts,
        f'5:["$","div",null,{json.dumps({"state": {"queries": first}})}]\n',
        f'6:["$","div",null,{json.dumps({"state": {"mutations": [], "queries": second}}, ensure_ascii=False)}]\n',
        *(f"7:{json.dumps({'title1': block}, ensure_ascii=False, separators=(',', ':'))}\n" for block in blocks),
    ]
    flight = "".join(rows).replace('"queries": ', '"queries":')
    chunks = [flight[i : i + chunk] for i in range(0, len(flight), chunk)]
    scripts = "".join(f"<script>self.__next_f.push([1,{json.dumps(c, ensure_ascii=False)}])</script>" for c in chunks)
    return f"<html><head>{head}</head><body>{scripts}</body></html>"


SHARE = '<meta property="og:title" content="짧은 제목"><meta property="og:image" content="https://cdn.example.com/share.png">'


# ----------------------------------------------------------------------
# 網址
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "label"),
    [
        (URL, "Fast Campus"),
        ("http://www.FastCampus.co.kr/dgn_online_sample?utm_source=x#top", "Fast Campus"),
        ("fastcampus.co.kr/dgn_online_sample", "Fast Campus"),
        ("https://fastcampus.co.kr.example.com/dgn_online_sample", "fastcampus.co.kr.example.com"),
        ("https://notfastcampus.co.kr/dgn_online_sample", "notfastcampus.co.kr"),
    ],
)
def test_site_name(url, label) -> None:
    assert extract_site_label(url) == label


def test_only_category_pages_count_as_lists() -> None:
    assert fastcampus.is_list_url(LIST_URL) and fastcampus.is_list_url("https://www.fastcampus.co.kr/category_online_ai/")
    assert not fastcampus.is_list_url(URL)
    assert not fastcampus.is_list_url("https://example.com/category_online_drawing")
    assert not fastcampus.is_fastcampus_url("https://[broken")


def test_tracking_parameters_do_not_hide_duplicates() -> None:
    assert normalize_url_for_compare(URL + "/?utm_source=ad&gclid=1#review") == normalize_url_for_compare(URL)


# ----------------------------------------------------------------------
# 課程資料
# ----------------------------------------------------------------------


@pytest.mark.parametrize("long_texts", [True, False])
def test_course_page(long_texts) -> None:
    course = fastcampus.parse_course_page(_page(long_texts=long_texts))
    assert course.title == "홍길동의 빛과 색 드로잉" and course.instructor == "홍길동"
    assert course.tags == ("디자인", "드로잉/일러스트")
    assert (course.price, course.currency) == (210000.0, "KRW")  # 買得到的方案裡最便宜的
    assert course.has_captions is True and course.has_assets is True
    assert course.cover_urls == (CDN + "banner.webp", CDN + "card.png")
    assert course.intro == tuple(COURSE[f"public{part}Description"] for part in ("", "Class", "Teacher"))
    assert course.outline.splitlines() == [
        "Part 1. 기초 (1:02:03)",
        "  Ch 1. 빛 (12:34)",
        "    01. 소개 (4:05)",
        "    02. 준비물",
        "",
        "부록",
        "  브러시 받기",
    ]


def test_missing_details_stay_empty() -> None:
    course = fastcampus.parse_course_page(
        _page(
            {
                "publicClassDescription": None,
                "publicTeacherDescription": None,
                "category": None,
                "subCategory": None,
                "publicTitle": "색채 입문",
                "desktopCoverAsset": CDN + "intro.webm",  # 有些課的橫幅是影片
                "desktopCardAsset": None,
                "mobileCoverAsset": CDN + "mobile.png",
            },
            detail="$7:1",
            products=[{"salePrice": 0}, {"salePrice": None}, "x"],
        )
    )
    assert course.instructor == "" and course.tags == () and course.outline == ""
    assert course.price is None and course.currency == ""
    assert course.has_captions is None and course.has_assets is False
    assert course.cover_urls == (CDN + "mobile.png",)


@pytest.mark.parametrize(
    "page",
    [
        "",
        "<html><body>getPublicCourseById</body></html>",
        '<script>self.__next_f.push([1,"getPublicCourseById \\"queries\\":[{]"])</script>',
        '<script>self.__next_f.push([1,"9:T7fffffff,getPublicCourseById"])</script>',
        _page({"publicTitle": None}),
        _page({"publicTitle": ["제목"]}),
        _page(chunk=10**6).replace("queryKey", "key"),
        _page(chunk=10**6).replace("getPublicCourseById", "getCourse"),
    ],
)
def test_changed_page_format_is_left_to_the_general_reader(page) -> None:
    assert fastcampus.parse_course_page(page) is None


@pytest.mark.parametrize(
    "field",
    ["detail", "products", "category", "publicTeacherDescription", "desktopCoverAsset", "keywords", "runningTime", "qualification"],
)
@pytest.mark.parametrize("value", [None, 7, "글", ["글"], [{"title": 3, "child": 5, "extras": 1}], {"title": {}}])
def test_unexpected_values_never_break_the_title(field, value) -> None:
    course = {"pageTemplate": "AutoCourse", field: value}
    page = _page(**{field: value}) if field in ("detail", "products") else _page(course, long_texts=False)
    assert fastcampus.parse_course_page(page).title == "홍길동의 빛과 색 드로잉"


# ----------------------------------------------------------------------
# 課程介紹開頭的兩行：期限 · 時數 · 程度，以及 # 標籤
# ----------------------------------------------------------------------

LIFETIME = [{"salePrice": 210000, "extras": {"publicPeriodCard": "평생소장 "}}]
FACTS = {
    "pageTemplate": "AutoCourse",
    "totalClassHours": 16,
    "runningTime": "15:59",
    "qualification": "사전지식 필요",
    "keywords": [
        {"name": "빛", "displayStatus": "DISPLAY"},
        {"name": "검색용", "displayStatus": "HIDDEN"},
        {"name": "색 이론", "displayStatus": "DISPLAY"},
        {"name": "빛", "displayStatus": "DISPLAY"},
    ],
}


def _headline(course=None, **parts) -> str:
    """課程介紹裡，網站原本的說明之前的文字。"""
    intro, _ = extract_course_outline(_page(course, **parts), URL)
    head, found, _ = intro.partition(COURSE["publicDescription"])
    assert found
    return head


def test_introduction_starts_with_what_the_page_shows_under_the_title() -> None:
    assert _headline(FACTS, products=LIFETIME) == "평생소장 · 약 15시간 · 사전지식 필요\n#빛 #색 이론\n\n"
    course = fastcampus.parse_course_page(_page(FACTS, products=LIFETIME))
    assert course.tags == ("디자인", "드로잉/일러스트")  # 只放進介紹，不加進分類標籤


def test_period_follows_the_first_offer_like_the_page() -> None:
    hidden = {"salePrice": 300000, "extras": {"publicPeriodCard": "미노출"}}
    assert _headline(FACTS | {"keywords": None}, products=[hidden, *LIFETIME]) == "약 15시간 · 사전지식 필요\n\n"


@pytest.mark.parametrize(
    ("template", "running", "seconds", "shown"),
    [
        ("AutoCourse", "10:0", 90_000, "약 10시간"),  # 還沒全部上架的課，影片總長比較短，以網頁為準
        ("AutoCourse", "0:45", None, "약 45분"),
        ("AutoCourse", "0:0", None, ""),
        ("AutoCourse", None, 5400, "약 1시간"),
        ("Composer", "18:5", 31_752, "약 9시간"),  # 手工排版的頁面，欄位常和實際不同
        ("Composer", "18:5", 1500, "약 25분"),
        ("Composer", "18:5", None, ""),
    ],
)
def test_course_length(template, running, seconds, shown) -> None:
    course = {"pageTemplate": template, "runningTime": running}
    assert _headline(course, detail=DETAIL | {"totalContentsPlayTime": seconds}).strip() == shown


def test_hand_made_pages_use_the_printed_hashtags() -> None:
    """手工排版的頁面：程度的欄位不可靠，標籤寫在版面裡。"""
    tag = '<span class="tag" style="color: #fff">\n {} </span>\n'
    top = "".join(map(tag.format, ("#\b캐릭터 투시", "#선 &amp; 색", "#캐릭터 투시")))
    below = "<p>" + "설명 " * 300 + "</p>" + tag.format("#아래쪽")
    course = FACTS | {"pageTemplate": "Composer"}
    page = {"products": LIFETIME, "detail": DETAIL | {"totalContentsPlayTime": 104_700}}
    assert _headline(course, blocks=[tag.format("#1"), top + below], **page) == "평생소장 · 약 29시간\n#캐릭터 투시 #선 & 색\n\n"
    assert _headline(course, **page) == "평생소장 · 약 29시간\n\n"
    # 自動排版的頁面只用欄位，不從版面上找
    assert "캐릭터 투시" not in _headline(FACTS, blocks=[top], **page)


def test_introduction_is_unchanged_when_nothing_is_shown() -> None:
    assert _headline() == "" and _headline({"pageTemplate": "AutoCourse"}) == ""


# ----------------------------------------------------------------------
# 講師：網站沒有固定欄位，只認得固定的寫法
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("profile", "names"),
    [
        ("김예시 강사님\n현) 예시 대표", "김예시"),
        ("▶ 김예시 작가님 | 일러스트레이터", "김예시"),
        ("예시아카데미 김예시 강사", "김예시"),
        ("AI 아티스트, 김예시", "김예시"),
        ("견본(Sample)님\n전) 다른 강사", "견본(Sample)"),
        ("Sample.J", "Sample.J"),
        ("[김예시]\n▶ 프로필\n네오아카데미 대표 강사\n경력\n기타\n[이견본]\n▶ 프로필\n네오아카데미 강사", "김예시, 이견본"),
        ("[김예시 Career]\n현) 대표\n연출\n[Project]\n작품\n[이견본 Career]", "김예시, 이견본"),
        ("김예시(@sample)\n이견본(@sample.2)", "김예시, 이견본"),
        ("네오아카데미 강사 김예시\n- 전시\n- 참여\n- 작업\n네오아카데미 강사 이견본\n네오아카데미 강사 활동", "김예시, 이견본"),
        ("김예시 강사님\n- 전시\n- 참여\n- 작업\n이견본 강사님\n김예시 강사님", "김예시, 이견본"),
        # 認不出名字時留空白，不拿職稱、公司或經歷充數
        ("프로필:\n일러스트레이터\n참여작품 :", ""),
        ("- 現 방송국 PD\n<수상 내역>\n우수상", ""),
        ("[이력]\n전) 회사 대표\n대표 강사", ""),
        ("SAMPLE STUDIO CEO & DIRECTOR\nDIRECTOR", ""),
        ("현) 강사 역임\n예시대학교 강사 역임", ""),
        ("", ""),
    ],
)
def test_instructor_names(profile, names) -> None:
    page = _page({"publicTitle": "색채 입문", "publicTeacherDescription": profile})
    assert fastcampus.parse_course_page(page).instructor == names


def test_instructor_from_page_sections_and_title() -> None:
    def name(title: str, *blocks: str) -> str:
        page = _page({"publicTitle": title, "publicTeacherDescription": ""}, blocks=blocks)
        return fastcampus.parse_course_page(page).instructor

    assert name("색채 입문", '<p style="color:#fff">김예시&nbsp;강사님</p>', "우리 강사님", "강사님 이력") == "김예시"
    assert name("인물 드로잉의 모든 것 by Sample Kim") == "Sample Kim"
    # 課名寫「某某的……」時，要內文也稱他為講師或作家才算；普通名詞不算
    assert name("김예시의 색채 입문", "전시로 만난 김예시 작가의 색") == "김예시"
    assert name("김예시의 색채 입문", "색을 배웁니다") == ""
    assert name("웹툰의 모든 것", "웹툰 작가 데뷔") == ""


def test_instructor_uses_the_spelling_in_the_title() -> None:
    page = _page({"publicTitle": "SAMPLE의 색채 입문", "publicTeacherDescription": "sample 작가님"})
    assert fastcampus.parse_course_page(page).instructor == "SAMPLE"


# ----------------------------------------------------------------------
# 接到程式原本的流程
# ----------------------------------------------------------------------


def test_metadata_prefers_course_data_over_share_tags() -> None:
    meta = web_fetcher.parse_html_metadata(_page(head=SHARE), URL)
    assert meta["title"] == "홍길동의 빛과 색 드로잉" and meta["instructor"] == "홍길동"
    assert (meta["price_amount"], meta["price_currency"]) == (210000.0, "KRW")
    assert meta["tags"] == ("디자인", "드로잉/일러스트")
    assert meta["subtitle_type"] == SubtitleType.FOREIGN.value and meta["has_assets"] is True
    assert meta["image_url"] == CDN + "banner.webp"
    assert meta["cover_urls"] == (CDN + "banner.webp", CDN + "card.png", CDN + "share.png")

    no_captions = web_fetcher.parse_html_metadata(_page(detail={"caption": False}), URL)
    assert no_captions["subtitle_type"] == SubtitleType.NONE.value and no_captions["has_assets"] is None

    # 其他網站就算有同樣格式的資料，也維持原本的辨識方式
    other = web_fetcher.parse_html_metadata(_page(head=SHARE), "https://example.com/dgn_online_sample")
    assert other["cover_urls"] == (CDN + "share.png",) and other["price_amount"] is None and other["tags"] == ()


def test_outline_keeps_paragraphs_and_falls_back_to_the_page() -> None:
    description, syllabus = extract_course_outline(_page(head=SHARE), URL)
    assert description == (
        "빛을 그리는 법을 배웁니다.\n\n수업 목표\n- 색을 고르는 기준\n\n강의 요약\n- 실습 12가지\n\n홍길동 강사님\n현) 예시 스튜디오 대표"
    )
    assert syllabus.startswith("Part 1. 기초 (1:02:03)\n  Ch 1. 빛")

    # 有些課沒有章節資料，改用網頁裡的結構化資料
    parts = json.dumps({"@type": "Course", "name": "x", "hasPart": [{"name": f"{n}강"} for n in (1, 2, 3)]}, ensure_ascii=False)
    page = _page(detail={"curriculum": []}, head=f'<script type="application/ld+json">{parts}</script>')
    assert extract_course_outline(page, URL) == (description, "1강\n2강\n3강")


@pytest.fixture
def site(monkeypatch):
    """模擬網站：`page` 是網頁內容，`images` 是圖片網址與大小；記錄實際下載了哪些網址。"""

    class Site:
        page = _page(head=SHARE)
        images = {"banner.webp": (1440, 520), "card.png": (800, 600), "share.png": (1200, 630)}
        opened: list[str] = []
        screenshots = 0

    Site.opened = []

    def fetch(url, **_kwargs):
        Site.opened.append(url.removeprefix(CDN))
        if not url.startswith(CDN):
            return Site.page.encode(), "utf-8"
        size = Site.images.get(url.removeprefix(CDN))
        if size is None:
            raise OSError
        out = io.BytesIO()
        Image.new("RGB", size, "navy").save(out, format="PNG")
        return out.getvalue(), "utf-8"

    def screenshot(*_args, **_kwargs):
        Site.screenshots += 1
        return b"shot"

    def no_browser(*_args, **_kwargs):
        raise AssertionError("內容都在靜態網頁裡，不必開瀏覽器")

    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", fetch)
    monkeypatch.setattr(web_fetcher, "capture_webpage_screenshot_bytes", screenshot)
    monkeypatch.setattr(web_fetcher, "dump_rendered_dom_via_browser", no_browser)
    return Site


def _width(raw: bytes) -> int:
    with Image.open(io.BytesIO(raw)) as img:
        return img.width


def test_cover_is_the_banner(site) -> None:
    info = web_fetcher.fetch_course_web_info(f" {URL} ")
    assert info.title == "홍길동의 빛과 색 드로잉" and info.syllabus.startswith("Part 1.")
    assert _width(info.image_bytes) == 1440 and info.image_source == "og_image"
    assert site.opened == [URL, "banner.webp"] and site.screenshots == 0


@pytest.mark.parametrize(
    ("images", "width"),
    [
        ({"card.png": (800, 600), "share.png": (1200, 630)}, 800),  # 橫幅下載不到就用卡片圖
        ({"card.png": (400, 300), "share.png": (1200, 630)}, 1200),  # 卡片圖太小，改用分享圖
        ({"card.png": (600, 450), "share.png": (400, 210)}, 600),  # 都不大時用最寬的
    ],
)
def test_smaller_covers_are_used_only_when_needed(site, images, width) -> None:
    site.images = images
    assert _width(web_fetcher.fetch_course_web_info(URL).image_bytes) == width


def test_screenshot_when_no_cover_works_or_when_asked(site) -> None:
    site.images = {}
    assert web_fetcher.fetch_course_web_info(URL).image_source == "screenshot"
    site.opened.clear()
    info = web_fetcher.fetch_course_web_info(URL, force_screenshot=True)
    assert info.image_bytes == b"shot" and info.instructor == "홍길동" and site.opened == [URL]


def test_list_page_is_not_read_as_a_course(site) -> None:
    info = web_fetcher.fetch_course_web_info(LIST_URL)
    assert info.is_list_page and not info.title and info.image_bytes is None and site.opened == []


def test_outline_refetch_never_opens_a_browser(site) -> None:
    snap = web_fetcher.fetch_course_outline(URL)
    assert snap.syllabus.startswith("Part 1.") and snap.source_url == URL
    site.page = _page(detail={"curriculum": []})
    assert web_fetcher.fetch_course_outline(URL).syllabus == ""


# ----------------------------------------------------------------------
# 圖片格式
# ----------------------------------------------------------------------


@pytest.mark.skipif(not features.check("avif"), reason="這個版本的 Pillow 讀不了 AVIF")
def test_avif_cover_is_converted_so_it_can_be_shown_and_saved(qapp, image_store, monkeypatch) -> None:
    out = io.BytesIO()
    Image.new("RGB", (800, 300), "teal").save(out, format="AVIF")
    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", lambda *_a, **_k: (out.getvalue(), "utf-8"))
    raw = web_fetcher.download_valid_image_bytes(CDN + "banner.avif")
    assert not QImage.fromData(raw).isNull()
    assert image_store.save_image_from_bytes(raw).endswith(".webp")


def test_transparent_unsupported_image_keeps_its_transparency(monkeypatch) -> None:
    out = io.BytesIO()
    Image.new("RGBA", (300, 200), (10, 20, 30, 0)).save(out, format="TIFF")
    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", lambda *_a, **_k: (out.getvalue(), "utf-8"))
    with Image.open(io.BytesIO(web_fetcher.download_valid_image_bytes(CDN + "a.tiff"))) as img:
        assert img.format == "WEBP" and img.convert("RGBA").getpixel((5, 5))[3] == 0


def test_partly_downloaded_image_is_rejected(monkeypatch) -> None:
    out = io.BytesIO()
    Image.effect_noise((400, 300), 90).save(out, format="PNG")
    monkeypatch.setattr(web_fetcher, "_MAX_IMAGE_BYTES", 5000)
    monkeypatch.setattr(web_fetcher, "_fetch_url_bytes", lambda *_a, max_bytes, **_k: (out.getvalue()[:max_bytes], ""))
    assert web_fetcher.download_valid_image_bytes(CDN + "huge.png") is None


# ----------------------------------------------------------------------
# 新增課程視窗
# ----------------------------------------------------------------------


@pytest.mark.parametrize("language", ["zh_TW", "zh_CN", "en"])
def test_form_explains_that_a_list_page_was_pasted(qapp, db, image_store, language) -> None:
    set_language(language)
    try:
        form = CourseFormDialog(db, image_store, auto_fetch_web=False)
        form.url_edit.setText(LIST_URL)
        assert form.url_info_label.text() == S.url_recognized_site_only.format(site="Fast Campus")
        form._on_web_fetch_finished(form._active_fetch_id, False, WebPageMetadata(url=LIST_URL, is_list_page=True))
        assert S.web_fetch_list_page in form.url_info_label.text() and form.title_edit.text() == ""
        form.done(0)
    finally:
        set_language("zh_TW")


def test_reader_does_not_touch_network_or_ui() -> None:
    source = Path(fastcampus.__file__).read_text(encoding="utf-8")
    assert "PySide6" not in source and "urlopen" not in source and "i18n" not in source
