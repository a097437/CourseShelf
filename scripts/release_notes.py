"""從 CHANGELOG.md 與 CHANGELOG.zh-CN.md 取出某一版的內容，當作 GitHub 發布說明；程式的更新視窗也會顯示。

用法：python scripts/release_notes.py v1.7.0
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 程式的更新視窗靠這個標題分開兩種語言，要和 courseshelf/updater.py 的 SIMPLIFIED_NOTES_HEADING 相同
SIMPLIFIED_HEADING = "## 简体中文"


def release_notes(version: str, changelog: str) -> str:
    """回傳該版標題以下、下一版標題以上的內容；找不到或沒有內容時拋出 ValueError。"""
    heading = re.compile(rf"^## \[{re.escape(version.removeprefix('v'))}\].*$", re.MULTILINE)
    found = heading.search(changelog)
    notes = re.split(r"^## \[", changelog[found.end():], maxsplit=1, flags=re.MULTILINE)[0].strip() if found else ""
    if not notes:
        raise ValueError(f"更新紀錄沒有 {version} 的內容")
    return notes + "\n"


def bilingual_notes(version: str) -> str:
    """繁體在前、簡體在後；任何一種沒寫都會停止發布。"""
    traditional, simplified = (
        release_notes(version, (ROOT / name).read_text(encoding="utf-8"))
        for name in ("CHANGELOG.md", "CHANGELOG.zh-CN.md")
    )
    return f"{traditional}\n{SIMPLIFIED_HEADING}\n\n{simplified}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(bilingual_notes(sys.argv[1]))
