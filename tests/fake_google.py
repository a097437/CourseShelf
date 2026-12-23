"""本機的模擬 Google：登入、資料夾、可續傳的上傳。測試一律用它，不連到真正的 Google。"""

from __future__ import annotations

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from urllib.error import HTTPError
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlsplit
from urllib.request import urlopen

from courseshelf.gdrive import FOLDER_MIME, SCOPE, Endpoints


class FakeGoogle:
    def __init__(self) -> None:
        self.email = "demo@example.com"
        self.used, self.limit = 5 * 1024**3, 15 * 1024**3
        self.files: dict[str, dict] = {}
        self.contents: dict[str, bytes] = {}
        self.sessions: dict[str, dict] = {}
        self.requests: list[tuple[str, str]] = []
        self.revoked = False
        self.access = "access-1"
        self.challenges: dict[str, str] = {}
        self.fail_next: list[int] = []  # 接下來幾次 API 請求要回傳的錯誤
        self.drop_after: int | None = None  # 下一次上傳收到這麼多位元組就斷線
        self.corrupt = False
        self.picked: list[str] = []
        self.deny = False
        self.scope = SCOPE
        self.per_page = 1000
        self._serial = 0
        self._lock = threading.RLock()
        fake = self

        class Handler(_Handler):
            google = fake

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.endpoints = Endpoints(
            auth=f"{self.base}/auth", token=f"{self.base}/token", api=f"{self.base}/drive", upload=f"{self.base}/upload"
        )
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def new_id(self) -> str:
        with self._lock:
            self._serial += 1
            return f"id-{self._serial}"

    def add_folder(self, name: str, parent: str = "", mark: str = "", **extra) -> str:
        file_id = self.new_id()
        self.files[file_id] = {
            "id": file_id, "name": name, "mimeType": FOLDER_MIME, "parents": [parent or "root"], "trashed": False,
            "appProperties": {"courseshelf": mark} if mark else {}, "capabilities": {"canAddChildren": True}, **extra,
        }
        return file_id

    def tree(self, parent: str) -> dict:
        """{名稱: 內容或下一層}，方便比對上傳結果。"""
        return {
            f["name"]: self.tree(f["id"]) if f["mimeType"] == FOLDER_MIME else self.contents[f["id"]]
            for f in self.files.values() if parent in f["parents"] and not f["trashed"]
        }

    def browser(self, url: str) -> str:
        """代替使用者的瀏覽器：同意登入，再轉回本機。回傳最後看到的網頁。"""
        query = dict(parse_qsl(urlsplit(url).query))
        self.last_auth = query
        answer = {"state": query["state"]}
        if self.deny:
            answer["error"] = "access_denied"
        else:
            code = f"code-{self.new_id()}"
            self.challenges[code] = query["code_challenge"]
            answer.update(code=code, scope=query["scope"])
            if query.get("trigger_onepick"):
                answer["picked_file_ids"] = ",".join(self.picked)
        try:
            with urlopen(f"{query['redirect_uri']}?{urlencode(answer)}", timeout=5) as page:
                return page.read().decode("utf-8")
        except HTTPError as exc:
            return str(exc.code)

    def search(self, q: str) -> list[dict]:
        found = [f for f in self.files.values() if not f["trashed"]]
        for part in re.split(r" and (?![^{]*\})", q):
            if m := re.fullmatch(r"'(.+)' in parents", part):
                found = [f for f in found if _plain(m[1]) in f["parents"]]
            elif m := re.fullmatch(r"name = '(.*)'", part):
                found = [f for f in found if f["name"].casefold() == _plain(m[1]).casefold()]
            elif m := re.fullmatch(r"mimeType = '(.*)'", part):
                found = [f for f in found if f["mimeType"] == m[1]]
            elif m := re.fullmatch(r"not appProperties has \{ key='(\w+)' and value='(\w+)' \}", part):
                found = [f for f in found if f.get("appProperties", {}).get(m[1]) != m[2]]
            else:
                assert part == "trashed = false", part
        return found


def _plain(text: str) -> str:
    return text.replace("\\'", "'").replace("\\\\", "\\")


class _Handler(BaseHTTPRequestHandler):
    google: FakeGoogle
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args) -> None:
        pass

    def reply(self, code: int, data: dict | None = None, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(data).encode() if data is not None else b""
        self.send_response(code)
        for key, value in {**(headers or {}), "Content-Length": str(len(body))}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def error(self, code: int, reason: str) -> None:
        self.reply(code, {"error": {"code": code, "message": reason, "errors": [{"reason": reason}]}})

    def handle_any(self) -> None:
        google, url = self.google, urlsplit(self.path)
        google.requests.append((self.command, url.path))
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        if url.path == "/session":
            self.receive(google.sessions.get(query["id"]), length)
            return
        body = self.rfile.read(length)
        if url.path == "/token":
            self.token(dict(parse_qsl(body.decode())))
            return
        if google.fail_next:
            code = google.fail_next.pop(0)
            self.error(code, {403: "storageQuotaExceeded", 429: "rateLimitExceeded"}.get(code, "backendError"))
            return
        if self.headers.get("Authorization") != f"Bearer {google.access}":
            self.error(401, "authError")
            return
        data = json.loads(body) if body else {}
        kind, _, rest = url.path.lstrip("/").partition("/")
        file_id = rest.partition("/")[2]
        if file_id and file_id not in google.files:
            self.error(404, "notFound")
        elif kind == "upload":
            session = google.new_id()
            google.sessions[session] = {
                "meta": data, "id": file_id, "size": int(self.headers["X-Upload-Content-Length"]), "data": b"",
            }
            self.reply(200, headers={"Location": f"{google.base}/session?id={quote(session)}"})
        elif rest == "about":
            self.reply(200, {
                "user": {"emailAddress": google.email},
                "storageQuota": {"usage": str(google.used), "limit": str(google.limit)},
            })
        elif self.command == "GET":
            found = google.search(query["q"])
            start = int(query.get("pageToken") or 0)
            page = {"files": found[start:start + google.per_page]}
            if start + google.per_page < len(found):
                page["nextPageToken"] = str(start + google.per_page)
            self.reply(200, page)
        elif self.command == "PATCH":
            google.files[file_id].update(data)
            self.reply(200, {"id": file_id})
        else:
            parent = (data.get("parents") or [""])[0]
            if parent and parent not in google.files:
                self.error(404, "notFound")
                return
            new = google.add_folder(data["name"], parent)
            google.files[new]["appProperties"] = data.get("appProperties", {})
            self.reply(200, {"id": new})

    do_GET = do_POST = do_PATCH = do_PUT = handle_any

    def token(self, form: dict[str, str]) -> None:
        google = self.google
        if form["grant_type"] == "authorization_code":
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if google.challenges.pop(form["code"], None) != challenge:
                self.reply(400, {"error": "invalid_grant"})
                return
        elif google.revoked:
            self.reply(400, {"error": "invalid_grant", "error_description": "Token has been revoked."})
            return
        self.reply(200, {"access_token": google.access, "refresh_token": "refresh-1", "expires_in": 3600, "scope": google.scope})

    def receive(self, session: dict | None, length: int) -> None:
        google = self.google
        if session is None:
            self.rfile.read(length)
            self.error(404, "notFound")
            return
        spec = self.headers.get("Content-Range") or ""
        if m := re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", spec):
            assert int(m[1]) == len(session["data"]) and int(m[2]) - int(m[1]) + 1 == length
        if length and google.drop_after is not None:
            session["data"] += self.rfile.read(min(length, google.drop_after))
            google.drop_after = None
            self.close_connection = True
            self.connection.close()
            return
        session["data"] += self.rfile.read(length)
        size, data = session["size"], session["data"]
        if len(data) < size:
            self.reply(308, headers={"Range": f"bytes=0-{len(data) - 1}"} if data else {})
            return
        file_id = session["id"] or google.new_id()
        record = google.files.setdefault(
            file_id, {"id": file_id, "mimeType": "application/octet-stream", "trashed": False}
        )
        record.update(session["meta"], size=str(size))
        google.contents[file_id] = data
        checksum = hashlib.md5(data + (b"?" if google.corrupt else b"")).hexdigest()
        self.reply(200, {"id": file_id, "size": str(size), "md5Checksum": checksum})
