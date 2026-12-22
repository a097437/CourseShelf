"""測試選擇性一鍵複製清單（網址／百度網盤）、GitHub 最新版本檢查與更新前後資料保護機制。"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from urllib.error import HTTPError

from PIL import Image
import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from courseshelf import __version__, updater
from courseshelf.backup import create_auto_safety_backup, import_backup_zip
from courseshelf.db import CourseDatabase
from courseshelf.exporter import format_courses_as_text
from courseshelf.i18n import S
from courseshelf.image_store import ImageStore
from courseshelf.models import (
    CopyListMode,
    CourseInput,
    CurrencyCode,
    ThemeMode,
    UpdateCheckResult,
)
from courseshelf.paths import DataPaths
from courseshelf.settings_store import SettingsStore
from courseshelf.ui.dialogs_misc import UpdateDialog
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager


def _wait_until(predicate, timeout_ms: int = 3000) -> None:
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)

    poll = QTimer()
    poll.setInterval(20)
    poll.timeout.connect(lambda: loop.quit() if predicate() else None)
    poll.start()
    try:
        if not predicate():
            loop.exec()
    finally:
        poll.stop()
        timer.stop()
    assert predicate()


def test_selective_copy_list_url_vs_baidu_cloud(qapp: QApplication, tmp_path: Path) -> None:
    """驗證一鍵複製「網址與標題」與「百度網盤與標題」的乾淨格式與無雲端連結顯示。"""
    paths = DataPaths.create(tmp_path / "copy_modes")
    db = CourseDatabase(paths.db_path)
    img_store = ImageStore(paths.images_dir)
    settings_store = SettingsStore(paths.settings_path)
    theme_mgr = ThemeManager(qapp, initial_mode=ThemeMode.LIGHT)

    db.add_course(
        CourseInput(
            title="光影與色彩少女插畫",
            instructor="Houkiboshi",
            url="https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
            tags=["插畫", "角色設計"],
            price_amount=180,
            price_currency=CurrencyCode.USD.value,
            cloud_url="https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9",
            cloud_passcode="h7k9",
            archive_password="coloso2026",
        )
    )
    db.add_course(
        CourseInput(
            title="概念設計背景課",
            instructor="Kim",
            url="https://coloso.co.kr/products/conceptartist-kim02",
            tags=["場景"],
            price_amount=3200,
            price_currency=CurrencyCode.TWD.value,
            cloud_url="",
        )
    )
    db.add_course(
        CourseInput(
            title="無繪師純標題課",
            instructor="",
            url="",
            cloud_url="https://pan.baidu.com/s/1NoPassOnlyUrl",
        )
    )

    win = MainWindow(
        paths=paths,
        db=db,
        image_store=img_store,
        settings_store=settings_store,
        theme_manager=theme_mgr,
    )
    clipboard = QGuiApplication.clipboard()

    # 1. 一鍵複製「網址與標題」（乾淨版：不含價格、不含 #標籤）
    win.toolbar_act_copy_url.trigger()
    url_list_text = clipboard.text()
    assert (
        "Houkiboshi｜光影與色彩少女插畫\n"
        "https://coloso.global/zh-TW/products/illustrator-houkiboshi-us"
    ) in url_list_text
    assert "Kim｜概念設計背景課\nhttps://coloso.co.kr/products/conceptartist-kim02" in url_list_text
    assert f"無繪師純標題課\n{S.copy_no_url}" in url_list_text
    assert "#插畫" not in url_list_text
    assert "US$" not in url_list_text

    # 2. 一鍵複製「百度網盤與標題」（附提取碼與解壓密碼；未填雲端連結者仍列出標題並顯示「（無雲端連結）」）
    win.toolbar_act_copy_cloud.trigger()
    cloud_list_text = clipboard.text()
    assert (
        "Houkiboshi｜光影與色彩少女插畫\n"
        "https://pan.baidu.com/s/1xYzAbCdEfG?pwd=h7k9 提取碼：h7k9 解壓密碼：coloso2026"
    ) in cloud_list_text
    assert f"Kim｜概念設計背景課\n{S.copy_no_cloud_url}" in cloud_list_text
    assert "無繪師純標題課\nhttps://pan.baidu.com/s/1NoPassOnlyUrl" in cloud_list_text
    assert "#場景" not in cloud_list_text
    assert "NT$" not in cloud_list_text

    # 直接呼叫 exporter 函式也應一致
    assert format_courses_as_text(win.course_model.courses, CopyListMode.CLOUD_AND_TITLE) == cloud_list_text
    win.close()


def test_version_comparison_and_github_release_checker(monkeypatch, tmp_path: Path) -> None:
    """驗證語意化版本比較、GitHub API 解析、403 轉址備援與安裝檔 SHA-256 校驗。"""
    assert updater.is_newer_version("v1.3.0", "1.2.0") is True
    assert updater.is_newer_version("1.10.0", "1.2.9") is True
    assert updater.is_newer_version("1.2.0", "1.2.0") is False
    assert updater.is_newer_version("1.1.9", "1.2.0") is False
    assert updater.is_newer_version("1.3.0", "1.3.0-dev") is True
    assert updater.is_newer_version("1.3.0-dev", "1.3.0") is False

    # 模擬有效 PE 安裝檔位元組
    fake_exe_bytes = b"MZ" + (b"\x90" * 4096)
    fake_sha256 = hashlib.sha256(fake_exe_bytes).hexdigest()

    fake_api_payload = {
        "tag_name": "v1.3.0",
        "html_url": "https://github.com/a097437/CourseShelf/releases/tag/v1.3.0",
        "body": "### 新功能\n- 支援檢查最新版本\n- 選擇性複製百度網盤清單",
        "published_at": "2026-12-19T00:00:00Z",
        "assets": [
            {
                "name": "CourseShelf-Setup-1.3.0.exe",
                "browser_download_url": "https://github.com/a097437/CourseShelf/releases/download/v1.3.0/CourseShelf-Setup-1.3.0.exe",
                "size": len(fake_exe_bytes),
                "digest": f"sha256:{fake_sha256}",
            }
        ],
    }

    class _FakeResp:
        def __init__(self, data: bytes, url: str = "", headers: dict[str, str] | None = None) -> None:
            self._buf = io.BytesIO(data)
            self._url = url
            self.headers = headers or {"Content-Length": str(len(data))}

        def read(self, size: int = -1) -> bytes:
            return self._buf.read(size)

        def geturl(self) -> str:
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        updater,
        "urlopen",
        lambda req, timeout=8.0: _FakeResp(
            json.dumps(fake_api_payload).encode("utf-8"),
            url=req.full_url,
        ),
    )

    res = updater.check_latest_release(current_version="1.2.0")
    assert res.has_update is True
    assert res.latest_version == "1.3.0"
    assert res.installer_name == "CourseShelf-Setup-1.3.0.exe"
    assert res.installer_sha256 == fake_sha256
    assert "選擇性複製百度網盤清單" in res.release_notes

    # 測試下載與 SHA-256 校驗成功
    progress_events: list[tuple[int, int]] = []
    monkeypatch.setattr(
        updater,
        "urlopen",
        lambda req, timeout=30.0: _FakeResp(fake_exe_bytes, url=req.full_url),
    )
    dl_path = updater.download_update_installer(
        res,
        dest_dir=tmp_path / "dl",
        progress_callback=lambda done, total: progress_events.append((done, total)),
    )
    assert dl_path.is_file()
    assert dl_path.read_bytes() == fake_exe_bytes
    assert progress_events[-1] == (len(fake_exe_bytes), len(fake_exe_bytes))

    # 測試 SHA-256 不符時必須拒絕並清除暫存檔
    tampered_res = UpdateCheckResult(
        current_version="1.2.0",
        latest_version="1.3.0",
        has_update=True,
        installer_url=res.installer_url,
        installer_name="Tampered.exe",
        installer_size=len(fake_exe_bytes),
        installer_sha256="0" * 64,
    )
    with pytest.raises(ValueError, match="SHA-256"):
        updater.download_update_installer(tampered_res, dest_dir=tmp_path / "dl_tampered")

    # 測試 GitHub API 403 速率限制時自動切換 releases/latest 轉址備援
    def _rate_limited_urlopen(req, timeout=8.0):
        if "api.github.com" in req.full_url:
            raise HTTPError(req.full_url, 403, "rate limit exceeded", hdrs=None, fp=None)
        return _FakeResp(
            b"",
            url="https://github.com/a097437/CourseShelf/releases/tag/v1.4.0",
        )

    monkeypatch.setattr(updater, "urlopen", _rate_limited_urlopen)
    fallback_res = updater.check_latest_release(current_version="1.2.0")
    assert fallback_res.has_update is True
    assert fallback_res.latest_version == "1.4.0"
    assert fallback_res.installer_name == "CourseShelf-Setup-1.4.0.exe"


def test_update_popup_one_click_upgrade_and_data_preservation(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """端對端驗證：啟動時跳出更新視窗、一鍵升級前自動備份、關閉資料庫啟動安裝檔，以及升級後資料與圖片 100% 保留。"""
    app_data_dir = tmp_path / "roaming_courseshelf"
    paths = DataPaths.create(app_data_dir)
    db = CourseDatabase(paths.db_path)
    img_store = ImageStore(paths.images_dir)
    settings_store = SettingsStore(paths.settings_path)
    theme_mgr = ThemeManager(qapp, initial_mode=ThemeMode.DARK)

    # 先建立一門含封面圖片與百度網盤資訊的既有課程
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), color=(65, 110, 195)).save(buf, format="PNG")
    saved_img_name = img_store.save_image_from_bytes(buf.getvalue(), hint_filename="hero.png")

    orig_course = db.add_course(
        CourseInput(
            title="升級前的重要收藏課程",
            instructor="Houkiboshi",
            url="https://coloso.global/zh-TW/products/illustrator-houkiboshi-us",
            tags=["插畫", "光影"],
            notes="這筆筆記與封面在更新後絕對不能不見",
            image_filename=saved_img_name,
            price_amount=180,
            price_currency="USD",
            cloud_url="https://pan.baidu.com/s/1KeepMyDataSafe",
            cloud_passcode="safe",
            archive_password="pw123",
        )
    )

    fake_update = UpdateCheckResult(
        current_version="1.2.0",
        latest_version="9.9.0",
        has_update=True,
        release_url="https://github.com/a097437/CourseShelf/releases/tag/v9.9.0",
        installer_url="https://github.com/a097437/CourseShelf/releases/download/v9.9.0/CourseShelf-Setup-9.9.0.exe",
        installer_name="CourseShelf-Setup-9.9.0.exe",
        release_notes="v9.9.0 測試更新說明",
    )

    fake_installer_file = tmp_path / "downloaded_CourseShelf-Setup-9.9.0.exe"
    fake_installer_file.write_bytes(b"MZ" + b"\x00" * 2048)
    launched_installers: list[Path] = []

    def _fake_download(info: UpdateCheckResult, progress_callback=None) -> Path:
        if progress_callback is not None:
            progress_callback(1024, 2050)
            progress_callback(2050, 2050)
        return fake_installer_file

    win = MainWindow(
        paths=paths,
        db=db,
        image_store=img_store,
        settings_store=settings_store,
        theme_manager=theme_mgr,
        update_check_fn=lambda: fake_update,
        update_download_fn=_fake_download,
        installer_launch_fn=lambda p: launched_installers.append(Path(p)),
    )
    win.show()
    qapp.processEvents()

    # 1. 背景自動檢查完成後直接跳出更新視窗，按「立即更新」就下載並啟動安裝檔
    shown: list[str] = []

    def _click_update_when_shown() -> None:
        modal = qapp.activeModalWidget()
        if not isinstance(modal, UpdateDialog):
            QTimer.singleShot(20, _click_update_when_shown)
            return
        shown.append(modal.lbl_latest.text())
        modal.btn_install_now.click()

    QTimer.singleShot(20, _click_update_when_shown)
    win.start_update_check(manual=False)
    _wait_until(lambda: bool(launched_installers))
    assert len(shown) == 1 and "9.9.0" in shown[0]
    assert launched_installers == [fake_installer_file]
    assert db._closed is True

    # 2. 驗證更新前已在 %APPDATA%\CourseShelf\backups 自動產生完整保險備份 ZIP
    auto_backups = list(paths.backups_dir.glob("auto-before-update-*.zip"))
    assert len(auto_backups) == 1

    # 3. 模擬新版安裝完成後重新啟動開啟同一個資料夾：所有課程、圖片、雲端密碼與筆記必須 100% 完整保留！
    db_after = CourseDatabase(paths.db_path)
    img_store_after = ImageStore(paths.images_dir)
    courses_after = db_after.list_courses()
    assert len(courses_after) == 1
    restored = courses_after[0]
    assert restored.id == orig_course.id
    assert restored.title == "升級前的重要收藏課程"
    assert restored.instructor == "Houkiboshi"
    assert restored.notes == "這筆筆記與封面在更新後絕對不能不見"
    assert restored.cloud_url == "https://pan.baidu.com/s/1KeepMyDataSafe"
    assert restored.cloud_passcode == "safe"
    assert restored.archive_password == "pw123"
    assert img_store_after.get_image_path(restored.image_filename) is not None

    # 且驗證自動保險備份 ZIP 本身也可完整匯入還原至全新環境
    verify_paths = DataPaths.create(tmp_path / "verify_restore")
    verify_db = CourseDatabase(verify_paths.db_path)
    verify_img = ImageStore(verify_paths.images_dir)
    imp_res = import_backup_zip(verify_db, verify_img, auto_backups[0], mode="replace")
    assert imp_res.imported_count == 1
    assert verify_db.list_courses()[0].cloud_passcode == "safe"

    # 測試自動備份輪替上限（max_keep=3）
    for idx in range(5):
        create_auto_safety_backup(
            db_after,
            img_store_after,
            paths.backups_dir,
            reason=f"rotate-{idx}",
            max_keep=3,
        )
    assert len(list(paths.backups_dir.glob("auto-*.zip"))) == 3

    verify_db.close()
    db_after.close()


def test_version_is_the_same_everywhere() -> None:
    """版本號寫在三個地方，發布前要一起改。"""
    root = Path(__file__).resolve().parents[1]
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    installer = (root / "installer" / "CourseShelf.iss").read_text(encoding="utf-8-sig")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in project
    assert f'#define MyAppVersion "{__version__}"' in installer
    assert f"## [{__version__}]" in changelog
