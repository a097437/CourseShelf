"""從 `main()` 真的啟動一次：在另一個行程執行，使用暫存的資料夾，不連網，也不會碰到使用者的資料。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

_RUN = """
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from courseshelf import __main__ as start

wait = QApplication.exec

def look_then_close():
    window = next(w for w in QApplication.topLevelWidgets() if isinstance(w, start.MainWindow))
    assert window.isVisible()
    # 有元件變成獨立的 Windows 視窗時，旁邊的按鈕才不會跟著收不到點擊
    assert QApplication.testAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    QTimer.singleShot(0, window, window.close)
    print("started")
    return wait()

QApplication.exec = staticmethod(look_then_close)
raise SystemExit(start.main(["courseshelf"]))
"""


def test_program_starts_and_closes(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text(json.dumps({"auto_check_updates": False}), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "COURSESHELF_DATA_DIR": str(tmp_path), "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, "-c", _RUN], cwd=Path(__file__).parent.parent, env=env, capture_output=True, text=True,
        encoding="utf-8", timeout=60,
    )
    assert done.returncode == 0 and "started" in done.stdout, done.stderr
    assert (tmp_path / "courses.db").exists()
