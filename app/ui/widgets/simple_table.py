"""Простая таблица только для чтения (промежуточные расчёты, отчёты)."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from app import utils


def read_only_table() -> QTableWidget:
    """Создать таблицу без редактирования."""
    table = QTableWidget()
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.verticalHeader().hide()
    table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return table


def _text(value) -> str:
    """Показать число в формате интерфейса: 8 500 или 12,5."""
    if isinstance(value, float):
        return utils.fmt_int(value) if value.is_integer() else utils.fmt_float(value, 1)
    return str(value)


def fill(
    table: QTableWidget,
    headers: Sequence[str],
    rows: Sequence[Sequence],
    highlight_row: int | None = None,
    stretch_first: bool = True,
) -> None:
    """Заполнить таблицу; highlight_row подсвечивает лучшую строку."""
    table.clear()
    table.setColumnCount(len(headers))
    table.setRowCount(len(rows))
    table.setHorizontalHeaderLabels([str(h) for h in headers])
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem(_text(value))
            if r == highlight_row:
                item.setBackground(QColor("#EFF5FF"))
            table.setItem(r, c, item)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    if stretch_first and len(headers) > 2:
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
