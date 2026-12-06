"""Аналитические SQL-запросы для панели управления и отчётов."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from app import config, utils
from app.db.connection import Database


class StatsRepository:
    """Все показатели считаются запросами к БД, ничего не захардкожено."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def _orders_on(self, day: str) -> int:
        """Количество заказов, созданных в указанный день."""
        return int(self.db.scalar("SELECT COUNT(*) FROM orders WHERE date(created_at)=?", (day,)))

    def today_orders(self) -> dict:
        """KPI «Бүгінгі тапсырыстар»: всего, разбивка и сравнение со вчера."""
        today = utils.today_iso()
        yesterday = utils.days_ago(1)
        rows = self.db.query(
            "SELECT status, COUNT(*) AS n FROM orders WHERE date(created_at)=? GROUP BY status",
            (today,),
        )
        by_status = {r["status"]: r["n"] for r in rows}
        total = sum(by_status.values())
        previous = self._orders_on(yesterday)
        return {
            "total": total,
            "delivered": by_status.get(config.ORDER_DELIVERED, 0),
            "on_way": by_status.get(config.ORDER_ON_WAY, 0),
            "change_pct": utils.pct_change(total, previous),
        }

    def _delivered_km(self, start: str, end: str) -> float:
        """Суммарный пробег доставленных заказов за период, км."""
        return float(
            self.db.scalar(
                """SELECT COALESCE(SUM(d.distance_km), 0)
               FROM orders o JOIN city_distances d
                 ON d.city_from = MIN(o.city_from, o.city_to) AND d.city_to = MAX(o.city_from, o.city_to)
               WHERE o.status = 'Жеткізілді' AND date(o.delivered_at) >= ? AND date(o.delivered_at) < ?""",
                (start, end),
            )
        )

    def _expense_total(self, start: str, end: str, category: str | None = None) -> float:
        """Сумма расходов за период [start, end)."""
        sql = """SELECT COALESCE(SUM(e.amount), 0) FROM expenses e
                 JOIN expense_categories c ON c.id = e.category_id
                 WHERE e.expense_date >= ? AND e.expense_date < ?"""
        params = [start, end]
        if category:
            sql += " AND c.name = ?"
            params.append(category)
        return float(self.db.scalar(sql, params))

    def monthly_expense(self, today: date | None = None) -> dict:
        """KPI «Айлық шығын» и «1 км құны» за последний завершённый месяц."""
        start, end = utils.last_complete_month(today)
        previous_start = utils.shift_months(start, -1)
        s, e = start.isoformat(), end.isoformat()
        ps, pe = previous_start.isoformat(), s
        total = self._expense_total(s, e)
        previous = self._expense_total(ps, pe)
        fuel = self._expense_total(s, e, "Жанармай")
        km = self._delivered_km(s, e)
        previous_km = self._delivered_km(ps, pe)
        cost_km = total / km if km else 0.0
        previous_cost_km = previous / previous_km if previous_km else 0.0
        return {
            "total": total,
            "change_pct": utils.pct_change(total, previous),
            "fuel_share": fuel / total * 100 if total else 0.0,
            "cost_per_km": cost_km,
            "cost_per_km_change": cost_km - previous_cost_km,
            "month": start.month,
        }

    def _on_time(self, start: str, end: str) -> float:
        """Доля доставленных вовремя за период, %."""
        row = self.db.query_one(
            """SELECT COUNT(*) AS n, SUM(date(delivered_at) <= planned_date) AS ok FROM orders
               WHERE status='Жеткізілді' AND date(delivered_at) >= ? AND date(delivered_at) < ?""",
            (start, end),
        )
        return 100.0 * (row["ok"] or 0) / row["n"] if row["n"] else 0.0

    def on_time(self) -> dict:
        """KPI «Уақытында жеткізу»: 30 дней против предыдущих 30."""
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        current = self._on_time(utils.days_ago(30), tomorrow)
        previous = self._on_time(utils.days_ago(60), utils.days_ago(30))
        return {"pct": current, "change": current - previous}

    def late_orders(self) -> dict:
        """KPI «Кешіккен тапсырыстар»: сейчас, изменение и средняя задержка."""
        count = int(self.db.scalar("SELECT COUNT(*) FROM orders WHERE status='Кешіктірілді'"))

        def entered(day: str) -> int:
            return int(
                self.db.scalar(
                    """SELECT COUNT(*) FROM order_status_history
                   WHERE status='Кешіктірілді' AND date(changed_at)=?""",
                    (day,),
                )
            )

        avg_hours = self.db.scalar(
            """SELECT AVG((julianday(delivered_at) - julianday(planned_date, '+1 day')) * 24)
               FROM orders WHERE status='Жеткізілді' AND date(delivered_at) > planned_date
               AND date(delivered_at) >= ?""",
            (utils.days_ago(30),),
            default=0.0,
        )
        return {
            "count": count,
            "change": entered(utils.today_iso()) - entered(utils.days_ago(1)),
            "avg_delay_hours": float(avg_hours),
        }

    def courier_status_counts(self) -> dict[str, int]:
        """Блок «Курьерлер мәртебесі»."""
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM couriers GROUP BY status")
        result = {r["status"]: r["n"] for r in rows}
        result["late"] = int(
            self.db.scalar(
                "SELECT COUNT(DISTINCT courier_id) FROM orders WHERE status='Кешіктірілді' AND courier_id IS NOT NULL"
            )
        )
        result["new_orders"] = self.new_orders_count()
        result["total"] = int(self.db.scalar("SELECT COUNT(*) FROM couriers"))
        return result

    def new_orders_count(self) -> int:
        """Счётчик новых заказов для сайдбара."""
        return int(self.db.scalar("SELECT COUNT(*) FROM orders WHERE status='Жаңа'"))

    def pending_expenses_count(self) -> int:
        """Количество неоплаченных расходов."""
        return int(self.db.scalar("SELECT COUNT(*) FROM expenses WHERE status='Күтуде'"))

    def top_routes(self, limit: int = config.TOP_ROUTES_LIMIT) -> list[dict]:
        """Самые затратные направления: сумма топлива и дорожных сборов."""
        rows = self.db.query(
            """SELECT start_city.name AS city_from, end_city.name AS city_to,
                      SUM(r.fuel_cost + r.road_fee) AS cost, MAX(r.distance_km) AS km
               FROM routes r
               JOIN route_stops s1 ON s1.route_id = r.id AND s1.stop_order = 1
               JOIN route_stops s2 ON s2.route_id = r.id AND s2.stop_order =
                    (SELECT MAX(stop_order) FROM route_stops WHERE route_id = r.id)
               JOIN cities start_city ON start_city.id = s1.city_id
               JOIN cities end_city ON end_city.id = s2.city_id
               GROUP BY s1.city_id, s2.city_id ORDER BY cost DESC LIMIT ?""",
            (limit,),
        )
        return [dict(r) for r in rows]

    def active_city_pairs(self, limit: int = config.MAP_ROUTES_LIMIT) -> list[sqlite3.Row]:
        """Активные направления для карты: число заказов и курьер на каждом."""
        return self.db.query(
            """SELECT o.city_from, o.city_to, COUNT(*) AS n,
                      SUM(o.status='Кешіктірілді') AS late,
                      SUM(o.status='Жолда') AS on_way,
                      SUM(o.status='Жаңа' AND o.courier_id IS NOT NULL) AS loading,
                      MIN(COALESCE(c.full_name, '')) AS courier_name,
                      MIN(COALESCE(v.plate_number, '')) AS plate_number
               FROM orders o
               LEFT JOIN couriers c ON c.id = o.courier_id
               LEFT JOIN vehicles v ON v.id = c.vehicle_id
               WHERE o.status IN ('Жаңа', 'Жолда', 'Кешіктірілді')
               GROUP BY o.city_from, o.city_to
               ORDER BY late DESC, on_way DESC, n DESC LIMIT ?""",
            (limit,),
        )

    # --- Отчёты ---------------------------------------------------------
    def courier_report(self, date_from: str, date_to: str) -> list[sqlite3.Row]:
        """Эффективность курьеров за период."""
        return self.db.query(
            """SELECT c.full_name, ci.name AS city, COUNT(o.id) AS orders,
                      SUM(o.status='Жеткізілді') AS delivered,
                      COALESCE(SUM(o.price), 0) AS revenue,
                      COALESCE(100.0 * SUM(o.status='Жеткізілді' AND date(o.delivered_at) <= o.planned_date)
                               / NULLIF(SUM(o.status='Жеткізілді'), 0), 0) AS on_time,
                      c.rating
               FROM couriers c JOIN cities ci ON ci.id = c.city_id
               LEFT JOIN orders o ON o.courier_id = c.id
                    AND date(o.created_at) BETWEEN ? AND ?
               GROUP BY c.id ORDER BY orders DESC""",
            (date_from, date_to),
        )

    def direction_report(self, date_from: str, date_to: str) -> list[sqlite3.Row]:
        """Направления: количество заказов, выручка, опоздания."""
        return self.db.query(
            """SELECT cf.name || ' → ' || ct.name AS direction, COUNT(*) AS orders,
                      SUM(o.price) AS revenue, AVG(o.weight_kg) AS avg_weight,
                      SUM(o.status='Жеткізілді' AND date(o.delivered_at) > o.planned_date) AS late
               FROM orders o JOIN cities cf ON cf.id = o.city_from JOIN cities ct ON ct.id = o.city_to
               WHERE date(o.created_at) BETWEEN ? AND ?
               GROUP BY o.city_from, o.city_to ORDER BY orders DESC""",
            (date_from, date_to),
        )
