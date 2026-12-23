"""首頁與隱私權政策：三種語言的內容一致、連結有效，並和程式實際的行為相符。"""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

import pytest

from courseshelf.gdrive import SCOPE
from courseshelf.i18n import ENGLISH, SIMPLIFIED, Strings
from courseshelf.paths import DataPaths, get_default_data_dir

SITE = Path(__file__).parent.parent / "site"
BASE = "https://a097437.github.io/CourseShelf/"
FOLDERS = ("", "zh-cn", "en")


class _Page(HTMLParser):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.links: list[str] = []
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs) -> None:
        self.tags.append(tag)
        self.links += [value for name, value in attrs if name in ("href", "src", "srcset")]


@pytest.mark.parametrize("name", ["index.html", "privacy.html"])
def test_three_languages_have_the_same_structure(name) -> None:
    pages = [_Page(SITE / folder / name) for folder in FOLDERS]
    assert pages[0].tags == pages[1].tags == pages[2].tags
    assert "script" not in pages[0].tags, "隱私權政策寫明網站沒有追蹤，不可加入程式碼"


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("name", ["index.html", "privacy.html"])
def test_links_inside_the_site_exist(folder, name) -> None:
    path = SITE / folder / name
    for link in _Page(path).links:
        if link.startswith(BASE):
            target = SITE / link.removeprefix(BASE)
        elif link.startswith(("https://", "mailto:", "#")):
            continue
        else:
            target = path.parent / link
        assert (target / "index.html" if target.is_dir() else target).is_file(), link
    if name == "index.html":
        assert "privacy.html" in _Page(path).links  # Google 要求首頁連到隱私權政策


def test_app_opens_the_policy_in_its_own_language() -> None:
    urls = [strings["settings_privacy_url"] for strings in (vars(Strings()), SIMPLIFIED, ENGLISH)]
    assert urls == [f"{BASE}privacy.html", f"{BASE}zh-cn/privacy.html", f"{BASE}en/privacy.html"]


@pytest.mark.parametrize("folder", FOLDERS)
def test_policy_names_the_permission_the_app_asks_for(folder) -> None:
    text = (SITE / folder / "privacy.html").read_text(encoding="utf-8")
    assert f"<code>{SCOPE.rsplit('/', 1)[1]}</code>" in text and " " not in SCOPE, "改了權限，政策也要一起改"


@pytest.mark.parametrize("folder", FOLDERS)
def test_policy_says_where_browsing_data_is_kept(folder, monkeypatch) -> None:
    """「找課程」的瀏覽資料：政策、解除安裝與程式實際的位置要一致。"""
    monkeypatch.delenv("COURSESHELF_DATA_DIR", raising=False)
    monkeypatch.setattr("courseshelf.paths.platformdirs.user_data_dir", lambda name, *_, roaming, **__: (
        f"C:/{'Roaming' if roaming else 'Local'}/{name}"
    ))
    assert DataPaths(get_default_data_dir()).browser_dir == Path("C:/Local/CourseShelf/browser")
    text = (SITE / folder / "privacy.html").read_text(encoding="utf-8")
    assert r"<code>%LOCALAPPDATA%\CourseShelf\browser</code>" in text
    for name in ("WebView2", "https://privacy.microsoft.com/privacystatement", "Google"):
        assert name in text
    installer = (SITE.parent / "installer" / "CourseShelf.iss").read_text(encoding="utf-8-sig")
    assert r'Type: filesandordirs; Name: "{localappdata}\CourseShelf\browser"' in installer


def test_browsing_data_stays_with_a_custom_data_folder(tmp_path, monkeypatch) -> None:
    assert DataPaths(tmp_path).browser_dir == tmp_path / "browser"
    monkeypatch.setenv("COURSESHELF_DATA_DIR", str(tmp_path))
    assert DataPaths(get_default_data_dir()).browser_dir == tmp_path / "browser"
