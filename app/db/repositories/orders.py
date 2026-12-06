"""Репозиторий заказов: поиск, CRUD и история статусов."""

from __future__ import annotations

from app import config, utils
from app.db.connection import Database, like_pattern
from app.models import Order, OrderFilters, StatusEvent, from_row

_SELECT = """
    SELECT o.*, cf.name AS city_from_name, ct.name AS city_to_name,
           COALESCE(c.full_name, '') AS courier_name, t.name AS tariff_name
    FROM orders o
    JOIN cities cf ON cf.id = o.city_from
    JOIN cities ct ON ct.id = o.city_to
    JOIN tariffs t ON t.id = o.tariff_id
    LEFT JOIN couriers c ON c.id = o.courier_id
"""

SORT_COLUMNS = {
    "code": "o.id",
    "client": "o.client_name",
    "weight": "o.weight_kg",
    "price": "o.price",
    "courier": "courier_name",
    "status": "o.status",
    "date": "o.created_at",
}
_PHONE_DIGITS_SQL = "replace(replace(replace(replace(o.phone,' ',''),'(',''),')',''),'-','')"
CODE_PREFIX = "ТП-"
FIRST_CODE = 1041

EVENT_CREATED = "Тапсырыс қабылданды"
EVENT_ASSIGNED = "Курьерге тағайындалды"


def status_event_text(status: str, order: Order) -> str:
    """Подпись события смены статуса для таймлайна."""
    if status == config.ORDER_ON_WAY:
        return f"Жолда — {order.city_to_name} бағыты" if order.city_to_name else "Жолда"
    return status


class OrderRepository:
    """Доступ к таблицам orders и order_status_history."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _where(filters: OrderFilters, with_status: bool = True) -> tuple[str, dict]:
        """Построить WHERE из фильтров (только параметризованные значения)."""
        clauses: list[str] = []
        params: dict = {}
        if filters.text.strip():
            parts = [
                f"kz_lower({col}) LIKE :text"
                for col in (
                    "o.code",
                    "o.client_name",
                    "o.phone",
                    "o.address",
                    "cf.name",
                    "ct.name",
                    "COALESCE(c.full_name, '')",
                )
            ]
            params["text"] = like_pattern(filters.text)
            digits = utils.phone_digits(filters.text)
            if len(digits) >= 3:
                parts.append(f"{_PHONE_DIGITS_SQL} LIKE :digits")
                params["digits"] = f"%{digits}%"
            clauses.append(f"({' OR '.join(parts)})")
        if filters.city_id:
            clauses.append("(o.city_from = :city OR o.city_to = :city)")
            params["city"] = filters.city_id
        if with_status and filters.status:
            clauses.append("o.status = :status")
            params["status"] = filters.status
        if filters.date_from:
            clauses.append("date(o.created_at) >= :dfrom")
            params["dfrom"] = filters.date_from
        if filters.date_to:
            clauses.append("date(o.created_at) <= :dto")
            params["dto"] = filters.date_to
        if filters.courier_id:
            clauses.append("o.courier_id = :courier")
            params["courier"] = filters.courier_id
        return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params

    def search(
        self,
        filters: OrderFilters | None = None,
        limit: int = -1,
        offset: int = 0,
        sort: str = "code",
        descending: bool = False,
    ) -> list[Order]:
        """Найти заказы с учётом фильтров, сортировки и страницы."""
        filters = filters or OrderFilters()
        where, params = self._where(filters)
        column = SORT_COLUMNS.get(sort, "o.id")
        direction = "DESC" if descending else "ASC"
        sql = f"{_SELECT}{where} ORDER BY {column} {direction}, o.id LIMIT :limit OFFSET :offset"
        rows = self.db.query(sql, params | {"limit": limit, "offset": offset})
        return [from_row(Order, r) for r in rows]

    def count(self, filters: OrderFilters | None = None) -> int:
        """Количество заказов по фильтрам."""
        where, params = self._where(filters or OrderFilters())
        sql = f"SELECT COUNT(*) FROM ({_SELECT}{where})"
        return int(self.db.scalar(sql, params))

    def status_counts(self, filters: OrderFilters | None = None) -> dict[str, int]:
        """Счётчики для вкладок: количество по статусам без учёта статуса-фильтра."""
        where, params = self._where(filters or OrderFilters(), with_status=False)
        sql = f"SELECT status, COUNT(*) AS n FROM ({_SELECT}{where}) GROUP BY status"
        return {r["status"]: r["n"] for r in self.db.query(sql, params)}

    def get(self, order_id: int) -> Order | None:
        """Заказ по идентификатору."""
        row = self.db.query_one(f"{_SELECT} WHERE o.id = ?", (order_id,))
        return from_row(Order, row) if row else None

    def get_by_code(self, code: str) -> Order | None:
        """Заказ по коду ТП-XXXX."""
        row = self.db.query_one(f"{_SELECT} WHERE o.code = ?", (code,))
        return from_row(Order, row) if row else None

    def active(self, limit: int = -1) -> list[Order]:
        """Незавершённые заказы, начиная с ближайшего плана."""
        statuses = ",".join(f"'{s}'" for s in config.ORDER_ACTIVE_STATUSES)
        sql = f"{_SELECT} WHERE o.status IN ({statuses}) ORDER BY o.planned_date, o.id LIMIT ?"
        return [from_row(Order, r) for r in self.db.query(sql, (limit,))]

    def next_code(self) -> str:
        """Следующий свободный код заказа."""
        last = self.db.scalar("SELECT MAX(CAST(substr(code, 4) AS INTEGER)) FROM orders", default=FIRST_CODE - 1)
        return f"{CODE_PREFIX}{int(last) + 1}"

    def create(self, order: Order, actor: str) -> Order:
        """Создать заказ и первую запись истории (в одной транзакции)."""
        order.code = order.code or self.next_code()
        order.created_at = order.created_at or utils.now_str()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO orders (code, client_name, phone, city_from, city_to, address,
                       weight_kg, price, courier_id, tariff_id, status, payment_method, note,
                       planned_date, created_at, delivered_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    order.code,
                    order.client_name,
                    order.phone,
                    order.city_from,
                    order.city_to,
                    order.address,
                    order.weight_kg,
                    order.price,
                    order.courier_id,
                    order.tariff_id,
                    order.status,
                    order.payment_method,
                    order.note,
                    order.planned_date,
                    order.created_at,
                    order.delivered_at,
                ),
            )
            order.id = int(cur.lastrowid)
            self._log(conn, order.id, order.status, actor, EVENT_CREATED, order.created_at)
            if order.courier_id:
                self._log(conn, order.id, order.status, actor, EVENT_ASSIGNED)
        return order

    def update(self, order: Order, actor: str) -> None:
        """Сохранить изменения; смена статуса или курьера пишется в историю."""
        old = self.get(order.id)
        if old is None:
            raise ValueError(f"Заказ {order.id} не найден")
        if order.status == config.ORDER_DELIVERED and old.status != config.ORDER_DELIVERED:
            order.delivered_at = utils.now_str()
        elif order.status != config.ORDER_DELIVERED:
            order.delivered_at = None
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE orders SET client_name=?, phone=?, city_from=?, city_to=?, address=?,
                       weight_kg=?, price=?, courier_id=?, tariff_id=?, status=?,
                       payment_method=?, note=?, planned_date=?, delivered_at=?
                   WHERE id=?""",
                (
                    order.client_name,
                    order.phone,
                    order.city_from,
                    order.city_to,
                    order.address,
                    order.weight_kg,
                    order.price,
                    order.courier_id,
                    order.tariff_id,
                    order.status,
                    order.payment_method,
                    order.note,
                    order.planned_date,
                    order.delivered_at,
                    order.id,
                ),
            )
            if order.courier_id != old.courier_id and order.courier_id:
                self._log(conn, order.id, order.status, actor, EVENT_ASSIGNED)
            if order.status != old.status:
                order.city_to_name = order.city_to_name or old.city_to_name
                self._log(conn, order.id, order.status, actor, status_event_text(order.status, order))

    def assign_courier(self, order_id: int, courier_id: int, actor: str) -> None:
        """Назначить курьера заказу и отметить это в истории."""
        order = self.get(order_id)
        if order is None:
            raise ValueError(f"Заказ {order_id} не найден")
        with self.db.transaction() as conn:
            conn.execute("UPDATE orders SET courier_id=? WHERE id=?", (courier_id, order_id))
            self._log(conn, order_id, order.status, actor, EVENT_ASSIGNED)

    def delete(self, order_id: int) -> None:
        """Удалить заказ (история удаляется каскадно)."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM orders WHERE id=?", (order_id,))

    def delete_many(self, order_ids: list[int]) -> None:
        """Удалить несколько заказов в одной транзакции."""
        with self.db.transaction() as conn:
            conn.executemany("DELETE FROM orders WHERE id=?", [(i,) for i in order_ids])

    def history(self, order_id: int) -> list[StatusEvent]:
        """История статусов заказа в хронологическом порядке."""
        rows = self.db.query(
            "SELECT * FROM order_status_history WHERE order_id=? ORDER BY changed_at, id",
            (order_id,),
        )
        return [from_row(StatusEvent, r) for r in rows]

    @staticmethod
    def _log(conn, order_id: int, status: str, actor: str, comment: str, at: str | None = None) -> None:
        """Добавить запись в историю статусов."""
        conn.execute(
            """INSERT INTO order_status_history (order_id, status, changed_at, changed_by, comment)
               VALUES (?, ?, ?, ?, ?)""",
            (order_id, status, at or utils.now_str(), actor, comment),
        )
