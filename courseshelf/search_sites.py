"""「找課程」用的網站清單、關鍵字對照與網址換算；不連網，也不碰介面。"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from courseshelf import fastcampus
from courseshelf.hanzi import fold
from courseshelf.i18n import S
from courseshelf.url_parser import is_safe_https_url, looks_like_url

KOREAN, JAPANESE, ENGLISH, CHINESE = "ko", "ja", "en", "zh"


@dataclass(frozen=True)
class SearchSite:
    key: str
    search: str  # 搜尋網址，{q} 是關鍵字
    language: str = ""  # 只認得這種語言的關鍵字；空白是什麼語言都可以
    translates: bool = True  # False：搜尋結果翻譯後會是空的，只有課程頁能翻譯

    @property
    def host(self) -> str:
        return _host(self.search)

    @property
    def home(self) -> str:
        return f"https://{self.host}/"

    @property
    def label(self) -> str:
        return _LABELS[self.key]()

    def address(self, words: str) -> str:
        return self.search.format(q=quote(words.strip(), safe=""))


_LABELS = {
    "google": lambda: S.browser_site_google,
    "coloso_global": lambda: S.fmt_browser_site.format(site="Coloso", area=S.site_coloso_global),
    "coloso_kr": lambda: S.fmt_browser_site.format(site="Coloso", area=S.site_coloso_kr),
    "coloso_jp": lambda: S.fmt_browser_site.format(site="Coloso", area=S.site_coloso_jp),
    "fastcampus": lambda: fastcampus.SITE_NAME,
    "class101": lambda: "CLASS101",
    "udemy": lambda: "Udemy",
    "hahow": lambda: "Hahow",
}


def search_sites(language: str) -> tuple[SearchSite, ...]:
    """可以搜尋的網站；`language` 是介面語言，決定國際網站顯示哪一種文字。"""
    english = language == "en"
    return (
        SearchSite("google", "https://www.google.com/search?q={q}"),
        SearchSite(
            "coloso_global",
            f"https://coloso.global/{'en' if english else 'zh-TW'}/search?keyword={{q}}",
            ENGLISH if english else CHINESE,
            translates=False,
        ),
        SearchSite("coloso_kr", "https://coloso.co.kr/search?keyword={q}", KOREAN),
        SearchSite("coloso_jp", "https://coloso.jp/search?keyword={q}", JAPANESE, translates=False),
        SearchSite("fastcampus", "https://fastcampus.co.kr/search?keyword={q}", KOREAN),
        SearchSite("class101", "https://class101.net/ko/search?query={q}", KOREAN, translates=False),
        SearchSite("udemy", "https://www.udemy.com/courses/search/?q={q}"),
        SearchSite("hahow", "https://hahow.in/search?query={q}", CHINESE, translates=False),
    )


def language_name(language: str) -> str:
    return {KOREAN: S.browser_korean, JAPANESE: S.browser_japanese, ENGLISH: S.browser_english}.get(
        language, S.browser_chinese
    )


# ---- 關鍵字對照 ----
# 課程網站常見的字：繁體、簡體、英文、韓文、日文。韓文以課程名稱實際的用字為準
_WORDS: tuple[tuple[str, str, str, str, str], ...] = (
    ("插畫", "插画", "illustration", "일러스트", "イラスト"),
    ("角色設計", "角色设计", "character design", "캐릭터 디자인", "キャラクターデザイン"),
    ("角色", "角色", "character", "캐릭터", "キャラクター"),
    ("背景", "背景", "background", "배경", "背景"),
    ("場景", "场景", "environment", "배경", "背景"),
    ("動畫", "动画", "animation", "애니메이션", "アニメーション"),
    ("漫畫", "漫画", "comics", "만화", "漫画"),
    ("條漫", "条漫", "webtoon", "웹툰", "ウェブトゥーン"),
    ("概念設計", "概念设计", "concept art", "컨셉아트", "コンセプトアート"),
    ("原畫", "原画", "concept art", "원화", "原画"),
    ("上色", "上色", "coloring", "채색", "塗り"),
    ("色彩", "色彩", "color", "색감", "色彩"),
    ("光影", "光影", "lighting", "빛", "光"),
    ("構圖", "构图", "composition", "구도", "構図"),
    ("透視", "透视", "perspective", "투시", "パース"),
    ("人體", "人体", "anatomy", "인체", "人体"),
    ("素描", "素描", "drawing", "소묘", "デッサン"),
    ("速寫", "速写", "sketch", "크로키", "クロッキー"),
    ("繪畫", "绘画", "drawing", "드로잉", "ドローイング"),
    ("繪圖", "绘图", "drawing", "드로잉", "ドローイング"),
    ("服裝", "服装", "costume", "의상", "衣装"),
    ("表情", "表情", "expression", "표정", "表情"),
    ("姿勢", "姿势", "pose", "포즈", "ポーズ"),
    ("頭髮", "头发", "hair", "머리카락", "髪"),
    ("女角色", "女角色", "female character", "여캐", "女性キャラ"),
    ("男角色", "男角色", "male character", "남캐", "男性キャラ"),
    ("動物", "动物", "animal", "동물", "動物"),
    ("怪物", "怪物", "creature", "크리처", "クリーチャー"),
    ("機械", "机械", "mecha", "메카닉", "メカ"),
    ("武器", "武器", "weapon", "무기", "武器"),
    ("遊戲", "游戏", "game", "게임", "ゲーム"),
    ("特效", "特效", "vfx", "이펙트", "エフェクト"),
    ("建模", "建模", "modeling", "모델링", "モデリング"),
    ("雕刻", "雕刻", "sculpting", "스컬핑", "スカルプト"),
    ("材質", "材质", "texture", "텍스처", "テクスチャ"),
    ("虛擬主播", "虚拟主播", "vtuber", "버튜버", "VTuber"),
    ("影片剪輯", "视频剪辑", "video editing", "영상 편집", "動画編集"),
    ("剪輯", "剪辑", "editing", "편집", "編集"),
    ("攝影", "摄影", "photography", "사진", "写真"),
    ("平面設計", "平面设计", "graphic design", "그래픽 디자인", "グラフィックデザイン"),
    ("介面設計", "界面设计", "ui design", "UI 디자인", "UIデザイン"),
    ("設計", "设计", "design", "디자인", "デザイン"),
    ("字體", "字体", "typography", "타이포그래피", "タイポグラフィ"),
    ("書法", "书法", "calligraphy", "캘리그라피", "カリグラフィー"),
    ("水彩", "水彩", "watercolor", "수채화", "水彩"),
    ("貼圖", "贴图", "emoticon", "이모티콘", "スタンプ"),
    ("分鏡", "分镜", "storyboard", "콘티", "絵コンテ"),
    ("故事", "故事", "story", "스토리", "ストーリー"),
    ("音樂", "音乐", "music", "음악", "音楽"),
    ("作曲", "作曲", "composition", "작곡", "作曲"),
    ("程式", "编程", "programming", "프로그래밍", "プログラミング"),
    ("行銷", "营销", "marketing", "마케팅", "マーケティング"),
    ("料理", "烹饪", "cooking", "요리", "料理"),
    ("烘焙", "烘焙", "baking", "베이킹", "製菓"),
    ("理財", "理财", "investing", "재테크", "投資"),
    ("入門", "入门", "beginner", "입문", "入門"),
    ("基礎", "基础", "basics", "기초", "基礎"),
)
# 起始頁直接列出來的，用繁體寫法指定
_COMMON = (
    "插畫", "角色設計", "背景", "上色", "人體", "動畫", "條漫", "概念設計", "建模", "特效", "虛擬主播", "水彩",
)
_COLUMNS = {CHINESE: 0, "zh_CN": 1, ENGLISH: 2, KOREAN: 3, JAPANESE: 4}


def common_words(language: str) -> list[str]:
    """起始頁的常用關鍵字，用介面語言顯示。"""
    column = {"en": _COLUMNS[ENGLISH], "zh_CN": _COLUMNS["zh_CN"]}.get(language, 0)
    by_name = {row[0]: row for row in _WORDS}
    return [by_name[name][column] for name in _COMMON]


def _lookup() -> dict[str, tuple[str, ...]]:
    table: dict[str, tuple[str, ...]] = {}
    for row in _WORDS:
        for name in (*(fold(text) for text in row[:2]), row[2]):
            table.setdefault(name, row)
    return table


_BY_WORD = _lookup()
_LONGEST = max(len(name) for name in _BY_WORD)


def _is_han(char: str) -> bool:
    return "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff"


@dataclass(frozen=True)
class Keywords:
    text: str  # 實際拿去搜尋的字
    changed: bool = False  # 換成別的語言了
    missing: bool = False  # 有中文字找不到對照


def translate_words(text: str, language: str) -> Keywords:
    """把中文（或英文）關鍵字換成網站的語言；對照不到的中文字會略過，全都對照不到就照原樣搜尋。"""
    text = " ".join(text.split())
    if language not in _COLUMNS:
        return Keywords(text)
    column = _COLUMNS[language]
    whole = _BY_WORD.get(fold(text.lower()))
    if whole is not None:
        return Keywords(whole[column], changed=whole[column] != text)
    found, missing = [], False
    for token in text.split(" "):
        pieces, unknown = _split(token)
        missing = missing or unknown
        found += [piece[column] if isinstance(piece, tuple) else piece for piece in pieces]
    if language == CHINESE or not any(map(_is_han, text)):
        return Keywords(text)  # 本來就是中文網站，或是韓文、日文、英文關鍵字
    if not found:
        return Keywords(text, missing=True)
    words = " ".join(found)
    return Keywords(words, changed=words != text, missing=missing)


def _split(token: str) -> tuple[list[tuple[str, ...] | str], bool]:
    """把一串字拆成認得的詞（從最長的開始比對）；第二個值是有沒有不認得的中文字。"""
    plain, pieces, unknown, rest, at = fold(token.lower()), [], False, "", 0
    while at < len(token):
        size = next((n for n in range(min(_LONGEST, len(token) - at), 0, -1) if plain[at:at + n] in _BY_WORD), 0)
        if size and (_is_han(token[at]) or size == len(token)):
            pieces += [rest] if rest else []
            pieces.append(_BY_WORD[plain[at:at + size]])
            rest, at = "", at + size
            continue
        if _is_han(token[at]):
            unknown = True
            pieces += [rest] if rest else []
            rest = ""
        else:
            rest += token[at]
        at += 1
    return pieces + ([rest] if rest else []), unknown


# ---- 網址 ----
def _host(address: str) -> str:
    try:
        return (urlsplit(address).hostname or "").lower()
    except ValueError:
        return ""


def as_address(text: str) -> str:
    """使用者輸入的是網址時，回傳完整的網址；是關鍵字時回傳空字串。"""
    text = text.strip()
    if looks_like_url(text):
        return text
    if not text or any(ch.isspace() for ch in text) or "." not in text.split("/")[0]:
        return ""
    candidate = f"https://{text}"
    name = _host(candidate)
    last = name.rpartition(".")[2]
    known = is_safe_https_url(candidate) and len(last) >= 2 and last.isascii() and last.isalpha() and last != "js"
    return candidate if known else ""


_TRANSLATED = ".translate.goog"


def is_translated(address: str) -> bool:
    return _host(address).endswith(_TRANSLATED)


def can_translate(address: str) -> bool:
    """一般的 https 網頁才能翻譯；Google 自己的網頁不行。"""
    name = _host(address)
    return is_safe_https_url(address) and "." in name and "google." not in name and not is_translated(address)


def no_translation_reason(address: str, language: str) -> str:
    """翻譯這一頁沒有用的原因；可以翻譯時是空白。`language` 是介面語言。"""
    site = next((s for s in search_sites(language) if s.host == _host(address)), None)
    if site is None:
        return ""
    if site.language == {"zh_TW": CHINESE, "en": ENGLISH}.get(language):  # 簡體介面仍可把繁體網站換成簡體
        area, shown = (urlsplit(text).path.lower().split("/")[1:2] for text in (site.search, address))
        if area == shown or area[0] not in _LOCALES:  # 同一個網站也可能有別的語言，例如 /en/
            return S.browser_translate_same
    return "" if site.translates or searched_site(address) is None else S.browser_translate_search


def searched_site(address: str) -> SearchSite | None:
    """這一頁是哪個網站的搜尋結果；不是搜尋結果時是 None。"""
    address = original_address(address) if _host(address) else ""
    if urlsplit(address).path.rstrip("/").rpartition("/")[2] != "search":
        return None
    return next((s for s in search_sites("") if s.host == _host(address)), None)


def translated_address(address: str, language: str) -> str:
    """同一個網頁的 Google 翻譯版本；`language` 是介面語言。"""
    parts = urlsplit(address)
    name = (parts.hostname or "").replace("-", "--").replace(".", "-")
    target = language.replace("_", "-")
    query = [*parse_qsl(parts.query, keep_blank_values=True), ("_x_tr_sl", "auto"), ("_x_tr_tl", target), ("_x_tr_hl", target)]
    return urlunsplit(("https", name + _TRANSLATED, parts.path or "/", urlencode(query), parts.fragment))


def original_address(address: str) -> str:
    """翻譯版本換回原本的網址；其他網址原樣回傳。"""
    if not is_translated(address):
        return address
    parts = urlsplit(address)
    name = (parts.hostname or "").removesuffix(_TRANSLATED).replace("--", "\0").replace("-", ".").replace("\0", "-")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("_x_tr_")]
    fragment = "" if parts.fragment.startswith("googtrans") else parts.fragment
    return urlunsplit(("https", name, parts.path, urlencode(query), fragment))


def course_address(address: str) -> str:
    """存進收藏的網址：換回原文，並拿掉只用來統計點擊的參數。"""
    address = original_address(address)
    parts = urlsplit(address)
    if any(parts.hostname == s.host for s in search_sites("") if s.key not in ("google",)):
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))  # 這些網站的課程只看路徑
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid", "gad_source", "srsltid", "couponcode")
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


_LOCALES = {"ko", "ja", "en", "zh-tw", "zh-cn", "zh", "tw", "kr", "jp", "us", "global"}
_LISTS = {"search", "category", "categories", "courses", "group", "login", "signin", "signup", "cart", "my", "info", "event", "events"}


def is_course_like(address: str) -> bool:
    """這一頁看起來是單一課程，不是首頁、搜尋結果或分類。拿不準時當作是，讓使用者自己決定。"""
    address = original_address(address)
    if not is_safe_https_url(address):
        return False
    if _host(address).removeprefix("www.").startswith(("google.", "bing.", "duckduckgo.")):
        return False
    steps = [step.lower() for step in urlsplit(address).path.split("/") if step]
    if steps and steps[0] in _LOCALES:
        steps = steps[1:]
    if not steps or steps[0].startswith("category_"):
        return False
    if steps[0] == "courses":  # Hahow 的課程是 /courses/編號，Udemy 的分類是 /courses/分類
        return len(steps) == 2 and steps[1] != "search" and _host(address).endswith("hahow.in")
    return steps[0] not in _LISTS
