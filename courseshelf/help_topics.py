"""使用說明的內容與搜尋；只處理文字，不碰介面。

文字放在 `i18n.py`：「# 」開頭的是小標題，{名稱} 會換成畫面上那個按鈕的字，按鈕改名時說明會跟著變。
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import re

from courseshelf.hanzi import fold
from courseshelf.i18n import S

TOUR = "tour"  # 按鈕是「開始導覽」
OPEN = "open:"  # 按鈕是「打開」，後面接設定視窗的分類；其他的是「帶我去」，內容是畫面上的位置
KEYS = "keys"  # 快捷鍵由主視窗提供，不在這裡


@dataclass(frozen=True)
class Section:
    topic: str
    title: str
    body: str
    show: str = ""


@dataclass(frozen=True)
class Topic:
    key: str
    icon: str
    title: str
    sections: tuple[Section, ...]


class _ButtonNames(dict):
    def __missing__(self, name: str) -> str:
        return plain(getattr(S, name))


def plain(text: str) -> str:
    """選單與按鈕上的字，去掉快捷字母、刪節號、冒號與加號。"""
    text = re.sub(r"\s*\(&\w\)|&(?=\w)", "", text)  # 「檔案(&F)」與「&File」；「A & B」要留著
    return text.strip(" .…:：＋+")


def with_names(text: str) -> str:
    return text.format_map(_ButtonNames())


def _sections(topic: str, text: str, shows: tuple[str, ...]) -> Iterator[Section]:
    parts = re.split(r"^# ", with_names(text), flags=re.MULTILINE)[1:]
    for part, show in zip(parts, shows, strict=True):
        title, _, body = part.strip().partition("\n")
        yield Section(topic, title, body, show)


def topics(*, cloud: bool = True) -> tuple[Topic, ...]:
    """`cloud=False` 是沒有 Google 登入功能的版本，不列出畫面上沒有的東西。"""
    drive = [(S.help_cloud, ("cloud", "cloud", "cloud", ""))] if cloud else []
    table = (
        ("start", "guide", S.help_start_title, [(S.help_start, (TOUR, "add", "browser", "backup", OPEN + "general"))]),
        ("add", "add", S.help_add_title, [(S.help_add, ("add", "browser", "", "", "wishlist", "batch"))]),
        ("find", "search", S.help_find_title, [(S.help_find, ("search", "filter", "sort", "quick", "size"))]),
        ("organize", "folder", S.help_organize_title, [
            (S.help_organize, ("folders", "drawer", "cards", "title", "copy", "stats")),
        ]),
        ("steps", "checklist", S.help_steps_title, [(S.help_steps, ("cards", "cards", "board", "expiring"))]),
        ("files", "drive", S.help_files_title, [
            (S.help_files, ("drawer", "drawer", "folder_tools", "folder_tools", "folder_tools")),
        ]),
        ("cloud", "upload", S.help_cloud_title, [*drive, (S.help_rclone, (OPEN + "cloud",))]),
        ("safe", "backup", S.help_safe_title, [(S.help_safe, ("backup", "backup", "trash", "health"))]),
        ("look", "options", S.help_look_title, [
            (S.help_look, (
                OPEN + "appearance", OPEN + "appearance", OPEN + "appearance", OPEN + "general", OPEN + "general",
                OPEN + "about",
            )),
        ]),
    )
    return tuple(
        Topic(key, icon, title, tuple(section for text, shows in texts for section in _sections(key, text, shows)))
        for key, icon, title, texts in table
    )


def matches(words: Iterable[str], *texts: str) -> bool:
    everything = fold("\n".join(texts))
    return all(word in everything for word in words)


def search(every: Iterable[Topic], text: str) -> list[Section]:
    """每個字詞都要出現，不分繁簡與大小寫；小標題就符合的排在前面。"""
    words = fold(text).split()
    if not words:
        return []
    found = [s for topic in every for s in topic.sections if matches(words, topic.title, s.title, s.body)]
    return sorted(found, key=lambda s: not matches(words, s.title))
