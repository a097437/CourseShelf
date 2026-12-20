"""單一執行個體保護：避免同時開啟兩個課程收藏簿。

同時開兩個視窗時，兩邊會各自把設定寫回 settings.json（後關的覆蓋先關的），
版本升級時也會重複建立自動備份。第二次啟動時改為喚醒已開啟的視窗並直接結束。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

_ACTIVATE_MESSAGE = b"activate"
_CONNECT_TIMEOUT_MS = 400


def server_name_for(data_dir: Path | str) -> str:
    """依資料夾路徑產生固定的本機通道名稱（不同資料夾互不干擾）。"""
    key = str(Path(data_dir).resolve()).casefold().encode("utf-8")
    return f"CourseShelf-{hashlib.sha256(key).hexdigest()[:16]}"


class SingleInstanceGuard(QObject):
    """以 QLocalServer 確保同一資料夾只有一個執行個體。"""

    activation_requested = Signal()

    def __init__(self, server_name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.server_name = server_name
        self._server: QLocalServer | None = None

    def try_acquire(self) -> bool:
        """成為主要執行個體則回傳 True；已有執行個體時通知它喚醒視窗並回傳 False。"""
        if self._notify_running_instance():
            return False

        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(self.server_name):
            # 上次異常結束可能留下失效的通道（Unix），清除後重試一次
            QLocalServer.removeServer(self.server_name)
            if not server.listen(self.server_name):
                # 無法建立通道時不阻擋使用者開啟程式
                return True
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None

    def _notify_running_instance(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if not socket.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False
        socket.write(_ACTIVATE_MESSAGE)
        socket.flush()
        socket.waitForBytesWritten(_CONNECT_TIMEOUT_MS)
        socket.disconnectFromServer()
        return True

    def _on_new_connection(self) -> None:
        # 能連上就代表有人再次啟動程式；不等待訊息內容，避免第二個行程太快結束而漏接
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                break
            conn.disconnected.connect(conn.deleteLater)
            conn.disconnectFromServer()
        self.activation_requested.emit()
