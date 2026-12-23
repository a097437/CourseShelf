"""過場動畫：每個變化都是漸漸發生，做完不留下東西；關閉動畫時馬上完成。"""

import gc

import fluentqt
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QVBoxLayout, QWidget
import shiboken6

from courseshelf.models import AnimationMode, ThemeMode
from courseshelf.ui import fluent, motion
from courseshelf.ui.messages import MessageDialog
from courseshelf.ui.theme import ThemeManager
from film import enter, hover_item, is_gradual, leave, mouse, press, release


@pytest.fixture
def host(qapp):
    ThemeManager(qapp, ThemeMode.DARK)
    widget = QWidget()
    widget.setAutoFillBackground(True)
    widget.resize(520, 420)
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    QVBoxLayout(widget)
    motion.animate_flyouts(widget)
    return widget


@pytest.fixture
def put(film, host):
    """把元件放進視窗並顯示出來。"""

    def put(*widgets: QWidget, window: QWidget = host) -> None:
        for widget in widgets:
            window.layout().addWidget(widget)
        window.layout().addStretch(1)
        window.setFocus()  # 正在輸入的欄位，滑鼠移過時外觀不會變
        film.show(window)

    return put


# ---------------------------------------------------------------- 時間與開關


def test_tween_runs_from_zero_to_one_and_finishes_once(film, host):
    seen, done = [], []
    motion.tween(host, "x", 160, seen.append, lambda: done.append(1))
    assert motion.is_running(host, "x") and seen == []
    film.tick(12)
    assert seen == sorted(seen) and len(seen) >= 9 and seen[-1] == 1.0
    assert done == [1] and not motion.is_running(host, "x")


def test_new_tween_replaces_the_old_one_and_finish_jumps_to_the_end(film, host):
    old, new, done = [], [], []
    motion.tween(host, "x", 160, old.append, lambda: done.append("old"))
    film.tick(2)
    count = len(old)
    motion.tween(host, "x", 160, new.append, lambda: done.append("new"))
    film.tick(2)
    motion.finish(host, "x")
    assert len(old) == count and new[-1] == 1.0 and done == ["new"]


def test_everything_is_instant_when_turned_off(film, host, put):
    motion.apply(AnimationMode.OFF)
    text = fluent.label("舊的文字", host)
    put(text)
    film.tick()
    seen = []
    motion.tween(host, "x", 160, seen.append)
    assert seen == [1.0]
    assert len(film.play(host, lambda: text.setText("換成新的文字"))) == 1
    assert fluentqt.motion_policy().mode() == fluentqt.MotionMode.Disabled


def test_following_windows_notices_a_changed_setting(moving, monkeypatch):
    allowed = [False]
    monkeypatch.setattr(motion, "windows_animates", lambda: allowed[0])
    motion.apply(AnimationMode.SYSTEM)
    assert not motion.enabled()
    allowed[0] = True
    motion.recheck()
    assert motion.enabled()
    motion.apply(AnimationMode.OFF)  # 使用者自己選了關閉，就不看 Windows 的設定
    motion.recheck()
    assert not motion.enabled()


# ---------------------------------------------------------------- 內容改變


def test_changed_text_fades_in_and_leaves_nothing_behind(film, host, put):
    text = fluent.label("舊的文字", host)
    put(text)
    assert is_gradual(film.play(host, lambda: text.setText("換成新的文字")))
    assert motion._veils_of(host) == []


def test_changing_again_while_running_does_not_jump(film, host, put):
    first, second = fluent.label("第一行", host), fluent.label("第二行", host)
    put(first, second)
    assert film.play(host, lambda: first.setText("換成比較長的第一行"), 3)
    assert motion._veils_of(host)
    assert is_gradual(film.play(host, lambda: second.setText("換成比較長的第二行")))
    assert motion._veils_of(host) == []


def test_closing_a_window_in_the_middle_is_harmless(film, host, put):
    other = QWidget()
    other.resize(300, 200)
    QVBoxLayout(other)
    gone = fluent.label("舊的文字", other)
    put(gone, window=other)
    text = fluent.label("舊的文字", host)
    put(text)
    gone.setText("換成新的文字")
    film.tick(2)
    assert motion._veils_of(other)
    shiboken6.delete(other)
    gc.collect()
    film.tick(30)
    assert is_gradual(film.play(host, lambda: text.setText("換成新的文字")))


def test_typing_ends_the_transition_at_once(film, host, put):
    text, edit = fluent.label("舊的文字", host), fluent.line_edit(host)
    put(text, edit)
    edit.setFocus()
    film.tick(12)
    text.setText("換成新的文字")
    film.tick(2)
    assert motion._veils_of(host)
    QTest.keyClick(host.windowHandle(), Qt.Key.Key_A)
    assert motion._veils_of(host) == []


def test_nothing_happens_before_the_first_paint(film, host):
    """還沒畫過的視窗沒有畫面可以拍；這時向 Qt 要圖會讓程式當掉。"""
    text = fluent.label("文字", host)
    motion.blend(text)
    motion.soften(host)
    text.setText("新的文字")
    dialog = MessageDialog(host, "標題", "內容", close="關閉")
    motion.blend(dialog)
    assert motion._veils_of(host) == motion._veils_of(dialog) == []


# ---------------------------------------------------------------- 每一種元件

CONTROLS = {
    "按鈕": lambda host: fluent.button("按鈕", host),
    "核取方塊": lambda host: fluent.check("選項", host),
    "下拉選單": lambda host: fluent.combo(host, [("一", 1), ("二", 2)]),
    "單行輸入框": lambda host: fluent.line_edit(host),
    "多行輸入框": lambda host: fluent.text_box(host, lines=(2, 4)),
    "搜尋框": fluent.SearchBox,
    "日期": fluent.DatePicker,
}


@pytest.mark.parametrize("kind", CONTROLS)
def test_hovering_a_control_is_gradual_both_ways(film, host, put, kind):
    control = CONTROLS[kind](host)
    put(control)
    film.tick(20)
    assert is_gradual(film.play(control, lambda: enter(control)))
    assert is_gradual(film.play(control, lambda: leave(control)))
    assert motion._veils_of(host) == []


def test_pressing_a_button_is_gradual(film, host, put):
    control = fluent.button("按鈕", host)
    put(control)
    enter(control)
    film.tick(12)
    assert is_gradual(film.play(control, lambda: press(control)))
    assert is_gradual(film.play(control, lambda: release(control)))


def test_buttons_made_by_fluentqt_inside_a_field_are_gradual(film, host, put):
    """清除文字的 × 由輸入框自己建立，滑鼠第一次移進輸入框時才接上過場。"""
    field = fluent.SearchBox(host)
    put(field)
    field.setText("攝影")
    enter(field)
    film.tick(12)
    button = field.clearActionButton()
    assert button.isVisible()
    assert is_gradual(film.play(button, lambda: enter(button)))
    assert is_gradual(film.play(button, lambda: leave(button)))


# ---------------------------------------------------------------- 下拉清單與日曆


def _items(host: QWidget) -> QAbstractItemView:
    popup, = motion._flyouts(host)
    return next(view for view in popup.findChildren(QAbstractItemView) if view.isVisible())


def test_items_of_an_open_dropdown_are_gradual(film, host, put):
    """FluentQt 自己建立的清單用 findChildren 找不到，也會把自己移回最上層，過場要一直留在它上面。"""
    box = fluent.combo(host, [(f"選項 {n}", n) for n in range(5)])
    put(box)
    box.showPopup()
    QTest.qWait(500)  # 打開的動畫由 FluentQt 播放，用的是真正的時間
    view = _items(host)
    enter(view.viewport())
    hover_item(view, view.model().index(1, 0))
    film.tick(12)
    steps = film.play(view, lambda: hover_item(view, view.model().index(3, 0)))
    assert is_gradual(steps)
    assert is_gradual(film.play(view, lambda: leave(view.viewport())))


def test_change_behind_an_open_dropdown_does_not_cover_it(film, host, put):
    box, text = fluent.combo(host, [(f"選項 {n}", n) for n in range(5)]), fluent.label("舊的文字", host)
    below = fluent.label("舊的文字", host)
    put(box, text)
    host.layout().addWidget(below)
    box.showPopup()
    QTest.qWait(500)
    view = _items(host)
    film.tick(12)
    before = film.picture(view)
    text.setText("換成新的文字")  # 完全被清單擋住
    below.setText("這一行看得到")
    inside = QRect(view.mapTo(host, QPoint(0, 0)), view.size())
    film.tick()
    veil, = motion._veils_of(host)
    assert veil.covers(below.geometry()) and not veil.covers(inside)
    for _ in range(12):
        assert film.picture(view) == before
        film.tick()
    text.setText("又換了一次")
    film.tick(30)  # 離上一次夠久，才會有過場
    text.setText("這次只有清單後面改變")
    film.tick()
    assert not any(veil.covers(inside) for veil in motion._veils_of(host)) and film.picture(view) == before


def test_days_of_the_calendar_are_gradual(film, host, put):
    calendar = fluentqt.CalendarView(host)
    calendar.setFixedSize(320, 352)
    put(calendar)
    motion.soften_inside(host)
    film.tick(12)

    def move(row: int, column: int):
        at = QPointF(calendar.cellRect(row, column).center())
        return lambda: mouse(calendar, QEvent.Type.MouseMove, at)  # QTest.mouseMove 會移動使用者的滑鼠

    film.play(calendar, move(1, 1))
    assert is_gradual(film.play(calendar, move(2, 4)))
    assert is_gradual(film.play(calendar, lambda: leave(calendar)))
    assert calendar.mapTo(host, QPoint(0, 0)).y() >= 0
