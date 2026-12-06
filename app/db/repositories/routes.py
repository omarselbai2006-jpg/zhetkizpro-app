"""Репозиторий маршрутов и их остановок."""

from __future__ import annotations

from app import config, utils
from app.db.connection import Database, like_pattern
from app.models import Route, RouteStop, from_row

_SELECT = """
    SELECT r.*, COALESCE(c.full_name, '') AS courier_name
    FROM routes r LEFT JOIN couriers c ON c.id = r.courier_id
"""
CODE_PREFIX = "М-"


class RouteRepository:
    """CRUD маршрутов; остановки сохраняются вместе с маршрутом."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def _stops(self, route_id: int) -> list[RouteStop]:
        """Остановки маршрута по порядку."""
        rows = self.db.query(
            """SELECT s.*, c.name AS city_name, c.lat, c.lon
               FROM route_stops s JOIN cities c ON c.id = s.city_id
               WHERE s.route_id = ? ORDER BY s.stop_order""",
            (route_id,),
        )
        return [from_row(RouteStop, r) for r in rows]

    def search(self, text: str = "", only_active: bool = False) -> list[Route]:
        """Найти маршруты по коду, курьеру или городу остановки."""
        clauses: list[str] = []
        params: dict = {}
        if text.strip():
            clauses.append(
                """(kz_lower(r.code) LIKE :t OR kz_lower(COALESCE(c.full_name, '')) LIKE :t
                    OR r.id IN (SELECT s.route_id FROM route_stops s JOIN cities ci ON ci.id = s.city_id
                                WHERE kz_lower(ci.name) LIKE :t))"""
            )
            params["t"] = like_pattern(text)
        if only_active:
            clauses.append("r.status <> :done")
            params["done"] = config.ROUTE_DONE
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        order = " ORDER BY CAST(substr(r.code, 3) AS INTEGER)"
        routes = [from_row(Route, r) for r in self.db.query(_SELECT + where + order, params)]
        for route in routes:
            route.stops = self._stops(route.id)
        return routes

    def get(self, route_id: int) -> Route | None:
        """Маршрут с остановками."""
        row = self.db.query_one(f"{_SELECT} WHERE r.id = ?", (route_id,))
        if row is None:
            return None
        route = from_row(Route, row)
        route.stops = self._stops(route_id)
        return route

    def current_for_courier(self, courier_id: int) -> Route | None:
        """Текущий (незавершённый) маршрут курьера."""
        row = self.db.query_one(
            f"{_SELECT} WHERE r.courier_id = ? AND r.status <> ? ORDER BY r.id LIMIT 1",
            (courier_id, config.ROUTE_DONE),
        )
        if row is None:
            return None
        route = from_row(Route, row)
        route.stops = self._stops(route.id)
        return route

    def next_code(self) -> str:
        """Следующий код маршрута."""
        last = self.db.scalar("SELECT MAX(CAST(substr(code, 3) AS INTEGER)) FROM routes", default=0)
        return f"{CODE_PREFIX}{int(last) + 1:02d}"

    def create(self, route: Route) -> int:
        """Добавить маршрут с остановками."""
        route.code = route.code or self.next_code()
        route.created_at = route.created_at or utils.now_str()
        route.updated_at = route.created_at
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO routes (code, courier_id, status, distance_km, duration_min,
                       fuel_liters, fuel_cost, road_fee, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    route.code,
                    route.courier_id,
                    route.status,
                    route.distance_km,
                    route.duration_min,
                    route.fuel_liters,
                    route.fuel_cost,
                    route.road_fee,
                    route.created_at,
                    route.updated_at,
                ),
            )
            route.id = int(cur.lastrowid)
            self._write_stops(conn, route)
        return route.id

    def update(self, route: Route) -> None:
        """Сохранить маршрут и полностью заменить список остановок."""
        route.updated_at = utils.now_str()
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE routes SET courier_id=?, status=?, distance_km=?, duration_min=?,
                       fuel_liters=?, fuel_cost=?, road_fee=?, updated_at=? WHERE id=?""",
                (
                    route.courier_id,
                    route.status,
                    route.distance_km,
                    route.duration_min,
                    route.fuel_liters,
                    route.fuel_cost,
                    route.road_fee,
                    route.updated_at,
                    route.id,
                ),
            )
            conn.execute("DELETE FROM route_stops WHERE route_id=?", (route.id,))
            self._write_stops(conn, route)

    def delete(self, route_id: int) -> None:
        """Удалить маршрут (остановки удаляются каскадно)."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM routes WHERE id=?", (route_id,))

    @staticmethod
    def _write_stops(conn, route: Route) -> None:
        """Записать остановки, пронумеровав их заново."""
        conn.executemany(
            """INSERT INTO route_stops (route_id, stop_order, city_id, title, address, orders_count,
                   note, planned_time, is_passed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (route.id, index, s.city_id, s.title, s.address, s.orders_count, s.note, s.planned_time, s.is_passed)
                for index, s in enumerate(route.stops, start=1)
            ],
        )
