"""測試用的假 rclone：模擬 listremotes 與 copy 的輸出格式與結束代碼，不連網路。

copy 會把檔案複製到 FAKE_RCLONE_ROOT／（遠端路徑，冒號換成底線）。
來源資料夾名稱含 FAIL → 以代碼 3 結束；含 SLOW → 持續輸出進度直到被中斷。
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import time


def stats(done: int, total: int) -> None:
    pct = int(done * 100 / total) if total else 0
    print(f"2025/01/01 10:00:00 NOTICE:   {done} MiB / {total} MiB, {pct}%, 12.5 MiB/s, ETA {max(total - done, 0)}s", flush=True)


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if not argv:
        return 1
    if argv[0] == "listremotes":
        print("gdrive:\nbox:", flush=True)
        return 0
    if argv[0] != "copy" or len(argv) < 3:
        print("Usage: rclone copy source dest", file=sys.stderr)
        return 1
    src, dst = Path(argv[1]), argv[2]
    dry = "--dry-run" in argv
    if "FAIL" in src.name:
        print(f"2025/01/01 10:00:00 ERROR : {src}: directory not found", file=sys.stderr, flush=True)
        return 3
    if "SLOW" in src.name:
        for i in range(600):
            stats(i % 100, 100)
            time.sleep(0.05)
        return 0
    files = [p for p in src.rglob("*") if p.is_file()]
    root = Path(os.environ.get("FAKE_RCLONE_ROOT", "."))
    target = root / dst.replace(":", "_")
    print("2025/01/01 10:00:00 NOTICE:   0 B / 0 B, -, 0 B/s, ETA -", flush=True)
    for i, f in enumerate(files, start=1):
        rel = f.relative_to(src)
        if dry:
            print(f"2025/01/01 10:00:00 NOTICE: {rel.as_posix()}: Skipped copy as --dry-run is set (size 1)", flush=True)
        else:
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out)
            print(f"2025/01/01 10:00:00 INFO  : {rel.as_posix()}: Copied (new)", flush=True)
        stats(i, len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
