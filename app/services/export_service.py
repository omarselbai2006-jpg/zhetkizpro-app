"""Экспорт табличных результатов в Excel и PDF."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app import config

logger = logging.getLogger(__name__)
MAX_COLUMN_WIDTH = 42
MIN_COLUMN_WIDTH = 10
PDF_RESOLUTION = 120
PDF_MARGIN_MM = 12


def export_excel(path: str | Path, title: str, headers: Sequence[str], rows: Sequence[Sequence]) -> None:
    """Сохранить таблицу в файл .xlsx с оформленным заголовком."""
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append(list(headers))
    fill = PatternFill("solid", fgColor=config.COLORS["primary"].lstrip("#"))
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        sheet.append(list(row))
    for index, header in enumerate(headers, start=1):
        values = [str(header)] + [str(r[index - 1]) for r in rows]
        width = min(MAX_COLUMN_WIDTH, max(MIN_COLUMN_WIDTH, max(map(len, values)) + 2))
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    book.save(path)
    logger.info("Экспорт Excel: %s (%d строк)", path, len(rows))


def table_html(title: str, headers: Sequence[str], rows: Sequence[Sequence], conclusion: str = "") -> str:
    """Сформировать HTML отчёта (используется для PDF и предпросмотра)."""
    head = "".join(f'<th bgcolor="#2563EB"><font color="white">{escape(str(h))}</font></th>' for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
    note = f"<p><b>Қорытынды:</b> {escape(conclusion)}</p>" if conclusion else ""
    stamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    return (
        f"<h2>{escape(title)}</h2><p>{config.APP_NAME} · {stamp}</p>{note}"
        f'<table border="1" cellspacing="0" cellpadding="4" width="100%"><tr>{head}</tr>{body}</table>'
    )


def export_pdf(
    path: str | Path, title: str, headers: Sequence[str], rows: Sequence[Sequence], conclusion: str = ""
) -> None:
    """Сохранить таблицу в PDF средствами Qt (QPdfWriter + QTextDocument)."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument

    writer = QPdfWriter(str(path))
    writer.setResolution(PDF_RESOLUTION)
    writer.setPageLayout(
        QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Landscape,
            QMarginsF(PDF_MARGIN_MM, PDF_MARGIN_MM, PDF_MARGIN_MM, PDF_MARGIN_MM),
        )
    )
    document = QTextDocument()
    document.setDefaultFont(QFont("Segoe UI", 9))
    document.setHtml(table_html(title, headers, rows, conclusion))
    area = writer.pageLayout().paintRectPixels(writer.resolution())
    document.setPageSize(QSizeF(area.width(), area.height()))
    document.print_(writer)
    logger.info("Экспорт PDF: %s (%d строк)", path, len(rows))


def export_table(
    path: str | Path, title: str, headers: Sequence[str], rows: Sequence[Sequence], conclusion: str = ""
) -> None:
    """Выбрать формат по расширению файла."""
    if str(path).lower().endswith(".pdf"):
        export_pdf(path, title, headers, rows, conclusion)
    else:
        export_excel(path, title, headers, rows)
