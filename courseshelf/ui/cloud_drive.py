"""Google 雲端硬碟的登入狀態與資料夾清單。連線都在背景執行，結果用訊號通知主視窗。"""

from __future__ import annotations

from html import escape
from pathlib import Path
import time
from typing import Callable

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from courseshelf import gdrive
from courseshelf.gdrive import (
    GOOGLE,
    BrowserSignIn,
    Cancelled,
    DriveApi,
    DriveError,
    DriveSession,
    Endpoints,
    FolderRow,
    FolderUpload,
    OAuthClient,
    SessionStore,
    UploadProgress,
    UploadResult,
    folder_rows,
)
from courseshelf.i18n import S
from courseshelf.logging_setup import get_logger
from courseshelf.ui.background import BackgroundTask

REFRESH_GAP_SECONDS = 60


def open_in_browser(url: str) -> bool:
    return QDesktopServices.openUrl(QUrl(url))


def drive_error_text(kind: str) -> str:
    return {
        gdrive.OFFLINE: S.cloud_err_offline,
        gdrive.SIGNED_OUT: S.cloud_err_signed_out,
        gdrive.FULL: S.cloud_err_full,
        gdrive.GONE: S.cloud_err_gone,
        gdrive.BUSY: S.cloud_err_busy,
        gdrive.DENIED: S.cloud_err_denied,
        gdrive.TIMED_OUT: S.cloud_err_timed_out,
        gdrive.WRONG_ACCOUNT: S.cloud_err_wrong_account,
    }.get(kind, S.cloud_err_other)


def _sign_in_page(ok: bool) -> tuple[str, str]:
    """登入後瀏覽器分頁顯示的內容。"""
    if ok:
        return escape(S.cloud_page_ok_title), escape(S.cloud_page_ok_text)
    return escape(S.cloud_page_failed_title), escape(S.cloud_page_failed_text)


class DriveTask(BackgroundTask):
    """執行一段連線工作；成功、失敗、取消各有一個訊號。"""

    succeeded = Signal(object)
    failed = Signal(str)  # 錯誤種類
    was_cancelled = Signal()

    def __init__(self, run: Callable[["DriveTask"], object]) -> None:
        super().__init__()
        self._run_drive = run

    def is_cancelled(self) -> bool:
        return self._cancel

    def work(self) -> None:
        try:
            result = self._run_drive(self)
        except Cancelled:
            self.was_cancelled.emit()
        except DriveError as exc:
            get_logger().warning("Google Drive: %s", exc)
            self.failed.emit(exc.kind)
        except Exception:
            get_logger().exception("Google Drive task failed")
            self.failed.emit(gdrive.OTHER)
        else:
            self.succeeded.emit(result)


class DriveUploadTask(BackgroundTask):
    """在背景把一個課程資料夾傳到雲端。"""

    progressed = Signal(object)  # UploadProgress
    log = Signal(str)
    done = Signal(object, str)  # UploadResult 或 None, 錯誤種類；取消時是空字串

    def __init__(self, api: DriveApi, source: str, parent_id: str, known_folders: frozenset[str] = frozenset()) -> None:
        super().__init__()
        self._api = api
        self._source = source
        self._parent_id = parent_id
        self._known_folders = known_folders

    def _progress(self, progress: UploadProgress) -> None:
        self.progressed.emit(progress)

    def work(self) -> None:
        result: UploadResult | None = None
        kind = ""
        try:
            result = FolderUpload(
                self._api, Path(self._source), self._parent_id, known_folders=self._known_folders,
                cancelled=lambda: self._cancel, on_progress=self._progress, on_log=self.log.emit,
            ).run()
        except Cancelled:
            pass
        except DriveError as exc:
            get_logger().warning("Google Drive upload: %s", exc)
            kind = exc.kind
        except Exception:
            get_logger().exception("Google Drive upload failed")
            kind = gdrive.OTHER
        self.done.emit(result, kind)


class DriveController(QObject):
    """左側欄、設定與上傳共用的登入狀態。"""

    changed = Signal()  # 登入狀態、資料夾或忙碌狀態變了
    message = Signal(str)  # 給狀態列的一句話

    def __init__(
        self, store_path: Path, client: OAuthClient | None, endpoints: Endpoints = GOOGLE, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._endpoints = endpoints
        self._store = SessionStore(store_path)
        self._session: DriveSession | None = None
        self._sign_in_task: DriveTask | None = None
        self._refresh_task: DriveTask | None = None
        self._tasks: set[DriveTask] = set()
        self._refreshed_at = 0.0
        self._refresh_again = False
        self.api: DriveApi | None = None
        self.rows: list[FolderRow] = []
        self.offline = False
        self.problem = ""  # 最近一次登入失敗或登入失效的原因，留在畫面上直到下一次操作
        if client is not None and (saved := self._store.load()) is not None:
            self._use(saved)

    # ---- 狀態 ----
    @property
    def available(self) -> bool:
        """這個版本有沒有附上 Google 登入代碼；沒有就把整個功能藏起來。"""
        return self._client is not None

    @property
    def signed_in(self) -> bool:
        return self.api is not None

    @property
    def signing_in(self) -> bool:
        return self._sign_in_task is not None

    @property
    def session(self) -> DriveSession | None:
        return self._session

    def hint(self) -> str:
        """給使用者看的一句狀態說明；一切正常時是空字串。"""
        if self.signing_in:
            return S.cloud_signing_in
        if self.problem:
            return drive_error_text(self.problem)
        return S.cloud_offline_hint if self.offline else ""

    def row(self, folder_id: str) -> FolderRow | None:
        return next((r for r in self.rows if r.folder.id == folder_id), None)

    def _use(self, session: DriveSession) -> None:
        assert self._client is not None
        if self.api is None or self._session is None or self._session.refresh_token != session.refresh_token:
            self.api = DriveApi(self._client, session.refresh_token, self._endpoints)
        self._session = session
        self.rows = folder_rows(session.folders)

    def _save(self) -> None:
        try:
            if self._session is not None:
                self._store.save(self._session)
        except OSError:
            get_logger().exception("Cannot save the Google session")

    # ---- 背景工作 ----
    def _start(self, run: Callable[[DriveTask], object], on_done: Callable, on_failed: Callable | None = None) -> DriveTask:
        task = DriveTask(run)
        # 只接 QObject 的方法：背景執行緒發出的訊號才會排進主執行緒
        task.succeeded.connect(on_done)
        task.failed.connect(on_failed or self._on_failed)
        task.finished.connect(self._forget_finished)
        self._tasks.add(task)
        task.start()
        return task

    def _forget_finished(self) -> None:
        self._tasks.discard(self.sender())  # type: ignore[arg-type]

    def _on_failed(self, kind: str) -> None:
        if kind == gdrive.SIGNED_OUT:
            self._expire()
        self.message.emit(drive_error_text(kind))

    def _expire(self) -> None:
        """使用者在 Google 帳戶取消了授權，或太久沒用：保留資料夾清單沒有意義，回到登入前。"""
        self._store.clear()
        self.api, self._session, self.rows = None, None, []
        self.problem = gdrive.SIGNED_OUT
        self.changed.emit()

    def shutdown(self) -> None:
        """關閉視窗時呼叫：之後的結果都不再處理。"""
        self.blockSignals(True)
        for task in self._tasks:
            task.cancel()
            task.blockSignals(True)

    # ---- 登入 ----
    def sign_in(self, *, pick_folders: bool = False) -> None:
        """打開瀏覽器登入；pick_folders 時接著讓使用者挑現有的雲端資料夾。"""
        if self._client is None or self.signing_in:
            return
        client, endpoints = self._client, self._endpoints
        email = self._session.email if self._session is not None else ""
        try:
            flow = BrowserSignIn(client, page=_sign_in_page, pick_folders=pick_folders, email=email, endpoints=endpoints)
        except OSError:
            get_logger().exception("Cannot open the loopback server")
            self.message.emit(S.cloud_err_other)
            return
        self.problem = ""
        first_folder = S.app_title

        def run(task: DriveTask) -> DriveSession:
            token = flow.wait(task.is_cancelled)
            api = DriveApi(client, token, endpoints)
            account, used, limit = api.about()
            if pick_folders and email and account != email:
                raise DriveError(gdrive.WRONG_ACCOUNT)
            folders = api.list_folders()
            if not any(not f.is_course for f in folders):
                api.create_folder(first_folder)  # 第一次使用時先準備一個可以放的地方
                folders = api.list_folders()
            return DriveSession(token, account, used, limit, folders)

        self._sign_in_task = self._start(run, self._on_signed_in, self._on_sign_in_failed)
        self._sign_in_task.was_cancelled.connect(self._on_sign_in_cancelled)
        self.changed.emit()
        if not open_in_browser(flow.url):
            self._sign_in_task.cancel()  # 沒有預設瀏覽器，等不到登入
            self.message.emit(S.cloud_err_browser)

    def cancel_sign_in(self) -> None:
        if self._sign_in_task is not None:
            self._sign_in_task.cancel()

    def _on_signed_in(self, session: DriveSession) -> None:
        self._sign_in_task = None
        self.problem, self.offline = "", False
        self._refreshed_at = time.monotonic()
        self._use(session)
        self._save()
        self.changed.emit()
        self.message.emit(S.cloud_signed_in.format(email=session.email))

    def _on_sign_in_failed(self, kind: str) -> None:
        self._sign_in_task = None
        self.problem = kind
        self.changed.emit()
        self.message.emit(drive_error_text(kind))

    def _on_sign_in_cancelled(self) -> None:
        self._sign_in_task = None
        self.changed.emit()

    def sign_out(self) -> None:
        """只清掉這台電腦的憑證。不向 Google 撤銷授權：撤銷後會看不到自己以前建立的資料夾。"""
        self._store.clear()
        self.api, self._session, self.rows = None, None, []
        self.problem, self.offline = "", False
        self.changed.emit()
        self.message.emit(S.cloud_signed_out)

    # ---- 資料夾 ----
    def refresh(self, *, force: bool = True) -> None:
        """重新讀取資料夾。force=False 時，一分鐘內讀過就略過（切回視窗時用）。"""
        if self.api is None or self._session is None or self.signing_in:
            return
        if force and self.problem:
            self.problem = ""
            self.changed.emit()
        if self._refresh_task is not None:
            self._refresh_again = self._refresh_again or force  # 讀到一半又有變動，讀完再讀一次
            return
        if not force and time.monotonic() - self._refreshed_at < REFRESH_GAP_SECONDS:
            return
        api, token = self.api, self._session.refresh_token

        def run(_task: DriveTask) -> DriveSession:
            folders = api.list_folders()
            return DriveSession(token, *api.about(), folders)

        self._refreshed_at = time.monotonic()
        self._refresh_task = self._start(run, self._on_refreshed, self._on_refresh_failed)

    def _finish_refresh(self) -> None:
        self._refresh_task = None
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _on_refreshed(self, session: DriveSession) -> None:
        self._finish_refresh()
        if self._session is None or session.refresh_token != self._session.refresh_token:
            return  # 讀取途中登出或換了帳號
        was_offline, self.offline = self.offline, False
        if session == self._session and not was_offline:
            return
        self._use(session)
        self._save()
        self.changed.emit()

    def _on_refresh_failed(self, kind: str) -> None:
        self._refresh_task, self._refresh_again = None, False
        if kind == gdrive.SIGNED_OUT:
            self._on_failed(kind)
        elif self._session is not None and not self.offline:
            self.offline = True  # 自動更新失敗不跳訊息，左側欄會註明是上次的內容
            self.changed.emit()

    def create_folder(self, name: str, parent_id: str = "") -> None:
        if self.api is not None:
            api = self.api
            self._start(lambda _task: api.create_folder(name, parent_id), self._on_edited)

    def rename_folder(self, folder_id: str, name: str) -> None:
        if self.api is not None:
            api = self.api
            self._start(lambda _task: api.rename(folder_id, name), self._on_edited)

    def _on_edited(self, _result: object) -> None:
        self.refresh()
