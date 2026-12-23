"""Google 雲端硬碟核心：登入、加密保存、資料夾與可續傳的上傳（全部連到本機的模擬伺服器）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading

import pytest

from courseshelf import gdrive
from courseshelf.gdrive import (
    BrowserSignIn,
    Cancelled,
    DriveApi,
    DriveError,
    DriveFolder,
    DriveSession,
    FolderUpload,
    OAuthClient,
    SessionStore,
    folder_id_of,
    folder_link,
    folder_rows,
    load_client,
)
from tests.fake_google import FakeGoogle

CLIENT = OAuthClient("client-1", "not-a-real-secret")


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(gdrive, "RETRY_BASE_SECONDS", 0.001)
    fake = FakeGoogle()
    yield fake
    fake.close()


@pytest.fixture
def api(google: FakeGoogle) -> DriveApi:
    return DriveApi(CLIENT, "refresh-1", google.endpoints)


@pytest.fixture
def course(tmp_path: Path) -> Path:
    folder = tmp_path / "林語晴 - 光影 'A'"
    (folder / "素材" / "筆刷").mkdir(parents=True)
    (folder / "01.mp4").write_bytes(os.urandom(700_000))
    (folder / "空白.txt").write_bytes(b"")
    (folder / "素材" / "筆刷" / "a.abr").write_bytes(b"brush")
    return folder


def _page(ok: bool) -> tuple[str, str]:
    return ("好了" if ok else "沒有登入"), "可以關閉"


def _sign_in(google: FakeGoogle, **options) -> tuple[BrowserSignIn, list[str]]:
    flow = BrowserSignIn(CLIENT, page=_page, endpoints=google.endpoints, **options)
    pages: list[str] = []
    threading.Thread(target=lambda: pages.append(google.browser(flow.url)), daemon=True).start()
    return flow, pages


def test_sign_in_uses_minimal_permission_and_pkce(google: FakeGoogle) -> None:
    flow, _pages = _sign_in(google)
    assert flow.wait(lambda: False, 10) == "refresh-1" and flow.picked == []
    query = google.last_auth
    assert query["scope"] == "https://www.googleapis.com/auth/drive.file"  # 不可要求整個雲端硬碟
    assert query["redirect_uri"].startswith("http://127.0.0.1:") and query["code_challenge_method"] == "S256"
    assert "trigger_onepick" not in query and CLIENT.client_secret not in flow.url


def test_picking_existing_folders(google: FakeGoogle) -> None:
    google.picked = ["x1", "x2"]
    flow, _pages = _sign_in(google, pick_folders=True, email="demo@example.com")
    flow.wait(lambda: False, 10)
    assert flow.picked == ["x1", "x2"]
    assert google.last_auth["allow_folder_selection"] == "true" and google.last_auth["prompt"] == "consent"


def test_sign_in_refused_cancelled_timed_out_or_forged(google: FakeGoogle) -> None:
    google.deny = True
    flow, _pages = _sign_in(google)
    with pytest.raises(DriveError) as info:
        flow.wait(lambda: False, 10)
    assert info.value.kind == gdrive.DENIED

    google.deny, google.scope = False, "openid"  # 登入了，但沒有同意存取雲端硬碟
    flow, _pages = _sign_in(google)
    with pytest.raises(DriveError) as info:
        flow.wait(lambda: False, 10)
    assert info.value.kind == gdrive.DENIED

    flow = BrowserSignIn(CLIENT, page=_page, endpoints=google.endpoints)
    forged = flow.url.replace("state=", "state=forged")
    assert google.browser(forged) == "404"  # 不是這次登入的回應，不可接受
    with pytest.raises(Cancelled):
        flow.wait(lambda: True, 10)
    flow = BrowserSignIn(CLIENT, page=_page, endpoints=google.endpoints)
    with pytest.raises(DriveError) as info:
        flow.wait(lambda: False, 0.01)
    assert info.value.kind == gdrive.TIMED_OUT


@pytest.mark.skipif(sys.platform != "win32", reason="用到 Windows 的帳號加密")
def test_session_is_encrypted_on_disk(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "google_drive.bin")
    assert store.load() is None
    session = DriveSession("refresh-secret", "demo@example.com", 1, 10, [DriveFolder("a", "插畫")])
    store.save(session)
    raw = store.path.read_bytes()
    assert b"refresh-secret" not in raw and b"demo@example.com" not in raw
    assert store.load() == session and session.free == 9
    store.path.write_bytes(raw[:-4] + b"oops")
    assert store.load() is None
    store.clear()
    store.clear()
    assert not store.path.exists()


def test_client_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "client.json"
    monkeypatch.setenv(gdrive.CLIENT_ENV, str(path))
    assert load_client() is None
    path.write_text(json.dumps({"web": {"client_id": "x"}}), encoding="utf-8")
    assert load_client() is None  # 「網頁應用程式」的代碼不能用在電腦版
    path.write_text(json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}), encoding="utf-8")
    assert load_client() == OAuthClient("x", "y")


def test_folders_are_listed_across_pages_without_inner_ones(google: FakeGoogle, api: DriveApi) -> None:
    google.per_page = 2
    top = google.add_folder("課程收藏簿")
    art = google.add_folder("插畫", top)
    course = google.add_folder("某課", art, "course")
    google.add_folder("素材", course, "inner")
    google.add_folder("唯讀", capabilities={"canAddChildren": False})
    google.add_folder("丟掉的", trashed=True)
    folders = api.list_folders()
    assert [f.name for f in folders] == ["課程收藏簿", "插畫", "某課", "唯讀"]
    assert [f.can_add for f in folders] == [True, True, True, False]
    rows = folder_rows(folders)
    assert [(r.path, r.depth, set(r.course_folders)) for r in rows] == [
        ("唯讀", 0, set()), ("課程收藏簿", 0, {course}), ("課程收藏簿 / 插畫", 1, {course}),
    ]
    assert api.about() == ("demo@example.com", google.used, google.limit)


def test_links() -> None:
    assert folder_id_of(folder_link("1aB-_x")) == "1aB-_x"
    assert folder_id_of("https://drive.google.com/drive/u/1/folders/abc?usp=sharing") == "abc"
    assert folder_id_of("https://example.com/drive/folders/abc") == folder_id_of("gdrive:Courses/abc") == ""


def test_upload_then_only_changed_files(google: FakeGoogle, api: DriveApi, course: Path) -> None:
    parent = google.add_folder("插畫")
    seen: list[tuple[int, int]] = []
    result = FolderUpload(api, course, parent, on_progress=lambda p: seen.append((p.done, p.total))).run()
    video = (course / "01.mp4").read_bytes()
    expected = {course.name: {"01.mp4": video, "空白.txt": b"", "素材": {"筆刷": {"a.abr": b"brush"}}}}
    assert google.tree(parent) == expected
    assert (result.uploaded, result.skipped, result.failed) == (3, 0, [])
    assert seen[-1] == (700_005, 700_005) and [d for d, _t in seen] == sorted(d for d, _t in seen)
    marks = {f["name"]: f["appProperties"].get("courseshelf") for f in google.files.values() if "appProperties" in f}
    assert marks == {"插畫": None, course.name: "course", "素材": "inner", "筆刷": "inner"}

    before = len(google.requests)
    again = FolderUpload(api, course, parent).run()
    assert (again.folder_id, again.uploaded, again.skipped) == (result.folder_id, 0, 3)
    assert not any(path.startswith("/upload") for _m, path in google.requests[before:])

    (course / "空白.txt").write_text("有內容了", encoding="utf-8")
    assert FolderUpload(api, course, parent).run().uploaded == 1
    assert google.tree(parent)[course.name]["空白.txt"].decode() == "有內容了"  # 更新原本的檔案，不會多一份


@pytest.mark.parametrize("dropped_at", [0, 300_000, 700_000])
def test_resumes_after_connection_loss(google: FakeGoogle, api: DriveApi, course: Path, dropped_at: int) -> None:
    parent = google.add_folder("插畫")
    google.drop_after = dropped_at
    result = FolderUpload(api, course, parent).run()
    assert result.failed == [] and google.tree(parent)[course.name]["01.mp4"] == (course / "01.mp4").read_bytes()
    assert sum(1 for m, p in google.requests if m == "POST" and p == "/upload/files") == 3  # 接著傳，沒有重來


def test_retries_busy_server_and_expired_token(google: FakeGoogle, api: DriveApi, course: Path) -> None:
    parent = google.add_folder("插畫")
    api.about()
    google.access = "access-2"  # 原本的憑證到期
    google.fail_next = [503, 429, 500]
    assert FolderUpload(api, course, parent).run().uploaded == 3
    assert [f["name"] for f in google.files.values()].count(course.name) == 1


def test_errors_are_classified(google: FakeGoogle, api: DriveApi, course: Path, monkeypatch) -> None:
    def kind(run) -> str:
        with pytest.raises(DriveError) as info:
            run()
        return info.value.kind

    parent = google.add_folder("插畫")
    google.used = google.limit - 1000
    assert kind(FolderUpload(api, course, parent).run) == gdrive.FULL
    assert not google.contents  # 空間不夠時一個檔案都不要傳
    google.used = 0
    assert kind(FolderUpload(api, course, "missing").run) == gdrive.GONE
    google.revoked, google.access = True, "access-9"
    assert kind(api.list_folders) == gdrive.SIGNED_OUT
    google.close()
    monkeypatch.setattr(gdrive, "MAX_ATTEMPTS", 2)  # 本機拒絕連線一次就要兩秒
    assert kind(DriveApi(CLIENT, "refresh-1", google.endpoints).about) == gdrive.OFFLINE


def test_same_folder_name_from_different_courses_is_kept_apart(google: FakeGoogle, api: DriveApi, tmp_path: Path) -> None:
    parent = google.add_folder("插畫")
    google.add_folder("影片", parent)  # 使用者自己的分類剛好同名，也不可以混進去
    sources = []
    for name in "AB":
        source = tmp_path / name / "影片"
        source.mkdir(parents=True)
        (source / "01.mp4").write_bytes(name.encode())
        sources.append(source)
    first, second = (FolderUpload(api, source, parent).run().folder_id for source in sources)
    expected = {"影片": {}, "影片 (2)": {"01.mp4": b"A"}, "影片 (3)": {"01.mp4": b"B"}}
    assert first != second and google.tree(parent) == expected
    assert [FolderUpload(api, source, parent).run().skipped for source in sources] == [1, 1]

    google.files[first]["name"] = "改過名字"  # 在 Google 網頁改名、電腦上也搬了位置：靠課程記錄的連結認得
    moved = sources[0].rename(tmp_path / "搬家")
    again = FolderUpload(api, moved, parent, known_folders=[first]).run()
    assert (again.folder_id, again.skipped) == (first, 1)


def test_cancel_and_unreadable_files(google: FakeGoogle, api: DriveApi, course: Path, monkeypatch) -> None:
    parent = google.add_folder("插畫")
    calls = iter([False] * 12 + [True] * 1000)
    with pytest.raises(Cancelled):
        FolderUpload(api, course, parent, cancelled=lambda: next(calls)).run()

    locked = course / "01.mp4"
    real_open = Path.open

    def deny(self: Path, *args, **kwargs):
        if self == locked:
            raise PermissionError("locked")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny)
    logs: list[str] = []
    result = FolderUpload(api, course, parent, on_log=logs.append).run()
    assert result.failed == ["01.mp4"] and result.uploaded + result.skipped == 2
    assert any("01.mp4" in line and "✖" in line for line in logs)


def test_corrupted_upload_is_reported_and_sent_again(google: FakeGoogle, api: DriveApi, course: Path) -> None:
    parent = google.add_folder("插畫")
    google.corrupt = True
    assert len(FolderUpload(api, course, parent).run().failed) == 3
    google.corrupt = False
    result = FolderUpload(api, course, parent).run()
    assert (result.uploaded, result.skipped, result.failed) == (3, 0, [])
