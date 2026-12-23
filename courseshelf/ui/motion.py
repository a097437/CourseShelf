"""過場動畫：時間、曲線與共用的做法。

版面變動不逐格重排：先拍下「之前」與「之後」兩張畫面，蓋上一層漸漸從前一張換到後一張，底下的元件已經是最後的樣子。
不管版面多複雜，每一格都只要貼兩張圖（約 3 毫秒），才能穩定達到每秒 60 格；半透明的玻璃材質也正確。

預設是關的，由 `__main__` 依使用者的設定打開。關閉時每個函式都直接變成最後的樣子，呼叫的地方不必另外判斷。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from functools import partial
import math
import sys
import time

import fluentqt as fluent
from PySide6.QtCore import (
    QAbstractNativeEventFilter, QCoreApplication, QEasingCurve, QEvent, QEventLoop, QModelIndex, QObject,
    QPersistentModelIndex, QPoint, QPointF, QRect, Qt, QTimer,
)
from PySide6.QtGui import QAction, QGuiApplication, QImage, QPainter, QRegion, QTransform
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractScrollArea, QApplication, QLineEdit, QListView, QMenu, QPlainTextEdit,
    QScrollBar, QStyle, QStyleOptionSlider, QTextEdit, QWidget,
)
import shiboken6

from courseshelf.models import AnimationMode
from courseshelf.ui.ghost import Ghost
from courseshelf.ui.icons import nearest_pixel

# 毫秒。離開比出現快，移動距離長的比較久
HOVER = 100
CLOSE = 120
SWAP = 180
OPEN = 200
MOVE = 230
WHEEL = 170

_FRAME = 16
_EASE = QEasingCurve(QEasingCurve.Type.OutCubic)
_SOFT = QEasingCurve(QEasingCurve.Type.OutQuad)  # 整片一起變淡、變深時，每一格平均一點比較柔和

_mode = AnimationMode.OFF
_on = False
_applied = False  # 測試裡沒有套用過設定，FluentQt 元件維持原本的行為
_tips: QAbstractNativeEventFilter | None = None  # Qt 不會保留它，要自己留著
_tweens: dict[tuple[int, str], _Tween] = {}


def windows_animates() -> bool:
    """使用者在 Windows 的「動畫效果」是不是開著。"""
    if sys.platform != "win32":
        return True
    value = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(value.value)


def apply(mode: AnimationMode) -> None:
    """依設定開關整個程式的動畫，FluentQt 元件自己的動畫也一起。"""
    global _applied, _mode, _on, _tips
    if not _applied:
        QApplication.instance().focusChanged.connect(_on_focus_changed)
        if QGuiApplication.platformName() == "windows":
            _tips = _Tips()
            QApplication.instance().installNativeEventFilter(_tips)
    _applied = True
    _mode = mode
    _on = mode == AnimationMode.ON or (mode == AnimationMode.SYSTEM and windows_animates())
    modes = fluent.MotionMode
    fluent.motion_policy().setMode(modes.Full if _on else modes.Disabled)
    # Qt 會照 Windows 的設定替選單與提示文字加上動畫，和這裡的疊在一起
    QApplication.setEffectEnabled(Qt.UIEffect.UI_General, False)


def mode() -> AnimationMode:
    return _mode


def enabled() -> bool:
    return _on


@contextmanager
def paused() -> Iterator[None]:
    """裡面的變動全部立刻完成，例如關閉程式的時候。"""
    global _on
    was, _on = _on, False
    try:
        yield
    finally:
        _on = was


def recheck() -> None:
    """跟隨 Windows 時，使用者可能剛在系統設定裡改過。"""
    if _mode == AnimationMode.SYSTEM and _on != windows_animates():
        apply(_mode)


def ease(t: float) -> float:
    return _EASE.valueForProgress(t)


# ----------------------------------------------------------------------
# 計時
# ----------------------------------------------------------------------


@dataclass
class _Tween:
    owner: QObject
    began: float
    ms: int
    step: Callable[[float], None]
    done: Callable[[], None] | None


class _Clock(QObject):
    """所有動畫共用的時鐘，每秒 60 次；沒有動畫時停下來。

    不用 QVariantAnimation：它在 Windows 上的計時不夠準，第一格與第二格會隔 30 毫秒。
    """

    def __init__(self) -> None:
        super().__init__(QCoreApplication.instance())
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(_FRAME)
        self._timer.timeout.connect(self._tick)

    def wake(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self) -> None:
        now = time.perf_counter()
        for key, item in list(_tweens.items()):
            if _tweens.get(key) is not item:  # 前面的動畫剛剛把它換掉或停掉了
                continue
            if not shiboken6.isValid(item.owner):
                del _tweens[key]
                continue
            t = min(1.0, (now - item.began) * 1000 / item.ms)
            if t >= 1:
                del _tweens[key]
            item.step(t)
            if t >= 1 and item.done is not None:
                item.done()
        if not _tweens:
            self._timer.stop()


_clock: _Clock | None = None


def _key(owner: QObject, name: str) -> tuple[int, str]:
    return shiboken6.getCppPointer(owner)[0], name


def tween(
    owner: QObject, name: str, ms: int, step: Callable[[float], None], done: Callable[[], None] | None = None,
    *, skip: int = 0,
) -> None:
    """每一格用 0 到 1 的進度呼叫 step，最後呼叫 done。同一個 owner 的同名動畫，後來的會取代前一個。

    skip 是開頭已經畫好、不必再播的毫秒數。
    """
    global _clock
    if not _on:
        stop(owner, name)
        step(1.0)
        if done is not None:
            done()
        return
    _tweens[_key(owner, name)] = _Tween(owner, time.perf_counter() - skip / 1000, ms, step, done)
    if _clock is None or not shiboken6.isValid(_clock):
        _clock = _Clock()
    _clock.wake()


def stop(owner: QObject, name: str) -> None:
    _tweens.pop(_key(owner, name), None)


def finish(owner: QObject, name: str) -> None:
    """不等了，馬上變成最後的樣子。"""
    item = _tweens.pop(_key(owner, name), None)
    if item is not None:
        item.step(1.0)
        if item.done is not None:
            item.done()


def is_running(owner: QObject, name: str) -> bool:
    item = _tweens.get(_key(owner, name))
    return item is not None and shiboken6.isValid(item.owner)


# ----------------------------------------------------------------------
# 前後兩張畫面的過場
# ----------------------------------------------------------------------

Draw = Callable[[QPainter, float], None]

_veils: list[Veil] = []
_busy: list[tuple[QWidget, QRect]] = []


def _veils_of(window: QWidget) -> list[Veil]:
    """這個視窗裡還在播放的過場。"""
    _veils[:] = [veil for veil in _veils if shiboken6.isValid(veil)]  # 視窗關掉時，裡面的也跟著沒了
    return [veil for veil in _veils if veil.parentWidget() is window]


class Veil(QWidget):
    """過場時蓋在變動區域上的一層；底下的元件這段時間不必重畫，滑鼠照樣點得到。"""

    def __init__(
        self, window: QWidget, box: QRect, after: QImage | None, draw: Draw, *, rows: tuple[int, int] | None = None
    ) -> None:
        """box 是兩張圖涵蓋的範圍；rows 是其中有變的那幾列（從 box 的上緣算起），其他地方照常更新。

        after 是 None 時，底下照常重畫，draw 只負責疊上去的部分。
        """
        super().__init__(window)
        self.after = after
        self.core = box  # 真正有變的範圍；相鄰的兩塊對齊像素後會稍微重疊，不能互相取代
        self._origin = box.topLeft()
        self.curve = _EASE
        self._draw = draw
        self._start: Callable[[], None] | None = None
        self._t = 0.0
        self._below: QWidget | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, after is not None)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(box if rows is None else QRect(box.x(), box.y() + rows[0], box.width(), rows[1] - rows[0]))
        window.installEventFilter(self)
        window.windowHandle().installEventFilter(self)
        _veils.append(self)

    def play(self, ms: int) -> None:
        if self not in _veils:
            return

        def start() -> None:
            if self._start is not None and self in _veils:
                self._start = None
                tween(self, "veil", ms, self.step, self.drop, skip=_FRAME)

        self._start = start
        self.step(_FRAME / ms)  # 第一格就要看得到變化，反應才快
        self.show()
        self.raise_()
        QTimer.singleShot(300, self, start)  # 視窗被縮到工作列時不會重畫，還是要結束

    def step(self, t: float) -> None:
        self._t = self.curve.valueForProgress(t)
        self.update()

    def patch(self, box: QRect, picture: QImage) -> None:
        """過場途中，底下的一小塊又變了：換掉「之後」畫面裡的那一塊。"""
        ratio = self.devicePixelRatioF()
        painter = QPainter(self.after)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        at = box.topLeft() - self._origin
        painter.drawImage(round(at.x() * ratio), round(at.y() * ratio), picture)
        painter.end()

    def leave_out(self, area: QWidget, holes: Iterable[QRect]) -> None:
        """不蓋住 holes（視窗裡的位置），也不蓋住浮在 area 上面的清單。

        area 就在清單裡時，要一直留在清單上面：視窗裡一多了元件，FluentQt 就會把清單移回最上層。
        """
        shape = QRegion(self.rect())
        for popup in _flyouts(self.parentWidget()):
            if popup is area or popup.isAncestorOf(area):
                self._below = popup
                popup.installEventFilter(self)
            else:
                shape -= popup.geometry().translated(-self.pos())
        for hole in holes:
            shape -= hole.translated(-self.pos())
        if shape.isEmpty():  # 全部都在清單底下，看不到；空白的遮罩等於沒有遮罩，反而會蓋住清單
            self.drop()
        elif shape != QRegion(self.rect()):
            self.setMask(shape)

    def covers(self, seen: QRect) -> bool:
        """這一塊（視窗裡的位置）歸不歸這個過場管；沒蓋住的清單裡面不算。"""
        shape = self.mask()
        return self.core.intersects(seen) and (shape.isEmpty() or shape.translated(self.pos()).intersects(seen))

    def drop(self) -> None:
        if self in _veils:
            _veils.remove(self)
            stop(self, "veil")
            let_back(self.parentWidget())  # 先請網頁回來，才拿掉蓋著的這一層
            self.hide()
            self.deleteLater()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        # 視窗變大變小，版面已經不一樣了；正在打字，字要馬上看得到
        if kind == QEvent.Type.KeyPress or kind == QEvent.Type.Resize and watched is self.parentWidget():
            self.drop()
        elif kind == QEvent.Type.ZOrderChange and watched is self._below:
            self.raise_()
        return False

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        # 直接換掉底下的像素而不是疊上去，半透明的玻璃才不會越疊越深
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        to_device = painter.deviceTransform()
        at = to_device.map(self._origin - self.pos())
        painter.setWorldTransform(QTransform.fromTranslate(at.x(), at.y()) * to_device.inverted()[0])
        self._draw(painter, self._t)
        painter.end()
        if self._start is not None:  # 第一格畫出來才開始計時，準備畫面花掉的時間才不會吃掉開頭
            QTimer.singleShot(0, self, self._start)


def _seen(area: QWidget, part: QRect | None, window: QWidget) -> QRect:
    """area（或其中的 part）在視窗裡看得到的範圍。"""
    seen = (area.rect() if part is None else part & area.rect()).translated(area.mapTo(window, QPoint(0, 0)))
    parent = None if area is window else area.parentWidget()  # 對話框的上層是另一個視窗
    while parent is not None and parent is not window:  # 捲動區外面的部分看不到，不必拍
        seen &= QRect(parent.mapTo(window, QPoint(0, 0)), parent.size())
        parent = parent.parentWidget()
    return seen


def _aligned(seen: QRect, window: QWidget) -> QRect:
    """往外對齊 4 的倍數：縮放 125%、150% 與 175% 時都剛好落在整數像素上，圖才不會變糊。"""
    if seen.isEmpty():
        return QRect()
    left, top = seen.left() // 4 * 4, seen.top() // 4 * 4
    right, bottom = -(-(seen.right() + 1) // 4) * 4, -(-(seen.bottom() + 1) // 4) * 4
    return QRect(left, top, right - left, bottom - top) & window.rect()


_outside: list[QWidget] = []


def drawn_outside(widget: QWidget) -> None:
    """這個元件由 Windows 自己畫（「找課程」的網頁）：Qt 的圖裡是空的，而且它一改變就馬上出現在螢幕上，不等 Qt 畫好。

    所以過場期間要先離開螢幕，結束後再回來。元件要有 `picture`（目前的畫面，離開時是最後的樣子）、`is_aside`（離開了沒）、
    `step_aside` 與 `come_back`；自己在出現、消失或移動之前，用 `is_changing` 判斷要不要先離開。
    """
    _outside.append(widget)


def is_changing(window: QWidget) -> bool:
    """視窗正在過場裡改變，新的樣子還沒畫出來。"""
    return any(other is window for other, _box in _busy)


def _outside_of(window: QWidget, *, hidden: bool = False) -> list[tuple[QWidget, QRect]]:
    """視窗裡不是 Qt 畫的元件與所在位置；hidden 是連沒有顯示的也算。"""
    _outside[:] = [widget for widget in _outside if shiboken6.isValid(widget)]
    return [
        (widget, QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())) for widget in _outside
        if widget.window() is window and (hidden or widget.isVisible())
    ]


def let_back(window: QWidget) -> None:
    """沒有過場蓋著了，暫時離開的網頁就回到螢幕上。"""
    if is_changing(window):
        return
    for widget, area in _outside_of(window):
        if widget.is_aside() and not any(veil.geometry().intersects(area) for veil in _veils_of(window)):
            widget.come_back()


@contextmanager
def _held(area: QWidget, part: QRect | None = None) -> Iterator[None]:
    """不播動畫時，不是 Qt 畫的元件一樣先離開，等其他地方都畫好才一起換，否則它會先跳一下。"""
    window = area.window()
    if _on or not area.isVisible() or is_changing(window) or not _outside_of(window, hidden=True):
        yield
        return
    seen = _seen(area, part, window)
    for widget, box in _outside_of(window):
        if box.intersects(seen):
            widget.step_aside()  # 改到一半才離開的話，拍照時 Windows 會要求先畫一次，就會看到換到一半的樣子
    entry = (window, QRect())
    _busy.append(entry)
    try:
        yield
        settle(window)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.UpdateRequest.value)
    finally:
        _busy.remove(entry)
        let_back(window)


_Part = tuple[QWidget, QPoint, QImage]  # 元件、它在視窗裡的位置、畫面


def _outside_parts(window: QWidget, box: QRect, *, aside: bool = False) -> list[_Part]:
    """box 裡不是 Qt 畫的部分，現在是什麼樣子；aside 是暫時離開、過場結束才會回來的那些。"""
    return [
        (widget, area.topLeft(), image) for widget, area in _outside_of(window)
        if widget.is_aside() == aside and box.intersects(area) and (image := widget.picture()) is not None
    ]


def _fill_in(image: QImage, parts: list[_Part], origin: QPoint, ratio: float) -> QImage:
    """把這些部分補進 Qt 的圖；origin 是圖的左上角在視窗裡的位置。"""
    if not parts:
        return image
    own = image.devicePixelRatioF()
    image = image.copy()
    image.setDevicePixelRatio(1.0)
    painter = QPainter(image)
    for _widget, place, picture in parts:
        at = place - origin
        painter.drawImage(nearest_pixel(at.x() * ratio), nearest_pixel(at.y() * ratio), picture)
    painter.end()
    image.setDevicePixelRatio(own)
    return image


def _picture_of(window: QWidget, *, stale: bool = False) -> QImage | None:
    """視窗目前畫在螢幕上的整張圖。還沒畫過時是 None，這時向 Qt 要圖會讓程式當掉。

    剛變大變小還沒重畫時也是 None；stale 表示原本大小的畫面也可以。
    """
    store = window.backingStore()
    if store is None or store.size().isEmpty() or (store.size() != window.size() and not stale):
        return None
    image = store.paintDevice()
    return image if isinstance(image, QImage) and not image.isNull() else None


def _on_screen(window: QWidget, box: QRect) -> QImage | None:
    """螢幕上目前的畫面；元件就算已經改了，只要還沒重畫，這裡仍是使用者看到的樣子。"""
    image = _picture_of(window)
    if image is None:
        return None
    ratio = window.devicePixelRatioF()
    picture = image.copy(
        nearest_pixel(box.x() * ratio), nearest_pixel(box.y() * ratio),
        math.ceil(box.width() * ratio), math.ceil(box.height() * ratio),
    )
    picture.setDevicePixelRatio(1.0)
    return picture


class Still(QWidget):
    """拖動視窗邊緣時，內容沒有變的一塊先貼著原本的畫面，不必每一格都重畫裡面的元件。

    area 是捲動區，或看板的一欄（有 list 與 FOOT）。放在它裡面，所以會跟著移動；變高時多出來的那一段照常畫。
    捲動、寬度改變、藏起來或裡面的元件移動時，內容就不同了，馬上拿掉；下一步再貼上新的畫面。
    沒有貼的時候大小是零而不是藏起來：重新顯示時，Qt 會多畫一次、多排一次版。
    """

    LAG = 48  # 變高時，下面露出這麼多才換成新的畫面

    def __init__(self, area: QWidget) -> None:
        self._is_lane = not isinstance(area, QAbstractScrollArea)
        self._host = host = area if self._is_lane else area.viewport()
        super().__init__(host)
        view = area.list if self._is_lane else area
        self._body = view.viewport() if self._is_lane else view.widget()
        self._bar = view.verticalScrollBar()
        self._foot = area.FOOT if self._is_lane else 0
        self._picture = QImage()
        self._tall = 0  # 貼著的畫面有多高
        self._shift = 0.0
        self._places: list[QRect] = []
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        host.installEventFilter(self)
        self._body.installEventFilter(self)
        self._bar.valueChanged.connect(self.drop)
        if self._is_lane:
            self._bar.rangeChanged.connect(self._leave_bar)
        self.drop()
        self.show()

    def drop(self, *_args) -> None:
        self._tall = 0
        self.resize(0, 0)

    def is_put(self) -> bool:
        return self._tall > 0

    def is_behind(self) -> bool:
        """還沒貼上，或變高之後下面露出一大段。左右差不到一個像素時先不換，否則上下兩段會對不齊。"""
        if not self._tall:
            return True
        return self._host.height() - self._foot - self._tall > self.LAG and self._shift == self._offset()

    def put(self) -> None:
        """貼上目前的畫面。有一部分在捲動區外面時不貼，那裡拍到的是別的東西。"""
        host, window = self._host, self.window()
        seen = _seen(host, None, window)
        picture = _on_screen(window, seen) if host.isVisible() and seen.size() == host.size() else None
        if picture is None:
            return
        self._picture = picture
        self._places = self._where()
        self._shift = self._offset()
        self._tall = host.height() - self._foot
        self.clearMask()
        self.resize(host.width(), self._tall)

    def _offset(self) -> float:
        """左緣落在一個像素裡的哪個位置。"""
        return self._host.mapTo(self.window(), QPoint(0, 0)).x() * self.devicePixelRatioF() % 1

    def _where(self) -> list[QRect]:
        if self._is_lane:  # 捲軸出現或消失時，卡片的寬度會變
            return [QRect(0, 0, self._body.width(), 0)]
        return [child.geometry() for child in self._body.children() if isinstance(child, QWidget)]

    def _leave_bar(self, *_args) -> None:
        """欄位變高或變矮時，捲軸把手的長度與位置也會變，所以那一條照常畫。"""
        if self.is_put():
            bar = QRect(self._bar.mapTo(self._host, QPoint(0, 0)), self._bar.size())
            self.setMask(QRegion(self.rect()) - QRegion(bar))

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if not self.is_put():
            return False
        kind = event.type()
        if kind in (QEvent.Type.Hide, QEvent.Type.ChildAdded):
            self.drop()
        elif watched is self._host:
            if kind == QEvent.Type.Resize:
                size = event.size()
                if size.width() == self.width():
                    self.resize(size.width(), min(self._tall, size.height() - self._foot))
                else:
                    self.drop()
        elif kind in (QEvent.Type.Resize, QEvent.Type.LayoutRequest) and self._where() != self._places:
            self.drop()
        return False

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        to_device = painter.deviceTransform()
        at = to_device.map(QPointF(0, 0))
        corner = QTransform.fromTranslate(nearest_pixel(at.x()), nearest_pixel(at.y()))
        painter.setWorldTransform(corner * to_device.inverted()[0])
        painter.drawImage(0, 0, self._picture)
        painter.end()


def hold_still(stills: Iterable[Still]) -> None:
    """還沒貼上的都貼上目前的畫面；還有過場在播放時先不貼，那時拍到的是變到一半的樣子。"""
    behind = [still for still in stills if still.is_behind()]
    if behind and not _veils_of(behind[0].window()):
        for still in behind:
            still.put()


def _flyouts(window: QWidget) -> list[QWidget]:
    """正在顯示的下拉清單、日曆與導覽小卡。FluentQt 自己建立的，用 findChildren 找不到，要一個一個看。"""
    floating = fluent.Popup, fluent.CoachMark
    return [child for child in window.children() if isinstance(child, floating) and child.isVisible()]


def _shot(area: QWidget, box: QRect, like: QImage) -> QImage:
    """視窗的 box 這一塊現在應該有的樣子，不含還在播放的過場，以及浮在 area 上面的清單（有自己的淡入淡出）。"""
    window = area.window()
    picture = QImage(like.size(), like.format())
    picture.setDevicePixelRatio(window.devicePixelRatioF())
    picture.fill(Qt.GlobalColor.transparent)
    flags = QWidget.RenderFlag
    window.render(picture, QPoint(), QRegion(box), flags.DrawWindowBackground)
    left_out = [popup for popup in _flyouts(window) if popup is not area and not popup.isAncestorOf(area)]
    for child in window.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
        seen = box & child.geometry()
        if not child.isVisible() or child.isWindow() or seen.isEmpty() or isinstance(child, Veil) or child in left_out:
            continue
        at, part = seen.topLeft() - box.topLeft(), seen.translated(-child.pos())
        if child.graphicsEffect() is None:
            child.render(picture, at, QRegion(part), flags.DrawChildren)
        else:  # 滑出的詳細面板：帶有特效的元件，用 render 拍會是空白
            painter = QPainter(picture)
            painter.drawPixmap(at, child.grab(part))
            painter.end()
    picture.setDevicePixelRatio(1.0)
    return picture


def _self_moving(area: QWidget) -> dict[QWidget, QRect]:
    """自己會動的元件（分頁的底線）與所在位置；沒有搬動位置時，過場不蓋住它。"""
    window = area.window()
    return {
        bar: QRect(bar.mapTo(window, QPoint(0, 0)), bar.size())
        for bar in area.findChildren(fluent.SelectorBar) if bar.isVisible()
    }


def _changed_rows(before: QImage, after: QImage) -> tuple[int, int] | None:
    """第一列與最後一列不一樣的像素；完全相同時是 None。"""
    old, new, step = bytes(before.constBits()), bytes(after.constBits()), after.bytesPerLine()
    if old == new:
        return None
    rows = range(after.height())

    def differs(y: int) -> bool:
        return old[y * step:(y + 1) * step] != new[y * step:(y + 1) * step]

    return next(filter(differs, rows)), next(filter(differs, reversed(rows)))


def settle(area: QWidget) -> None:
    """把還沒做完的排版做完，拍下來的才是最後的樣子。"""
    for _ in range(5):  # 裡層排好才會通知外層，每呼叫一次只處理一層
        QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest.value)
    for view in (area.parentWidget(), *area.findChildren(QAbstractItemView)):  # area 可能就是清單的檢視區
        if isinstance(view, QAbstractItemView) and view.isVisible():
            view.executeDelayedItemsLayout()


def can_show(widget: QWidget) -> bool:
    if not (_on and widget.isVisible()):
        return False
    window = widget.window()
    return not window.isMinimized() and window.windowOpacity() > 0


def drop(area: QWidget) -> None:
    """area 要捲動或連續變化了：上面的過場馬上結束。"""
    if not _veils:
        return
    window = area.window()
    seen = _seen(area, None, window)
    for veil in _running(window, seen):
        veil.drop()


def _is_busy(window: QWidget, box: QRect) -> bool:
    """外層已經有人負責這一塊的過場。"""
    return any(w is window and other.contains(box) for w, other in _busy)


def _covered(area: QWidget, part: QRect | None = None) -> bool:
    window = area.window()
    return bool(_busy) and _is_busy(window, _aligned(_seen(area, part, window), window))


def _running(window: QWidget, seen: QRect) -> list[Veil]:
    return [veil for veil in _veils_of(window) if veil.covers(seen)]


def _outer(running: list[Veil], seen: QRect, box: QRect) -> Veil | None:
    """更大的一塊正在過場，這一塊跟著它一起。"""
    return next((v for v in running if v.after is not None and v.core != seen and v.geometry().contains(box)), None)


@contextmanager
def transition(
    area: QWidget, make: Callable[[QImage, QImage, float, QRect], Draw], *, part: QRect | None = None, ms: int = SWAP,
    late: float = 0.5,
) -> Iterator[None]:
    """在 with 裡改變畫面，結束後把 area（或其中的 part）從螢幕上原本的樣子漸漸換成現在的樣子。

    make 收到前後兩張圖、螢幕縮放與這一塊在視窗裡的位置，回傳每一格怎麼畫（座標是螢幕上的像素）。
    範圍更大的過場還沒結束時，由它一起負責。花了超過 late 秒（例如中途跳出詢問視窗）就直接換好，不播放。
    實際蓋住的只有真的變了的那幾列，其他地方照常更新。
    """
    window = area.window()
    seen = _seen(area, part, window) if can_show(area) else QRect()
    box = _aligned(seen, window)
    if box.isEmpty() or _is_busy(window, box):
        with _held(area, part):
            yield
        return
    before = _on_screen(window, box)
    outside = _outside_parts(window, box)
    moving = _self_moving(area)
    started = time.perf_counter()
    entry = (window, box)
    _busy.append(entry)
    try:
        yield
        if before is None or time.perf_counter() - started > late or not (shiboken6.isValid(area) and can_show(area)):
            return
        settle(area)
        _play(area, seen, box, make, ms, before, outside, moving)
    finally:
        _busy.remove(entry)
        let_back(window)


def _play(
    area: QWidget, seen: QRect, box: QRect, make: Callable[[QImage, QImage, float, QRect], Draw], ms: int,
    before: QImage, outside: list[_Part], moving: dict[QWidget, QRect],
) -> None:
    window = area.window()
    ratio = window.devicePixelRatioF()
    # 還在螢幕上的會蓋在過場上面，補進去反而會留下影子
    gone = [part for part in outside if not part[0].isVisible() or part[0].is_aside()]
    before = _fill_in(before, gone, box.topLeft(), ratio)
    after = _fill_in(_shot(area, box, before), _outside_parts(window, box, aside=True), box.topLeft(), ratio)
    running = _running(window, seen)
    outer = _outer(running, seen, box)
    if outer is not None:
        outer.patch(box, after)
        return
    changed = _changed_rows(before, after)
    if changed is None:
        return
    draw = make(before, after, ratio, box)
    for veil in running:
        veil.drop()
    unit = 4 * ratio  # 一樣對齊 4 的倍數
    rows = math.floor(changed[0] / unit) * 4, min(box.height(), math.ceil((changed[1] + 1) / unit) * 4)
    veil = Veil(window, box, after, draw, rows=rows)
    veil.core = seen & veil.geometry()
    veil.leave_out(area, [bar_box for bar, bar_box in moving.items() if _self_moving(area).get(bar) == bar_box])
    veil.play(ms)


def _fade(before: QImage, after: QImage, dx: int, dy: int, inner: QRect | None = None) -> Draw:
    """inner 是會移動的範圍，其他地方在原位置淡入淡出；預設整張都會移動。"""
    whole = after.rect()
    inner = whole if inner is None else inner & whole
    frame = [box for box in QRegion(whole) - QRegion(inner)]

    def draw(painter: QPainter, t: float) -> None:
        painter.drawImage(0, 0, before)
        painter.setOpacity(t)
        for box in frame:
            painter.drawImage(box, after, box)
        x, y = round((1 - t) * dx), round((1 - t) * dy)
        seen = inner & inner.translated(x, y)
        painter.drawImage(seen, after, seen.translated(-x, -y))
        # 還沒移到定位時，邊緣露出的一條先用原位置的畫面補上
        for box in QRegion(inner) - QRegion(seen):
            painter.drawImage(box, after, box)

    return draw


def swap(
    area: QWidget, *, dx: int = 0, dy: int = 0, inner: QRect | None = None, part: QRect | None = None, ms: int = SWAP,
    late: float = 0.5,
) -> AbstractContextManager[None]:
    """同一個位置換內容：淡入淡出，新內容從 (dx, dy) 的方向稍微移進來；inner 是 area 裡會移動的範圍。"""

    def make(before: QImage, after: QImage, ratio: float, box: QRect) -> Draw:
        moving = None
        if inner is not None:
            at = inner.translated(area.mapTo(area.window(), QPoint(0, 0)) - box.topLeft())
            moving = QRect(round(at.x() * ratio), round(at.y() * ratio), round(at.width() * ratio), round(at.height() * ratio))
        return _fade(before, after, round(dx * ratio), round(dy * ratio), moving)

    return transition(area, make, part=part, ms=ms, late=late)


def soften(area: QWidget, *, part: QRect | None = None, ms: int = HOVER) -> None:
    """畫面剛剛已經改了、還沒重畫：從螢幕上原本的樣子淡到現在的樣子。"""
    with swap(area, part=part, ms=ms):
        pass


def blend(area: QWidget, *, part: QRect | None = None, ms: int = HOVER) -> None:
    """外觀正要改變：原本的樣子漸漸淡去，底下照常重畫，所以元件自己的動畫也看得到。

    改變之前或剛改完時呼叫都可以。底下每一格都要重畫，只給按鈕、一列這麼小的範圍用。
    """
    if not can_show(area):
        return
    window = area.window()
    seen = _seen(area, part, window)
    box = _aligned(seen, window)
    if box.isEmpty() or _is_busy(window, box):
        return
    running = _running(window, seen)
    if _outer(running, seen, box) is not None:
        _TurnEnd(lambda: soften(area, part=part, ms=ms) if shiboken6.isValid(area) else None)
        return
    before = _on_screen(window, box)
    if before is None:
        return
    for veil in running:
        veil.drop()

    def draw(painter: QPainter, t: float) -> None:
        painter.setOpacity(1 - t)
        painter.drawImage(0, 0, before)

    veil = Veil(window, box, None, draw)
    veil.core = seen
    veil.curve = _SOFT
    veil.leave_out(area, ())
    veil.play(ms)


def _split(before: QImage, after: QImage, old: int, new: int, vertical: bool) -> Draw:
    """分界從 old 移到 new（像素）。超出畫面的部分不算，否則分界在看不見的地方移動時，畫面會像停住。"""
    width, height = after.width(), after.height()
    length = height if vertical else width
    old, new = (max(0, min(length, line)) for line in (old, new))

    def piece(painter: QPainter, picture: QImage, to: int, at: int, size: int) -> None:
        if size <= 0:
            return
        if vertical:
            painter.drawImage(0, to, picture, 0, at, width, size)
        else:
            painter.drawImage(to, 0, picture, at, 0, size, height)

    def draw(painter: QPainter, t: float) -> None:
        line = round(old + (new - old) * t)
        # 分界前面的內容不動，後面的跟著分界走。兩邊都先畫範圍大的那張，另一張蓋不到的地方才不會空白
        grows = new > old
        first, second, weight = (after, before, 1 - t) if grows else (before, after, t)
        piece(painter, first, 0, 0, line)
        painter.setOpacity(weight)
        piece(painter, second, 0, 0, min(line, old, new))
        painter.setOpacity(1.0)
        low, high = min(old, new), max(old, new)
        first, second, weight = (before, after, t) if grows else (after, before, 1 - t)
        piece(painter, first, line, low, length - line)
        painter.setOpacity(weight)
        piece(painter, second, line, high, length - max(line, high))

    return draw


Line = Callable[[], int]


@contextmanager
def sliding(area: QWidget, line: Line, *, part: QRect | None = None, ms: int = MOVE) -> Iterator[None]:
    """在 with 裡左右展開或收合一欄：分界左邊的內容不動，右邊的跟著分界平順移動。

    line 回傳分界目前在視窗裡的橫座標。上下移動的用 flow，會自己找到分界。
    """
    old = line() if _on else 0

    def make(before: QImage, after: QImage, ratio: float, box: QRect) -> Draw:
        return _split(before, after, *(round((x - box.left()) * ratio) for x in (old, line())), False)

    with transition(area, make, part=part, ms=ms):
        yield


def left_of(widget: QWidget) -> Line:
    """元件的左緣，給 sliding 當分界。"""
    return lambda: widget.mapTo(widget.window(), QPoint(0, 0)).x()


def right_of(widget: QWidget) -> Line:
    return lambda: widget.mapTo(widget.window(), QPoint(0, 0)).x() + widget.width()


def _tops(area: QWidget, window: QWidget) -> dict[int, int]:
    """裡面每個看得到的元件，上緣在視窗裡的位置。"""
    return {
        shiboken6.getCppPointer(child)[0]: child.mapTo(window, QPoint(0, 0)).y() for child in area.findChildren(QWidget)
        if child.isVisible() and child.window() is window and not isinstance(child, Veil)
    }


@contextmanager
def flow(area: QWidget, *, part: QRect | None = None, ms: int = SWAP) -> Iterator[None]:
    """在 with 裡讓一塊內容出現、消失或變高：下面的內容平順地移到新位置；都沒有移動時就是淡入淡出。"""
    if not can_show(area):
        with _held(area, part):
            yield
        return
    window = area.window()
    old = _tops(area, window)

    def make(before: QImage, after: QImage, ratio: float, box: QRect) -> Draw:
        now = _tops(area, window)
        moved = min(((y, now[key]) for key, y in old.items() if y >= box.top() and now.get(key, y) != y), default=(0, 0))
        return _split(before, after, *(round((y - box.top()) * ratio) for y in moved), True)

    with transition(area, make, part=part, ms=ms):
        yield


class _TurnEnd(QObject):
    """目前這一輪事件處理完、重畫之前執行。"""

    _KIND = QEvent.Type(QEvent.registerEventType())

    def __init__(self, run: Callable[[], None]) -> None:
        super().__init__(QCoreApplication.instance())
        self._run = run
        QCoreApplication.postEvent(self, QEvent(self._KIND), Qt.EventPriority.HighEventPriority.value)

    def event(self, event) -> bool:
        if event.type() != self._KIND:
            return super().event(event)
        self._run()
        self.deleteLater()
        return True


def _until_turn_end(change: AbstractContextManager[None]) -> None:
    turn = ExitStack()
    turn.enter_context(change)
    _TurnEnd(turn.close)


class _Stage(QObject):
    def __init__(self, area: QWidget) -> None:
        super().__init__(area)
        self.resized = 0.0
        area.installEventFilter(self)

    def eventFilter(self, area, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:  # 正在拉動視窗或分隔線，畫面要馬上跟上
            self.resized = time.perf_counter()
            drop(area)
        return False


def stage(area: QWidget) -> None:
    """標記各自獨立的一塊；changing 只處理元件所在的那一塊，不必重畫整個視窗。"""
    area.motion_stage = _Stage(area)


def changing(
    widget: QWidget, *, area: QWidget | None = None, part: QRect | None = None,
    how: Callable[..., AbstractContextManager[None]] | None = None,
) -> None:
    """widget 馬上要出現、消失或換文字：這一輪一起改的，會在重畫之前收集起來，一起平順地變過去。

    範圍預設是 widget 所在的那一塊（見 stage）；會影響到別處時用 area 與 part 指定。how 預設是 flow，整塊換掉時用 swap。
    """
    parent = widget.parentWidget()
    if parent is None or widget.isWindow() or not (can_show(parent) or not _on and _outside):
        return
    if area is None:
        area = parent
        while not area.isWindow() and not hasattr(area, "motion_stage"):
            area = area.parentWidget()
    if not _on:
        _until_turn_end(_held(area, part))
        return
    if hasattr(area, "motion_stage") and time.perf_counter() - area.motion_stage.resized < 0.1:
        return
    window = area.window()
    box = _aligned(_seen(area, part, window), window)
    if not (box.isEmpty() or _is_busy(window, box)):
        _until_turn_end((how or flow)(area, part=part))


@contextmanager
def everywhere(*, ms: int = OPEN) -> Iterator[None]:
    """換主題與材質：所有開著的視窗一起淡入淡出。"""
    with ExitStack() as stack:
        for window in QApplication.topLevelWidgets():
            if window.windowType() in (Qt.WindowType.Window, Qt.WindowType.Dialog):
                stack.enter_context(swap(window, ms=ms, late=5.0))
        yield


# ----------------------------------------------------------------------
# 滑鼠移過、按下與焦點
# ----------------------------------------------------------------------


def _on_focus_changed(old: QWidget | None, new: QWidget | None) -> None:
    """外框與底線已經換了位置、還沒重畫，剛好可以接著淡入淡出。"""
    if not _on:
        return
    for widget in (old, new):
        if widget is not None and shiboken6.isValid(widget) and all(widget is not own for own in _outside):
            outer = widget.parentWidget()
            if isinstance(outer, (fluent.ComboBox, fluent.AutoSuggestBox)):  # 底線畫在外面那一層
                blend(outer)
            elif isinstance(widget, QAbstractScrollArea) and not isinstance(widget, (QTextEdit, QPlainTextEdit)):
                if not isinstance(widget, QAbstractItemView):
                    soften(widget)  # 範圍大，通常也沒有變
            else:
                blend(widget)


class Appears:
    """出現與消失時，和周圍的內容一起平順地變過去。和元件類別一起繼承，寫在前面。"""

    def setVisible(self, visible: bool) -> None:  # noqa: N802
        if _on and visible == self.isHidden():
            changing(self)
        super().setVisible(visible)


class Rewords(Appears):
    """再加上換文字的時候。"""

    _changed_at = 0.0

    def setText(self, text: str) -> None:  # noqa: N802
        if _on and text != self.text():
            now = time.perf_counter()
            if now - self._changed_at > 0.4:  # 進度這類一直在變的文字直接換，才不會糊成一團
                changing(self)
            self._changed_at = now
        super().setText(text)


class Hovers(Appears):
    """滑鼠移入、移出，以及變成能不能用時，外觀漸漸改變。"""

    _entered = False

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._entered:  # 裡面由 FluentQt 建立的小按鈕（例如清除文字的 ×），到這時一定都建好了
            self._entered = True
            soften_inside(self)
        blend(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        blend(self)
        super().leaveEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if _on and event.type() == QEvent.Type.EnabledChange:
            blend(self)


class Soft(Hovers):
    """再加上按下、放開與勾選。"""

    def mousePressEvent(self, event) -> None:  # noqa: N802
        blend(self)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        blend(self)  # 點了之後可能會打開視窗，等它關閉才輪到下一行
        super().mouseReleaseEvent(event)

    def checkStateSet(self) -> None:  # noqa: N802
        """由程式勾選或取消時。"""
        blend(self)
        super().checkStateSet()


class Zones(Soft):
    """元件裡分成好幾塊，滑鼠移到不同塊時外觀不同；`zone(位置)` 回傳在哪一塊。"""

    _zone: object = None

    def zone(self, pos: QPoint) -> object:
        raise NotImplementedError

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        zone = self.zone(event.position().toPoint())
        if zone != self._zone:
            self._zone = zone
            blend(self)


class _Softener(QObject):
    _KINDS = (
        QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
        QEvent.Type.EnabledChange,
    )

    def eventFilter(self, widget, event) -> bool:  # noqa: N802
        if event.type() in self._KINDS:
            blend(widget)
        return False


class _RowSoftener(QObject):
    """FluentQt 自己建立的清單（下拉選單、搜尋建議）：滑鼠移到與用方向鍵選到的項目漸漸變色。

    清單一律用 parent() 取得；存起來的話，FluentQt 重新打開清單後，手上的那一個會失效。
    """

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._hovered = QPersistentModelIndex()
        view.viewport().installEventFilter(self)
        view.selectionModel().selectionChanged.connect(self._picked)

    def eventFilter(self, _viewport, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.HoverEnter, QEvent.Type.HoverMove, QEvent.Type.HoverLeave):
            view, now = self.parent(), QModelIndex()
            if kind != QEvent.Type.HoverLeave:
                now = view.indexAt(event.position().toPoint())
            old = self._hovered
            if now != old:
                self._hovered = QPersistentModelIndex(now)
                _blend_rows(view, (QModelIndex(old), now))
        return False

    def _picked(self, selected, deselected) -> None:
        _blend_rows(self.parent(), (*selected.indexes(), *deselected.indexes()))


class _DaySoftener(QObject):
    """日曆整塊由 FluentQt 自己畫：滑鼠移到的日期、月份與上方按鈕漸漸變色，換月份時淡入淡出。"""

    def __init__(self, calendar: fluent.CalendarView) -> None:
        super().__init__(calendar)
        self._hovered = QRect()
        calendar.installEventFilter(self)

    @staticmethod
    def _at(calendar: fluent.CalendarView, pos: QPoint) -> QRect:
        spots = [calendar.previousButtonRect(), calendar.nextButtonRect(), calendar.titleButtonRect()]
        if calendar.contentLevel() == calendar.CalendarContentLevel.Day:
            spots += [calendar.cellRect(row, column) for row in range(6) for column in range(7)]
        else:
            spots += [calendar.contentCellRect(row, column) for row in range(4) for column in range(3)]
        return next((spot for spot in spots if spot.contains(pos)), QRect())

    def eventFilter(self, calendar, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.MouseMove, QEvent.Type.Leave):
            now = QRect() if kind == QEvent.Type.Leave else self._at(calendar, event.position().toPoint())
            old, self._hovered = self._hovered, now
            if now != old:
                for spot in (old, now):
                    if not spot.isEmpty():
                        blend(calendar, part=spot)
        elif kind in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            blend(calendar)
        return False


def soften_inside(root: QWidget) -> None:
    """root 裡由 FluentQt 自己建立的元件也漸漸變化：對話框的按鈕、清除文字的 ×、下拉清單的項目、日曆的日期。"""
    softener = _Softener(root)
    for widget in (*root.findChildren(QAbstractButton), *root.findChildren(QLineEdit)):
        if not (isinstance(widget, Hovers) or widget.property("softened")):
            widget.setProperty("softened", True)
            widget.installEventFilter(softener)
    for kind, soften_it in ((QAbstractItemView, _RowSoftener), (fluent.CalendarView, _DaySoftener)):
        for widget in root.findChildren(kind):
            if not (isinstance(widget, SoftRows) or widget.property("softened")):
                widget.setProperty("softened", True)
                soften_it(widget)
    soften_bars(root)


class _BarSoftener(QObject):
    """捲軸漸漸變色，並且平順地捲動。

    一般捲軸只有滑鼠在把手上時會變色；FluentQt 的捲軸移入時自己有動畫，離開時沒有。
    """

    _HOVERS = (QEvent.Type.HoverEnter, QEvent.Type.HoverMove, QEvent.Type.HoverLeave)
    _lit: QScrollBar | None = None  # 滑鼠在它的把手上

    def eventFilter(self, bar, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.Wheel:
            table = bar.parentWidget()
            if isinstance(table, SoftTable):
                # FluentQt 沒有替表格的捲軸設定一步多大，轉一格只會動 3 像素；當成滑鼠在內容上
                return QCoreApplication.sendEvent(table.viewport(), event)
            moved = _would_move(bar, lambda: bar.event(event)) if can_show(bar) and _is_notch(event) else 0
            if moved:
                glide(bar, moved)
            return bool(moved)
        if kind == QEvent.Type.MouseButtonPress and can_show(bar) and isinstance(bar.parent().parent(), QPlainTextEdit):
            start = bar.value()
            bar.event(event)  # 純文字區會自己翻頁，不經過 _step_bar
            moved = bar.value() - start
            if moved:
                bar.setValue(start)
                glide(bar, moved)
            return True
        if isinstance(bar, fluent.ScrollBar):
            if kind == QEvent.Type.Leave:
                blend(bar)
        elif kind in self._HOVERS:
            lit = kind != QEvent.Type.HoverLeave and self._handle(bar).contains(event.position().toPoint())
            if lit != (self._lit is bar):
                self._lit = bar if lit else None
                blend(bar)
        return False

    @staticmethod
    def _handle(bar: QScrollBar) -> QRect:
        option = QStyleOptionSlider()
        bar.initStyleOption(option)
        parts = QStyle.SubControl
        return bar.style().subControlRect(QStyle.ComplexControl.CC_ScrollBar, option, parts.SC_ScrollBarSlider, bar)


def _step_bar(bar: QScrollBar, action: int) -> None:
    """點了捲軸的空白處，或用鍵盤捲動、翻頁。Qt 已經算好要到哪裡，這時還沒有真的過去。"""
    moved = bar.sliderPosition() - bar.value()
    # 捲軸本身可能沒有顯示：FluentQt 的捲動區把它藏起來，另外畫一條
    if moved and action != QScrollBar.SliderAction.SliderMove.value and can_show(bar.window()):
        bar.setSliderPosition(bar.value())
        glide(bar, moved)


def soften_bars(root: QWidget) -> None:
    """root 裡全部的捲軸都有過場。視窗出現時呼叫，內容這時已經建好了；重複呼叫沒有關係。"""
    softener = root.findChild(_BarSoftener, options=Qt.FindChildOption.FindDirectChildrenOnly) or _BarSoftener(root)
    for bar in root.findChildren(QScrollBar):
        if not bar.property("softened"):
            bar.setProperty("softened", True)
            bar.installEventFilter(softener)
            bar.actionTriggered.connect(partial(_step_bar, bar))


def _blend_rows(view: QAbstractItemView, indexes: Iterable[QModelIndex], inset: int = 0) -> None:
    """這幾項的外觀正要改變；表格與樹狀清單整列一起處理。"""
    for index in indexes:
        if index.isValid():
            box = view.visualRect(index)
            if not isinstance(view, QListView):
                box = QRect(0, box.y(), view.viewport().width(), box.height())
            blend(view.viewport(), part=box.adjusted(inset, 0, 0, 0))


class SoftRows:
    """清單裡的項目漸漸改變：滑鼠移到、選取、勾選與內容更新，並且平順地捲動。和清單類別一起繼承，寫在前面。"""

    ROW_INSET = 0  # 左邊這麼寬不處理，留給元件自己的動畫

    _hovered = QPersistentModelIndex()

    def viewportEvent(self, event) -> bool:  # noqa: N802
        result = super().viewportEvent(event)
        if _on and event.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverMove, QEvent.Type.HoverLeave):
            leaving = event.type() == QEvent.Type.HoverLeave
            index = QModelIndex() if leaving else self.indexAt(event.position().toPoint())
            old = self._hovered
            if index != old:
                self._hovered = QPersistentModelIndex(index)
                self.soften_rows(QModelIndex(old), index)
        return result

    def soften_rows(self, *indexes: QModelIndex) -> None:
        """這幾項的外觀剛剛改了。"""
        if _on:
            _blend_rows(self, indexes, self.ROW_INSET)

    def selectionChanged(self, selected, deselected) -> None:  # noqa: N802
        super().selectionChanged(selected, deselected)
        if _on:
            rows = {index.siblingAtColumn(0) for index in (*selected.indexes(), *deselected.indexes())}
            if len(rows) > 40:  # 全選這類一次改很多列的
                soften(self.viewport())
            else:
                self.soften_rows(*rows)

    def dataChanged(self, top_left, bottom_right, roles=()) -> None:  # noqa: N802
        super().dataChanged(top_left, bottom_right, roles)
        if _on and not (is_running(self.verticalScrollBar(), "wheel") or self.verticalScrollBar().isSliderDown()):
            changing(self, area=self.viewport())  # 一次改很多項時合併成一次

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.soften_rows(self.currentIndex())

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.soften_rows(self.currentIndex())

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        drop(self.viewport())
        super().scrollContentsBy(dx, dy)

    def scrollTo(self, index, hint=QAbstractItemView.ScrollHint.EnsureVisible) -> None:  # noqa: N802
        """用鍵盤移到看不見的項目時平順地捲過去；指定位置的要馬上到，由呼叫的地方負責過場。"""
        base = super().scrollTo
        if hint != QAbstractItemView.ScrollHint.EnsureVisible or not can_show(self) or _covered(self.viewport()):
            stop(self.verticalScrollBar(), "wheel")
            base(index, hint)
            return
        bar = self.verticalScrollBar()
        moved = _would_move(bar, lambda: base(index, hint))
        if moved:
            stop(bar, "wheel")
            glide(bar, moved)

    def wheelEvent(self, event) -> None:  # noqa: N802
        wheel(self, event, super().wheelEvent)


class SoftTable(SoftRows):
    """再加上整列增加、移除、隱藏，以及整份換掉的時候。"""

    def _refilling(self) -> None:
        if _on:
            changing(self, area=self.viewport())  # 一次改很多列時合併成一次

    def rowsInserted(self, parent, start: int, end: int) -> None:  # noqa: N802
        self._refilling()
        super().rowsInserted(parent, start, end)

    def rowsAboutToBeRemoved(self, parent, start: int, end: int) -> None:  # noqa: N802
        self._refilling()
        super().rowsAboutToBeRemoved(parent, start, end)

    def reset(self) -> None:
        self._refilling()
        super().reset()

    def setRowHidden(self, row: int, hide: bool) -> None:  # noqa: N802
        if hide != self.isRowHidden(row):
            self._refilling()
            super().setRowHidden(row, hide)


# ----------------------------------------------------------------------
# 視窗的出現與消失
# ----------------------------------------------------------------------

_SOLID = 0.999  # 畫面上等於完全不透明；設成 1.0 會讓 Windows 換一種畫法，那一刻會閃一下


class _Shield(QObject):
    """視窗正在消失時擋住滑鼠與鍵盤，連按兩下「儲存」才不會存兩次。"""

    _KINDS = (
        QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride, QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel, QEvent.Type.ContextMenu,
    )

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        window.windowHandle().installEventFilter(self)  # 分派給各個元件之前就擋下來

    def eventFilter(self, _window, event) -> bool:  # noqa: N802
        return event.type() in self._KINDS


def _no_system_animation(window: QWidget) -> None:
    """Windows 自己的開關動畫會和程式的疊在一起。"""
    if QGuiApplication.platformName() == "windows":
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(window.winId())), 3, ctypes.byref(on), ctypes.sizeof(on)
        )


def window_in(window: QWidget, *, rise: int = 10) -> None:
    """工作視窗在 showEvent 裡呼叫：淡入，並往上移動 rise 像素到定位。"""
    if not _on:
        return
    window.setWindowOpacity(0.0)
    _no_system_animation(window)
    moved = window.testAttribute(Qt.WidgetAttribute.WA_Moved)
    home = placed = QPoint()

    def start() -> None:
        nonlocal home, placed
        window.repaint()  # 先把內容畫好再開始，淡入的過程才不會卡住
        home = placed = window.pos()
        tween(window, "window", OPEN, step, lambda: window.setAttribute(Qt.WidgetAttribute.WA_Moved, moved))

    def step(t: float) -> None:
        nonlocal placed
        window.setWindowOpacity(_SOFT.valueForProgress(t) * _SOLID)
        if window.pos() == placed:  # 使用者已經開始拖曳視窗，就不再移動它
            placed = home + QPoint(0, round((1 - ease(t)) * rise))
            window.move(placed)

    QTimer.singleShot(0, window, start)


def is_leaving(window: QWidget) -> bool:
    return is_running(window, "leave")


def window_out(window: QWidget, finish: Callable[[], None]) -> None:
    """視窗淡出後才呼叫 finish（真正關閉）；淡出途中再叫一次不會有作用。"""
    if is_leaving(window):
        return
    if not can_show(window):
        finish()
        return
    stop(window, "window")
    start = window.windowOpacity()
    shield = _Shield(window)

    def done() -> None:
        shield.deleteLater()
        window.windowHandle().removeEventFilter(shield)
        finish()
        if shiboken6.isValid(window):
            window.setWindowOpacity(_SOLID if window.isVisible() else 1.0)  # 同一個視窗之後可能再打開

    tween(window, "leave", CLOSE, lambda t: window.setWindowOpacity(start * (1 - t)), done)


def _caught_up(window: QWidget) -> bool:
    """視窗已經畫好，也跟上了 Windows 剛給的大小。"""
    if not window.windowHandle().isExposed():
        return False
    if QGuiApplication.platformName() != "windows":
        return True
    box, ratio = wintypes.RECT(), window.devicePixelRatioF()
    ctypes.windll.user32.GetClientRect(wintypes.HWND(int(window.winId())), ctypes.byref(box))
    return max(abs(box.right - window.width() * ratio), abs(box.bottom - window.height() * ratio)) < 2


def main_window_in(
    window: QWidget, plate: Callable[[float], None], started: Callable[[], None] | None = None
) -> None:
    """主視窗第一次出現、從工作列還原，或剛換了大小：等內容畫好再淡入。

    玻璃底板是另一個視窗，由 plate 用 0 到 1 的進度一起調整；開始淡入時呼叫 started。
    """
    if not _on:
        return
    window.setWindowOpacity(0.0)
    plate(0.0)

    def step(t: float) -> None:
        shown = _SOFT.valueForProgress(t)
        window.setWindowOpacity(shown * _SOLID)
        plate(shown)

    def start(tries: int = 40) -> None:
        if tries and not _caught_up(window):
            QTimer.singleShot(5, window, lambda: start(tries - 1))
            return
        tween(window, "window", OPEN, step)
        if started is not None:
            started()

    QTimer.singleShot(0, window, start)


def is_arriving(window: QWidget) -> bool:
    """主視窗還在出現的途中。"""
    return is_running(window, "window") or window.windowOpacity() == 0


def main_window_out(window: QWidget, plate: Callable[[float], None]) -> None:
    """關閉程式：淡出並等它播完，之後的收拾工作就在看不見的情況下進行。"""
    if not can_show(window):
        return
    loop = QEventLoop(window)

    def step(t: float) -> None:
        window.setWindowOpacity((1 - t) * _SOLID)
        plate(1 - t)

    tween(window, "window", CLOSE, step, loop.quit)
    QTimer.singleShot(CLOSE + 500, loop, loop.quit)
    loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    finish(window, "window")


def leave_behind(window: QWidget) -> Callable[..., None] | None:
    """主視窗正要縮到工作列或換大小：把現在的樣子留在原地，蓋過它突然變掉的那一刻。

    呼叫回傳的函式，留下的圖才開始淡去；沒有動畫時是 None。
    """
    finish(window, "window")
    image = _picture_of(window) if can_show(window) and QGuiApplication.platformName() == "windows" else None
    if image is None:
        return None
    image = _fill_in(image, _outside_parts(window, window.rect()), QPoint(0, 0), window.devicePixelRatioF())
    return Ghost(int(window.winId()), image).leave


def fade_over(widget: QWidget, picture: QImage) -> None:
    """由 Windows 自己畫的元件馬上要換成別的樣子：picture 先蓋在它的位置，再漸漸淡去。Qt 畫的東西蓋不到它上面。"""
    window = widget.window()
    if can_show(window) and QGuiApplication.platformName() == "windows":
        ratio = window.devicePixelRatioF()
        place = widget.mapTo(window, QPoint(0, 0))
        at = QPoint(nearest_pixel(place.x() * ratio), nearest_pixel(place.y() * ratio))
        Ghost(int(window.winId()), picture, at=at).leave(ms=SWAP)


# ----------------------------------------------------------------------
# 選單與下拉清單
# ----------------------------------------------------------------------


def popup_out(popup: QWidget) -> None:
    """選單這類獨立的彈出元件，隱藏之前或剛隱藏時呼叫。選單本身要立刻關掉，點選的功能才不會延後。"""
    # 選了項目以後，選單會先關閉再隱藏一次，那時已經沒有視窗了。這時不可以問 winId：Qt 會重新建立視窗，
    # 還會把上層的所有元件都變成獨立視窗，結果網頁跑到別的位置，按鈕也收不到點擊
    hwnd = int(popup.internalWinId())
    image = _picture_of(popup, stale=True) if _on and hwnd and QGuiApplication.platformName() == "windows" else None
    if image is not None:
        Ghost(hwnd, image, opacity=popup.windowOpacity(), topmost=True).leave(ms=CLOSE)


def popup_in(popup: QWidget) -> None:
    """自己沒有動畫的彈出元件，在 showEvent 裡呼叫。"""
    if _on:
        popup.setWindowOpacity(0.0)
        QTimer.singleShot(0, popup, lambda: tween(popup, "window", CLOSE, lambda t: popup.setWindowOpacity(t * _SOLID)))


class _Tips(QAbstractNativeEventFilter):
    """提示文字的過場。它由 Qt 自己建立，移到旁邊的按鈕時會直接跳過去，離開時會直接消失，只能從 Windows 的訊息得知。"""

    def nativeEventFilter(self, _kind, message):  # noqa: N802
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0046 and _on:  # WM_WINDOWPOSCHANGING：正要出現、移動或消失，螢幕上還是原本的樣子
            tip = QWidget.find(msg.hWnd)
            if tip is not None and tip.objectName() == "qtooltip_label" and tip.windowOpacity() > 0:
                popup_out(tip)
                if not tip.isHidden():
                    popup_in(tip)
        return False, 0


def soften_items(menu: QMenu) -> None:
    """滑鼠在選單裡移動時，選取的底色漸漸換到另一項。"""
    last = QRect()

    def moved(action: QAction) -> None:
        nonlocal last
        now = menu.actionGeometry(action)
        if now != last:
            for box in (last, now):
                if not box.isEmpty():
                    blend(menu, part=box)
            last = now

    menu.hovered.connect(moved)


def context_menu(event, base: Callable[[object], None]) -> None:
    """文字欄位的右鍵選單由 FluentQt 建立，只有打開時有動畫；base 是原本的 contextMenuEvent。"""
    base(event)
    menu = QApplication.activePopupWidget()
    if isinstance(menu, QMenu):
        menu.aboutToHide.connect(lambda: popup_out(menu))
        soften_items(menu)


class _Flyouts(QObject):
    """下拉清單、日曆與搜尋建議都畫在視窗裡面，FluentQt 有動畫但預設關著；第一次出現時打開。"""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.ChildPolished and isinstance(event.child(), fluent.Popup):
            event.child().setAnimationEnabled(_applied)
            event.child().installEventFilter(self)
        elif event.type() == QEvent.Type.Show and isinstance(watched, fluent.Popup):
            soften_inside(watched)
        elif event.type() == QEvent.Type.Hide and isinstance(watched, fluent.Popup) and watched.parentWidget():
            blend(watched.parentWidget(), part=watched.geometry())  # 清空搜尋時會直接消失；已經淡出的看不出差別
        return False


def animate_flyouts(window: QWidget) -> None:
    window.installEventFilter(_Flyouts(window))


# ----------------------------------------------------------------------
# 滾輪
# ----------------------------------------------------------------------

_goals: dict[int, tuple[int, int]] = {}


class EdgeScroll(QObject):
    """拖曳時停在邊緣就持續捲動。拖曳中每次移動都呼叫 push，方向是 -1、0（停下來）或 1。"""

    STEP = 8

    def __init__(self, bar: QScrollBar, moved: Callable[[], None] = lambda: None) -> None:
        super().__init__(bar)
        self._bar = bar
        self._moved = moved
        self._way = 0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(_FRAME)
        self._timer.timeout.connect(self._scroll)

    def push(self, way: int) -> None:
        self._way = way
        if not way:
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()
            self._scroll()

    def _scroll(self) -> None:
        self._bar.setValue(self._bar.value() + self._way * self.STEP)
        self._moved()


def wheel(area: QAbstractScrollArea, event, base: Callable[[object], None]) -> None:
    """平順地捲動。base 是原本的 wheelEvent：要捲多少由 Qt 決定，這裡只把一次跳過去改成漸漸移動。"""
    delta = event.angleDelta()
    bar = area.horizontalScrollBar() if abs(delta.x()) > abs(delta.y()) else area.verticalScrollBar()
    drop(area)
    if not can_show(area) or not _is_notch(event):
        stop(bar, "wheel")
        base(event)
        return
    moved = _would_move(bar, lambda: base(event))
    if moved:
        glide(bar, moved)


def _is_notch(event) -> bool:
    """滑鼠滾輪轉了一格以上；觸控板送出很多小步，本來就是連續的。"""
    delta = event.angleDelta()
    return max(abs(delta.x()), abs(delta.y())) >= 120 and event.pixelDelta().isNull()


def _would_move(bar: QScrollBar, scroll: Callable[[], None]) -> int:
    """scroll 會讓捲軸移動多少；只借用它算出目的地，畫面不動。"""
    start = bar.value()
    bar.blockSignals(True)
    try:
        scroll()
        return bar.value() - start
    finally:
        bar.setValue(start)
        bar.blockSignals(False)


def glide(bar: QScrollBar, moved: int) -> None:
    """平順地捲 moved；還在捲的時候再滾，會接著原本的目的地往下加。"""
    pointer = shiboken6.getCppPointer(bar)[0]
    start = bar.value()
    goal, last = _goals.get(pointer, (start, start))
    if not is_running(bar, "wheel") or last != start or (goal - start) * moved < 0:
        goal = start
    goal = max(bar.minimum(), min(bar.maximum(), goal + moved))

    def step(t: float) -> None:
        if bar.value() != _goals[pointer][1]:  # 使用者拖動捲軸，或程式捲到別處了
            QTimer.singleShot(0, bar, lambda: stop(bar, "wheel"))
            return
        bar.setValue(round(start + (goal - start) * ease(t)))
        _goals[pointer] = goal, bar.value()

    _goals[pointer] = goal, start
    tween(bar, "wheel", WHEEL, step)
