"""Отправка отчёта по электронной почте."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from app import config
from app.context import AppContext
from app.db.repositories.action_log import CAT_EMAIL
from app.services import email_service, export_service, validation
from app.services.email_service import EmailError, SendResult
from app.services.report_service import Report
from app.ui.widgets.base import Banner, button, label, vbox
from app.ui.widgets.form import Field, combo, line_edit
from app.ui.widgets.modal import ModalDialog

FORMATS = (("Excel (.xlsx)", ("xlsx",)), ("PDF (.pdf)", ("pdf",)), ("Excel + PDF", ("xlsx", "pdf")))


def report_file_stem(title: str) -> str:
    """Безопасное имя файла вложения."""
    safe = re.sub(r"[^\w\-]+", "_", title, flags=re.UNICODE).strip("_")
    return f"{safe or 'esep'}_{datetime.now():%Y%m%d_%H%M}"


class SendReportDialog(ModalDialog):
    """Окно «Есепті поштаға жіберу»: адрес, тема, текст и формат вложения."""

    def __init__(self, parent: QWidget | None, ctx: AppContext, report: Report, period: str) -> None:
        super().__init__(parent, 560)
        self.ctx, self.report, self.period = ctx, report, period
        self.result: SendResult | None = None
        self.add_header("Есепті поштаға жіберу", f"«{report.title}» · {period}", "file")
        self.to = line_edit("name@mail.kz (бірнеше мекенжай үтір арқылы)", "user")
        if ctx.user and ctx.user.email:
            self.to.setText(ctx.user.email)
        self.subject = line_edit("Хат тақырыбы")
        self.subject.setText(f"{config.APP_NAME}: {report.title} ({period})")
        self.body = QPlainTextEdit()
        self.body.setFixedHeight(110)
        self.body.setPlainText(
            f"Сәлеметсіз бе!\n\n«{report.title}» есебі ({period}) қосымшада берілген.\n"
            f"Қорытынды: {report.conclusion}\n\nҚұрметпен, {ctx.user.full_name if ctx.user else config.APP_NAME}"
        )
        self.format = combo([(name, kinds) for name, kinds in FORMATS], "download")
        self.to_field = Field("Алушы", self.to, True)
        self.subject_field = Field("Тақырып", self.subject, True)
        mode = (
            "SMTP сервері бапталған: хат нақты жіберіледі."
            if email_service.is_configured()
            else "SMTP бапталмаған (.env): хат data/outbox қалтасына .eml файлы ретінде сақталады."
        )
        self.status = Banner(mode, "info")
        self.content.addLayout(
            vbox(
                self.to_field,
                self.subject_field,
                Field("Хат мәтіні", self.body),
                Field("Қосымша файл форматы", self.format),
                label(f"Жолдар саны: {len(report.rows)}", "muted"),
                self.status,
                spacing=10,
                margins=(24, 16, 24, 18),
            )
        )
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        self.send_button = button("Есепті жіберу", "primary", "arrow-right")
        self.send_button.clicked.connect(self.send)
        self.add_footer(cancel, self.send_button)

    def send(self) -> None:
        """Проверить адрес, сформировать вложения и отправить письмо."""
        ok = all(
            [
                self.to_field.set_error(validation.validate_emails(self.to.text())),
                self.subject_field.set_error(validation.required(self.subject.text(), "Тақырыпты енгізіңіз")),
            ]
        )
        if not ok:
            return
        recipients = ", ".join(p.strip() for p in self.to.text().replace(";", ",").split(",") if p.strip())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            files = self._attachments()
            self.result = email_service.send_email(recipients, self.subject.text().strip(), self.body.toPlainText(), files)
        except EmailError as error:
            self.status.set_text(f"<b>Қате:</b> {error}")
            self.ctx.log(CAT_EMAIL, "Есепті жіберу сәтсіз", f"{recipients}: {error}")
            return
        except OSError as error:
            self.status.set_text(f"<b>Қате:</b> қосымша файлды жасау мүмкін болмады ({error})")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.ctx.log(CAT_EMAIL, "Есеп поштаға жіберілді", f"{self.report.title} → {recipients}")
        self.accept()

    def _attachments(self) -> list[Path]:
        """Сохранить отчёт во временные файлы выбранных форматов."""
        config.EXPORT_TMP_DIR.mkdir(parents=True, exist_ok=True)
        stem = report_file_stem(self.report.title)
        files = []
        for kind in self.format.currentData():
            path = config.EXPORT_TMP_DIR / f"{stem}.{kind}"
            r = self.report
            export_service.export_table(path, r.title, r.headers, r.rows, r.conclusion)
            files.append(path)
        return files


__all__ = ["SendReportDialog", "report_file_stem"]
