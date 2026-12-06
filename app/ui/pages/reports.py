"""Есептер: выбор отчёта, предпросмотр и экспорт."""

from __future__ import annotations

from datetime import date, timedelta

from app import config
from app.context import AppContext
from app.services import export_service, report_service, validation
from app.services.report_service import Report
from app.ui.dialogs.email_dialog import SendReportDialog
from app.ui.pages.base import EXCEL_FILTER, PDF_FILTER, Page
from app.ui.widgets.base import Banner, Card, button, hbox, label, vbox
from app.ui.widgets.form import Field, combo, date_edit, from_qdate
from app.ui.widgets.simple_table import fill, read_only_table

DEFAULT_PERIOD_DAYS = 30
PREVIEW_LIMIT = 300


class ReportsPage(Page):
    """Отчёты за период с экспортом в Excel и PDF."""

    title = "Есептер"
    subtitle = "Кезең мен есеп түрін таңдап, нәтижені Excel немесе PDF форматында сақтаңыз"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.report: Report | None = None
        layout = self.scrollable()
        controls = Card(margins=16)
        self.kind = combo([(k, k) for k in report_service.REPORT_TYPES], "file")
        self.date_from = date_edit(date.today() - timedelta(days=DEFAULT_PERIOD_DAYS))
        self.date_to = date_edit(date.today())
        self.period_field = Field("Кезең соңы", self.date_to)
        show = button("Көрсету", "primary", "search")
        show.clicked.connect(self.build)
        excel = button("Excel", "", "download")
        excel.clicked.connect(lambda: self.export("xlsx"))
        pdf = button("PDF", "", "download")
        pdf.clicked.connect(lambda: self.export("pdf"))
        mail = button("Поштаға жіберу", "", "arrow-right")
        mail.setToolTip("Есепті электрондық поштаға жіберу")
        mail.clicked.connect(self.send_email)
        self.mail_button = mail
        self.kind.currentIndexChanged.connect(lambda _i: self.build())
        row = hbox(
            Field("Есеп түрі", self.kind),
            Field("Кезең басы", self.date_from),
            self.period_field,
            vbox(None, hbox(show, excel, pdf, mail, spacing=8)),
            spacing=14,
        )
        row.setStretch(0, 2)
        controls.body.addLayout(row)
        layout.addWidget(controls)
        self.conclusion = Banner("", "info")
        layout.addWidget(self.conclusion)
        card = Card(margins=14)
        self.info = label("", "muted")
        card.body.addLayout(hbox(label("Алдын ала қарау", "h2"), None, self.info))
        self.table = read_only_table()
        self.table.setMinimumHeight(430)
        card.body.addWidget(self.table, 1)
        layout.addWidget(card, 1)

    def refresh(self) -> None:
        """Построить отчёт при открытии страницы."""
        self.build()

    def build(self) -> None:
        """Сформировать отчёт и показать его первые строки."""
        start, end = from_qdate(self.date_from.date()), from_qdate(self.date_to.date())
        if not self.period_field.set_error(validation.validate_date_range(start, end)):
            return
        self.report = report_service.build_report(self.ctx, self.kind.currentData(), start.isoformat(), end.isoformat())
        fill(self.table, self.report.headers, self.report.rows[:PREVIEW_LIMIT])
        self.conclusion.set_text(f"<b>Қорытынды:</b> {self.report.conclusion}")
        shown = min(len(self.report.rows), PREVIEW_LIMIT)
        self.info.setText(f"Көрсетілді: {shown} / {len(self.report.rows)} жол")

    def export(self, kind: str) -> None:
        """Сохранить весь отчёт в файл."""
        if self.report is None:
            return
        path = self.save_path("Есепті сақтау", f"esep.{kind}", EXCEL_FILTER if kind == "xlsx" else PDF_FILTER)
        if not path:
            return
        r = self.report
        export_service.export_table(path, r.title, r.headers, r.rows, r.conclusion)
        self.toast("Экспорт дайын", f"«{r.title}»: {len(r.rows)} жол сақталды")

    def period_text(self) -> str:
        """Кезең «01.11.2026 – 30.11.2026» түрінде."""
        start, end = from_qdate(self.date_from.date()), from_qdate(self.date_to.date())
        return f"{start:%d.%m.%Y} – {end:%d.%m.%Y}"

    def send_email(self) -> None:
        """Открыть окно отправки текущего отчёта по почте."""
        if self.report is None:
            self.build()
        if self.report is None:
            return
        dialog = SendReportDialog(self, self.ctx, self.report, self.period_text())
        if dialog.exec() and dialog.result is not None:
            self.toast_requested.emit("Пошта", dialog.result.message, False)


__all__ = ["ReportsPage", "config"]
