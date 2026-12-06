"""Репозиторий курьеров и транспорта."""

from __future__ import annotations

from app import utils
from app.db.connection import Database, like_pattern
from app.models import Courier, Vehicle, from_row

_SELECT = """
    SELECT c.*, ci.name AS city_name,
           COALESCE(v.model, '') AS vehicle_model,
           COALESCE(v.plate_number, '') AS plate_number,
           COALESCE(v.capacity_kg, 0) AS capacity_kg,
           COALESCE(v.fuel_l_per_100km, 0) AS fuel_l_per_100km,
           (SELECT COUNT(*) FROM orders o
             WHERE o.courier_id = c.id AND date(o.created_at) = :today) AS today_orders,
           (SELECT COALESCE(SUM(o.weight_kg), 0) FROM orders o
             WHERE o.courier_id = c.id
               AND o.status IN ('Жаңа', 'Жолда', 'Кешіктірілді')) AS active_weight,
           (SELECT COUNT(*) FROM orders o
             WHERE o.courier_id = c.id AND date(o.created_at) >= :month) AS month_orders,
           (SELECT COALESCE(100.0 * SUM(date(o.delivered_at) <= o.planned_date) / COUNT(*), 0)
              FROM orders o
             WHERE o.courier_id = c.id AND o.status = 'Жеткізілді') AS on_time_pct
    FROM couriers c
    JOIN cities ci ON ci.id = c.city_id
    LEFT JOIN vehicles v ON v.id = c.vehicle_id
"""


class CourierRepository:
    """CRUD и поиск курьеров, справочник транспорта."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _params() -> dict[str, str]:
        """Параметры периодов для показателей загрузки."""
        return {"today": utils.today_iso(), "month": utils.month_start_iso()}

    @staticmethod
    def _where(text: str, city_id: int | None, status: str | None) -> tuple[str, dict]:
        """Собрать условие WHERE для поиска."""
        clauses: list[str] = []
        params: dict = {}
        if text.strip():
            clauses.append(
                "(kz_lower(c.full_name) LIKE :text OR kz_lower(c.phone) LIKE :text "
                "OR kz_lower(COALESCE(v.plate_number, '')) LIKE :text "
                "OR kz_lower(COALESCE(v.model, '')) LIKE :text)"
            )
            params["text"] = like_pattern(text)
        if city_id:
            clauses.append("c.city_id = :city")
            params["city"] = city_id
        if status:
            clauses.append("c.status = :status")
            params["status"] = status
        return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params

    def search(
        self, text: str = "", city_id: int | None = None, status: str | None = None, limit: int = -1, offset: int = 0
    ) -> list[Courier]:
        """Найти курьеров: сначала самые загруженные за сегодня."""
        where, params = self._where(text, city_id, status)
        params |= self._params() | {"limit": limit, "offset": offset}
        sql = f"{_SELECT}{where} ORDER BY today_orders DESC, c.id LIMIT :limit OFFSET :offset"
        return [from_row(Courier, r) for r in self.db.query(sql, params)]

    def count(self, text: str = "", city_id: int | None = None, status: str | None = None) -> int:
        """Количество найденных курьеров."""
        where, params = self._where(text, city_id, status)
        sql = f"""SELECT COUNT(*) FROM couriers c
                  LEFT JOIN vehicles v ON v.id = c.vehicle_id{where}"""
        return int(self.db.scalar(sql, params))

    def get(self, courier_id: int) -> Courier | None:
        """Курьер по идентификатору."""
        row = self.db.query_one(f"{_SELECT} WHERE c.id = :id", self._params() | {"id": courier_id})
        return from_row(Courier, row) if row else None

    def available(self) -> list[Courier]:
        """Курьеры, которым можно назначить заказ."""
        sql = f"{_SELECT} WHERE c.status IN ('Бос', 'Жолда') AND c.vehicle_id IS NOT NULL"
        return [from_row(Courier, r) for r in self.db.query(sql, self._params())]

    def active_order_count(self, courier_id: int) -> int:
        """Сколько незавершённых заказов у курьера."""
        return int(
            self.db.scalar(
                "SELECT COUNT(*) FROM orders WHERE courier_id = ? AND status IN ('Жаңа', 'Жолда', 'Кешіктірілді')",
                (courier_id,),
            )
        )

    def create(self, courier: Courier) -> int:
        """Добавить курьера и вернуть его id."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO couriers
                   (full_name, phone, city_id, vehicle_id, license_category, hired_at, status, rating)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    courier.full_name,
                    courier.phone,
                    courier.city_id,
                    courier.vehicle_id,
                    courier.license_category,
                    courier.hired_at,
                    courier.status,
                    courier.rating,
                ),
            )
            return int(cur.lastrowid)

    def update(self, courier: Courier) -> None:
        """Сохранить изменения курьера."""
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE couriers SET full_name=?, phone=?, city_id=?, vehicle_id=?,
                   license_category=?, hired_at=?, status=?, rating=? WHERE id=?""",
                (
                    courier.full_name,
                    courier.phone,
                    courier.city_id,
                    courier.vehicle_id,
                    courier.license_category,
                    courier.hired_at,
                    courier.status,
                    courier.rating,
                    courier.id,
                ),
            )

    def delete(self, courier_id: int) -> None:
        """Удалить курьера (в заказах courier_id станет NULL)."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM couriers WHERE id=?", (courier_id,))

    # --- Транспорт ------------------------------------------------------
    def vehicles(self) -> list[Vehicle]:
        """Весь транспорт."""
        rows = self.db.query("SELECT * FROM vehicles ORDER BY model, plate_number")
        return [from_row(Vehicle, r) for r in rows]

    def get_vehicle(self, vehicle_id: int) -> Vehicle | None:
        """Транспорт по идентификатору."""
        row = self.db.query_one("SELECT * FROM vehicles WHERE id=?", (vehicle_id,))
        return from_row(Vehicle, row) if row else None

    def plate_exists(self, plate: str, exclude_id: int | None = None) -> bool:
        """Проверить уникальность госномера."""
        return bool(
            self.db.scalar(
                "SELECT COUNT(*) FROM vehicles WHERE plate_number = ? AND id IS NOT ?",
                (plate, exclude_id),
            )
        )

    def create_vehicle(self, vehicle: Vehicle) -> int:
        """Добавить транспорт и вернуть его id."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO vehicles (model, plate_number, capacity_kg, fuel_l_per_100km)
                   VALUES (?, ?, ?, ?)""",
                (vehicle.model, vehicle.plate_number, vehicle.capacity_kg, vehicle.fuel_l_per_100km),
            )
            return int(cur.lastrowid)

    def update_vehicle(self, vehicle: Vehicle) -> None:
        """Сохранить изменения транспорта."""
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE vehicles SET model=?, plate_number=?, capacity_kg=?, fuel_l_per_100km=? WHERE id=?",
                (vehicle.model, vehicle.plate_number, vehicle.capacity_kg, vehicle.fuel_l_per_100km, vehicle.id),
            )
