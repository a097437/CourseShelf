"""願望清單「轉為已購買」確認視窗：順手補填價格、購買日期、管道與雲端下載連結。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from courseshelf.i18n import S
from courseshelf.models import Course, CurrencyCode
from courseshelf.ui.course_form_dialog import currency_options
from courseshelf.ui.form_widgets import OptionalDateField
from courseshelf.url_parser import parse_cloud_share_text


@dataclass(frozen=True)
class PurchaseInfo:
    price_amount: float | None
    price_currency: str
    purchase_date: str
    purchase_channel: str
    cloud_url: str
    cloud_passcode: str
    archive_password: str


def _format_amount(value: float | None) -> str:
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")


class PurchaseDialog(QDialog):
    def __init__(self, course: Course, *, channels: list[str] | None = None, today: date | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(S.purchase_dialog_title)
        self.setMinimumWidth(480)
        self._suppress_cloud = False

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        intro = QLabel(S.purchase_dialog_intro.format(title=course.title), self)
        intro.setWordWrap(True)
        root.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(8)

        price_row = QHBoxLayout()
        price_row.setSpacing(8)
        self.price_edit = QLineEdit(_format_amount(course.price_amount), self)
        self.price_edit.setPlaceholderText(S.form_price_placeholder)
        validator = QDoubleValidator(0.0, 99999999.0, 2, self.price_edit)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.price_edit.setValidator(validator)
        price_row.addWidget(self.price_edit, stretch=1)
        self.currency_combo = QComboBox(self)
        for code, label in currency_options():
            self.currency_combo.addItem(label, code)
        idx = self.currency_combo.findData(course.price_currency)
        self.currency_combo.setCurrentIndex(max(0, idx))
        price_row.addWidget(self.currency_combo)
        form.addRow(S.form_price_label, price_row)

        self.date_field = OptionalDateField(self)
        self.date_field.set_iso(course.purchase_date or (today or date.today()).isoformat())
        form.addRow(S.form_purchase_date_label, self.date_field)

        self.channel_combo = QComboBox(self)
        self.channel_combo.setEditable(True)
        self.channel_combo.addItems(channels or [])
        self.channel_combo.setEditText(course.purchase_channel)
        self.channel_combo.lineEdit().setPlaceholderText(S.form_channel_placeholder)
        form.addRow(S.form_channel_label, self.channel_combo)

        self.cloud_edit = QLineEdit(course.cloud_url, self)
        self.cloud_edit.setPlaceholderText(S.form_cloud_url_placeholder)
        self.cloud_edit.textChanged.connect(self._on_cloud_changed)
        form.addRow(S.form_cloud_url_label, self.cloud_edit)

        self.passcode_edit = QLineEdit(course.cloud_passcode, self)
        self.passcode_edit.setPlaceholderText(S.form_cloud_passcode_placeholder)
        form.addRow(S.form_cloud_passcode_label, self.passcode_edit)

        self.archive_pwd_edit = QLineEdit(course.archive_password, self)
        self.archive_pwd_edit.setPlaceholderText(S.form_archive_pwd_placeholder)
        form.addRow(S.form_archive_pwd_label, self.archive_pwd_edit)
        root.addLayout(form)

        self.lbl_cloud_hint = QLabel("", self)
        self.lbl_cloud_hint.setObjectName("MutedLabel")
        self.lbl_cloud_hint.hide()
        root.addWidget(self.lbl_cloud_hint)

        buttons = QDialogButtonBox(self)
        self.btn_confirm = buttons.addButton(S.purchase_dialog_confirm, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(S.form_btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_confirm.setObjectName("PrimaryButton")
        self.btn_confirm.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.price_edit.setFocus()

    def _on_cloud_changed(self, raw: str) -> None:
        """貼上整段賣家分享文時，拆出乾淨連結、提取碼與解壓密碼（已填的不覆蓋）。"""
        if self._suppress_cloud:
            return
        parsed = parse_cloud_share_text(raw)
        if not parsed.cloud_url:
            return
        changed = False
        if parsed.cloud_url != raw.strip():
            self._suppress_cloud = True
            try:
                self.cloud_edit.setText(parsed.cloud_url)
            finally:
                self._suppress_cloud = False
        if parsed.passcode and not self.passcode_edit.text().strip():
            self.passcode_edit.setText(parsed.passcode)
            changed = True
        if parsed.archive_password and not self.archive_pwd_edit.text().strip():
            self.archive_pwd_edit.setText(parsed.archive_password)
            changed = True
        if changed:
            self.lbl_cloud_hint.setText(S.purchase_cloud_parsed)
            self.lbl_cloud_hint.show()

    def info(self) -> PurchaseInfo:
        raw = self.price_edit.text().strip().replace(",", "")
        try:
            price = float(raw) if raw else None
        except ValueError:
            price = None
        return PurchaseInfo(
            price_amount=price,
            price_currency=str(self.currency_combo.currentData() or CurrencyCode.TWD.value),
            purchase_date=self.date_field.iso(),
            purchase_channel=self.channel_combo.currentText().strip(),
            cloud_url=self.cloud_edit.text().strip(),
            cloud_passcode=self.passcode_edit.text().strip(),
            archive_password=self.archive_pwd_edit.text().strip(),
        )
