"""呼叫 Windows 物件（COM）的共用做法：依編號呼叫方法，以及把 Python 函式交給 Windows 回呼。"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
from functools import lru_cache
import sys
import uuid

from courseshelf.logging_setup import get_logger

P = ctypes.c_void_p
_function = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # 其他系統只求能載入這個檔案
_IUNKNOWN = "00000000-0000-0000-c000-000000000046"
_E_NOINTERFACE = -2147467262


def _guid(text: str) -> bytes:
    return uuid.UUID(text).bytes_le


@lru_cache(maxsize=64)
def _prototype(*types):
    return _function(ctypes.c_long, P, *types)


def _count(pointer, index: int) -> None:
    """登記（1）或歸還（2）一次使用。"""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(P))).contents
    _function(ctypes.c_ulong, P)(table[index])(pointer)


class Com:
    """Windows 物件的薄包裝：依編號呼叫方法，不用時自動歸還。失敗一律是 OSError。"""

    def __init__(self, pointer) -> None:
        if not pointer:
            raise OSError("empty COM pointer")
        self._p = P(pointer.value if isinstance(pointer, P) else pointer)

    @classmethod
    def borrowed(cls, pointer: int) -> Com:
        """回呼收到的物件是借來的，要先登記使用，之後歸還時次數才會對。"""
        com = cls(pointer)
        _count(com._p, 1)
        return com

    def call(self, index: int, *args, types=()) -> None:
        table = ctypes.cast(self._p, ctypes.POINTER(ctypes.POINTER(P))).contents
        result = _prototype(*types)(table[index])(self._p, *args)
        if result < 0:
            raise OSError(f"COM method {index} failed: {result & 0xFFFFFFFF:#x}")

    def get(self, index: int, *args, types=()) -> Com:
        out = P()
        self.call(index, *args, ctypes.byref(out), types=(*types, P))
        return Com(out)

    def cast(self, iid: str) -> Com:
        data = (ctypes.c_byte * 16).from_buffer_copy(_guid(iid))
        return self.get(0, ctypes.byref(data), types=(P,))

    def put(self, index: int, value: Com) -> None:
        self.call(index, value._p, types=(P,))

    # ---- 常見的欄位型別 ----
    def number(self, index: int) -> int:
        out = ctypes.c_int()
        self.call(index, ctypes.byref(out), types=(P,))
        return out.value

    def text(self, index: int) -> str:
        out = P()
        self.call(index, ctypes.byref(out), types=(P,))
        try:
            return ctypes.wstring_at(out) if out else ""
        finally:
            ctypes.WinDLL("ole32").CoTaskMemFree(out)

    def put_flag(self, index: int, value: bool) -> None:
        self.call(index, int(value), types=(wintypes.BOOL,))

    # ---- 回呼 ----
    def listen(self, index: int, iid: str, run: Callable[[int, int], None]) -> None:
        """發生某件事時呼叫 run，直到這個物件消失。"""
        self._hand_over(index, Callback(iid, run), ctypes.byref(ctypes.c_longlong()), types=(P,))

    def ask(self, index: int, iid: str, run: Callable[[int, int], None], *args, types=()) -> None:
        """開始一件要等的事，做完時呼叫 run 一次；回呼一定是最後一個參數。"""
        self._hand_over(index, Callback(iid, run), before=args, before_types=types)

    def _hand_over(self, index: int, callback: Callback, *after, types=(), before=(), before_types=()) -> None:
        try:
            self.call(index, *before, callback.address, *after, types=(*before_types, P, *types))
        finally:
            callback.drop_if_unused()

    def __del__(self) -> None:
        pointer, self._p = getattr(self, "_p", None), None
        if pointer and not sys.is_finalizing():
            _count(pointer, 2)


class Callback:
    """交給 Windows 的回呼物件；Windows 還握著它的時候，這裡也會一直留著。

    run 收到兩個整數。「做完了」的回呼是（結果代碼, 物件），「發生了」的回呼是（來源, 內容）。
    """

    def __init__(self, iid: str, run: Callable[[int, int], None]) -> None:
        self._ids = (_guid(_IUNKNOWN), _guid(iid))
        self._run = run
        self._holders = 0
        self._memory = P(ctypes.addressof(_TABLE))
        self.address = ctypes.addressof(self._memory)
        _callbacks[self.address] = self

    def drop_if_unused(self) -> None:
        if self._holders <= 0:
            _callbacks.pop(self.address, None)


_callbacks: dict[int, Callback] = {}


def _query(this, iid, out) -> int:
    callback = _callbacks.get(this)
    if callback is None or ctypes.string_at(iid, 16) not in callback._ids:
        out[0] = None
        return _E_NOINTERFACE
    out[0] = this
    callback._holders += 1
    return 0


def _add_ref(this) -> int:
    callback = _callbacks.get(this)
    if callback is None:
        return 1
    callback._holders += 1
    return callback._holders


def _release(this) -> int:
    callback = _callbacks.get(this)
    if callback is None:
        return 0
    callback._holders -= 1
    callback.drop_if_unused()
    return max(0, callback._holders)


def _invoke(this, first, second) -> int:
    callback = _callbacks.get(this)
    if callback is not None:
        try:
            callback._run(first or 0, second or 0)
        except Exception:  # 錯誤不能往外丟給 Windows
            get_logger().exception("COM callback failed")
    return 0


_FUNCTIONS = (
    _function(ctypes.c_long, P, P, ctypes.POINTER(P))(_query),
    _function(ctypes.c_ulong, P)(_add_ref),
    _function(ctypes.c_ulong, P)(_release),
    _function(ctypes.c_long, P, P, P)(_invoke),
)
_TABLE = (P * len(_FUNCTIONS))(*(ctypes.cast(f, P) for f in _FUNCTIONS))
