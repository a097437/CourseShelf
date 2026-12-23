"""願望清單「轉為已購買」確認視窗：順手補填價格、購買日期、管道與雲端下載連結。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from PySide6.QtGui import QDoubleValidator

from courseshelf.i18n import S
from courseshelf.models import Course, CurrencyCode
from courseshelf.ui.course_form_dialog import currency_options
from courseshelf.ui.fluent import ButtonStyle, Role, button, combo, label, line_edit
from courseshelf.ui.form_widgets import FormCard, OptionalDateField, hbox, vbox
from courseshelf.ui.work_dialog import WorkDialog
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


class PurchaseDialog(WorkDialog):
    help_topic = "add"

    def __init__(self, course: Course, *, channels: list[str] | None = None, today: date | None = None, parent=None) -> None:
        super().__init__(S.purchase_dialog_title, parent)
        self.setMinimumWidth(520)
        self._suppress_cloud = False

        self.body.addWidget(label(S.purchase_dialog_intro.format(title=course.title), self, wrap=True))
        card = FormCard(self)

        self.price_edit = line_edit(card, _format_amount(course.price_amount), S.form_price_placeholder)
        self.price_edit.setAccessibleName(S.form_price_label.rstrip("：: "))
        validator = QDoubleValidator(0.0, 99999999.0, 2, self.price_edit)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.price_edit.setValidator(validator)
        self.currency_combo = combo(card, [(text, code) for code, text in currency_options()])
        self.currency_combo.setAccessibleName(S.form_currency_name)
        self.currency_combo.setCurrentIndex(max(0, self.currency_combo.findData(course.price_currency)))
        card.row(S.form_price_label, hbox((self.price_edit, 1), self.currency_combo))

        self.date_field = OptionalDateField(card)
        self.date_field.set_iso(course.purchase_date or (today or date.today()).isoformat())
        card.row(S.form_purchase_date_label, self.date_field)

        self.channel_combo = combo(
            card, [(name, None) for name in channels or []], editable=True, placeholder=S.form_channel_placeholder
        )
        self.channel_combo.setEditText(course.purchase_channel)
        card.row(S.form_channel_label, self.channel_combo)

        self.cloud_edit = line_edit(card, course.cloud_url, S.form_cloud_url_placeholder)
        self.cloud_edit.setAccessibleName(S.form_cloud_url_label.rstrip("：: "))
        self.cloud_edit.textChanged.connect(self._on_cloud_changed)
        self.lbl_cloud_hint = label(S.purchase_cloud_parsed, card, Role.Caption, secondary=True, wrap=True)
        card.row(S.form_cloud_url_label, vbox(self.cloud_edit, self.lbl_cloud_hint))

        self.passcode_edit = line_edit(card, course.cloud_passcode, S.form_cloud_passcode_placeholder)
        card.row(S.form_cloud_passcode_label, self.passcode_edit)
        self.archive_pwd_edit = line_edit(card, course.archive_password, S.form_archive_pwd_placeholder)
        card.row(S.form_archive_pwd_label, self.archive_pwd_edit)
        self.body.addWidget(card)
        self.body.addStretch(1)

        self.btn_confirm = button(S.purchase_dialog_confirm, self, style=ButtonStyle.Accent, on_click=self.accept)
        self.add_action(button(S.form_btn_cancel, self, on_click=self.reject))
        self.add_action(self.btn_confirm, default=True)
        self.fit_to_screen(self.sizeHint())  # 先留好提示的位置，提示出現時視窗才不會突然變高
        self.lbl_cloud_hint.hide()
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
