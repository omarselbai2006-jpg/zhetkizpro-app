"""Репозиторий расходов."""

from __future__ import annotations

import sqlite3

from app.db.connection import Database, like_pattern
from app.models import Expense, from_row

_SELECT = """
    SELECT e.*, ec.name AS category_name,
           COALESCE(v.plate_number || ' · ' || v.model, '—') AS vehicle_label,
           COALESCE(c.full_name, '—') AS courier_name
    FROM expenses e
    JOIN expense_categories ec ON ec.id = e.category_id
    LEFT JOIN vehicles v ON v.id = e.vehicle_id
    LEFT JOIN couriers c ON c.id = e.courier_id
"""
CODE_PREFIX = "ШЫ-"


class ExpenseRepository:
    """CRUD, поиск и агрегаты по расходам."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def categories(self) -> list[sqlite3.Row]:
        """Справочник категорий."""
        return self.db.query("SELECT id, name FROM expense_categories ORDER BY id")

    @staticmethod
    def _where(
        text: str, category_id: int | None, status: str | None, date_from: str | None, date_to: str | None
    ) -> tuple[str, dict]:
        """Собрать WHERE для поиска расходов."""
        clauses: list[str] = []
        params: dict = {}
        if text.strip():
            clauses.append(
                """(kz_lower(e.code) LIKE :t OR kz_lower(ec.name) LIKE :t
                    OR kz_lower(COALESCE(v.plate_number, '')) LIKE :t
                    OR kz_lower(COALESCE(v.model, '')) LIKE :t
                    OR kz_lower(COALESCE(c.full_name, '')) LIKE :t)"""
            )
            params["t"] = like_pattern(text)
        if category_id:
            clauses.append("e.category_id = :cat")
            params["cat"] = category_id
        if status:
            clauses.append("e.status = :status")
            params["status"] = status
        if date_from:
            clauses.append("e.expense_date >= :dfrom")
            params["dfrom"] = date_from
        if date_to:
            clauses.append("e.expense_date <= :dto")
            params["dto"] = date_to
        return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params

    def search(
        self,
        text: str = "",
        category_id: int | None = None,
        status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = -1,
        offset: int = 0,
    ) -> list[Expense]:
        """Найти расходы, новые — первыми."""
        where, params = self._where(text, category_id, status, date_from, date_to)
        sql = f"{_SELECT}{where} ORDER BY e.expense_date DESC, e.id DESC LIMIT :l OFFSET :o"
        return [from_row(Expense, r) for r in self.db.query(sql, params | {"l": limit, "o": offset})]

    def count(
        self,
        text: str = "",
        category_id: int | None = None,
        status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> int:
        """Количество найденных расходов."""
        where, params = self._where(text, category_id, status, date_from, date_to)
        return int(self.db.scalar(f"SELECT COUNT(*) FROM ({_SELECT}{where})", params))

    def get(self, expense_id: int) -> Expense | None:
        """Расход по идентификатору."""
        row = self.db.query_one(f"{_SELECT} WHERE e.id = ?", (expense_id,))
        return from_row(Expense, row) if row else None

    def next_code(self) -> str:
        """Следующий код расхода."""
        last = self.db.scalar("SELECT MAX(CAST(substr(code, 4) AS INTEGER)) FROM expenses", default=0)
        return f"{CODE_PREFIX}{int(last) + 1:04d}"

    def create(self, expense: Expense) -> int:
        """Добавить расход."""
        expense.code = expense.code or self.next_code()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO expenses (code, expense_date, category_id, vehicle_id, courier_id,
                       amount, status, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    expense.code,
                    expense.expense_date,
                    expense.category_id,
                    expense.vehicle_id,
                    expense.courier_id,
                    expense.amount,
                    expense.status,
                    expense.note,
                ),
            )
            expense.id = int(cur.lastrowid)
        return expense.id

    def update(self, expense: Expense) -> None:
        """Сохранить изменения расхода."""
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE expenses SET expense_date=?, category_id=?, vehicle_id=?, courier_id=?,
                       amount=?, status=?, note=? WHERE id=?""",
                (
                    expense.expense_date,
                    expense.category_id,
                    expense.vehicle_id,
                    expense.courier_id,
                    expense.amount,
                    expense.status,
                    expense.note,
                    expense.id,
                ),
            )

    def delete(self, expense_id: int) -> None:
        """Удалить расход."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM expenses WHERE id=?", (expense_id,))

    def month_total(self, start: str, end: str, category: str | None = None) -> float:
        """Сумма за период [start, end), при необходимости по одной категории."""
        sql = """SELECT COALESCE(SUM(e.amount), 0) FROM expenses e
                 JOIN expense_categories ec ON ec.id = e.category_id
                 WHERE e.expense_date >= ? AND e.expense_date < ?"""
        params: list = [start, end]
        if category:
            sql += " AND ec.name = ?"
            params.append(category)
        return float(self.db.scalar(sql, params))

    def month_count(self, start: str, end: str, category: str) -> int:
        """Количество расходов категории за период."""
        return int(
            self.db.scalar(
                """SELECT COUNT(*) FROM expenses e JOIN expense_categories ec ON ec.id = e.category_id
               WHERE e.expense_date >= ? AND e.expense_date < ? AND ec.name = ?""",
                (start, end, category),
            )
        )

    def by_category(self, start: str, end: str) -> list[sqlite3.Row]:
        """Суммы по категориям за период, по убыванию."""
        return self.db.query(
            """SELECT ec.name, SUM(e.amount) AS total FROM expenses e
               JOIN expense_categories ec ON ec.id = e.category_id
               WHERE e.expense_date >= ? AND e.expense_date < ?
               GROUP BY ec.id ORDER BY total DESC""",
            (start, end),
        )

    def monthly_series(self) -> list[sqlite3.Row]:
        """Суммы по всем календарным месяцам."""
        return self.db.query(
            """SELECT substr(expense_date, 1, 7) AS month, SUM(amount) AS total
               FROM expenses GROUP BY month ORDER BY month"""
        )
