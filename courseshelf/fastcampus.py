"""Fast Campus（fastcampus.co.kr）課程頁的資料解析。

課程頁用 Next.js 產生，完整的課程資料就寫在網頁的內嵌程式碼裡，不必登入、也不必開瀏覽器就讀得到。
只處理已經下載好的 HTML，不連網、不碰介面。網站改版而讀不懂時回傳 None，由一般網頁的辨識接手。
"""

from __future__ import annotations

from dataclasses import dataclass
import html
import json
import re
from urllib.parse import urlsplit

HOST = "fastcampus.co.kr"
SITE_NAME = "Fast Campus"

_SPACES_RE = re.compile(r"[\s\x00-\x1f\x7f\u200b-\u200f\u2028\u2029\ufeff]+")
_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)
_ROW_KEY_RE = re.compile(rb"[0-9a-f]*")
_VIDEO_SUFFIXES = (".mp4", ".webm", ".mov")

# 網站沒有固定的講師欄位，名字寫在自由填寫的講師簡介裡，只能從固定的寫法判斷。
# 寧可留空白，也不要把職稱或公司名稱當成名字。
_ROLE = r"(?:강사|작가|선생|교수|감독)"
_NAME = r"[^\s,|/()\[\]<>]{2,20}"
_NAME_WITH_ALIAS = rf"{_NAME}(?:\([^()\s@]{{2,20}}\))?"
_MAX_NAMES = 10
# 多位講師的課程，每個人的簡介前都有一行名字，所以整份簡介都要看
_HEADING_PATTERNS = (
    re.compile(rf"^({_NAME_WITH_ALIAS})\s*{_ROLE}님$"),  # 小明 講師
    re.compile(rf"^({_NAME_WITH_ALIAS})님$"),  # 小明先生
    re.compile(rf"^\[\s*({_NAME})\s*career\s*\]$", re.I),  # [小明 Career]
    re.compile(rf"^({_NAME})\(@[\w.]+\)$"),  # 小明(@帳號)
    re.compile(rf"^네오아카데미 강사 ({_NAME})$"),  # 合作學院的固定寫法
)
# 較寬鬆的寫法只看開頭幾行，以及「프로필（簡介）」的前一行；其他地方多半是經歷
_OPENING_LINES = 3
_OPENING_PATTERNS = (
    re.compile(rf"(?:^|\s)({_NAME_WITH_ALIAS})\s*{_ROLE}님?$"),  # 某某學院 小明 講師
    re.compile(rf"(?:^|\s)({_NAME_WITH_ALIAS})님$"),
    re.compile(rf"(?:강사|일러스트레이터|아티스트),?\s+({_NAME})$"),  # 插畫家 小明
    re.compile(rf"^\[\s*({_NAME})\s*\]$"),
)
_SINGLE_WORD_RE = re.compile(r"[\w.]{2,20}")
_CAREER_LINE_RE = re.compile(r"-|(?:현|전|現|前)\s*[)）]")
_PROFILE_HEADING_RE = re.compile(r"\W*(?:프로필|이력|경력|약력|소개)\W*")
_BLOCK_TITLE_RE = re.compile(r'"title\d?":"((?:[^"\\]|\\.){2,200})"')
_BLOCK_NAME_RE = re.compile(rf"({_NAME_WITH_ALIAS}) {_ROLE}님")
_BYLINE_RE = re.compile(r"\bby\.?\s+([^|:()\[\]]{2,20})$", re.I)
_TITLE_NAME_RE = re.compile(r"(?<!\w)([\w.]{2,20}?)(?:의|와|과|에게)(?=\s)")  # 小明的……
_NOT_NAME_RE = re.compile(
    rf"(?:{_ROLE}|일러스트레이터|아티스트|디자이너|개발자|엔지니어|디렉터|크리에이터|마케터|기획자|연구원|대표|이사|팀장"
    r"|프로필|이력|경력|약력|학력|수상|저서|참여|소개|강의|클래스|커리어|포트폴리오|프로젝트|주요|현직|전문|전담|담당"
    r"|프리랜서|네오아카데미|패스트캠퍼스|우리|모든|프로|최고|일타|스타|초빙|역임|활동|재직|출강|근무|겸임|다수"
    r"|이번|다른|여러|각|본|[\d한두세네]+명의?|\d+인의?"
    r"|profile|career|about|intro|instructor|ceo|pd|director|artist|designer|developer)(?:사항|소개|정보|들)?",
    re.I,
)
# 課名裡常見的普通名詞，後面也會接「作家」「導演」（例如網路漫畫作家）
_COMMON_WORD_RE = re.compile(
    r"웹툰|웹소설|소설|만화|드라마|영화|영상|광고|음악|사진|방송|그림|드로잉|일러스트|미술|디자인|캐릭터|게임"
    r"|애니메이션|애니|유튜브|콘텐츠|브랜드|세상|나만|ai|2d|3d|vfx",
    re.I,
)
# 手工排版的頁面把 # 標籤直接寫在版面的 HTML 裡：<span> #標籤 </span>
_HASHTAG_RE = re.compile(r'>(?:\s|\\[bfnrt])*#((?:[^<>"\\#]|\\.){1,60}?)</')
_HASHTAG_GAP = 600  # 同一排標籤之間只隔著樣式；隔得更遠的是頁面其他地方的文字
_MAX_HASHTAGS = 12
_PERIOD_NOT_SHOWN = "미노출"


@dataclass(frozen=True, slots=True)
class FastCampusCourse:
    title: str
    instructor: str
    tags: tuple[str, ...]
    price: float | None
    currency: str
    cover_urls: tuple[str, ...]  # 依優先順序：橫幅大圖、卡片圖、手機版橫幅
    has_captions: bool | None
    has_assets: bool
    intro: tuple[str, ...]  # 期限與 # 標籤、簡短說明、課程目標與重點、講師簡介，都是網站上的原文
    outline: str


def is_fastcampus_url(url: str) -> bool:
    try:
        host = urlsplit(url.strip()).hostname or ""
    except ValueError:
        return False
    return host.lower().removeprefix("www.") == HOST


def is_list_url(url: str) -> bool:
    """課程分類頁：一頁列出很多門課，不是單一課程。"""
    return is_fastcampus_url(url) and urlsplit(url.strip()).path.lower().startswith("/category_")


def parse_course_page(html_text: str) -> FastCampusCourse | None:
    """讀出課程頁裡的課程資料；不是課程頁或格式改變時回傳 None。"""
    if "getPublicCourseById" not in html_text:
        return None
    try:
        flight = "".join(json.loads(literal) for literal in _CHUNK_RE.findall(html_text))
        queries = _queries(flight)
        course = queries.get("getPublicCourseById")
        title = _one_line(course.get("publicTitle")) if isinstance(course, dict) else ""
        if not title:
            return None
        texts = _long_texts(flight)
        detail = queries.get("getCourseDetailById")
        detail = detail if isinstance(detail, dict) else {}
        intro = [_text(course, f"public{part}Description", texts) for part in ("", "Class", "Teacher")]
        products = queries.get("getCourseProducts")
        price, currency = _lowest_price(products)
        captions = detail.get("caption")
        return FastCampusCourse(
            title=title,
            instructor=", ".join(_instructors(intro[-1], flight, title)),
            tags=tuple(
                name
                for key in ("category", "subCategory")
                if isinstance(course.get(key), dict) and (name := _one_line(course[key].get("title")))
            ),
            price=price,
            currency=currency,
            cover_urls=_covers(course),
            has_captions=captions if isinstance(captions, bool) else None,
            has_assets=detail.get("courseAssets") is True,
            intro=tuple(filter(None, [_headline(course, detail, products, flight), *intro])),
            outline="\n\n".join("\n".join(_outline([part])) for part in _dicts(detail.get("curriculum"))),
        )
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        return None


# ----------------------------------------------------------------------
# Next.js 的內嵌資料
# ----------------------------------------------------------------------


def _queries(flight: str) -> dict[str, object]:
    """網頁把每次查詢的結果存成 {queryKey: [類別, 名稱, 參數], state: {data}}，整理成 名稱 → 資料。"""
    found: dict[str, object] = {}
    decoder = json.JSONDecoder()
    for match in re.finditer(r'"queries":(?=\[)', flight):
        try:
            queries, _ = decoder.raw_decode(flight, match.end())
        except ValueError:
            continue
        for query in _dicts(queries):
            key, state = query.get("queryKey"), query.get("state")
            data = state.get("data") if isinstance(state, dict) else None
            # 同一筆資料重複出現時，後面只留一個指回前面的文字代號
            if isinstance(key, list) and len(key) > 1 and isinstance(key[1], str) and isinstance(data, (dict, list)):
                found.setdefault(key[1], data)
    return found


def _long_texts(flight: str) -> dict[str, str]:
    """較長的文字另外存成一列 `代號:T長度,內容`，原本的位置只寫 `$代號`。長度以位元組計算。"""
    raw = flight.encode("utf-8", "surrogatepass")
    texts: dict[str, str] = {}
    pos = 0
    while (colon := raw.find(b":", pos)) >= 0:
        key = raw[pos:colon]
        if _ROW_KEY_RE.fullmatch(key) and raw[colon + 1 : colon + 2] == b"T":
            comma = raw.index(b",", colon)
            end = comma + 1 + int(raw[colon + 2 : comma], 16)
            texts[key.decode("ascii")] = raw[comma + 1 : end].decode("utf-8", "replace")
            pos = end
            continue
        newline = raw.find(b"\n", pos)
        if newline < 0:
            break
        pos = newline + 1
    return texts


def _dicts(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _one_line(value: object) -> str:
    return _SPACES_RE.sub(" ", value).strip() if isinstance(value, str) else ""


def _text(course: dict, key: str, texts: dict[str, str]) -> str:
    value = course.get(key)
    if not isinstance(value, str):
        return ""
    if re.fullmatch(r"\$[0-9a-f]+", value):
        value = texts.get(value[1:], "")
    return value.replace("\u2028", "\n").replace("\u2029", "\n").strip()


# ----------------------------------------------------------------------
# 各個欄位
# ----------------------------------------------------------------------


def _lowest_price(products: object) -> tuple[float | None, str]:
    """同一門課常有好幾種方案，和網頁一樣取目前買得到的最低價。"""
    offers = [
        (float(item["salePrice"]), _one_line(item.get("currency")).upper() or "KRW")
        for item in _dicts(products)
        if item.get("isPurchasable") is not False
        and isinstance(item.get("salePrice"), (int, float))
        and item["salePrice"] > 0
    ]
    return min(offers) if offers else (None, "")


def _covers(course: dict) -> tuple[str, ...]:
    urls = (course.get(key) for key in ("desktopCoverAsset", "desktopCardAsset", "mobileCoverAsset"))
    return tuple(
        url
        for url in urls
        if isinstance(url, str)
        and url.startswith("https://")
        and not urlsplit(url).path.lower().endswith(_VIDEO_SUFFIXES)  # 有些課的橫幅是影片
    )


def _headline(course: dict, detail: dict, products: object, flight: str) -> str:
    """課名下方的兩行：「觀看期限 · 時數 · 程度」與 # 標籤。

    大多數頁面由網站自動排版，畫面上的文字就是這些欄位。手工排版的頁面，時數與程度的欄位常和頁面上寫的不同，
    所以時數改用影片總長，程度不填，標籤從頁面上讀。
    """
    extras = next((item.get("extras") for item in _dicts(products)), None)  # 和網頁一樣看第一個方案
    period = _one_line(extras.get("publicPeriodCard")) if isinstance(extras, dict) else ""
    facts = [period if period != _PERIOD_NOT_SHOWN else ""]
    seconds = detail.get("totalContentsPlayTime")
    minutes = int(seconds // 60) if isinstance(seconds, (int, float)) else 0
    if course.get("pageTemplate") == "AutoCourse":
        if running := re.match(r"(\d+):(\d+)", _one_line(course.get("runningTime"))):
            minutes = int(running[1]) * 60 + int(running[2])
        facts += [_about(minutes), _one_line(course.get("qualification"))]
        keywords = (item for item in _dicts(course.get("keywords")) if item.get("displayStatus") == "DISPLAY")
        tags = [_one_line(item.get("name")) for item in keywords]
    else:
        facts.append(_about(minutes + 30 if minutes >= 60 else minutes))  # 四捨五入到小時
        tags = _printed_hashtags(flight)
    tags = list(filter(None, dict.fromkeys(tags)))[:_MAX_HASHTAGS]
    return "\n".join(filter(None, [" · ".join(filter(None, facts)), " ".join(f"#{tag}" for tag in tags)]))


def _about(minutes: int) -> str:
    """網站的寫法：大約幾小時，不到一小時寫分鐘。"""
    if minutes >= 60:
        return f"약 {minutes // 60}시간"
    return f"약 {minutes}분" if minutes > 0 else ""


def _printed_hashtags(flight: str) -> list[str]:
    """只取最前面連在一起的那一排。"""
    tags: list[str] = []
    end = 0
    for match in _HASHTAG_RE.finditer(flight):
        if tags and match.start() - end > _HASHTAG_GAP:
            break
        try:
            tag = _one_line(html.unescape(json.loads(f'"{match[1]}"')))
        except ValueError:
            continue
        if re.search(r"[^\W\d_]", tag):  # 「#1」這類編號不是標籤
            tags.append(tag)
            end = match.end()
    return tags


def _outline(items: list[dict], depth: int = 0) -> list[str]:
    """部 → 章 → 影片，附上片長，方便和下載的檔案核對。"""
    lines: list[str] = []
    for item in items:
        title = _one_line(item.get("title"))
        if title:
            length = _one_line(item.get("time"))
            length = re.sub(r"^0(?=\d)", "", re.sub(r"^00:", "", length)) if re.fullmatch(r"\d+:\d\d:\d\d", length) else ""
            lines.append("  " * depth + title + (f" ({length})" if length and length != "0:00" else ""))
        if depth < 6:
            lines += _outline(_dicts(item.get("child")), depth + (1 if title else 0))
    return lines


def _instructors(profile: str, flight: str, title: str) -> list[str]:
    found: list[str] = []

    def add(name: str) -> None:
        name = name.strip(" .,:-–—·")
        if len(name) < 2 or _NOT_NAME_RE.fullmatch(name):
            return
        # 簡介和課名的大小寫常不一樣，以課名為準
        at = title.lower().find(name.lower())
        name = title[at : at + len(name)] if at >= 0 else name
        if all(name.lower() not in other.lower() for other in found):
            found.append(name)

    lines = [line for line in map(_one_line, profile.splitlines()) if line]
    for number, (line, following) in enumerate(zip(lines, [*lines[1:], ""])):
        if _CAREER_LINE_RE.match(line):  # 條列的經歷，不是名字
            continue
        line = re.split(r"\s*[|｜]\s*", re.sub(r"^[^\w\[]+", "", line))[0]
        opening = number < _OPENING_LINES or _PROFILE_HEADING_RE.fullmatch(following)
        patterns = _HEADING_PATTERNS + (_OPENING_PATTERNS if opening else ())
        match = next((m for pattern in patterns if (m := pattern.search(line))), None)
        if match:
            add(match.group(1))
        elif number == 0 and _SINGLE_WORD_RE.fullmatch(line):
            add(line)

    for literal in _BLOCK_TITLE_RE.findall(flight):  # 頁面上的講師區塊：「小明 講師」
        try:
            text = _one_line(html.unescape(re.sub(r"<[^>]+>", " ", json.loads(f'"{literal}"'))))
        except ValueError:
            continue
        block = _BLOCK_NAME_RE.fullmatch(text)
        if block:
            add(block.group(1))

    if not found and (byline := _BYLINE_RE.search(title)):
        add(byline.group(1))
    if not found:  # 課名寫「小明的……」，而且內文也稱他為講師或作家，才算數
        for name in _TITLE_NAME_RE.findall(title):
            if not _COMMON_WORD_RE.fullmatch(name) and re.search(rf"(?<!\w){re.escape(name)}\s?{_ROLE}", flight):
                add(name)
    return found[:_MAX_NAMES]
