"""從 CHANGELOG.md 取出某一版的內容，當作 GitHub 發布說明；程式的更新視窗也會顯示這段文字。

用法：python scripts/release_notes.py v1.7.0
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def release_notes(version: str, changelog: str) -> str:
    """回傳該版標題以下、下一版標題以上的內容；找不到或沒有內容時拋出 ValueError。"""
    heading = re.compile(rf"^## \[{re.escape(version.removeprefix('v'))}\].*$", re.MULTILINE)
    found = heading.search(changelog)
    notes = re.split(r"^## \[", changelog[found.end():], maxsplit=1, flags=re.MULTILINE)[0].strip() if found else ""
    if not notes:
        raise ValueError(f"CHANGELOG.md 沒有 {version} 的更新內容")
    return notes + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(release_notes(sys.argv[1], CHANGELOG.read_text(encoding="utf-8")))
