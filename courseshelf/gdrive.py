"""Google 雲端硬碟：在瀏覽器登入、加密保存憑證、列出資料夾，以及可以續傳的上傳。

- 只要求 drive.file 權限：看得到的只有本程式建立的，以及使用者在 Google 選擇畫面挑選的資料夾。
- 只新增或更新檔案，不會刪除雲端上的任何東西。
- 這個模組不碰介面；耗時的函式都要在背景執行緒呼叫。
"""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
from http.client import HTTPException, HTTPMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
import time
from typing import BinaryIO, Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from courseshelf import __version__
from courseshelf.paths import get_package_assets_dir

SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_MIME = "application/vnd.google-apps.folder"
CLIENT_ENV = "COURSESHELF_GOOGLE_CLIENT"
CLIENT_FILENAME = "google_client.json"

# 本程式建立的資料夾會標上用途，左側欄才分得出「分類資料夾」與「課程資料夾」
MARK = "courseshelf"
MARK_COURSE = "course"  # 一門課的資料夾
MARK_INNER = "inner"  # 課程資料夾裡的子資料夾，不列在左側欄
MARK_SOURCE = "courseshelf_source"  # 從哪個本機資料夾傳上來的，分辨同名的不同課程

BLOCK_SIZE = 256 * 1024
TIMEOUT = 60
SIGN_IN_TIMEOUT = 600
MAX_ATTEMPTS = 7
RETRY_BASE_SECONDS = 1.0
RETRY_MAX_SECONDS = 30.0


@dataclass(frozen=True)
class Endpoints:
    """Google 的網址；測試時換成本機的模擬伺服器。"""

    auth: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token: str = "https://oauth2.googleapis.com/token"
    api: str = "https://www.googleapis.com/drive/v3"
    upload: str = "https://www.googleapis.com/upload/drive/v3"


GOOGLE = Endpoints()


# ----------------------------------------------------------------------
# 錯誤
# ----------------------------------------------------------------------

OFFLINE = "offline"
SIGNED_OUT = "signed_out"
FULL = "full"
GONE = "gone"
BUSY = "busy"
DENIED = "denied"
TIMED_OUT = "timed_out"
WRONG_ACCOUNT = "wrong_account"
OTHER = "other"


class DriveError(Exception):
    """`kind` 決定要顯示哪一句說明，`detail` 是 Google 回傳的原文，只寫進日誌。"""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


class Cancelled(Exception):
    """使用者按了取消或停止。"""


class LocalFileError(OSError):
    """本機檔案讀不到，或上傳途中被改過；和網路無關，不必重試。"""


_BUSY_REASONS = {"userRateLimitExceeded", "rateLimitExceeded", "sharingRateLimitExceeded", "backendError"}
_FULL_REASONS = {"storageQuotaExceeded", "quotaExceeded", "teamDriveFileLimitExceeded"}


def _http_error(exc: HTTPError) -> DriveError:
    try:
        raw = exc.read(65536).decode("utf-8", "replace")
    except OSError:
        raw = ""
    reason = message = ""
    try:
        error = json.loads(raw).get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "")
            details = error.get("errors")
            if isinstance(details, list) and details and isinstance(details[0], dict):
                reason = str(details[0].get("reason") or "")
        elif isinstance(error, str):
            reason = error  # 登入伺服器的格式
    except (ValueError, AttributeError):
        pass
    detail = f"HTTP {exc.code} {reason} {message}".strip()
    if reason in _FULL_REASONS:
        return DriveError(FULL, detail)
    if exc.code == 401 or reason == "invalid_grant":
        return DriveError(SIGNED_OUT, detail)
    if exc.code in (404, 410):
        return DriveError(GONE, detail)
    if exc.code in (408, 429) or exc.code >= 500 or reason in _BUSY_REASONS:
        return DriveError(BUSY, detail)
    return DriveError(OTHER, detail)


class _NoRedirect(HTTPRedirectHandler):
    """不跟著轉址：避免把憑證帶到別的網站，續傳用的 308 也不是真的轉址。"""

    def redirect_request(self, *_args, **_kwargs):
        return None


_opener = build_opener(_NoRedirect)


def _fetch(request: Request) -> tuple[dict, HTTPMessage]:
    """送出請求並讀完回應。HTTP 錯誤維持 HTTPError，網路不通或中途斷線一律轉成 DriveError(OFFLINE)。"""
    request.add_header("User-Agent", f"CourseShelf/{__version__}")
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            raw, headers = response.read(), response.headers
    except (HTTPError, LocalFileError):
        raise
    except URLError as exc:
        if isinstance(exc.reason, LocalFileError):
            raise exc.reason from None
        raise DriveError(OFFLINE, str(exc.reason)) from exc
    except (OSError, HTTPException) as exc:
        raise DriveError(OFFLINE, repr(exc)) from exc
    try:
        data = json.loads(raw) if raw else {}
    except ValueError as exc:
        raise DriveError(BUSY, "bad response") from exc
    return (data if isinstance(data, dict) else {}), headers


# ----------------------------------------------------------------------
# 登入代碼與憑證
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str = ""


def load_client(path: Path | None = None) -> OAuthClient | None:
    """讀取 Google 登入代碼（Google Cloud 下載的 JSON）。沒有就回傳 None，介面會隱藏整個功能。

    依序：指定的檔案、環境變數、程式內附的檔案。代碼不放進公開的原始碼，由發布流程寫入。
    """
    if path is None:
        custom = os.environ.get(CLIENT_ENV, "").strip()
        path = Path(custom) if custom else get_package_assets_dir() / CLIENT_FILENAME
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        info = data["installed"]  # 只接受「電腦版應用程式」
        client_id = str(info["client_id"]).strip()
        secret = str(info.get("client_secret") or "").strip()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return OAuthClient(client_id, secret) if client_id else None


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    """用 Windows 帳號加密或解密：只有同一台電腦的同一個使用者讀得到。"""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    call.argtypes = [
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(Blob),
    ]
    call.restype = wintypes.BOOL
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    ui_forbidden = 0x1
    if not call(ctypes.byref(source), None, None, None, None, ui_forbidden, ctypes.byref(result)):
        raise OSError(ctypes.get_last_error(), "DPAPI")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        free(result.data)


@dataclass
class DriveFolder:
    id: str
    name: str
    parent_id: str = ""
    can_add: bool = True
    is_course: bool = False


@dataclass
class DriveSession:
    """登入狀態，以及上次看到的資料夾（沒有網路時也能先顯示）。"""

    refresh_token: str
    email: str = ""
    used: int = 0
    limit: int = 0  # 0 = 沒有上限或還不知道
    folders: list[DriveFolder] = field(default_factory=list)

    @property
    def free(self) -> int | None:
        return max(0, self.limit - self.used) if self.limit else None


class SessionStore:
    """加密存在使用者資料夾的 google_drive.bin；不會放進備份，也不寫進 settings.json。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> DriveSession | None:
        try:
            raw = json.loads(_dpapi(self.path.read_bytes(), protect=False))
            session = DriveSession(
                refresh_token=str(raw["refresh_token"]),
                email=str(raw.get("email") or ""),
                used=int(raw.get("used") or 0),
                limit=int(raw.get("limit") or 0),
            )
        except (OSError, ImportError, AttributeError, ValueError, KeyError, TypeError):
            return None  # 檔案不存在、換了電腦或帳號，或內容損毀：重新登入即可
        try:
            session.folders = [DriveFolder(**item) for item in raw["folders"]]
        except (KeyError, TypeError):
            pass  # 別的版本存的格式：重新整理就會補上
        return session if session.refresh_token else None

    def save(self, session: DriveSession) -> None:
        if sys.platform != "win32":
            return  # 沒有 DPAPI 就不寫檔，只在這次執行期間有效
        payload = {**vars(session), "folders": [vars(f) for f in session.folders]}
        temp = self.path.with_suffix(".tmp")
        temp.write_bytes(_dpapi(json.dumps(payload).encode("utf-8"), protect=True))
        temp.replace(self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


# ----------------------------------------------------------------------
# 在瀏覽器登入
# ----------------------------------------------------------------------


def _post_form(url: str, values: dict[str, str]) -> dict:
    try:
        return _fetch(Request(url, data=urlencode(values).encode("ascii"), method="POST"))[0]
    except HTTPError as exc:
        raise _http_error(exc) from exc


class BrowserSignIn:
    """在本機等待瀏覽器登入後轉回來。`url` 交給系統瀏覽器開啟，再呼叫 `wait`。

    pick_folders：登入頁後面接著 Google 的選擇畫面，讓使用者挑現有的資料夾。
    page：登入完成與失敗時，瀏覽器分頁顯示的（標題, 說明）。
    """

    def __init__(
        self,
        client: OAuthClient,
        *,
        page: Callable[[bool], tuple[str, str]],
        pick_folders: bool = False,
        email: str = "",
        endpoints: Endpoints = GOOGLE,
    ) -> None:
        self._client = client
        self._endpoints = endpoints
        self._verifier = secrets.token_urlsafe(64)
        self._state = secrets.token_urlsafe(24)
        self._answer: dict[str, str] = {}
        self._answered = threading.Event()
        self.picked: list[str] = []
        self._server = _LoopbackServer(self._receive, page)
        self._redirect = f"http://127.0.0.1:{self._server.server_address[1]}"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self._verifier.encode("ascii")).digest())
        query = {
            "client_id": client.client_id,
            "redirect_uri": self._redirect,
            "response_type": "code",
            "scope": SCOPE,
            "state": self._state,
            "code_challenge": challenge.rstrip(b"=").decode("ascii"),
            "code_challenge_method": "S256",
            "access_type": "offline",
            # 沒有 consent，第二次登入就拿不到長期憑證；挑資料夾時 Google 規定只能寫 consent
            "prompt": "consent" if pick_folders else "select_account consent",
        }
        if email:
            query["login_hint"] = email
        if pick_folders:
            query.update(
                trigger_onepick="true", allow_multiple="true", allow_folder_selection="true", mimetypes=FOLDER_MIME
            )
        self.url = f"{endpoints.auth}?{urlencode(query)}"
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()

    def _receive(self, query: dict[str, str]) -> bool | None:
        """回傳登入是否成功；None 代表不是這次登入的回應。"""
        if not secrets.compare_digest(query.get("state", "").encode(), self._state.encode()):
            return None
        if not self._answered.is_set():
            self._answer = query
            self._answered.set()
        return bool(self._answer.get("code"))

    def wait(self, cancelled: Callable[[], bool], timeout: float = SIGN_IN_TIMEOUT) -> str:
        """等使用者完成登入，回傳長期憑證（refresh token）。"""
        try:
            deadline = time.monotonic() + timeout
            while not self._answered.wait(0.2):
                if cancelled():
                    raise Cancelled
                if time.monotonic() > deadline:
                    raise DriveError(TIMED_OUT)
        finally:
            self.close()
        code = self._answer.get("code", "")
        if not code:
            raise DriveError(DENIED, self._answer.get("error", ""))
        self.picked = [part for part in self._answer.get("picked_file_ids", "").split(",") if part]
        values = {
            "client_id": self._client.client_id,
            "code": code,
            "code_verifier": self._verifier,
            "grant_type": "authorization_code",
            "redirect_uri": self._redirect,
        }
        if self._client.client_secret:
            values["client_secret"] = self._client.client_secret
        data = _post_form(self._endpoints.token, values)
        granted = str(data.get("scope") or SCOPE).split()
        if SCOPE not in granted:
            raise DriveError(DENIED, "scope not granted")  # 登入了，但沒有同意存取雲端硬碟
        token = str(data.get("refresh_token") or "")
        if not token:
            raise DriveError(OTHER, "no refresh token")
        return token

    def close(self) -> None:
        # shutdown 會等伺服器迴圈結束，網頁的最後一個回應才送得完
        threading.Thread(target=self._server.stop, daemon=True).start()


class _LoopbackServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # Windows 上允許重複使用，別的程式就能搶同一個連接埠

    def __init__(self, receive, page) -> None:
        self.receive = receive
        self.page = page
        super().__init__(("127.0.0.1", 0), _LoopbackHandler)

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


class _LoopbackHandler(BaseHTTPRequestHandler):
    timeout = 10
    server: _LoopbackServer

    def do_GET(self) -> None:  # noqa: N802
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        ok = self.server.receive(query) if urlsplit(self.path).path == "/" else None
        if ok is None:
            self.send_error(404)
            return
        title, text = self.server.page(ok)
        body = (
            "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>{title}</title><style>:root{{color-scheme:light dark}}"
            "body{font:16px/1.7 'Segoe UI Variable Text','Segoe UI','Microsoft JhengHei UI',sans-serif;"
            "max-width:32em;margin:18vh auto;padding:0 24px}h1{font-size:24px;line-height:1.4}</style>"
            f"<h1>{title}</h1><p>{text}</p>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        pass  # 網址裡有登入代碼，不可寫進任何紀錄


# ----------------------------------------------------------------------
# 雲端硬碟
# ----------------------------------------------------------------------


def folder_link(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


_FOLDER_LINK = re.compile(r"^https://drive\.google\.com/(?:drive/(?:u/\d+/)?(?:mobile/)?folders/|open\?id=)([\w-]+)")


def folder_id_of(url: str) -> str:
    match = _FOLDER_LINK.match(url.strip())
    return match.group(1) if match else ""


def _quoted(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _never() -> bool:
    return False


class DriveApi:
    """同一個帳號的連線；可以在不同的背景執行緒使用。"""

    def __init__(self, client: OAuthClient, refresh_token: str, endpoints: Endpoints = GOOGLE) -> None:
        self._client = client
        self._refresh_token = refresh_token
        self._endpoints = endpoints
        self._lock = threading.Lock()
        self._access = ""
        self._expires = 0.0

    # ---- 連線 ----
    def _token(self, rejected: str = "") -> str:
        with self._lock:
            if self._access and self._access != rejected and time.monotonic() < self._expires:
                return self._access
            values = {
                "client_id": self._client.client_id,
                "refresh_token": self._refresh_token,
                "grant_type": "refresh_token",
            }
            if self._client.client_secret:
                values["client_secret"] = self._client.client_secret
            data = _post_form(self._endpoints.token, values)
            self._access = str(data.get("access_token") or "")
            if not self._access:
                raise DriveError(SIGNED_OUT, "no access token")
            self._expires = time.monotonic() + max(60, int(data.get("expires_in") or 3600) - 120)
            return self._access

    def _send(self, method: str, url: str, body: dict | None, headers: dict[str, str]) -> tuple[dict, HTTPMessage]:
        """送出一次請求；憑證剛好過期就換新的再試一次。"""
        rejected = ""
        while True:
            token = self._token(rejected)
            data = json.dumps(body).encode("utf-8") if body is not None else None
            request = Request(url, data=data, method=method, headers=headers)
            request.add_header("Authorization", f"Bearer {token}")
            if data is not None:
                request.add_header("Content-Type", "application/json; charset=UTF-8")
            try:
                return _fetch(request)
            except HTTPError as exc:
                error = _http_error(exc)
                if error.kind == SIGNED_OUT and not rejected:
                    rejected = token
                    continue
                raise error from exc

    def _call(
        self,
        method: str,
        path: str,
        params: dict[str, str],
        body: dict | None = None,
        *,
        retry: bool = True,
        cancelled: Callable[[], bool] = _never,
    ) -> dict:
        url = f"{self._endpoints.api}/{path}?{urlencode({'supportsAllDrives': 'true', **params})}"

        def run() -> dict:
            return self._send(method, url, body, {})[0]

        return with_retry(run, cancelled) if retry else run()

    # ---- 帳號與資料夾 ----
    def about(self) -> tuple[str, int, int]:
        """（電子郵件, 已用空間, 空間上限）；沒有上限時是 0。"""
        data = self._call("GET", "about", {"fields": "user(emailAddress),storageQuota(limit,usage)"})
        user, quota = data.get("user") or {}, data.get("storageQuota") or {}
        return str(user.get("emailAddress") or ""), int(quota.get("usage") or 0), int(quota.get("limit") or 0)

    def _list(self, query: str, fields: str, cancelled: Callable[[], bool] = _never) -> list[dict]:
        found: list[dict] = []
        params = {
            "q": query, "pageSize": "1000", "fields": f"nextPageToken,files({fields})",
            "includeItemsFromAllDrives": "true",
        }
        while True:
            data = self._call("GET", "files", params, cancelled=cancelled)
            found += [item for item in data.get("files") or [] if isinstance(item, dict)]
            token = data.get("nextPageToken")
            if not token:
                return found
            params["pageToken"] = str(token)

    def list_folders(self) -> list[DriveFolder]:
        """看得到的所有資料夾，不含課程資料夾裡面的子資料夾。"""
        rows = self._list(
            f"mimeType = '{FOLDER_MIME}' and trashed = false"
            f" and not appProperties has {{ key='{MARK}' and value='{MARK_INNER}' }}",
            "id,name,parents,appProperties,capabilities(canAddChildren)",
        )
        folders = []
        for row in rows:
            mark = (row.get("appProperties") or {}).get(MARK)
            if mark == MARK_INNER:
                continue
            folders.append(DriveFolder(
                id=str(row["id"]),
                name=str(row.get("name") or ""),
                parent_id=str((row.get("parents") or [""])[0]),
                can_add=(row.get("capabilities") or {}).get("canAddChildren") is not False,
                is_course=mark == MARK_COURSE,
            ))
        return folders

    def create_folder(self, name: str, parent_id: str = "", mark: str = "", source: str = "") -> str:
        body: dict = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            body["parents"] = [parent_id]
        if mark:
            body["appProperties"] = {MARK: mark, **({MARK_SOURCE: source} if source else {})}
        # 不自動重試：回應遺失時再送一次，會變成兩個同名資料夾
        return str(self._call("POST", "files", {"fields": "id"}, body, retry=False)["id"])

    def rename(self, file_id: str, name: str) -> None:
        self._call("PATCH", f"files/{file_id}", {"fields": "id"}, {"name": name})

    def set_modified(self, file_id: str, when: str) -> None:
        self._call("PATCH", f"files/{file_id}", {"fields": "id"}, {"modifiedTime": when})

    def children(self, parent_id: str, cancelled: Callable[[], bool] = _never) -> dict[str, dict]:
        rows = self._list(
            f"{_quoted(parent_id)} in parents and trashed = false", "id,name,mimeType,size,modifiedTime", cancelled
        )
        return {str(row.get("name") or ""): row for row in reversed(rows)}

    def ensure_course_folder(
        self, name: str, parent_id: str, source: str, known: Iterable[str], cancelled: Callable[[], bool]
    ) -> tuple[str, bool]:
        """找到這門課之前傳上去的資料夾，沒有就新建。回傳（編號, 是不是新建的）。

        只有名稱相同還不夠：兩門課的本機資料夾都叫「影片」時，不可以混在一起、互相蓋掉檔案，
        所以要是課程記錄過的資料夾（known），或是從同一個本機資料夾傳上來的。
        """
        known = set(known)

        def run() -> tuple[str, bool]:
            rows = self._list(
                f"{_quoted(parent_id)} in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                "id,name,appProperties", cancelled,
            )
            for row in rows:
                if row["id"] in known:
                    return str(row["id"]), False
            for row in rows:
                properties = row.get("appProperties") or {}
                if properties.get(MARK) == MARK_COURSE and properties.get(MARK_SOURCE) == source:
                    return str(row["id"]), False
            taken = {str(row.get("name") or "").casefold() for row in rows}
            unique, number = name, 2
            while unique.casefold() in taken:
                unique, number = f"{name} ({number})", number + 1
            return self.create_folder(unique, parent_id, MARK_COURSE, source), True

        return with_retry(run, cancelled)

    def ensure_folder(self, name: str, parent_id: str, mark: str, cancelled: Callable[[], bool]) -> tuple[str, bool]:
        """同名資料夾已經存在就沿用。回傳（編號, 是不是新建的）。"""

        def run() -> tuple[str, bool]:
            query = (
                f"{_quoted(parent_id)} in parents and name = {_quoted(name)}"
                f" and mimeType = '{FOLDER_MIME}' and trashed = false"
            )
            for row in self._list(query, "id,name", cancelled):
                if row.get("name") == name:
                    return str(row["id"]), False
            return self.create_folder(name, parent_id, mark), True

        return with_retry(run, cancelled)

    # ---- 上傳 ----
    def start_upload(self, metadata: dict, size: int, file_id: str = "") -> str:
        """建立可續傳的上傳，回傳上傳專用網址；有 file_id 時更新原本的檔案。"""
        path = f"files/{file_id}" if file_id else "files"
        params = {"uploadType": "resumable", "supportsAllDrives": "true", "fields": "id,size,md5Checksum"}
        url = f"{self._endpoints.upload}/{path}?{urlencode(params)}"
        headers = {"X-Upload-Content-Length": str(size)}
        location = self._send("PATCH" if file_id else "POST", url, metadata, headers)[1].get("Location") or ""
        expected, actual = urlsplit(self._endpoints.upload), urlsplit(location)
        if (actual.scheme, actual.netloc) != (expected.scheme, expected.netloc):
            raise DriveError(OTHER, "unexpected upload address")
        return location


def _pause(attempt: int, cancelled: Callable[[], bool]) -> None:
    delay = min(RETRY_MAX_SECONDS, RETRY_BASE_SECONDS * 2**attempt) * (0.75 + secrets.randbelow(50) / 100)
    until = time.monotonic() + delay
    while (left := until - time.monotonic()) > 0:
        if cancelled():
            raise Cancelled
        time.sleep(min(0.1, left))


def with_retry(run: Callable, cancelled: Callable[[], bool] = _never):
    """網路中斷或 Google 忙線時隔一段時間再試，間隔逐次加長。"""
    for attempt in range(MAX_ATTEMPTS):
        if cancelled():
            raise Cancelled
        try:
            return run()
        except DriveError as exc:
            if exc.kind not in (OFFLINE, BUSY) or attempt == MAX_ATTEMPTS - 1:
                raise
        _pause(attempt, cancelled)


# ----------------------------------------------------------------------
# 上傳整個課程資料夾
# ----------------------------------------------------------------------


@dataclass
class UploadProgress:
    total: int = 0
    done: int = 0
    speed: float = 0.0  # 每秒位元組

    @property
    def percent(self) -> int:
        # 全部傳完並核對過才會是 100
        return min(99, int(self.done * 100 / self.total)) if self.total else 0

    @property
    def eta_seconds(self) -> int | None:
        return int((self.total - self.done) / self.speed) if self.speed > 0 else None


@dataclass(frozen=True)
class UploadResult:
    folder_id: str
    uploaded: int
    skipped: int
    failed: list[str]


@dataclass(frozen=True)
class _LocalFile:
    path: Path
    size: int
    mtime: float

    @property
    def modified(self) -> str:
        when = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=max(0, int(self.mtime)))
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")


class _Body:
    """邊讀邊傳的檔案內容；讀取時順便回報進度、計算檢查碼並檢查有沒有取消。"""

    def __init__(self, handle: BinaryIO, length: int, on_read: Callable[[bytes], None]) -> None:
        self._handle = handle
        self._left = length
        self._on_read = on_read

    def read(self, _size: int = -1) -> bytes:
        if self._left <= 0:
            return b""
        try:
            block = self._handle.read(min(BLOCK_SIZE, self._left))
        except OSError as exc:
            raise LocalFileError(str(exc)) from exc
        if not block:
            raise LocalFileError("file became shorter")
        self._left -= len(block)
        self._on_read(block)
        return block


def _is_link(path: Path) -> bool:
    """捷徑式的資料夾（符號連結、連接點）不跟進去，避免傳到別的地方或繞圈。"""
    try:
        return getattr(path.lstat(), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT or path.is_symlink()
    except OSError:
        return False


def _source_mark(source: Path) -> str:
    """本機資料夾的代號。不含磁碟代號（外接硬碟會變），也不把路徑原文傳給 Google。"""
    path = source.absolute()
    return hashlib.sha256(path.relative_to(path.anchor).as_posix().casefold().encode("utf-8")).hexdigest()[:32]


class FolderUpload:
    """把一個本機資料夾傳到雲端資料夾底下；已經傳過而且沒改過的檔案會略過。"""

    def __init__(
        self,
        api: DriveApi,
        source: Path,
        parent_id: str,
        *,
        known_folders: Iterable[str] = (),
        cancelled: Callable[[], bool] = _never,
        on_progress: Callable[[UploadProgress], None] = lambda _p: None,
        on_log: Callable[[str], None] = lambda _t: None,
    ) -> None:
        self._api = api
        self._source = Path(source)
        self._parent_id = parent_id
        self._known_folders = frozenset(known_folders)
        self._cancelled = cancelled
        self._on_progress = on_progress
        self._on_log = on_log
        self.progress = UploadProgress()
        self._samples: deque[tuple[float, int]] = deque()
        self._sent = 0
        self._last_report = 0.0
        self._failed: list[str] = []

    def run(self) -> UploadResult:
        folders, files = self._scan()
        self.progress.total = sum(f.size for f in files.values())
        self._report(force=True)
        cancelled = self._cancelled
        root, created = self._api.ensure_course_folder(
            self._source.name, self._parent_id, _source_mark(self._source), self._known_folders, cancelled
        )
        cloud: dict[Path, tuple[str, dict[str, dict]]] = {}
        todo: list[tuple[Path, _LocalFile, str, str]] = []
        skipped = 0
        for folder in folders:
            if folder == Path():
                folder_id = root
            else:
                parent_cloud, siblings = cloud[folder.parent]
                known = siblings.get(folder.name)
                if known and known.get("mimeType") == FOLDER_MIME:
                    folder_id, created = str(known["id"]), False
                else:
                    folder_id, created = self._api.ensure_folder(folder.name, parent_cloud, MARK_INNER, cancelled)
            cloud[folder] = folder_id, {} if created else self._api.children(folder_id, cancelled)
        for relative, local in files.items():
            folder_id, siblings = cloud[relative.parent]
            known = siblings.get(relative.name)
            if known is not None and known.get("mimeType") == FOLDER_MIME:
                known = None
            if known is not None and self._same(known, local):
                skipped += 1
                self.progress.done += local.size
                continue
            todo.append((relative, local, folder_id, str(known["id"]) if known else ""))
        self._report(force=True)
        self._check_space(sum(local.size for _r, local, _f, _k in todo))

        unreadable = len(self._failed)
        for relative, local, folder_id, known_id in todo:
            if cancelled():
                raise Cancelled
            before = self.progress.done
            try:
                self._upload(relative.name, local, folder_id, known_id)
            except OSError as exc:  # 檔案被鎖住、刪除，或上傳途中被改過：其他檔案繼續傳
                self.progress.done = before + local.size
                self._fail(relative, exc)
            else:
                self._on_log(f"✔ {relative.as_posix()}")
            self._report(force=True)
        return UploadResult(root, len(todo) - len(self._failed) + unreadable, skipped, self._failed)

    def _fail(self, relative: Path, error: OSError) -> None:
        self._failed.append(relative.as_posix())
        self._on_log(f"✖ {relative.as_posix()}: {error}")

    # ---- 準備 ----
    def _scan(self) -> tuple[list[Path], dict[Path, _LocalFile]]:
        """相對路徑的資料夾（上層在前）與檔案。讀不到的項目記成失敗，其他的繼續傳。"""

        def skip(error: OSError) -> None:
            relative = Path(error.filename or "").relative_to(self._source)
            if relative == Path():
                raise error
            self._fail(relative, error)

        folders: list[Path] = []
        files: dict[Path, _LocalFile] = {}
        for current, subfolders, names in os.walk(self._source, onerror=skip):
            if self._cancelled():
                raise Cancelled
            here = Path(current)
            relative = here.relative_to(self._source)
            folders.append(relative)
            subfolders[:] = sorted(name for name in subfolders if not _is_link(here / name))
            for name in sorted(names):
                try:
                    info = (here / name).stat()
                except OSError as exc:
                    self._fail(relative / name, exc)
                    continue
                files[relative / name] = _LocalFile(here / name, info.st_size, info.st_mtime)
        return folders, files

    @staticmethod
    def _same(known: dict, local: _LocalFile) -> bool:
        return str(known.get("size") or "0") == str(local.size) and str(known.get("modifiedTime") or "")[:19] == (
            local.modified[:19]
        )

    def _check_space(self, needed: int) -> None:
        """傳到一半才發現空間不夠很浪費時間，先檢查。"""
        _email, used, limit = self._api.about()
        if limit and needed > limit - used:
            raise DriveError(FULL, f"need {needed}, free {limit - used}")

    # ---- 傳一個檔案 ----
    def _upload(self, name: str, local: _LocalFile, folder_id: str, known_id: str) -> None:
        metadata: dict = {"modifiedTime": local.modified}
        if not known_id:
            metadata.update(name=name, parents=[folder_id])
        base = self.progress.done
        session = ""
        attempt = confirmed = 0
        with local.path.open("rb") as handle:
            while True:
                try:
                    result, offset = None, 0
                    if session:
                        result, offset = self._ask_progress(session, local.size)
                        if offset > confirmed:
                            attempt, confirmed = 0, offset
                    else:
                        session = self._api.start_upload(metadata, local.size, known_id)
                    digest = None
                    if result is None:
                        self.progress.done = base + offset
                        handle.seek(offset)
                        if offset == 0:
                            digest = hashlib.md5(usedforsecurity=False)
                        result = self._put(session, handle, offset, local.size, digest)
                    if result is not None:
                        break
                    error = DriveError(BUSY, "incomplete upload")
                except DriveError as exc:
                    error = exc
                    if exc.kind == GONE and session:  # 上傳網址過期（Google 保留一週），重新開始
                        session, confirmed = "", 0
                    elif exc.kind not in (OFFLINE, BUSY):
                        raise
                if attempt >= MAX_ATTEMPTS - 1:
                    raise error
                _pause(attempt, self._cancelled)
                attempt += 1
            info = local.path.stat()
            changed = (info.st_size, info.st_mtime) != (local.size, local.mtime)
            expected = str(result.get("md5Checksum") or "")
            if not changed and expected:
                if digest is None:  # 中途續傳過，重新讀一次檔案計算
                    digest = self._hash(handle)
                changed = digest.hexdigest() != expected
        if changed:
            # 雲端上這一份不完整：把日期改掉，下次上傳才不會誤以為已經傳好而略過
            self._api.set_modified(str(result["id"]), "1980-01-01T00:00:00Z")
            raise LocalFileError("file changed while uploading")
        self.progress.done = base + local.size

    def _put(self, session: str, handle: BinaryIO, offset: int, size: int, digest) -> dict | None:
        """從 offset 傳到檔案結尾。回傳完成的檔案資訊；Google 還沒收完時是 None。"""

        def on_read(block: bytes) -> None:
            if self._cancelled():
                raise Cancelled
            if digest is not None:
                digest.update(block)
            self.progress.done += len(block)
            self._sent += len(block)
            self._report()

        length = size - offset
        request = Request(session, data=_Body(handle, length, on_read) if length else b"", method="PUT")
        request.add_header("Content-Length", str(length))
        request.add_header("Content-Type", "application/octet-stream")
        if size:
            request.add_header("Content-Range", f"bytes {offset}-{size - 1}/{size}")
        return self._finish(request)[0]

    def _ask_progress(self, session: str, size: int) -> tuple[dict | None, int]:
        """中斷之後，問 Google 已經收到哪裡。"""
        return self._finish(Request(session, data=b"", method="PUT", headers={"Content-Range": f"bytes */{size}"}))

    @staticmethod
    def _finish(request: Request) -> tuple[dict | None, int]:
        """（完成的檔案資訊, 已收到的位元組）；還沒完成時前者是 None。"""
        try:
            data = _fetch(request)[0]
        except HTTPError as exc:
            if exc.code != 308:
                raise _http_error(exc) from exc
            received = re.fullmatch(r"bytes=0-(\d+)", exc.headers.get("Range") or "")
            return None, int(received.group(1)) + 1 if received else 0
        if not data.get("id"):
            raise DriveError(BUSY, "bad response")
        return data, 0

    def _hash(self, handle: BinaryIO):
        handle.seek(0)
        digest = hashlib.md5(usedforsecurity=False)
        while block := handle.read(BLOCK_SIZE * 4):
            if self._cancelled():
                raise Cancelled
            digest.update(block)
        return digest

    # ---- 進度 ----
    def _report(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_report < 0.25:
            return
        self._last_report = now
        self._samples.append((now, self._sent))
        while len(self._samples) > 2 and now - self._samples[0][0] > 10:
            self._samples.popleft()
        elapsed = now - self._samples[0][0]
        self.progress.speed = (self._sent - self._samples[0][1]) / elapsed if elapsed >= 1 else 0.0
        self._on_progress(UploadProgress(self.progress.total, self.progress.done, self.progress.speed))


# ----------------------------------------------------------------------
# 左側欄的樹狀順序
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class FolderRow:
    folder: DriveFolder
    depth: int
    path: str
    course_folders: frozenset[str]  # 這個資料夾（含子資料夾）裡的課程資料夾編號


def folder_rows(folders: Iterable[DriveFolder]) -> list[FolderRow]:
    """上層在前、同層依名稱排序；看不到上層的資料夾放在最外層。課程資料夾不列出，只算進所屬的資料夾。"""
    everything = {f.id: f for f in folders}
    children: dict[str, list[DriveFolder]] = {}
    for folder in everything.values():
        parent = folder.parent_id if folder.parent_id in everything else ""
        children.setdefault(parent, []).append(folder)

    def courses_in(folder_id: str) -> set[str]:
        found: set[str] = set()
        for child in children.get(folder_id, ()):
            found |= {child.id} if child.is_course else courses_in(child.id)
        return found

    rows: list[FolderRow] = []

    def walk(parent_id: str, depth: int, prefix: str) -> None:
        for folder in sorted(children.get(parent_id, ()), key=lambda f: (f.name.casefold(), f.id)):
            if folder.is_course:
                continue
            path = f"{prefix}{folder.name}"
            rows.append(FolderRow(folder, depth, path, frozenset(courses_in(folder.id))))
            walk(folder.id, depth + 1, f"{path} / ")

    walk("", 0, "")
    return rows
