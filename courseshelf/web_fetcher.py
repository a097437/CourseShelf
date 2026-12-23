"""課程網頁深度自動辨識（標題、繪師、分類標籤、價格、字幕、素材與封面）及去頂部導覽列無頭截圖模組。"""

from __future__ import annotations

import base64
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen

from PIL import Image, UnidentifiedImageError

from courseshelf import fastcampus
from courseshelf.db import utc_now_iso
from courseshelf.i18n import S
from courseshelf.models import CURRENCY_PREFIXES, CourseSnapshot, CurrencyCode, SubtitleType, WebPageMetadata
from courseshelf.syllabus import extract_course_outline
from courseshelf.url_parser import parse_course_url

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)

_MAX_HTML_BYTES = 2 * 1024 * 1024  # 2 MB
_MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
_SCREENSHOT_WIDTH = 1920  # 版面寬度不變，用較高的像素密度拍，標題與講師名字才清楚
_MIN_COVER_WIDTH = 120
_MIN_COVER_HEIGHT = 80
_GOOD_COVER_WIDTH = 640  # 至少這麼寬，放大到詳細面板才不會模糊
_DISPLAYABLE_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "GIF"})  # 介面能顯示、也能存檔的格式

_SITE_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Coloso\.?(?:\s*(?:Global|Japan|Korea|台灣|日本|韓國))?)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:CLASS101(?:\+|Plus)?)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Wingfox|翼狐网|翼狐網)\s*$", re.I),
    re.compile(r"(?:\s*-\s*線上教學課程)?\s*-\s*Hahow 好學校\s*$"),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:Udemy|Palmie|パルミー|Gumroad|BOOTH|Domestika|Hahow|PressPlay)\s*$", re.I),
    re.compile(r"\s*[\|\-–—·•_]\s*(?:哔哩哔哩|bilibili|嗶哩嗶哩|虎课网|藍鉛筆|蓝铅笔).*$", re.I),
)

_GENERIC_LOGO_URL_RE = re.compile(
    r"(?:"
    r"coloso-opengraph"
    r"|/opengraph\.(?:png|jpe?g|webp|gif)"
    r"|(?:^|[/_-])(?:default[-_]?og|og[-_]?default|common[-_]?og|share[-_]?default|default[-_]?share)"
    r"|(?:^|[/_-])(?:site[-_]?logo|brand[-_]?logo|header[-_]?logo|footer[-_]?logo)"
    r"|/logo\.(?:png|jpe?g|webp|svg|gif)"
    r"|(?:^|[/_-])(?:favicon|apple-touch-icon)"
    r")",
    re.IGNORECASE,
)

_BRAND_ONLY_TITLES: frozenset[str] = frozenset(
    {
        "coloso",
        "coloso.",
        "class101",
        "wingfox",
        "udemy",
        "palmie",
        "domestika",
        "hahow",
        "hahow 好學校",
        "gumroad",
        "booth",
    }
)

# 網站懷疑不是真人時先擋下來的「請稍候」頁面，不是課程內容
_WAITING_TITLE_RE = re.compile(r"<title>\s*(?:Just a moment|請稍候|请稍候|しばらくお待ち|잠시만 기다리)", re.I)

_IGNORED_BREADCRUMB_LABELS: frozenset[str] = frozenset(
    {
        "home",
        "首頁",
        "首页",
        "ホーム",
        "홈",
        "all",
        "全部",
        "全部課程",
        "所有課程",
        "查看全部",
        "courses",
        "course",
        "products",
        "product",
        "catalog",
        "category",
        "categories",
        "課程",
        "课程",
        "講座",
        "coloso",
        "coloso.",
        "class101",
        "wingfox",
        "udemy",
    }
)

_ARTIST_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # 1. 中文職稱後緊接英文／羅馬拼音名字（遇到後續中文敘述自動斷開，不黏連「學習如何...」）
    re.compile(
        r"(?:插[畫画]師|插[畫画]家|[繪绘][師师]|[畫画][師师]|原[畫画][師师]|概念藝[術术]家|動畫[師师]|3D[藝艺][術术]家|講師|讲师|老師|老师|作者)"
        r"[\s:：,，]*"
        r"([A-Za-z][A-Za-z0-9_.\-]{0,28}(?:\s+[A-Za-z0-9_.\-]{1,20}){0,2})"
    ),
    # 2. 英文職稱後接名字（支援 "Illustrator Houkiboshi" 與 "Illustrator, Houkiboshi"）
    re.compile(
        r"(?:3D\s+Character\s+Artist|Environment\s+Artist|Background\s+Artist|Character\s+Artist"
        r"|Concept\s+Artist|Graphic\s+Designer|Motion\s+Designer|Game\s+Designer|Art\s+Director"
        r"|2D\s+Animator|3D\s+Animator|3D\s+Artist|VFX\s+Artist|Live2D\s+Artist"
        r"|Illustrator|Animator|Artist|Instructor|Creator|Lecturer)"
        r"[\s,，:：]+"
        r"([A-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][A-Za-z0-9_.\-\s\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]{0,28}?)"
        r"(?='s\b|\s*[\|\-–—:：,，。!！?？\)\）\]】]|$)",
        re.IGNORECASE,
    ),
    # 3. 中文職稱後接中日韓名字（遇到常見動詞／助詞即停住）
    re.compile(
        r"(?:插[畫画]師|插[畫画]家|[繪绘][師师]|[畫画][師师]|原[畫画][師师]|概念藝[術术]家|動畫[師师]|3D[藝艺][術术]家|講師|讲师|老師|老师|作者)"
        r"\s*[:：]?\s*"
        r"([A-Za-z0-9_\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][A-Za-z0-9_\-\s\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]{0,22}?)"
        r"(?=\s*(?:的|老師|老师|所|親授|亲授|帶來|带来|教你|帶你|带你|學習|学习|分享|解析|傳授|传授|課程|课程|線上|线上|[\|\-–—:：,，。!！?？\)\）\]】]|$))"
    ),
    # 4. by Creator
    re.compile(
        r"\bby\s+([A-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][A-Za-z0-9_.\-\s\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]{0,28}?)(?:\s*[\|\-–—,\)\]]|$)",
        re.IGNORECASE,
    ),
)

_NEXT_INSTRUCTOR_KEYS: frozenset[str] = frozenset(
    {
        "instructorname",
        "creatorname",
        "teachername",
        "artistname",
        "authorname",
        "lecturername",
        "lecturer",
        "mentorname",
    }
)

_NEXT_TITLE_KEYS: frozenset[str] = frozenset(
    {
        "publictitle",
        "coursetitle",
        "producttitle",
        "classtitle",
        "productname",
        "coursename",
    }
)

_ASSETS_HINT_RE = re.compile(
    r"(?:提供\s*PSD\s*檔|未合併的分層\s*PSD|附贈?\s*(?:筆刷|畫筆|工程檔|專案檔|素材|範例檔)"
    r"|筆刷指南|\.(?:psd|clip|abr|sut|blend|hip|spp|c4d|zpr)\b)",
    re.IGNORECASE,
)

_TEXT_PRICE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:NT\$|NTD|TWD)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I), CurrencyCode.TWD.value),
    (re.compile(r"(?:US\$|USD)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I), CurrencyCode.USD.value),
    (re.compile(r"(?:CNY|RMB|人民幣)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I), CurrencyCode.CNY.value),
    (re.compile(r"(?:JPY|JP¥)\s*([0-9][0-9,]*)", re.I), CurrencyCode.JPY.value),
    (re.compile(r"([0-9][0-9,]{2,})\s*円"), CurrencyCode.JPY.value),
    (re.compile(r"(?:KRW|₩)\s*([0-9][0-9,]*)", re.I), CurrencyCode.KRW.value),
    (re.compile(r"([0-9][0-9,]{3,})\s*원"), CurrencyCode.KRW.value),
)

# 無頭瀏覽器截圖前執行的 DOM 清理與裁切量測腳本：
# 1. 隱藏頂部網站導覽列（header / sticky navbar），只保留純淨的課程主視覺橫幅
# 2. 隱藏插畫師／講師名稱下方的圖示列、關鍵字膠囊、購買面板與分享按鈕
# 3. 隱藏 Cookie 同意橫幅、全螢幕黑幕遮罩（modal-dialog）與行銷推播彈窗（Braze 等）
# 4. 自動對齊主視覺頂端並回傳精準裁切高度（剛好停在插畫師名稱下方留白處）
_PREPARE_CLEAN_HERO_JS = r"""
(() => {
  const style = document.createElement('style');
  style.textContent = `
    section.modal-dialog,
    [data-testid="modal-dialog"],
    .ab-iam-root,
    #onetrust-consent-sdk,
    #CybotCookiebotDialog,
    .fc-consent-root,
    [class*="cookie-banner"],
    [class*="CookieBanner"],
    [id*="cookie-banner"],
    body > header,
    #__next > header,
    #__nuxt > header,
    #app > header,
    header[class*="header"],
    header[class*="Header"],
    header[class*="gnb"],
    header[class*="Gnb"],
    nav[class*="navbar"],
    nav[class*="Navbar"],
    [role="banner"],
    [data-testid*="header"],
    .site-header,
    .global-header,
    .catalog-cover__meta,
    #purchase-panel-trigger,
    .catalog-keyword,
    [data-testid="intl.product.cover.keyword-list"],
    .catalog-panel,
    .catalog-cover__caption-heading button {
      display: none !important;
      opacity: 0 !important;
      visibility: hidden !important;
      pointer-events: none !important;
    }
    html, body, main {
      margin-top: 0 !important;
      padding-top: 0 !important;
      overflow: auto !important;
    }
  `;
  document.documentElement.appendChild(style);

  const vw = window.innerWidth || 1280;
  for (const el of Array.from(document.querySelectorAll('header, nav, div'))) {
    const st = window.getComputedStyle(el);
    if (st.position === 'fixed' || st.position === 'sticky') {
      const r = el.getBoundingClientRect();
      if (r.top <= 10 && r.height > 0 && r.height <= 180 && r.width >= vw * 0.55) {
        el.style.setProperty('display', 'none', 'important');
      }
      if (r.bottom >= (window.innerHeight - 10) && r.height > 0 && r.height <= 220 && r.width >= vw * 0.55) {
        el.style.setProperty('display', 'none', 'important');
      }
    }
  }

  window.scrollTo(0, 0);

  const hero = document.querySelector('figure.catalog-cover, .catalog-cover, main > *:first-child, main');
  if (hero) {
    const r = hero.getBoundingClientRect();
    if (r.top > 2 && r.top <= 220) {
      window.scrollBy(0, Math.round(r.top));
    }
  }

  const creatorEl = document.querySelector(
    '[data-testid="intl.product.cover.creator-name"], ' +
    '.catalog-cover__caption [class*="baseText"], ' +
    '.catalog-cover__creator, ' +
    '.catalog-cover__sub-title'
  );
  if (creatorEl) {
    const row = creatorEl.parentElement || creatorEl;
    const cr = row.getBoundingClientRect();
    if (cr.bottom > 160 && cr.bottom <= 780) {
      return { cropHeight: Math.round(cr.bottom + 24) };
    }
  }

  const coverImg = document.querySelector('.catalog-cover__image');
  if (coverImg) {
    const ir = coverImg.getBoundingClientRect();
    if (ir.bottom > 200 && ir.bottom <= 780) {
      return { cropHeight: Math.round(ir.bottom + 12) };
    }
  }

  return { cropHeight: 720 };
})()
"""


# 可以拍照了嗎。課程頁只看封面圖、字型、標題與講師名字：標題會淡入，太早拍會只有底圖；
# 頁面下方的圖要捲動才載入，等不到，所以不列入條件
_HERO_READY_JS = r"""
((needCaption) => {
  if (!needCaption) {
    return document.readyState === 'complete' && Array.from(document.images).slice(0, 8).every(i => i.complete);
  }
  const covers = Array.from(document.querySelectorAll('.catalog-cover img'));
  if (document.fonts.status !== 'loaded' || !covers.every(i => i.complete || i.loading === 'lazy')) return false;
  const shown = (selector) => {
    const el = document.querySelector(selector);
    if (!el || !el.textContent.trim() || el.getBoundingClientRect().height < 1) return false;
    for (let node = el; node; node = node.parentElement) {
      const style = window.getComputedStyle(node);
      if (style.visibility === 'hidden' || Number(style.opacity) < 0.99) return false;
    }
    return true;
  };
  return shown('[data-testid="intl.product.cover.title"], .catalog-cover__caption-title')
    && shown('[data-testid="intl.product.cover.creator-name"], .catalog-cover__creator');
})(__NEED_CAPTION__)
"""


def _is_http_url(url: str) -> bool:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def is_generic_logo_image_url(image_url: str) -> bool:
    """判斷圖片網址是否為網站通用預設 Logo（例如 coloso-opengraph.png），避免誤當成課程封面。"""
    cleaned = (image_url or "").strip()
    if not cleaned:
        return True
    try:
        path_and_query = urlsplit(cleaned).path
    except ValueError:
        path_and_query = cleaned
    return bool(_GENERIC_LOGO_URL_RE.search(path_and_query))


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _clean_page_title(raw_title: str, site_name: str = "") -> str:
    title = _clean_whitespace(raw_title)
    if not title:
        return ""
    for pattern in _SITE_SUFFIX_PATTERNS:
        cleaned = pattern.sub("", title).strip()
        if cleaned:
            title = cleaned
    if site_name:
        escaped = re.escape(site_name.strip())
        if escaped:
            cleaned = re.sub(rf"\s*[\|\-–—·•]\s*{escaped}\s*$", "", title, flags=re.IGNORECASE).strip()
            if cleaned:
                title = cleaned
    if title.casefold() in _BRAND_ONLY_TITLES:
        return ""
    return title


def extract_artist_from_text(text: str) -> str:
    """從文字段落辨識繪師／講師名稱。"""
    cleaned = _clean_whitespace(text)
    if not cleaned:
        return ""
    for pattern in _ARTIST_TEXT_PATTERNS:
        m = pattern.search(cleaned)
        if m:
            candidate = _clean_whitespace(m.group(1)).strip(" -–—|:：,'\"()（）[]【】")
            if 1 <= len(candidate) <= 32 and candidate.casefold() not in _BRAND_ONLY_TITLES:
                return candidate
    return ""


def _parse_float_price(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    m = re.search(r"\d+(?:\.\d{1,2})?", text)
    if not m:
        return None
    try:
        num = float(m.group(0))
        return num if num >= 0 else None
    except ValueError:
        return None


def extract_price_from_text(text: str) -> tuple[float | None, str]:
    """從文字中擷取明確帶有幣別標記的價格（例如 'USD 180.00'、'NT$ 3,200'）。"""
    cleaned = _clean_whitespace(text)
    if not cleaned:
        return None, ""
    for pattern, currency in _TEXT_PRICE_PATTERNS:
        m = pattern.search(cleaned)
        if m:
            val = _parse_float_price(m.group(1))
            if val is not None and val > 0:
                return val, currency
    return None, ""


def _dedup_clean_tags(candidates: list[str], *, title: str = "", max_tags: int = 3) -> tuple[str, ...]:
    out: list[str] = []
    seen: set[str] = set()
    title_cf = title.strip().casefold()
    for raw in candidates:
        tag = _clean_whitespace(raw).strip("#＞>/\\|｜,，")
        if not tag or len(tag) > 24:
            continue
        cf = tag.casefold()
        if cf in _IGNORED_BREADCRUMB_LABELS or cf in _BRAND_ONLY_TITLES:
            continue
        if title_cf and cf == title_cf:
            continue
        if cf not in seen:
            seen.add(cf)
            out.append(tag)
            if len(out) >= max_tags:
                break
    return tuple(out)


class _CourseMetaHTMLParser(HTMLParser):
    """HTML 中繼資料與關鍵課程區塊解析器（og/twitter meta、主視覺標題／繪師／分類、JSON-LD、Next.js）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.h1_candidates: list[str] = []
        self.hero_title_parts: list[str] = []
        self.hero_creator_parts: list[str] = []
        self.category_nav_links: list[str] = []
        self.price_texts: list[str] = []
        self.json_ld_blocks: list[str] = []
        self.next_data_blocks: list[str] = []
        self.next_f_scripts: list[str] = []

        self._in_title = False
        self._in_h1 = False
        self._h1_buf: list[str] = []
        self._in_hero_title = False
        self._hero_title_tag = ""
        self._in_hero_creator = False
        self._hero_creator_tag = ""
        self._cat_nav_depth = 0
        self._in_cat_link = False
        self._cat_link_buf: list[str] = []
        self._in_price_tag = False
        self._price_tag_name = ""
        self._price_buf: list[str] = []
        self._script_mode: str = ""  # "jsonld" | "nextdata" | "inline" | ""
        self._script_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls = attr_map.get("class", "")
        testid = attr_map.get("data-testid", "")

        if self._cat_nav_depth > 0:
            self._cat_nav_depth += 1
            if tag_l == "a":
                self._in_cat_link = True
                self._cat_link_buf = []

        if tag_l == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").strip().lower()
            content = attr_map.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif tag_l == "title":
            self._in_title = True
        elif tag_l == "h1" and len(self.h1_candidates) < 4:
            self._in_h1 = True
            self._h1_buf = []
        elif tag_l == "nav" and "catalog-category" in cls and self._cat_nav_depth == 0:
            self._cat_nav_depth = 1
        elif tag_l == "script":
            stype = attr_map.get("type", "").strip().lower()
            sid = attr_map.get("id", "").strip()
            src = attr_map.get("src", "").strip()
            if "ld+json" in stype:
                self._script_mode = "jsonld"
                self._script_buf = []
            elif sid == "__NEXT_DATA__":
                self._script_mode = "nextdata"
                self._script_buf = []
            elif not src and stype in ("", "text/javascript", "application/javascript"):
                self._script_mode = "inline"
                self._script_buf = []

        if not self.hero_title_parts and not self._in_hero_title:
            if testid == "intl.product.cover.title" or "catalog-cover__caption-title" in cls:
                self._in_hero_title = True
                self._hero_title_tag = tag_l

        if not self.hero_creator_parts and not self._in_hero_creator:
            if testid == "intl.product.cover.creator-name":
                self._in_hero_creator = True
                self._hero_creator_tag = tag_l

        if not self._in_price_tag and (
            "sale-price__view" in cls or "default-price__view" in cls
        ):
            self._in_price_tag = True
            self._price_tag_name = tag_l
            self._price_buf = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title":
            self._in_title = False
        elif tag_l == "h1" and self._in_h1:
            self._in_h1 = False
            txt = _clean_whitespace("".join(self._h1_buf))
            if txt and txt.casefold() not in _BRAND_ONLY_TITLES:
                self.h1_candidates.append(txt)
            self._h1_buf = []

        if self._in_hero_title and tag_l == self._hero_title_tag:
            self._in_hero_title = False
        if self._in_hero_creator and tag_l == self._hero_creator_tag:
            self._in_hero_creator = False
        if self._in_price_tag and tag_l == self._price_tag_name:
            self._in_price_tag = False
            ptxt = _clean_whitespace("".join(self._price_buf))
            if ptxt:
                self.price_texts.append(ptxt)
            self._price_buf = []

        if self._cat_nav_depth > 0:
            if tag_l == "a" and self._in_cat_link:
                self._in_cat_link = False
                ctxt = _clean_whitespace("".join(self._cat_link_buf))
                if ctxt:
                    self.category_nav_links.append(ctxt)
                self._cat_link_buf = []
            self._cat_nav_depth -= 1

        if tag_l == "script" and self._script_mode:
            raw = "".join(self._script_buf).strip()
            if raw:
                if self._script_mode == "jsonld":
                    self.json_ld_blocks.append(raw)
                elif self._script_mode == "nextdata":
                    self.next_data_blocks.append(raw)
                elif self._script_mode == "inline" and "self.__next_f.push" in raw:
                    self.next_f_scripts.append(raw)
            self._script_mode = ""
            self._script_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_h1:
            self._h1_buf.append(data)
        if self._in_hero_title:
            self.hero_title_parts.append(data)
        if self._in_hero_creator:
            self.hero_creator_parts.append(data)
        if self._in_cat_link:
            self._cat_link_buf.append(data)
        if self._in_price_tag:
            self._price_buf.append(data)
        if self._script_mode:
            self._script_buf.append(data)


def _extract_name_field(val: object) -> str:
    if isinstance(val, str):
        return _clean_whitespace(val)
    if isinstance(val, dict):
        name = val.get("name") or val.get("publicName") or val.get("alternateName") or ""
        return _clean_whitespace(str(name)) if name else ""
    if isinstance(val, list):
        for item in val:
            found = _extract_name_field(item)
            if found:
                return found
    return ""


def _extract_image_field(val: object) -> str:
    if isinstance(val, str):
        cand = val.strip()
        return "" if is_generic_logo_image_url(cand) else cand
    if isinstance(val, dict):
        url = val.get("url") or val.get("contentUrl") or ""
        cand = str(url).strip() if url else ""
        return "" if is_generic_logo_image_url(cand) else cand
    if isinstance(val, list):
        for item in val:
            found = _extract_image_field(item)
            if found:
                return found
    return ""


def _parse_json_ld_blocks(blocks: list[str]) -> dict[str, object]:
    result: dict[str, object] = {}
    breadcrumb_tags: list[str] = []
    category_tags: list[str] = []

    def _visit(node: object) -> None:
        if isinstance(node, list):
            for elem in node:
                _visit(elem)
            return
        if not isinstance(node, dict):
            return

        if "@graph" in node:
            _visit(node["@graph"])

        raw_type = node.get("@type", "")
        types = (
            [str(t).lower() for t in raw_type]
            if isinstance(raw_type, list)
            else [str(raw_type).lower()]
        )

        if "breadcrumblist" in types:
            elems = node.get("itemListElement")
            if isinstance(elems, list):
                for el in elems:
                    if isinstance(el, dict):
                        name = _extract_name_field(el.get("name") or el.get("item"))
                        if name:
                            breadcrumb_tags.append(name)
            return

        is_relevant = any(
            t in ("course", "product", "creativework", "videoobject", "article", "webpage")
            for t in types
        )
        if not is_relevant:
            return

        if not result.get("title"):
            name = node.get("name") or node.get("headline")
            if isinstance(name, str) and name.strip():
                cleaned = _clean_whitespace(name)
                if cleaned.casefold() not in _BRAND_ONLY_TITLES:
                    result["title"] = cleaned

        if not result.get("instructor"):
            for key in ("instructor", "creator", "author", "provider"):
                if key == "provider" and "course" not in types:
                    continue
                cand = _extract_name_field(node.get(key))
                if cand and cand.casefold() not in _BRAND_ONLY_TITLES:
                    result["instructor"] = cand
                    break

        if not result.get("image_url"):
            img = _extract_image_field(node.get("image") or node.get("thumbnailUrl"))
            if img:
                result["image_url"] = img

        for cat_key in ("category", "genre"):
            cat_val = node.get(cat_key)
            if isinstance(cat_val, str) and cat_val.strip():
                for part in re.split(r"[>/＞,，]", cat_val):
                    if part.strip():
                        category_tags.append(part.strip())
            elif isinstance(cat_val, list):
                for item in cat_val:
                    cname = _extract_name_field(item)
                    if cname:
                        category_tags.append(cname)

        if result.get("price_amount") is None and "offers" in node:
            offers = node["offers"]
            offer_list = offers if isinstance(offers, list) else [offers]
            for offer in offer_list:
                if isinstance(offer, dict):
                    p = _parse_float_price(offer.get("price") or offer.get("lowPrice"))
                    cur = str(offer.get("priceCurrency") or "").strip().upper()
                    if p is not None:
                        result["price_amount"] = p
                        if cur in CURRENCY_PREFIXES:
                            result["price_currency"] = cur
                        break

    for raw in blocks:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        _visit(data)

    if category_tags:
        result["tags"] = category_tags
    elif breadcrumb_tags:
        result["tags"] = breadcrumb_tags

    return result


def _parse_next_data_blocks(blocks: list[str]) -> dict[str, object]:
    result: dict[str, object] = {}

    def _walk(node: object, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(node, list):
            for item in node[:20]:
                _walk(item, depth + 1)
            return
        if not isinstance(node, dict):
            return

        for key, val in node.items():
            kl = key.lower()
            if isinstance(val, str) and val.strip():
                if not result.get("instructor") and kl in _NEXT_INSTRUCTOR_KEYS:
                    cleaned = _clean_whitespace(val)
                    if 1 <= len(cleaned) <= 40 and cleaned.casefold() not in _BRAND_ONLY_TITLES:
                        result["instructor"] = cleaned
                elif not result.get("title") and kl in _NEXT_TITLE_KEYS:
                    cleaned = _clean_whitespace(val)
                    if 2 <= len(cleaned) <= 160 and cleaned.casefold() not in _BRAND_ONLY_TITLES:
                        result["title"] = cleaned
                elif not result.get("image_url") and kl in (
                    "mobilecoverimage",
                    "desktopcoverimage",
                    "desktopcardasset",
                    "coverimage",
                    "coverimageurl",
                    "thumbnailurl",
                ):
                    if _is_http_url(val) and not is_generic_logo_image_url(val):
                        result["image_url"] = val.strip()
            elif isinstance(val, (dict, list)):
                if not result.get("instructor") and kl in (
                    "instructor",
                    "creators",
                    "creator",
                    "teacher",
                    "artist",
                    "lecturer",
                ):
                    name = _extract_name_field(val)
                    if 1 <= len(name) <= 40 and name.casefold() not in _BRAND_ONLY_TITLES:
                        result["instructor"] = name
                _walk(val, depth + 1)

    for raw in blocks:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        _walk(data, 0)

    return result


def _parse_next_f_scripts(scripts: list[str]) -> dict[str, object]:
    """解析 Next.js App Router (RSC `self.__next_f.push`) 內嵌課程結構資料（如 Coloso）。"""
    if not scripts:
        return {}

    chunks: list[str] = []
    for raw_script in scripts:
        for s_lit in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', raw_script, flags=re.S):
            try:
                decoded = json.loads(s_lit)
                if isinstance(decoded, str):
                    chunks.append(decoded)
            except (json.JSONDecodeError, ValueError):
                continue

    if not chunks:
        return {}

    combined = "\n".join(chunks)
    result: dict[str, object] = {}

    m_title = re.search(r'"publicTitle"\s*:\s*"((?:[^"\\]|\\.)+)"', combined)
    if m_title:
        try:
            result["title"] = _clean_whitespace(json.loads(f'"{m_title.group(1)}"'))
        except ValueError:
            result["title"] = _clean_whitespace(m_title.group(1))

    m_creator = re.search(r'"creators"\s*:\s*\[\s*\{[^}]*?"publicName"\s*:\s*"((?:[^"\\]|\\.)+)"', combined)
    if m_creator:
        try:
            result["instructor"] = _clean_whitespace(json.loads(f'"{m_creator.group(1)}"'))
        except ValueError:
            result["instructor"] = _clean_whitespace(m_creator.group(1))
    else:
        m_desc = re.search(r'"publicDescription"\s*:\s*"((?:[^"\\]|\\.)+)"', combined)
        if m_desc:
            try:
                desc_val = json.loads(f'"{m_desc.group(1)}"')
            except ValueError:
                desc_val = m_desc.group(1)
            extracted = extract_artist_from_text(desc_val)
            if extracted:
                result["instructor"] = extracted

    for img_key in ("mobileCoverImage", "desktopCoverImage", "desktopCardAsset"):
        m_img = re.search(rf'"{img_key}"\s*:\s*"(https?://(?:[^"\\]|\\.)+)"', combined)
        if m_img:
            cand = m_img.group(1).replace(r"\/", "/").strip()
            if not is_generic_logo_image_url(cand):
                result["image_url"] = cand
                break

    m_captions = re.search(r'"captions"\s*:\s*"([^"]+)"', combined)
    if m_captions:
        result["captions"] = m_captions.group(1).strip()

    m_assets = re.search(r'"assets"\s*:\s*"([^"]+)"', combined)
    if m_assets and m_assets.group(1).strip():
        result["has_assets"] = True

    return result


def _infer_subtitle_and_assets(
    *,
    html_text: str,
    base_url: str,
    captions_code: str,
    next_f_has_assets: bool,
) -> tuple[str, bool | None]:
    """根據結構化字幕代碼、網址版本與頁面內文自動推斷字幕類型與是否附贈素材。"""
    subtitle_type = ""
    url_path_lower = urlsplit(base_url).path.lower().rstrip("/")
    slug = url_path_lower.rsplit("/", 1)[-1] if "/" in url_path_lower else url_path_lower

    if captions_code:
        tokens = {tok.strip().lower() for tok in captions_code.split(",") if tok.strip()}
        is_zh_edition = bool(re.search(r"-(?:zh-tw|zh-hk|tw|hk|zh)$", slug))
        is_cn_edition = slug.endswith("-cn") or slug.endswith("-zh-cn")

        if any(t in ("zhtw", "zh-tw", "zh_tw", "zh-hant") for t in tokens):
            subtitle_type = (
                SubtitleType.ZH_TW.value if is_zh_edition else SubtitleType.MACHINE_ZH.value
            )
        elif any(t in ("zhcn", "zh-cn", "zh_cn", "zh-hans") for t in tokens):
            subtitle_type = (
                SubtitleType.ZH_CN.value if is_cn_edition else SubtitleType.MACHINE_ZH.value
            )
        elif tokens:
            subtitle_type = SubtitleType.FOREIGN.value

    if not subtitle_type:
        if re.search(r"繁體中文字幕|繁中字幕", html_text):
            subtitle_type = SubtitleType.ZH_TW.value
        elif re.search(r"簡體中文字幕|简体中文字幕|簡中字幕", html_text):
            subtitle_type = SubtitleType.ZH_CN.value
        elif re.search(r"AI\s*中文字幕|機翻中字|機器翻譯字幕", html_text, re.I):
            subtitle_type = SubtitleType.MACHINE_ZH.value
        elif re.search(r"提供(?:英文|日文|韓文|英語|日語|韓語)字幕", html_text):
            subtitle_type = SubtitleType.FOREIGN.value

    has_assets: bool | None = True if (next_f_has_assets or _ASSETS_HINT_RE.search(html_text)) else None
    return subtitle_type, has_assets


def parse_html_metadata(html_text: str, base_url: str) -> dict[str, object]:
    """純函式解析 HTML 字串，回傳標題、繪師、主分類標籤、非 Logo 封面圖網址、價格、字幕與素材。

    `cover_urls` 是依優先順序排列的封面圖網址，第一個和 `image_url` 相同。
    """
    parser = _CourseMetaHTMLParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass

    meta = parser.meta
    site_name = meta.get("og:site_name", "")
    json_ld = _parse_json_ld_blocks(parser.json_ld_blocks)
    next_data = _parse_next_data_blocks(parser.next_data_blocks)
    next_f = _parse_next_f_scripts(parser.next_f_scripts)

    hero_dom_title = _clean_whitespace("".join(parser.hero_title_parts))
    hero_dom_creator = _clean_whitespace("".join(parser.hero_creator_parts))

    # 優先採用頁面主視覺完整標題（如 Coloso 的 publicTitle / hero title），避免被截短版 og:title 蓋過
    raw_title = (
        str(next_f.get("title") or "")
        or hero_dom_title
        or meta.get("og:title")
        or meta.get("twitter:title")
        or str(json_ld.get("title") or "")
        or str(next_data.get("title") or "")
        or _clean_whitespace("".join(parser.title_parts))
        or (parser.h1_candidates[0] if parser.h1_candidates else "")
    )
    title = _clean_page_title(raw_title, site_name=site_name)

    parsed_url = parse_course_url(base_url)
    instructor = (
        str(next_f.get("instructor") or "")
        or hero_dom_creator
        or str(json_ld.get("instructor") or "")
        or str(next_data.get("instructor") or "")
        or _clean_whitespace(meta.get("author") or meta.get("article:author") or "")
        or extract_artist_from_text(raw_title)
        or extract_artist_from_text(meta.get("og:description") or meta.get("description") or "")
        or parsed_url.guessed_instructor
    )
    if instructor and (
        (site_name and instructor.casefold() == site_name.casefold())
        or instructor.casefold() in _BRAND_ONLY_TITLES
    ):
        instructor = parsed_url.guessed_instructor or ""
    if instructor:  # 有些網站把講師接在課名後面
        title = re.sub(rf"\s*\|\s*{re.escape(instructor)}\s*$", "", title) or title

    # 挑選真實封面圖（嚴格過濾官網通用預設 Logo 如 coloso-opengraph.png）
    image_candidates = [
        meta.get("og:image:secure_url", ""),
        meta.get("og:image", ""),
        meta.get("twitter:image", ""),
        meta.get("twitter:image:src", ""),
        str(json_ld.get("image_url") or ""),
        str(next_data.get("image_url") or ""),
        str(next_f.get("image_url") or ""),
    ]
    image_url = ""
    for cand in image_candidates:
        cand_s = cand.strip()
        if cand_s and not is_generic_logo_image_url(cand_s):
            image_url = urljoin(base_url, cand_s)
            break

    # 分類標籤：只取主分類與子分類（最多 2~3 個精簡分類，不塞入大量長尾關鍵字）
    raw_tag_candidates: list[str] = []
    if parser.category_nav_links:
        raw_tag_candidates.extend(parser.category_nav_links)
    elif json_ld.get("tags"):
        raw_tag_candidates.extend(str(t) for t in json_ld["tags"])  # type: ignore[index]
    elif meta.get("article:section"):
        raw_tag_candidates.append(meta["article:section"])

    max_cat_count = 2 if parser.category_nav_links else 3
    tags = _dedup_clean_tags(raw_tag_candidates, title=title, max_tags=max_cat_count)

    # 價格與幣別
    price_amount = json_ld.get("price_amount")
    price_currency = str(json_ld.get("price_currency") or "")
    if price_amount is None:
        meta_price = meta.get("product:price:amount") or meta.get("og:price:amount")
        meta_cur = (meta.get("product:price:currency") or meta.get("og:price:currency") or "").upper()
        parsed_p = _parse_float_price(meta_price)
        if parsed_p is not None:
            price_amount = parsed_p
            if meta_cur in CURRENCY_PREFIXES:
                price_currency = meta_cur
    if price_amount is None and parser.price_texts:
        for ptxt in parser.price_texts:
            p_val, p_cur = extract_price_from_text(ptxt)
            if p_val is not None:
                price_amount = p_val
                price_currency = p_cur
                break

    subtitle_type, has_assets = _infer_subtitle_and_assets(
        html_text=html_text,
        base_url=base_url,
        captions_code=str(next_f.get("captions") or ""),
        next_f_has_assets=bool(next_f.get("has_assets")),
    )

    result: dict[str, object] = {
        "title": title,
        "instructor": instructor,
        "image_url": image_url,
        "cover_urls": (image_url,) if image_url else (),
        "price_amount": price_amount,
        "price_currency": price_currency,
        "tags": tags,
        "subtitle_type": subtitle_type,
        "has_assets": has_assets,
    }
    if fastcampus.is_fastcampus_url(base_url) and (course := fastcampus.parse_course_page(html_text)):
        result.update(_fastcampus_fields(course, share_image_url=image_url))
    return result


def _fastcampus_fields(course: fastcampus.FastCampusCourse, *, share_image_url: str) -> dict[str, object]:
    """Fast Campus 的課程資料換成 `parse_html_metadata` 的欄位。"""
    subtitle_type = ""
    if course.has_captions is not None:
        subtitle_type = (SubtitleType.FOREIGN if course.has_captions else SubtitleType.NONE).value
    # 分享用的圖上面有課名與網站標誌，而且比較小，只在沒有更好的圖時使用
    cover_urls = tuple(dict.fromkeys(filter(None, (*course.cover_urls, share_image_url))))
    return {
        "title": course.title,
        "instructor": course.instructor,
        "image_url": cover_urls[0] if cover_urls else "",
        "cover_urls": cover_urls,
        "price_amount": course.price,
        "price_currency": course.currency,
        "tags": _dedup_clean_tags(list(course.tags), title=course.title, max_tags=2),
        "subtitle_type": subtitle_type,
        "has_assets": True if course.has_assets else None,
    }


def _fetch_url_bytes(url: str, *, max_bytes: int, timeout: float, referer: str = "") -> tuple[bytes, str]:
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,ko;q=0.7,en;q=0.6",
    }
    if referer:
        headers["Referer"] = referer
    # 網址裡的中文、韓文要先編碼，否則連線會直接失敗；已經編碼過的 % 不動
    req = Request(quote(url, safe="%/:=&?~#+!$,;'@()*[]"), headers=headers)
    with urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        data = resp.read(max_bytes)
        return data, charset


def _as_webp(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.convert("RGBA" if img.has_transparency_data else "RGB").save(out, format="WEBP", quality=95)
    return out.getvalue()


def download_valid_image_bytes(image_url: str, *, referer: str = "", timeout: float = 10.0) -> bytes | None:
    """下載網路圖片並以 Pillow 驗證為有效且非過小圖示的封面圖；AVIF 等介面不會顯示的格式轉成 WebP。"""
    if not _is_http_url(image_url) or is_generic_logo_image_url(image_url):
        return None
    try:
        raw, _ = _fetch_url_bytes(
            image_url,
            max_bytes=_MAX_IMAGE_BYTES,
            timeout=timeout,
            referer=referer,
        )
        if not raw or len(raw) >= _MAX_IMAGE_BYTES:  # 達到上限表示沒有下載完整
            return None
        with Image.open(io.BytesIO(raw)) as img:
            if img.width < _MIN_COVER_WIDTH or img.height < _MIN_COVER_HEIGHT:
                return None
            return raw if img.format in _DISPLAYABLE_FORMATS else _as_webp(img)
    except (HTTPError, URLError, TimeoutError, OSError, UnidentifiedImageError, ValueError):
        return None


def _image_width(raw: bytes) -> int:
    try:
        with Image.open(io.BytesIO(raw)) as img:
            return img.width
    except (UnidentifiedImageError, OSError):
        return 0


def _download_best_cover(urls: tuple[str, ...], *, referer: str, timeout: float) -> bytes | None:
    """依序下載，用第一張夠大的；每一張都太小時，用其中最寬的。"""
    best: bytes | None = None
    best_width = -1
    for url in urls:
        raw = download_valid_image_bytes(url, referer=referer, timeout=timeout)
        width = _image_width(raw) if raw else -1
        if width > best_width:
            best, best_width = raw, width
        if best_width >= _GOOD_COVER_WIDTH:
            break
    return best


def find_headless_browsers() -> list[Path]:
    """本機可用的 Microsoft Edge 與 Google Chrome，依嘗試順序排列；前一個沒有結果就換下一個。"""
    candidates: list[Path] = []
    pf_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    local_app = os.environ.get("LOCALAPPDATA", "")

    candidates.extend(
        [
            Path(pf_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    )
    if local_app:
        candidates.append(Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe")
        candidates.append(Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe")

    found = [path for path in dict.fromkeys(candidates) if path.is_file()]
    if found:
        return found
    return [Path(exe) for name in ("msedge", "chrome", "chromium") if (exe := shutil.which(name))]


# Edge 預設會重新啟動自己再結束原本的程序：拿不到輸出，也沒辦法關掉它。第二個參數讓它直接執行；Chrome 會忽略
_HEADLESS_ARGS = ("--headless=new", "--edge-skip-compat-layer-relaunch")


def _stop_browser(proc: subprocess.Popen) -> None:
    """連同子程序一起關掉。Chrome 會再啟動一組程序，只結束最外層的話，其餘會留在背景拖慢電腦。"""
    if proc.poll() is None and os.name == "nt":
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
        try:
            subprocess.run(
                [str(taskkill), "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.kill()
        proc.wait(timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass


def _run_browser(cmd: list[str], *, timeout: float) -> bytes:
    """執行一次就結束的瀏覽器指令，回傳輸出內容；逾時會整組關掉。"""
    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        try:
            return proc.communicate(timeout=timeout)[0] or b""
        except subprocess.TimeoutExpired:
            return b""
        finally:
            _stop_browser(proc)


# ---------------------------------------------------------------------------
# 輕量級標準庫 CDP WebSocket 客戶端（支援隱藏頂部導覽列與 Cookie 遮罩後再截圖）
# ---------------------------------------------------------------------------


def _cdp_ws_connect(host: str, port: int, path: str, timeout: float = 4.0) -> socket.socket:
    sock = socket.create_connection((host, port), timeout=timeout)
    key = base64.b64encode(b"courseshelf-cdp1").decode("ascii")
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(req.encode("ascii"))
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            sock.close()
            raise OSError("CDP WebSocket handshake closed")
        buf += chunk
    return sock


def _cdp_ws_send(sock: socket.socket, payload: dict[str, object]) -> None:
    data = json.dumps(payload).encode("utf-8")
    mask = b"\x37\xfa\x21\x3d"
    header = bytearray([0x81])
    n = len(data)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)


def _cdp_ws_recv(sock: socket.socket, target_id: int, deadline: float) -> dict[str, object]:
    buf = bytearray()

    def _read_exact(count: int) -> bytes:
        while len(buf) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("CDP WebSocket read timeout")
            sock.settimeout(max(0.15, remaining))
            chunk = sock.recv(65536)
            if not chunk:
                raise OSError("CDP WebSocket closed")
            buf.extend(chunk)
        out = bytes(buf[:count])
        del buf[:count]
        return out

    while time.monotonic() < deadline:
        b1, b2 = _read_exact(2)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _read_exact(8))[0]
        mask_key = _read_exact(4) if masked else b""
        payload = _read_exact(length)
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        if opcode == 0x8:
            raise OSError("CDP WebSocket close frame")
        if opcode == 0x9:
            continue
        if opcode == 0x1:
            msg = json.loads(payload.decode("utf-8", errors="replace"))
            if isinstance(msg, dict) and msg.get("id") == target_id:
                return msg
    raise TimeoutError("CDP response timeout")


def _capture_screenshot_via_cdp(
    browser: Path,
    url: str,
    *,
    remove_top_header: bool = True,
    timeout: float = 20.0,
) -> bytes | None:
    """透過本機無頭瀏覽器 CDP 協定移除頂部導覽列與彈窗遮罩後，拍攝乾淨、寬 1920 像素的主視覺截圖。"""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock_probe:
            sock_probe.bind(("127.0.0.1", 0))
            port = sock_probe.getsockname()[1]
    except OSError:
        return None

    is_coloso = parse_course_url(url).is_coloso
    viewport_w = 960 if is_coloso else 1280
    # 只有課程頁有標題與講師名字；分類頁等其他頁面不必等
    need_caption = is_coloso and "/products/" in urlsplit(url).path
    ready_js = _HERO_READY_JS.replace("__NEED_CAPTION__", "true" if need_caption else "false")
    deadline = time.monotonic() + timeout
    try:
        with tempfile.TemporaryDirectory(prefix="courseshelf_cdp_", ignore_cleanup_errors=True) as tmpdir:
            user_data_dir = Path(tmpdir) / "profile"
            proc = subprocess.Popen(
                [
                    str(browser),
                    *_HEADLESS_ARGS,
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--mute-audio",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--lang=zh-TW",
                    f"--user-agent={_USER_AGENT}",
                    f"--user-data-dir={user_data_dir}",
                    f"--window-size={viewport_w},820",
                    f"--remote-debugging-port={port}",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            try:
                targets: list[dict[str, object]] = []
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        return None  # 瀏覽器一開就結束，等下去也不會有回應
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1.0) as resp:
                            loaded = json.loads(resp.read().decode("utf-8", errors="replace"))
                            if isinstance(loaded, list) and loaded:
                                targets = loaded
                                break
                    except Exception:
                        time.sleep(0.12)

                ws_url = ""
                for t in targets:
                    if isinstance(t, dict) and t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                        ws_url = str(t["webSocketDebuggerUrl"])
                        break
                if not ws_url:
                    return None

                ws_path = "/" + ws_url.split("/", 3)[3]
                ws = _cdp_ws_connect("127.0.0.1", port, ws_path, timeout=4.0)
                try:
                    _cdp_ws_send(
                        ws,
                        {
                            "id": 1,
                            "method": "Emulation.setDeviceMetricsOverride",
                            "params": {
                                "width": viewport_w,
                                "height": 820,
                                "deviceScaleFactor": _SCREENSHOT_WIDTH / viewport_w,
                                "mobile": False,
                            },
                        },
                    )
                    _cdp_ws_recv(ws, 1, deadline)

                    _cdp_ws_send(ws, {"id": 2, "method": "Page.enable"})
                    _cdp_ws_recv(ws, 2, deadline)

                    _cdp_ws_send(ws, {"id": 3, "method": "Page.navigate", "params": {"url": url}})
                    _cdp_ws_recv(ws, 3, deadline)

                    wait_end = min(deadline - 4.0, time.monotonic() + (12.0 if need_caption else 4.8))
                    req_id = 10
                    while time.monotonic() < wait_end:
                        req_id += 1
                        _cdp_ws_send(
                            ws,
                            {
                                "id": req_id,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": ready_js,
                                    "returnByValue": True,
                                },
                            },
                        )
                        res = _cdp_ws_recv(ws, req_id, deadline)
                        val = (
                            res.get("result", {})  # type: ignore[union-attr]
                            .get("result", {})
                            .get("value")
                        )
                        if val is True:
                            break
                        time.sleep(0.22)

                    time.sleep(0.3)

                    clip_h = 720
                    if remove_top_header:
                        req_id += 1
                        _cdp_ws_send(
                            ws,
                            {
                                "id": req_id,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": _PREPARE_CLEAN_HERO_JS,
                                    "returnByValue": True,
                                },
                            },
                        )
                        prep_res = _cdp_ws_recv(ws, req_id, deadline)
                        prep_val = (
                            prep_res.get("result", {})  # type: ignore[union-attr]
                            .get("result", {})
                            .get("value")
                        )
                        if isinstance(prep_val, dict):
                            cand_h = int(prep_val.get("cropHeight") or 720)
                            if 160 <= cand_h <= 780:
                                clip_h = cand_h
                        time.sleep(0.1)

                    req_id += 1
                    _cdp_ws_send(
                        ws,
                        {
                            "id": req_id,
                            "method": "Page.captureScreenshot",
                            "params": {
                                "format": "png",
                                "clip": {
                                    "x": 0,
                                    "y": 0,
                                    "width": viewport_w,
                                    "height": clip_h,
                                    "scale": 1,
                                },
                            },
                        },
                    )
                    shot_msg = _cdp_ws_recv(ws, req_id, deadline)
                    b64_data = shot_msg.get("result", {}).get("data", "")  # type: ignore[union-attr]
                    if not isinstance(b64_data, str) or not b64_data:
                        return None
                    raw = base64.b64decode(b64_data)
                    with Image.open(io.BytesIO(raw)) as img:
                        if img.width < _MIN_COVER_WIDTH or img.height < _MIN_COVER_HEIGHT:
                            return None
                    return raw
                finally:
                    try:
                        ws.close()
                    except OSError:
                        pass
            finally:
                _stop_browser(proc)
    except Exception:
        return None


def _capture_screenshot_via_cli(browser: Path, url: str, *, timeout: float = 20.0) -> bytes | None:
    """備援截圖模式：直接以無頭瀏覽器 `--screenshot` 參數拍攝。"""
    try:
        with tempfile.TemporaryDirectory(prefix="courseshelf_shot_", ignore_cleanup_errors=True) as tmpdir:
            out_png = Path(tmpdir) / "capture.png"
            user_data_dir = Path(tmpdir) / "profile"
            cmd = [
                str(browser),
                *_HEADLESS_ARGS,
                "--disable-gpu",
                "--hide-scrollbars",
                "--mute-audio",
                "--no-first-run",
                "--no-default-browser-check",
                "--lang=zh-TW",
                f"--user-data-dir={user_data_dir}",
                "--window-size=1280,720",
                f"--force-device-scale-factor={_SCREENSHOT_WIDTH / 1280}",
                "--virtual-time-budget=3500",
                f"--screenshot={out_png}",
                url,
            ]
            _run_browser(cmd, timeout=timeout)
            if not out_png.is_file():
                return None
            raw = out_png.read_bytes()
            if not raw:
                return None
            with Image.open(io.BytesIO(raw)) as img:
                if img.width < _MIN_COVER_WIDTH or img.height < _MIN_COVER_HEIGHT:
                    return None
            return raw
    except (subprocess.SubprocessError, OSError, UnidentifiedImageError, ValueError):
        return None


def capture_webpage_screenshot_bytes(
    url: str,
    *,
    remove_top_header: bool = True,
    timeout: float = 20.0,
) -> bytes | None:
    """以本機 Edge / Chrome 無頭模式拍攝寬 1920 像素的課程主視覺截圖，含標題與講師名字（自動去除頂部導覽列與彈窗遮罩）。"""
    if not _is_http_url(url):
        return None
    for browser in find_headless_browsers():
        shot = _capture_screenshot_via_cdp(
            browser,
            url,
            remove_top_header=remove_top_header,
            timeout=timeout,
        ) or _capture_screenshot_via_cli(browser, url, timeout=timeout)
        if shot is not None:
            return shot
    return None


def dump_rendered_dom_via_browser(url: str, *, timeout: float = 12.0) -> str:
    """當靜態 HTTP 無法取得標題（SPA 動態網站或 403）時，以無頭瀏覽器取得渲染後 DOM。"""
    if not _is_http_url(url):
        return ""
    for browser in find_headless_browsers():
        html_text = _dump_dom(browser, url, timeout=timeout)
        if html_text:
            return html_text
    return ""


def _dump_dom(browser: Path, url: str, *, timeout: float) -> str:
    try:
        with tempfile.TemporaryDirectory(prefix="courseshelf_dom_", ignore_cleanup_errors=True) as tmpdir:
            user_data_dir = Path(tmpdir) / "profile"
            cmd = [
                str(browser),
                *_HEADLESS_ARGS,
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--lang=zh-TW",
                f"--user-data-dir={user_data_dir}",
                "--virtual-time-budget=3000",
                "--dump-dom",
                url,
            ]
            return _run_browser(cmd, timeout=timeout)[:_MAX_HTML_BYTES].decode("utf-8", errors="replace")
    except (subprocess.SubprocessError, OSError):
        pass
    return ""


def fetch_course_outline(url: str, *, timeout: float = 12.0) -> CourseSnapshot:
    """只擷取課程介紹與大綱（供舊課程補抓）；抓不到時回傳空白快照。

    靜態網頁找不到大綱時，再用無頭瀏覽器讀取一次渲染後的內容。
    """
    cleaned_url = url.strip()
    description = syllabus = ""
    if _is_http_url(cleaned_url):
        try:
            raw_html, charset = _fetch_url_bytes(cleaned_url, max_bytes=_MAX_HTML_BYTES, timeout=timeout)
            description, syllabus = extract_course_outline(raw_html.decode(charset, errors="replace"), cleaned_url)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, LookupError):
            pass
        if not syllabus and not fastcampus.is_fastcampus_url(cleaned_url):  # 它的內容都已經在靜態網頁裡
            rendered = extract_course_outline(dump_rendered_dom_via_browser(cleaned_url, timeout=timeout))
            description, syllabus = description or rendered[0], rendered[1]
    if not description and not syllabus:
        return CourseSnapshot()
    return CourseSnapshot(description, syllabus, cleaned_url, utc_now_iso())


def fetch_course_web_info(
    url: str,
    *,
    force_screenshot: bool = False,
    timeout: float = 12.0,
    page_html: str = "",
) -> WebPageMetadata:
    """深度擷取課程網頁標題、繪師、主分類標籤、價格、字幕、素材與無頂欄主視覺截圖／官方封面。

    `page_html` 是「找課程」裡已經打開的網頁內容。有些網站不讓程式下載，只有這樣才讀得到。
    """
    cleaned_url = url.strip()
    if not _is_http_url(cleaned_url):
        return WebPageMetadata(url=cleaned_url, error_message=S.err_invalid_url)
    if fastcampus.is_list_url(cleaned_url) and not force_screenshot:
        return WebPageMetadata(url=cleaned_url, is_list_page=True)

    parsed_url = parse_course_url(cleaned_url)
    title = ""
    instructor = ""
    cover_urls: tuple[str, ...] = ()
    price_amount: float | None = None
    price_currency = ""
    tags: tuple[str, ...] = ()
    subtitle_type = ""
    has_assets: bool | None = None
    html_text = ""
    rendered_html = ""

    # 1. 擷取靜態 HTML 與內嵌 JSON-LD / Next.js 結構化資料
    try:
        html_text = page_html
        if not html_text:
            raw_html, charset = _fetch_url_bytes(cleaned_url, max_bytes=_MAX_HTML_BYTES, timeout=timeout)
            html_text = raw_html.decode(charset, errors="replace")
        if _WAITING_TITLE_RE.search(html_text):
            html_text = ""
        parsed = parse_html_metadata(html_text, cleaned_url)
        title = str(parsed.get("title") or "")
        instructor = str(parsed.get("instructor") or "")
        cover_urls = tuple(parsed.get("cover_urls") or ())  # type: ignore[arg-type]
        price_amount = parsed.get("price_amount")  # type: ignore[assignment]
        price_currency = str(parsed.get("price_currency") or "")
        tags = tuple(parsed.get("tags") or ())  # type: ignore[arg-type]
        subtitle_type = str(parsed.get("subtitle_type") or "")
        has_assets = parsed.get("has_assets")  # type: ignore[assignment]
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        pass

    # 2. 若靜態 HTML 抓不到標題，嘗試以本機無頭瀏覽器補抓渲染後 DOM
    if not title:
        rendered_html = dump_rendered_dom_via_browser(cleaned_url, timeout=min(timeout, 12.0))
        if _WAITING_TITLE_RE.search(rendered_html) and not force_screenshot:
            return WebPageMetadata(url=cleaned_url)  # 截圖也只會拍到「請稍候」
        if rendered_html:
            parsed = parse_html_metadata(rendered_html, cleaned_url)
            title = str(parsed.get("title") or "")
            if not instructor:
                instructor = str(parsed.get("instructor") or "")
            if not cover_urls:
                cover_urls = tuple(parsed.get("cover_urls") or ())  # type: ignore[arg-type]
            if price_amount is None:
                price_amount = parsed.get("price_amount")  # type: ignore[assignment]
                price_currency = str(parsed.get("price_currency") or "")
            if not tags:
                tags = tuple(parsed.get("tags") or ())  # type: ignore[arg-type]
            if not subtitle_type:
                subtitle_type = str(parsed.get("subtitle_type") or "")
            if has_assets is None:
                has_assets = parsed.get("has_assets")  # type: ignore[assignment]

    if not instructor:
        instructor = parsed_url.guessed_instructor

    description, syllabus = extract_course_outline(rendered_html or html_text, cleaned_url)

    # 3. 決定封面圖片：
    # - Coloso 課程或強制截圖模式，或網頁沒有非 Logo 封面圖時：優先拍攝「去除頂部導覽列與遮罩」的主視覺橫幅截圖
    # - 若無頭瀏覽器不可用則退回下載非 Logo 課程原畫圖
    image_bytes: bytes | None = None
    image_source = ""
    prefer_hero_screenshot = force_screenshot or parsed_url.is_coloso or not cover_urls

    if prefer_hero_screenshot:
        image_bytes = capture_webpage_screenshot_bytes(
            cleaned_url,
            remove_top_header=True,
            timeout=max(timeout, 18.0),
        )
        if image_bytes is not None:
            image_source = "screenshot"
        elif not force_screenshot and cover_urls:
            image_bytes = _download_best_cover(cover_urls, referer=cleaned_url, timeout=min(timeout, 10.0))
            if image_bytes is not None:
                image_source = "og_image"
    else:
        image_bytes = _download_best_cover(cover_urls, referer=cleaned_url, timeout=min(timeout, 10.0))
        if image_bytes is not None:
            image_source = "og_image"
        else:
            image_bytes = capture_webpage_screenshot_bytes(
                cleaned_url,
                remove_top_header=True,
                timeout=max(timeout, 18.0),
            )
            if image_bytes is not None:
                image_source = "screenshot"

    return WebPageMetadata(
        url=cleaned_url,
        title=title,
        instructor=instructor,
        image_bytes=image_bytes,
        image_source=image_source,
        price_amount=price_amount,
        price_currency=price_currency,
        tags=tags,
        subtitle_type=subtitle_type,
        has_assets=has_assets,
        description=description,
        syllabus=syllabus,
    )
