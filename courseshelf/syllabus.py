"""從課程網頁擷取「課程介紹」與「章節大綱」的純文字快照。

只處理已經下載好的 HTML，不連網、不碰介面。依可靠程度嘗試：
1. Coloso 新舊兩種課程頁版面（Fast Campus 依網址另外處理，見 `fastcampus.py`）
2. JSON-LD 的 Course 結構化資料
3. Next.js 的 __NEXT_DATA__
4. 頁面上名稱或標題像「課程大綱」「Curriculum」的區塊
5. 介紹最後退回 OpenGraph／meta description
"""

from __future__ import annotations

from html.parser import HTMLParser
import json
import re
from typing import Iterator

from courseshelf import fastcampus

MAX_TEXT_CHARS = 60_000  # 單一欄位上限；一般課程大綱約數千字
_MIN_OUTLINE_LINES = 3  # 少於這個行數多半只是標題或連結，不當成大綱

_VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
# 內容不是給人讀的，或是影片播放器的替代文字
_DROP_TAGS = frozenset("script style svg noscript template video audio iframe object select textarea".split())
# 導覽、頁尾與表單
_CHROME_TAGS = frozenset("nav footer aside form dialog".split())
_CHROME_ROLES = frozenset("navigation banner contentinfo dialog search complementary".split())
_CHROME_CLASS_RE = re.compile(
    r"cookie|breadcrumb|modal|popup|log-?in|sign-?(?:in|up)|navbar|site-(?:header|footer)|share-|social|recommend|related",
    re.I,
)
_BLOCK_TAGS = frozenset(
    "address article blockquote button dd details div dl dt fieldset figure figcaption h1 h2 h3 h4 h5 h6 "
    "header hr li main ol p pre section summary table tbody td th thead tr ul".split()
)
_NOISE_LINES = frozenset(
    s.casefold()
    for s in (
        "Previous", "Next", "Pause", "Play", "Prev", "Share", "Login", "Log in", "Sign in", "Sign up", "Register",
        "Show more", "Show less", "See more", "Read more", "View more", "Expand all", "Collapse all", "Preview",
        "Add to cart", "Buy now", "Enroll now", "Close", "Menu", "Back to top",
        "登入", "註冊", "登入／註冊", "登入/註冊", "分享", "關閉", "選單", "上一頁", "下一頁", "上一個", "下一個",
        "展開", "收合", "展開全部", "全部展開", "收合全部", "顯示更多", "查看更多", "看更多", "閱讀更多", "試看", "預覽",
        "加入購物車", "立即購買", "立即報名", "回到頂端",
        "登录", "注册", "关闭", "加入购物车", "立即购买", "查看更多内容",
        "로그인", "회원가입", "더보기", "ログイン", "もっと見る",
    )
)

_OUTLINE_CLASS_RE = re.compile(
    r"curriculum|syllabus|course-?(?:outline|content)|lesson-?list|chapter-?list|table-of-contents", re.I
)
_OUTLINE_HEADING_RE = re.compile(
    r"^(?:(?:課程|章節|教學|详细|詳細|课程|章节)?(?:大綱|大纲|目錄|目录|課表|课表|章節|章节)(?:目錄|目录|列表|內容|内容)?"
    r"|課程內容|课程内容|課程單元|课程安排|課程安排"
    r"|(?:course |class )?(?:curriculum|syllabus|outline|contents?)|what you(?:'|’)ll learn in each lesson"
    r"|커리큘럼|강의 목차|カリキュラム|講座内容|目次)$",
    re.I,
)
_INTRO_HEADING_RE = re.compile(
    r"^(?:(?:課程|课程)(?:介紹|簡介|說明|特色|介绍|简介|说明)|關於(?:這門|這堂|本)?課程|关于(?:这门|本)?课程"
    r"|about (?:this |the )?(?:course|class)|(?:course|class) (?:description|overview|introduction)|description|overview"
    r"|강의 소개|클래스 소개|コース紹介|講座紹介|コースの説明)$",
    re.I,
)


# ----------------------------------------------------------------------
# HTML → 簡單的節點樹
# ----------------------------------------------------------------------


class _Node:
    __slots__ = ("tag", "attrs", "classes", "children", "parent")

    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.classes = frozenset(attrs.get("class", "").split())
        self.children: list[_Node | str] = []
        self.parent = parent

    def walk(self) -> Iterator[_Node]:
        """依頁面順序走訪自己與所有子節點。"""
        stack: list[_Node] = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(c for c in reversed(node.children) if isinstance(c, _Node))

    def all_with(self, css_class: str) -> list[_Node]:
        return [n for n in self.walk() if css_class in n.classes]


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {}, None)
        self.meta: dict[str, str] = {}
        self.json_ld: list[str] = []
        self.next_data: list[str] = []
        self._cur = self.root
        self._drop_tag = ""  # 正在略過的標籤，以及同名標籤的巢狀深度
        self._drop_depth = 0
        self._script: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._drop_tag:
            self._drop_depth += tag == self._drop_tag
            return
        attr = {k: v or "" for k, v in attrs}
        if tag in _DROP_TAGS:
            self._drop_tag, self._drop_depth = tag, 1
            if tag == "script":
                if "ld+json" in attr.get("type", "").lower():
                    self._script = self.json_ld
                elif attr.get("id") == "__NEXT_DATA__":
                    self._script = self.next_data
            return
        if tag == "meta":
            key = (attr.get("property") or attr.get("name") or "").strip().lower()
            if key and attr.get("content", "").strip():
                self.meta.setdefault(key, attr["content"])
        if tag in ("li", "p"):  # 結尾標籤可省略，遇到下一個同名標籤就代表前一個結束
            self._close_open(tag, stop=("ul", "ol", "div", "section", "article", "td", "#root"))
        node = _Node(tag, attr, self._cur)
        self._cur.children.append(node)
        if tag not in _VOID_TAGS:
            self._cur = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_TAGS:
            self.handle_starttag(tag, attrs)
        elif not self._drop_tag and tag not in _DROP_TAGS:
            self._cur.children.append(_Node(tag, {k: v or "" for k, v in attrs}, self._cur))

    def handle_endtag(self, tag: str) -> None:
        if self._drop_tag:
            if tag == self._drop_tag:
                self._drop_depth -= 1
                if self._drop_depth == 0:
                    self._drop_tag, self._script = "", None
            return
        self._close_open(tag, stop=("#root",))

    def _close_open(self, tag: str, *, stop: tuple[str, ...]) -> None:
        node: _Node | None = self._cur
        while node is not None and node.tag not in stop:
            if node.tag == tag:
                self._cur = node.parent or self.root
                return
            node = node.parent

    def handle_data(self, data: str) -> None:
        if not self._drop_tag:
            self._cur.children.append(data)
        elif self._script is not None:
            self._script.append(data)


def _parse(html_text: str) -> _TreeBuilder:
    builder = _TreeBuilder()
    builder.feed(html_text)
    builder.close()
    return builder


def _is_streamed(node: _Node) -> bool:
    """React 分段傳送的內容：先放在 `<div hidden id="S:數字">`，瀏覽器執行後才搬到正確位置。"""
    return re.fullmatch(r"S:[0-9a-f]+", node.attrs.get("id", "")) is not None


def _is_chrome(node: _Node) -> bool:
    """導覽列、頁尾、登入提示這類不屬於課程內容的區塊。"""
    if node.tag in ("html", "body", "main", "article"):
        return False
    if node.tag in _CHROME_TAGS or node.attrs.get("role") in _CHROME_ROLES:
        return True
    if "hidden" in node.attrs and not _is_streamed(node):
        return True
    if node.tag == "header" and any(n.tag in ("nav", "form") for n in node.walk()):
        return True
    return bool(_CHROME_CLASS_RE.search(f"{node.attrs.get('class', '')} {node.attrs.get('id', '')}"))


# ----------------------------------------------------------------------
# 節點 → 乾淨的文字
# ----------------------------------------------------------------------


def _clean_line(text: str) -> str:
    return re.sub(r"[\s\u200b-\u200f\u2028\u2029\ufeff]+", " ", text).strip()


def _flow(node: _Node, *, keep_newlines: bool = False) -> list[tuple[str, int]]:
    """把節點轉成 (一行文字, 標題層級)；不是標題時層級為 0。"""
    lines: list[tuple[str, int]] = []
    buf: list[str] = []

    def flush(level: int) -> None:
        raw = "".join(buf)
        buf.clear()
        for part in raw.split("\n") if keep_newlines else raw.split("\x00"):
            for piece in part.split("\x00"):
                line = _clean_line(piece)
                if line and line.casefold() not in _NOISE_LINES and re.search(r"\w", line):
                    lines.append((line, level))

    def visit(n: _Node, level: int) -> None:
        if n is not node and _is_chrome(n):
            return
        if n.tag == "br":
            buf.append("\x00")
            return
        if len(n.tag) == 2 and n.tag[0] == "h" and n.tag[1] in "123456":
            flush(level)
            level = int(n.tag[1])
        block = n.tag in _BLOCK_TAGS
        if block:
            flush(level if level and n.tag[0] != "h" else 0)
        for child in n.children:
            if isinstance(child, str):
                buf.append(child)
            else:
                visit(child, level)
        if block:
            flush(level)

    visit(node, 0)
    flush(0)
    # 輪播會把同一張卡片複製好幾份，連續重複的行只留一行
    return [item for i, item in enumerate(lines) if i == 0 or item[0] != lines[i - 1][0]]


def _lines(node: _Node, *, keep_newlines: bool = False) -> list[str]:
    return [text for text, _ in _flow(node, keep_newlines=keep_newlines)]


def html_to_text(text: str) -> str:
    """欄位值可能是純文字，也可能夾帶 HTML；一律轉成乾淨的純文字，保留分行。"""
    if "<" not in text and "&" not in text:
        return "\n".join(line for line in map(_clean_line, text.splitlines()) if line)
    return "\n".join(_lines(_parse(text).root, keep_newlines=True))


def _finish(blocks: list[str]) -> str:
    text = re.sub(r"\n{3,}", "\n\n", "\n\n".join(b for b in blocks if b.strip())).strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS].rsplit("\n", 1)[0]
    return text


# ----------------------------------------------------------------------
# Coloso
# ----------------------------------------------------------------------


def _lesson(title: str, details: list[str]) -> str:
    return "\n".join([title, *(f"  {d}" for d in details if d != title)])


def _inside(node: _Node, tag: str) -> bool:
    parent = node.parent
    while parent is not None and parent.tag != tag:
        parent = parent.parent
    return parent is not None


def _first(node: _Node, css_class: str) -> _Node | None:
    return next((n for n in node.walk() if css_class in n.classes), None)


def _coloso_new_syllabus(section: _Node) -> str:
    """新版課程頁：`catalog-curriculum` 裡每個章節一個 `curriculum__title`，底下是各課。"""
    chapters: list[str] = []
    for title in section.all_with("curriculum__title"):
        lessons = []
        for desc in (title.parent or title).all_with("curriculum__info-desc"):
            lines = _lines(desc, keep_newlines=True)
            name = next((c for c in desc.children if isinstance(c, _Node) and c.tag == "span"), None)
            head = " ".join(_lines(name)) if name is not None else ""
            if head:
                rest = _Node("p", {}, None)
                rest.children = [c for c in desc.children if c is not name]
                lines = [head, *_lines(rest, keep_newlines=True)]
            if lines:
                lessons.append(_lesson(lines[0], lines[1:]))
        chapters.append("\n".join([" ".join(_lines(title)), *lessons]))
    return _finish(chapters)


def _coloso_old_syllabus(blocks: list[_Node]) -> str:
    """舊版課程頁：`fc-layout-214` 是一課，前面最近的 `fc-label-type2` 是章節標題。"""
    out: list[str] = []
    pending = ""
    for block in blocks:
        if "fc-layout-002" in block.classes:
            pending = " ".join(_lines(block))
        elif "fc-layout-214" in block.classes:
            title = _first(block, "card__title")
            lines = _lines(title) if title is not None else []
            if not lines:
                continue
            details = [d for item in block.all_with("card__content") for d in _lines(item)]
            lesson = _lesson(lines[0], lines[1:] + details)
            if pending or not out:
                out.append(f"{pending}\n{lesson}".strip())
                pending = ""
            else:
                out[-1] += f"\n{lesson}"
    return _finish(out)


def _coloso(root: _Node) -> tuple[str, str]:
    blocks: list[_Node] = []
    new_section: _Node | None = None
    learning: _Node | None = None  # 新版的「你會學到」沒有專屬名稱，是大綱前面最後一個區塊
    for node in root.walk():
        if "catalog-curriculum" in node.classes:  # 後面是講師介紹、訪談與推薦課程
            new_section = node
            break
        if "fc-block" in node.classes:
            learning = None
            if "fc-layout-909" not in node.classes:  # 限時優惠廣告
                blocks.append(node)
        elif node.tag == "section" and blocks and not _inside(node, "section"):
            learning = node
    if not blocks and new_section is None:
        return "", ""
    syllabus = _coloso_new_syllabus(new_section) if new_section is not None else _coloso_old_syllabus(blocks)

    # `fc-layout-899` 是「介紹／講師／重點／課程／推薦」各分頁的錨點，`fc-layout-802` 是講師經歷
    tabs: list[list[_Node]] = []
    for block in blocks:
        if "fc-layout-899" in block.classes:
            tabs.append([])
        elif tabs:
            tabs[-1].append(block)
    intro: list[str] = []
    for tab in tabs:
        kinds = {c for block in tab for c in block.classes}
        if "fc-layout-214" in kinds:
            break
        if "fc-layout-802" not in kinds:
            intro.extend("\n".join(_lines(block)) for block in tab)
    if new_section is not None and learning is not None:
        intro.append("\n".join(_lines(learning)))
    return _finish(intro), syllabus


# ----------------------------------------------------------------------
# 結構化資料
# ----------------------------------------------------------------------

_TITLE_KEYS = ("title", "name", "headline", "chaptername", "lessonname", "label")
_DETAIL_KEYS = ("description", "summary", "subtitle", "text")
_NEXT_OUTLINE_KEYS = (
    "curriculum", "curriculums", "curricula", "syllabus", "syllabussections", "courseoutline", "chapters",
    "modules", "units", "lessons", "lectures", "sections",
)
_NEXT_INTRO_KEYS = ("description", "introduction", "intro", "overview", "longdescription", "about", "summary")


def _load_json(blocks: list[str]) -> list[object]:
    found: list[object] = []
    for raw in blocks:
        try:
            found.append(json.loads(raw))
        except ValueError:
            continue
    return found


def _dicts(data: object) -> Iterator[dict]:
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))


def _pick_text(item: dict, keys: tuple[str, ...]) -> str:
    lowered = {str(k).lower(): v for k, v in item.items()}
    for key in keys:
        value = lowered.get(key)
        if isinstance(value, str) and value.strip():
            return html_to_text(value)
    return ""


def _outline_lines(value: object, depth: int = 0) -> list[str]:
    """把巢狀的章節清單轉成縮排文字；看不懂的內容一律略過。"""
    pad = "  " * depth
    if isinstance(value, str):
        return [pad + line for line in html_to_text(value).splitlines()]
    if isinstance(value, dict):
        title = _pick_text(value, _TITLE_KEYS).replace("\n", " ")
        lines = [pad + title] if title else []
        if title:
            lines += [f"{pad}  {d}" for d in _pick_text(value, _DETAIL_KEYS).splitlines() if d != title]
        for child in value.values():
            if isinstance(child, list):
                lines += _outline_lines(child, depth + (1 if title else 0))
        return lines
    if isinstance(value, list) and depth < 6:
        return [line for item in value if isinstance(item, (dict, str)) for line in _outline_lines(item, depth)]
    return []


def _outline_text(value: object) -> str:
    lines = _outline_lines(value)
    return "\n".join(lines) if len(lines) >= _MIN_OUTLINE_LINES else ""


def _from_json_ld(blocks: list[str]) -> tuple[str, str]:
    for data in _load_json(blocks):
        for node in _dicts(data):
            kind = node.get("@type")
            types = [str(t).lower() for t in (kind if isinstance(kind, list) else [kind])]
            if "course" not in types:
                continue
            for key in ("syllabusSections", "hasPart", "itemListElement"):
                parts = node.get(key)
                syllabus = _outline_text(parts if isinstance(parts, list) else [parts])
                if syllabus:
                    break
            return _pick_text(node, ("description", "abstract")), syllabus
    return "", ""


def _from_next_data(blocks: list[str]) -> tuple[str, str]:
    intro = ""
    best: tuple[int, str] = (len(_NEXT_OUTLINE_KEYS), "")
    for data in _load_json(blocks):
        for node in _dicts(data):
            lowered = {str(k).lower(): v for k, v in node.items()}
            for rank, key in enumerate(_NEXT_OUTLINE_KEYS):
                if rank >= best[0]:
                    break
                text = _outline_text(lowered[key]) if lowered.get(key) else ""
                if text:
                    best = (rank, text)
                    # 和大綱放在同一層的說明才是這門課的，其他層常是推薦課程或網站文案
                    intro = _pick_text(node, _NEXT_INTRO_KEYS) or intro
    return intro, best[1]


# ----------------------------------------------------------------------
# 一般網頁
# ----------------------------------------------------------------------


def _section_after_heading(flow: list[tuple[str, int]], pattern: re.Pattern[str]) -> list[str]:
    """找出標題符合的段落，取到下一個同級或更高級的標題為止；多處符合時取內容最多的。"""
    best: list[str] = []
    for i, (text, level) in enumerate(flow):
        if not level or not pattern.match(text.rstrip(":： ")):
            continue
        body: list[str] = []
        for line, other in flow[i + 1 :]:
            if other and other <= level:
                break
            body.append(line)
        if len(body) > len(best):
            best = body
    return best


def _from_page(root: _Node) -> tuple[str, str]:
    streamed = any(_is_streamed(n) for n in root.walk())  # 這時內容不在 <main> 裡
    body = root if streamed else next((n for n in root.walk() if n.tag == "main"), root)
    flow = _flow(body)
    intro = _section_after_heading(flow, _INTRO_HEADING_RE)

    syllabus: list[str] = []
    for node in body.walk():
        if node.tag in ("html", "body", "main"):
            continue
        names = f"{node.attrs.get('class', '')} {node.attrs.get('id', '')}"
        if _OUTLINE_CLASS_RE.search(names) and not _inside_chrome(node):
            lines = [line for line in _lines(node) if not _OUTLINE_HEADING_RE.match(line)]
            if len(lines) > len(syllabus):
                syllabus = lines
    if len(syllabus) < _MIN_OUTLINE_LINES:
        syllabus = _section_after_heading(flow, _OUTLINE_HEADING_RE)
    if len(syllabus) < _MIN_OUTLINE_LINES:
        syllabus = []
    return "\n".join(intro), "\n".join(syllabus)


def _inside_chrome(node: _Node | None) -> bool:
    while node is not None:
        if _is_chrome(node):
            return True
        node = node.parent
    return False


def _paragraphs(text: str) -> str:
    """轉成純文字並保留段落之間的空行。"""
    return "\n\n".join(filter(None, map(html_to_text, re.split(r"\n\s*\n", text))))


def extract_course_outline(html_text: str, url: str = "") -> tuple[str, str]:
    """回傳（課程介紹, 章節大綱）；找不到的部分是空字串。

    網頁內容不可信任也不固定，任何解析錯誤都當成找不到，不可影響標題、講師與封面。
    """
    course_intro = ""
    try:
        if fastcampus.is_fastcampus_url(url) and (course := fastcampus.parse_course_page(html_text)):
            course_intro = _finish([_paragraphs(text) for text in course.intro])
            if course.outline:
                return course_intro, _finish([course.outline])
            # 有些課沒有附章節清單，改從頁面內容找
        page = _parse(html_text)
        summary = next(
            (
                text
                for key in ("og:description", "description", "twitter:description")
                if (text := html_to_text(page.meta.get(key, "")))
            ),
            "",
        )
        intro = syllabus = ""
        for source in (
            lambda: _coloso(page.root),
            lambda: _from_json_ld(page.json_ld),
            lambda: _from_next_data(page.next_data),
            lambda: _from_page(page.root),
        ):
            if intro and syllabus:
                break
            found_intro, found_syllabus = source()
            intro = intro or found_intro
            syllabus = syllabus or found_syllabus
    except Exception:  # noqa: BLE001 - 見上方說明
        return course_intro, ""
    if course_intro:
        return course_intro, _finish([syllabus])
    if summary and _clean_line(summary) not in _clean_line(intro):
        intro = f"{summary}\n\n{intro}" if intro else summary
    return _finish([intro]), _finish([syllabus])
