"""Добавление и редактирование расхода."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QGridLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import Expense
from app.services import validation
from app.ui.widgets.base import button, vbox
from app.ui.widgets.form import Field, combo, date_edit, from_qdate, line_edit, select_value, to_qdate
from app.ui.widgets.modal import ModalDialog

NONE_ID = 0


class ExpenseDialog(ModalDialog):
    """Форма записи журнала расходов."""

    def __init__(self, parent: QWidget | None, ctx: AppContext, expense: Expense | None = None) -> None:
        super().__init__(parent, 620)
        self.ctx = ctx
        self.expense = expense
        self.add_header("Шығынды өңдеу" if expense else "Шығын қосу", "Шығын деректерін толтырыңыз", "wallet")
        self.date = date_edit(date.today())
        self.category = combo([(r["name"], r["id"]) for r in ctx.expenses.categories()])
        self.vehicle = combo(
            [("—", NONE_ID)] + [(f"{v.plate_number} · {v.model}", v.id) for v in ctx.couriers.vehicles()]
        )
        self.courier = combo([("—", NONE_ID)] + [(c.full_name, c.id) for c in ctx.couriers.search()])
        self.amount = line_edit("0", "dollar")
        self.status = combo([(s, s) for s in config.EXPENSE_STATUSES])
        self.note = line_edit("Ескертпе")
        self.amount_field = Field("Сомасы (₸)", self.amount, True)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.addWidget(Field("Күні", self.date), 0, 0)
        grid.addWidget(Field("Санат", self.category), 0, 1)
        grid.addWidget(Field("Көлік", self.vehicle), 1, 0)
        grid.addWidget(Field("Курьер", self.courier), 1, 1)
        grid.addWidget(self.amount_field, 2, 0)
        grid.addWidget(Field("Мәртебе", self.status), 2, 1)
        grid.addWidget(Field("Ескертпе", self.note), 3, 0, 1, 2)
        self.content.addLayout(vbox(grid, margins=(24, 16, 24, 18)))
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        save = button("Сақтау", "primary", "check")
        save.clicked.connect(self.save)
        self.add_footer(cancel, save)
        self.amount.textChanged.connect(self._validate)
        if expense:
            self._load(expense)

    def _load(self, e: Expense) -> None:
        self.date.setDate(to_qdate(date.fromisoformat(e.expense_date)))
        select_value(self.category, e.category_id)
        select_value(self.vehicle, e.vehicle_id or NONE_ID)
        select_value(self.courier, e.courier_id or NONE_ID)
        self.amount.setText(utils.fmt_int(e.amount))
        select_value(self.status, e.status)
        self.note.setText(e.note)

    def _validate(self) -> bool:
        return self.amount_field.set_error(validation.validate_amount(self.amount.text()))

    def save(self) -> None:
        """Сохранить расход."""
        if not self._validate():
            return
        item = self.expense or Expense()
        item.expense_date = from_qdate(self.date.date()).isoformat()
        item.category_id = self.category.currentData()
        item.vehicle_id = self.vehicle.currentData() or None
        item.courier_id = self.courier.currentData() or None
        item.amount = validation.parse_number(self.amount.text())
        item.status = self.status.currentData()
        item.note = self.note.text().strip()
        try:
            if item.id:
                self.ctx.expenses.update(item)
            else:
                self.ctx.expenses.create(item)
        except DatabaseError as error:
            self.amount_field.set_error(str(error))
            return
        self.accept()
