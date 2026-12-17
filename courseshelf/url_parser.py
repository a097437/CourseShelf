"""課程網址解析、標準化比對與 Coloso 講師自動推測模組。"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from courseshelf.i18n import S
from courseshelf.models import ParsedUrlInfo

# Coloso 站別網域對應表
COLOSO_DOMAIN_MAP: dict[str, str] = {
    "coloso.co.kr": S.site_coloso_kr,
    "coloso.global": S.site_coloso_global,
    "coloso.jp": S.site_coloso_jp,
}

# Coloso 產品網址常見職稱／分類前綴（依長度由長至短排序，避免部分前綴提前截斷）
_RAW_COLOSO_PREFIXES: tuple[str, ...] = (
    "3dcharacterartist-",
    "environmentartist-",
    "backgroundartist-",
    "characterartist-",
    "graphicdesigner-",
    "productdesigner-",
    "technicalartist-",
    "cinematographer-",
    "motiondesigner-",
    "gameprogrammer-",
    "conceptartist-",
    "sounddesigner-",
    "makeupartist-",
    "screenwriter-",
    "hairdesigner-",
    "gamedesigner-",
    "illustrator-",
    "comicartist-",
    "artdirector-",
    "photographer-",
    "2danimator-",
    "3danimator-",
    "dictionary-",
    "uidesigner-",
    "uxdesigner-",
    "3dmodeler-",
    "vfxartist-",
    "patissier-",
    "3dartist-",
    "animator-",
    "director-",
    "composer-",
    "youtuber-",
    "designer-",
    "webtoon-",
    "creator-",
    "live2d-",
    "vtuber-",
    "artist-",
    "writer-",
    "bundle-",
    "asset-",
    "class-",
    "event-",
    "baker-",
    "chef-",
    "pack-",
    "ta-",
)

COLOSO_PREFIXES: tuple[str, ...] = tuple(
    sorted(_RAW_COLOSO_PREFIXES, key=len, reverse=True)
)

# 語系／地區後綴正則（例如 -us, -zh, -jp, -kr, -en, -tw, -zh-tw 等）
_LOCALE_SUFFIX_RE = re.compile(
    r"-(?:zh-tw|zh-hk|zh-cn|us|zh|tw|hk|cn|jp|ja|kr|ko|en|es|id|th|vn|global)$",
    re.IGNORECASE,
)

# 結尾期數或數字（例如 -02, -2, 02, 2, -2nd, -3rd）
_TRAILING_ORDINAL_RE = re.compile(r"-(?:\d+(?:st|nd|rd|th))$", re.IGNORECASE)
_TRAILING_HYPHEN_DIGITS_RE = re.compile(r"-+\d+$")
_TRAILING_ATTACHED_DIGITS_RE = re.compile(r"^(.*[a-zA-Z])\d+$")


def is_safe_https_url(url: str) -> bool:
    """檢查網址是否為安全的 https:// 網址（供「開啟課程頁」驗證使用）。"""
    cleaned = url.strip()
    if not cleaned:
        return False
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return False
    return parts.scheme.lower() == "https" and bool(parts.hostname)


def looks_like_url(text: str) -> bool:
    """判斷剪貼簿文字是否為單一 http:// 或 https:// 網址。"""
    cleaned = text.strip()
    if not cleaned or any(ch in cleaned for ch in ("\n", "\r", " ", "\t")):
        return False
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def normalize_url_for_compare(url: str) -> str:
    """標準化網址以供重複課程比對：忽略查詢參數、fragment、預設連接埠與結尾斜線。"""
    cleaned = url.strip()
    if not cleaned:
        return ""

    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return cleaned.rstrip("/")

    if not parts.scheme or not parts.hostname:
        # 若無 scheme 但像網址（如 example.com/course/），補上解析再標準化
        if "/" in cleaned or "." in cleaned:
            try:
                fallback = urlsplit("https://" + cleaned)
                if fallback.hostname and "." in fallback.hostname:
                    host = fallback.hostname.lower()
                    path = fallback.path.rstrip("/")
                    return f"https://{host}{path}"
            except ValueError:
                pass
        return cleaned.rstrip("/")

    scheme = parts.scheme.lower()
    host = parts.hostname.lower()
    try:
        port = parts.port
    except ValueError:
        port = None

    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        netloc = f"{host}:{port}"
    else:
        netloc = host

    # 移除重複結尾斜線，忽略 query 與 fragment
    path = parts.path.rstrip("/")
    return f"{scheme}://{netloc}{path}"


def _clean_hostname(hostname: str) -> str:
    host = hostname.lower().strip(".")
    if host.startswith("www.") and len(host) > 4:
        return host[4:]
    return host


def _match_coloso_site(clean_host: str) -> str | None:
    for domain, label in COLOSO_DOMAIN_MAP.items():
        if clean_host == domain or clean_host.endswith("." + domain):
            return label
    return None


def _strip_trailing_digits(slug: str) -> str:
    """移除結尾數字（如 -02、-2nd 或緊接在英文字母後的 2），但避免把整個字串清空。"""
    candidate = _TRAILING_ORDINAL_RE.sub("", slug)
    if candidate:
        slug = candidate

    candidate = _TRAILING_HYPHEN_DIGITS_RE.sub("", slug)
    if candidate:
        slug = candidate

    m = _TRAILING_ATTACHED_DIGITS_RE.match(slug)
    if m and m.group(1):
        slug = m.group(1)

    return slug.strip("-_")


def guess_coloso_instructor_from_slug(slug: str) -> str:
    """從 Coloso /products/<slug> 推測講師名稱。

    範例：
    - illustrator-kanda-us -> Kanda
    - conceptartist-sung-moo-02 -> Sung Moo
    - 2danimator-tanaka2-jp -> Tanaka
    """
    working = unquote(slug).strip().strip("/").lower()
    if not working:
        return ""

    # 1. 去掉職稱／分類前綴（如 illustrator-, conceptartist- 等）
    changed = True
    while changed:
        changed = False
        for prefix in COLOSO_PREFIXES:
            if working.startswith(prefix) and len(working) > len(prefix):
                working = working[len(prefix) :]
                changed = True
                break

    # 2. 去掉語系後綴與結尾數字（雙向清理以支援 -us-02、2-us、-us2 等格式）
    working = _strip_trailing_digits(working)
    stripped_locale = _LOCALE_SUFFIX_RE.sub("", working)
    if stripped_locale:
        working = stripped_locale
    working = _strip_trailing_digits(working)
    stripped_locale_again = _LOCALE_SUFFIX_RE.sub("", working)
    if stripped_locale_again:
        working = stripped_locale_again
    working = _strip_trailing_digits(working)

    if not working:
        return ""

    # 3. 轉為易讀的名稱（以連字號或底線分詞並首字母大寫）
    tokens = [tok for tok in re.split(r"[-_]+", working) if tok]
    if not tokens:
        return ""

    formatted_tokens = [
        tok.capitalize() if tok.isascii() and tok.isalpha() else tok
        for tok in tokens
    ]
    return " ".join(formatted_tokens)


def extract_site_label(url: str) -> str:
    """從網址取得顯示用站別（Coloso 顯示韓國站／國際站／日本站，其餘顯示網域名稱）。"""
    return parse_course_url(url).site_label


def parse_course_url(url: str) -> ParsedUrlInfo:
    """解析課程網址，回傳標準化網址、安全性、站別與推測講師資訊。"""
    raw = url.strip()
    if not raw:
        return ParsedUrlInfo(
            raw_url="",
            normalized_url="",
            is_https=False,
            site_label="",
            is_coloso=False,
            guessed_instructor="",
        )

    normalized = normalize_url_for_compare(raw)
    is_https = is_safe_https_url(raw)

    parse_target = raw if "://" in raw else f"https://{raw}"
    try:
        parts = urlsplit(parse_target)
    except ValueError:
        return ParsedUrlInfo(
            raw_url=raw,
            normalized_url=normalized,
            is_https=is_https,
            site_label="",
            is_coloso=False,
            guessed_instructor="",
        )

    hostname = parts.hostname or ""
    clean_host = _clean_hostname(hostname) if hostname else ""
    if not clean_host or "." not in clean_host:
        return ParsedUrlInfo(
            raw_url=raw,
            normalized_url=normalized,
            is_https=is_https,
            site_label="",
            is_coloso=False,
            guessed_instructor="",
        )

    coloso_site = _match_coloso_site(clean_host)
    if coloso_site is not None:
        guessed_instructor = ""
        segments = [seg for seg in parts.path.split("/") if seg]
        # 尋找 /products/<slug>（亦相容 /en/products/<slug> 等路徑）
        for idx, seg in enumerate(segments):
            if seg.lower() == "products" and idx + 1 < len(segments):
                guessed_instructor = guess_coloso_instructor_from_slug(segments[idx + 1])
                break
        return ParsedUrlInfo(
            raw_url=raw,
            normalized_url=normalized,
            is_https=is_https,
            site_label=coloso_site,
            is_coloso=True,
            guessed_instructor=guessed_instructor,
        )

    return ParsedUrlInfo(
        raw_url=raw,
        normalized_url=normalized,
        is_https=is_https,
        site_label=clean_host,
        is_coloso=False,
        guessed_instructor="",
    )
