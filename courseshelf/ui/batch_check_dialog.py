"""買前批次撞課檢查對話框：貼上賣家清單 → 背景執行緒比對 → 分類呈現 → 一鍵複製未購買清單。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from courseshelf.dup_checker import (
    CATEGORY_ORDER,
    MATCH_CLOUD,
    MATCH_URL,
    CheckCategory,
    CheckMatch,
    CheckQuery,
    CheckResult,
    check_queries,
    group_results,
    not_owned_text,
    parse_check_lines,
)
from courseshelf.i18n import S
from courseshelf.models import Course

ROLE_COURSE_ID = Qt.ItemDataRole.UserRole + 1


def category_label(cat: CheckCategory) -> str:
    return {
        CheckCategory.OWNED: S.batch_check_cat_owned,
        CheckCategory.SIMILAR: S.batch_check_cat_similar,
        CheckCategory.WISHLIST: S.batch_check_cat_wishlist,
        CheckCategory.NOT_OWNED: S.batch_check_cat_not_owned,
    }[cat]


def match_reason(match: CheckMatch) -> str:
    if match.kind == MATCH_URL:
        return S.batch_check_reason_url
    if match.kind == MATCH_CLOUD:
        return S.batch_check_reason_cloud
    return S.batch_check_reason_name.format(percent=round(match.score * 100))


def match_label(match: CheckMatch) -> str:
    c = match.course
    text = f"{c.instructor.strip()}{S.fmt_name_separator}{c.title}" if c.instructor.strip() else c.title
    if c.is_wishlist:
        text += S.batch_check_wishlist_suffix
    return text


class BatchCheckWorker(QThread):
    """在背景比對；課程清單由主執行緒先讀好傳進來，背景不碰資料庫。"""

    progress = Signal(int, int)
    done = Signal(object)  # list[CheckResult]

    def __init__(self, queries: list[CheckQuery], courses: list[Course], parent=None) -> None:
        super().__init__(parent)
        self._queries = queries
        self._courses = courses
        self._cancel = False
        self._last_emit = -1

    def cancel(self) -> None:
        self._cancel = True

    def _on_progress(self, done: int, total: int) -> None:
        # 進度訊號最多約 100 次，避免大量清單時塞爆事件佇列
        step = max(1, total // 100)
        if done == total or done - self._last_emit >= step:
            self._last_emit = done
            self.progress.emit(done, total)

    def run(self) -> None:
        results = check_queries(
            self._queries,
            self._courses,
            progress=self._on_progress,
            cancel_requested=lambda: self._cancel,
        )
        self.done.emit(results)


class BatchCheckDialog(QDialog):
    """非強制回應視窗：可以一邊比對結果、一邊在主視窗查看課程。"""

    course_activated = Signal(int)
    status_message = Signal(str)

    def __init__(self, load_courses, parent=None) -> None:
        """load_courses：回傳目前所有課程的函式（每次比對時重新讀取，確保結果是最新的）。"""
        super().__init__(parent)
        self.setWindowTitle(S.batch_check_title)
        self.setObjectName("BatchCheckDialog")
        self.setModal(False)
        self.resize(860, 640)
        self._load_courses = load_courses
        self._worker: BatchCheckWorker | None = None
        self.results: list[CheckResult] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        hint = QLabel(S.batch_check_hint, self)
        hint.setObjectName("SecondaryLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        splitter.setChildrenCollapsible(False)

        # 上半：輸入區
        top = QWidget(splitter)
        top_lay = QVBoxLayout(top)
        top_lay.setContentsMargins(0, 0, 0, 0)
        top_lay.setSpacing(6)
        self.input_edit = QPlainTextEdit(top)
        self.input_edit.setPlaceholderText(S.batch_check_placeholder)
        self.input_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(max(9, QFont().pointSize()))
        self.input_edit.setFont(mono)
        top_lay.addWidget(self.input_edit, stretch=1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_paste = QPushButton(S.batch_check_paste, top)
        self.btn_paste.clicked.connect(self.paste_from_clipboard)
        row.addWidget(self.btn_paste)
        self.btn_clear = QPushButton(S.batch_check_clear, top)
        self.btn_clear.clicked.connect(self.input_edit.clear)
        row.addWidget(self.btn_clear)
        self.lbl_count = QLabel("", top)
        self.lbl_count.setObjectName("MutedLabel")
        row.addWidget(self.lbl_count)
        row.addStretch(1)
        self.progress = QProgressBar(top)
        self.progress.setFixedWidth(160)
        self.progress.setTextVisible(False)
        self.progress.hide()
        row.addWidget(self.progress)
        self.btn_run = QPushButton(S.batch_check_run, top)
        self.btn_run.setObjectName("PrimaryButton")
        self.btn_run.setDefault(True)
        self.btn_run.clicked.connect(self._on_run_clicked)
        row.addWidget(self.btn_run)
        top_lay.addLayout(row)

        # 下半：結果
        bottom = QWidget(splitter)
        bot_lay = QVBoxLayout(bottom)
        bot_lay.setContentsMargins(0, 0, 0, 0)
        bot_lay.setSpacing(6)
        self.lbl_summary = QLabel("", bottom)
        self.lbl_summary.setWordWrap(True)
        bot_lay.addWidget(self.lbl_summary)
        self.tree = QTreeWidget(bottom)
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([S.batch_check_col_input, S.batch_check_col_match, S.batch_check_col_reason])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setToolTip(S.batch_check_open_tip)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        bot_lay.addWidget(self.tree, stretch=1)

        splitter.addWidget(top)
        splitter.addWidget(bottom)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, stretch=1)

        foot = QHBoxLayout()
        self.chk_include_wishlist = QCheckBox(S.batch_check_include_wishlist, self)
        self.chk_include_wishlist.setChecked(True)
        foot.addWidget(self.chk_include_wishlist)
        foot.addSpacing(12)
        self.lbl_copy = QLabel("", self)
        self.lbl_copy.setObjectName("MutedLabel")
        foot.addWidget(self.lbl_copy, stretch=1)
        self.btn_copy = QPushButton(S.batch_check_copy_not_owned, self)
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self.copy_not_owned)
        foot.addWidget(self.btn_copy)
        self.btn_close = QPushButton(S.batch_check_close, self)
        self.btn_close.clicked.connect(self.close)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

        self._count_timer = QTimer(self)
        self._count_timer.setSingleShot(True)
        self._count_timer.setInterval(250)
        self._count_timer.timeout.connect(self._refresh_count)
        self.input_edit.textChanged.connect(self._count_timer.start)
        self._refresh_count()

    # ------------------------------------------------------------------
    def set_text(self, text: str) -> None:
        self.input_edit.setPlainText(text)
        self._refresh_count()

    def paste_from_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text()
        if text.strip():
            self.set_text(text)

    def _refresh_count(self) -> None:
        n = len(parse_check_lines(self.input_edit.toPlainText()))
        self.lbl_count.setText(S.batch_check_line_count.format(count=n) if n else "")

    @property
    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _on_run_clicked(self) -> None:
        if self.is_running:
            self._worker.cancel()
            return
        self.start_check()

    def start_check(self) -> bool:
        queries = parse_check_lines(self.input_edit.toPlainText())
        if not queries:
            self.lbl_summary.setText(S.batch_check_empty)
            return False
        courses = list(self._load_courses())
        worker = BatchCheckWorker(queries, courses, self)
        worker.progress.connect(self._on_progress)
        worker.done.connect(self._on_done)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self.progress.setRange(0, len(queries))
        self.progress.setValue(0)
        self.progress.show()
        self.btn_run.setText(S.batch_check_stop)
        self.btn_copy.setEnabled(False)
        self.lbl_copy.clear()
        self.lbl_summary.setText(S.batch_check_running.format(done=0, total=len(queries)))
        worker.start()
        return True

    def wait_done(self, timeout_ms: int = 10000) -> bool:
        """測試用：等背景比對結束並處理結果訊號。"""
        if self._worker is None:
            return True
        ok = self._worker.wait(timeout_ms)
        QGuiApplication.processEvents()
        QGuiApplication.processEvents()
        return ok

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setValue(done)
        self.lbl_summary.setText(S.batch_check_running.format(done=done, total=total))

    def _on_done(self, results: list[CheckResult]) -> None:
        self.results = results
        self._populate(results)

    def _on_worker_finished(self) -> None:
        self.progress.hide()
        self.btn_run.setText(S.batch_check_run)
        if self._worker is not None:
            self._worker.deleteLater()
        self._worker = None

    def _populate(self, results: list[CheckResult]) -> None:
        self.tree.clear()
        groups = group_results(results)
        bold = QFont(self.tree.font())
        bold.setBold(True)
        for cat in CATEGORY_ORDER:
            items = groups[cat]
            if not items:
                continue
            top = QTreeWidgetItem([S.batch_check_cat_count.format(name=category_label(cat), count=len(items))])
            top.setFont(0, bold)
            top.setData(0, Qt.ItemDataRole.UserRole, cat.value)
            self.tree.addTopLevelItem(top)
            for r in items:
                first = r.matches[0] if r.matches else None
                child = QTreeWidgetItem([
                    r.query.line,
                    match_label(first) if first else "",
                    match_reason(first) if first else "",
                ])
                child.setToolTip(0, r.query.line)
                if first is not None:
                    child.setData(0, ROLE_COURSE_ID, first.course.id)
                    child.setToolTip(1, match_label(first))
                top.addChild(child)
                for extra in r.matches[1:]:
                    sub = QTreeWidgetItem(["", match_label(extra), match_reason(extra)])
                    sub.setData(0, ROLE_COURSE_ID, extra.course.id)
                    sub.setToolTip(1, match_label(extra))
                    child.addChild(sub)
            top.setExpanded(True)
        counts = {cat: len(groups[cat]) for cat in CATEGORY_ORDER}
        self.lbl_summary.setText(
            S.batch_check_summary.format(
                total=len(results),
                owned=counts[CheckCategory.OWNED],
                similar=counts[CheckCategory.SIMILAR],
                wishlist=counts[CheckCategory.WISHLIST],
                not_owned=counts[CheckCategory.NOT_OWNED],
            )
        )
        self.btn_copy.setEnabled(bool(results))

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        course_id = item.data(0, ROLE_COURSE_ID)
        if course_id is not None:
            self.course_activated.emit(int(course_id))

    def copy_not_owned(self) -> str:
        text = not_owned_text(self.results, include_wishlist=self.chk_include_wishlist.isChecked())
        if not text:
            self.lbl_copy.setText(S.batch_check_nothing_to_copy)
            return ""
        QGuiApplication.clipboard().setText(text)
        msg = S.batch_check_copied.format(count=len(text.splitlines()))
        self.lbl_copy.setText(msg)
        self.status_message.emit(msg)
        return text

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.is_running:
            self._worker.cancel()
            self._worker.wait(3000)
        super().closeEvent(event)
