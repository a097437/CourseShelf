"""主視窗的過場：沒有漏掉的元件、靜止時不重複排版，拖動視窗邊緣時只重畫需要的部分。"""

import ast
from pathlib import Path

import fluentqt
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QScrollBar, QWidget

import courseshelf
from courseshelf.db import QUICK_VIEW_ALL, QUICK_VIEW_BOARD, QUICK_VIEW_TRASH
from courseshelf.models import CourseInput, DownloadStatus, ThemeMode
from courseshelf.settings_store import SettingsStore
from courseshelf.ui import fluent, motion
from courseshelf.ui.flow_layout import FlowLayout
from courseshelf.ui.ghost import Ghost
from courseshelf.ui.main_window import MainWindow
from courseshelf.ui.theme import ThemeManager
from film import enter, is_gradual, leave, press, release, without_motion

STATUSES = [status.value for status in DownloadStatus]


@pytest.fixture
def win(film, temp_paths, db, image_store, qapp):
    for n in range(40):
        db.add_course(CourseInput(
            title=f"課程 {n}", instructor="講師", download_status=STATUSES[n % len(STATUSES)], notes="很長的筆記\n" * 60,
        ))
    window = MainWindow(
        temp_paths, db, image_store, SettingsStore(temp_paths.settings_path), ThemeManager(qapp, ThemeMode.DARK),
        enable_startup_update_check=False,
    )
    window.resize(1500, 860)
    film.show(window)
    window.course_view.setCurrentIndex(window.course_model.index(0, 0))
    film.tick(30)
    yield window
    with motion.paused():
        window.close()


class _Counter(QObject):
    """數 root 與裡面的元件收到幾次某種事件。"""

    def __init__(self, root: QWidget, kind: QEvent.Type) -> None:
        super().__init__()
        self._kind = kind
        self.count = 0
        for widget in (root, *root.findChildren(QWidget)):
            widget.installEventFilter(self)

    def eventFilter(self, _widget, event) -> bool:  # noqa: N802
        self.count += event.type() == self._kind
        return False


# ---------------------------------------------------------------- 沒有漏掉的地方


@pytest.mark.parametrize("view", [QUICK_VIEW_ALL, QUICK_VIEW_BOARD, QUICK_VIEW_TRASH])
def test_every_control_of_the_main_window_has_motion(film, win, view):
    win.sidebar.set_quick_view(view)
    film.tick(30)
    drawn_by_us = {*win.caption_buttons.buttons, win.caption_buttons.corner}  # 圓形的視窗按鈕自己處理過場
    names = {f"{type(b).__name__}「{b.accessibleName() or b.objectName()}」" for b in drawn_by_us}
    assert set(without_motion(win)) <= names


def test_every_menu_fades(win):
    menus = win.findChildren(QMenu)
    assert menus and all(isinstance(menu, fluent.FadingMenu) for menu in menus)


def test_controls_are_created_through_the_fluent_module():
    """直接建立 FluentQt 或一般 Qt 的元件就沒有過場，一律改用 `ui/fluent.py` 裡的。"""
    without_hover = {"Divider", "Card", "SettingCard", "FontIcon", "ScrollView", "ContentDialog", "Window"}
    own_animation = {"Slider", "ColorPicker", "DrawerView"}
    plain = {"QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QComboBox", "QLineEdit", "QTextEdit", "QMenu",
             "QPlainTextEdit", "QListView", "QTreeView", "QTableView", "QSlider", "QSpinBox"}
    found = []
    for path in Path(courseshelf.__file__).parent.rglob("*.py"):
        if path.name in ("fluent.py", "motion.py"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id in plain:
                found.append(f"{path.name}:{node.lineno} {func.id}")
            elif (
                isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "fluent"
                and func.attr[:1].isupper() and func.attr not in without_hover | own_animation
                and not hasattr(fluent, func.attr)
            ):
                found.append(f"{path.name}:{node.lineno} fluent.{func.attr}")
    assert found == []


def test_the_check_notices_a_control_without_motion(film):
    root = QWidget()
    plain, ours = fluentqt.Button(root), fluent.button("按鈕", root)
    assert len(without_motion(root)) == 1
    motion.soften_inside(root)
    assert without_motion(root) == []
    assert not isinstance(plain, motion.Hovers) and isinstance(ours, motion.Hovers)


# ---------------------------------------------------------------- 靜止時


@pytest.mark.parametrize("width", [1500, 1300, 1000, 800])
def test_idle_window_does_not_lay_out_or_paint_again(film, win, width):
    """排版時呼叫的函式只能設定真的變了的值，否則會一直重新排版，讓處理器忙個不停。"""
    win.resize(width, 860)
    film.tick(40)
    QTest.qWait(300)
    layouts, paints = _Counter(win, QEvent.Type.LayoutRequest), _Counter(win, QEvent.Type.Paint)
    for _ in range(10):
        QTest.qWait(20)
    assert layouts.count == 0 and paints.count <= 2  # 輸入游標會閃


# ---------------------------------------------------------------- 捲動


def _follow(film, bar: QScrollBar, act) -> list[int]:
    """執行 act 之後，捲軸每一格的位置。"""
    act()
    seen = [bar.value()]
    for _ in range(20):
        film.tick()
        if bar.value() != seen[-1]:
            seen.append(bar.value())
    return seen


def test_wheel_keys_and_trough_scroll_smoothly(film, win):
    view, bar = win.course_view, win.course_view.verticalScrollBar()
    assert bar.maximum() > 0

    def wheel() -> None:
        port = view.viewport()
        pos = QPointF(port.rect().center())
        QApplication.sendEvent(port, QWheelEvent(
            pos, QPointF(port.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        ))

    seen = _follow(film, bar, wheel)
    assert len(seen) > 5 and seen == sorted(seen)
    page = _follow(film, bar, lambda: bar.triggerAction(QScrollBar.SliderAction.SliderPageStepAdd))
    assert len(page) > 5 and page == sorted(page) and page[-1] > page[0]
    back = _follow(film, bar, lambda: bar.triggerAction(QScrollBar.SliderAction.SliderToMinimum))
    assert len(back) > 5 and back == sorted(back, reverse=True) and back[-1] == 0


def test_dragging_the_scroll_bar_follows_the_mouse(film, win):
    bar = win.course_view.verticalScrollBar()
    bar.setSliderDown(True)
    bar.setSliderPosition(50)
    bar.setSliderDown(False)
    assert bar.value() == 50


# ---------------------------------------------------------------- 拖動視窗邊緣


def _start_drag(win) -> list[motion.Still]:
    win.corners.drag(True)
    held = win.corners._held
    motion.hold_still(held)
    return held


def test_unchanged_panes_keep_their_picture_while_the_edge_is_dragged(film, win):
    held = _start_drag(win)
    side, panel = held[0], held[1]
    assert side.is_put() and panel.is_put()
    before = film.picture(win.sidebar.scroll.viewport())
    film.tick()
    assert film.picture(win.sidebar.scroll.viewport()) == before  # 貼上的畫面和原本一樣
    inside = win.sidebar.scroll.widget()
    paints = _Counter(inside, QEvent.Type.Paint)
    win.resize(win.width(), win.height() - 12)
    film.tick()
    assert side.is_put() and paints.count == 0  # 裡面的元件不必重畫
    win.corners.drag(False)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert win.corners._held == [] and not win.findChildren(motion.Still)


def test_picture_is_taken_off_as_soon_as_the_content_differs(film, win):
    panel = _start_drag(win)[1]
    bar = win.drawer.scroll.verticalScrollBar()
    assert panel.is_put() and bar.maximum() > 0
    bar.setValue(30)
    assert not panel.is_put()
    motion.hold_still([panel])
    film.tick()
    assert panel.is_put()
    win.drawer.scroll.resize(win.drawer.scroll.width() - 20, win.drawer.scroll.height())
    assert not panel.is_put()
    win.corners.drag(False)


def test_growing_window_takes_a_new_picture_only_now_and_then(film, win):
    """每一步都重拍比照常畫還慢；露出來的那一段先照常畫，夠長了才換成新的畫面。"""
    win.resize(1300, 640)
    film.tick(30)
    side = _start_drag(win)[0]
    win.resize(win.width(), win.height() + 12)
    film.tick()
    assert side.is_put() and not side.is_behind()
    win.resize(win.width(), win.height() + motion.Still.LAG)
    film.tick()
    assert side.is_behind()
    win.corners.drag(False)


def test_board_changes_only_some_lanes_per_step_and_evens_out_afterwards(film, win):
    win.sidebar.set_quick_view(QUICK_VIEW_BOARD)
    film.tick(30)
    lanes = win.board.lanes
    win.corners.drag(True)
    for step in (10, 20, -14):
        before = [lane.width() for lane in lanes]
        win.resize(win.width() + step, win.height())
        film.tick()
        after = [lane.width() for lane in lanes]
        assert sum(a != b for a, b in zip(after, before)) <= 2
        assert sum(after) - sum(before) == step
        assert all(right.x() - left.geometry().right() - 1 == win.board._row.GAP for left, right in zip(lanes, lanes[1:]))
    assert is_gradual(film.play(win.board.scroll, lambda: win.corners.drag(False)))
    widths = [lane.width() for lane in lanes]
    assert max(widths) - min(widths) <= 1


def test_same_picture_is_not_sent_to_the_screen_twice(win):
    corners = win.corners
    expose = QEvent(QEvent.Type.Expose)
    corners._sent_already(QEvent(QEvent.Type.Paint))
    assert corners._sent_already(expose)
    win.resize(win.width() + 40, win.height())
    corners._painted = win.size() / 2
    assert not corners._sent_already(expose)


# ---------------------------------------------------------------- 個別的地方


def test_cover_height_always_follows_its_width(film, win):
    """捲軸出現時內容會變窄；高度如果晚一步才算，整個面板會跳一下。"""
    cover = win.drawer.cover
    for width in (1500, 1420, 1260):
        win.resize(width, 860)
        film.tick()
        assert cover.height() == cover.heightForWidth(cover.width())


def test_flow_layout_measures_again_after_its_content_changed(qapp):
    host = QWidget()
    flow = FlowLayout(host)
    for n in range(12):
        flow.addWidget(fluent.button(f"按鈕 {n}", host))
    tall = flow.heightForWidth(200)
    assert flow.heightForWidth(200) == tall > flow.heightForWidth(2000)
    flow.clear()
    assert flow.heightForWidth(200) < tall


def test_slide_out_panel_is_in_the_picture(film, win):
    """滑出的詳細面板帶有特效，用 render 拍會是空白，後面的內容改變時面板就會消失一下。"""
    win.resize(1000, 860)
    film.tick(30)
    win.set_drawer_visible(True)
    QTest.qWait(600)  # 滑出的動畫由 FluentQt 播放，用的是真正的時間
    film.tick(30)
    assert win.is_drawer_visible() and win.drawer.window() is win
    panel = QRect(win.drawer.mapTo(win, QPoint(0, 0)), win.drawer.size()).adjusted(24, 24, -24, -24) & win.rect()
    seen = motion._on_screen(win, panel)
    assert motion._shot(win, panel, seen) == seen


def test_title_bar_buttons_are_gradual(film, win):
    button = win.title_buttons[-1]
    film.tick(20)
    assert is_gradual(film.play(button, lambda: enter(button)))
    assert is_gradual(film.play(button, lambda: press(button)))
    release(button)
    leave(button)


def test_closed_window_leaves_a_fading_picture(qapp):
    """離屏模式沒有真正的視窗；用 QT_QPA_PLATFORM=windows 執行時才會檢查。"""
    if QGuiApplication.platformName() != "windows":
        pytest.skip("需要真正的 Windows 視窗")
    window = QWidget()
    window.setWindowOpacity(0.01)
    window.setGeometry(40, 40, 60, 40)
    window.show()
    qapp.processEvents()
    picture = QImage(60, 40, QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(Qt.GlobalColor.transparent)
    ghost = Ghost(int(window.winId()), picture)
    assert ghost in Ghost.alive
    ghost.leave(ms=60)
    QTest.qWait(400)
    assert ghost not in Ghost.alive
