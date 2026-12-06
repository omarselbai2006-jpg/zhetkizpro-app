"""Формирование отчётов для страницы «Есептер»."""

from __future__ import annotations

import json
from dataclasses import dataclass

from app import utils
from app.context import AppContext
from app.models import OrderFilters

REPORT_ORDERS = "Тапсырыстар"
REPORT_COURIERS = "Курьерлер тиімділігі"
REPORT_DIRECTIONS = "Бағыттар"
REPORT_EXPENSES = "Шығындар"
REPORT_DECISIONS = "Шешімдер тарихы"
REPORT_AI = "ЖИ болжамдары журналы"
REPORT_TYPES = (REPORT_ORDERS, REPORT_COURIERS, REPORT_DIRECTIONS, REPORT_EXPENSES, REPORT_DECISIONS, REPORT_AI)


@dataclass(frozen=True)
class Report:
    """Готовый отчёт."""

    title: str
    headers: list[str]
    rows: list[list]
    conclusion: str


def _orders(ctx: AppContext, start: str, end: str) -> Report:
    data = ctx.orders.search(OrderFilters(date_from=start, date_to=end), descending=True)
    rows = [
        [
            o.code,
            o.client_name,
            f"{o.city_from_name} → {o.city_to_name}",
            o.weight_kg,
            o.price,
            o.courier_name,
            o.status,
            utils.fmt_date(o.created_at),
        ]
        for o in data
    ]
    revenue = sum(o.price for o in data)
    done = sum(o.status == "Жеткізілді" for o in data)
    return Report(
        REPORT_ORDERS,
        ["№", "Клиент", "Бағыт", "Салмақ, кг", "Құны, ₸", "Курьер", "Мәртебе", "Күні"],
        rows,
        f"Кезеңде {len(data)} тапсырыс тіркелді, {done} жеткізілді, жалпы құны {utils.fmt_money(revenue)}.",
    )


def _couriers(ctx: AppContext, start: str, end: str) -> Report:
    data = ctx.stats.courier_report(start, end)
    rows = [
        [
            r["full_name"],
            r["city"],
            r["orders"],
            r["delivered"] or 0,
            round(r["revenue"]),
            round(r["on_time"], 1),
            r["rating"],
        ]
        for r in data
    ]
    active = [r for r in data if r["delivered"]]
    best = max(active, key=lambda r: (r["on_time"], r["delivered"]), default=None)
    text = f"Ең жоғары уақтылылық: {best['full_name']} ({best['on_time']:.0f}%)." if best else "Кезеңде жеткізілім жоқ."
    return Report(
        REPORT_COURIERS, ["Курьер", "Қала", "Тапсырыс", "Жеткізілді", "Түсім, ₸", "Уақытында, %", "Рейтинг"], rows, text
    )


def _directions(ctx: AppContext, start: str, end: str) -> Report:
    data = ctx.stats.direction_report(start, end)
    rows = [[r["direction"], r["orders"], round(r["revenue"]), round(r["avg_weight"], 1), r["late"] or 0] for r in data]
    text = (
        f"Ең көп сұранысқа ие бағыт: {data[0]['direction']} ({data[0]['orders']} тапсырыс)."
        if data
        else "Деректер жоқ."
    )
    return Report(REPORT_DIRECTIONS, ["Бағыт", "Тапсырыс", "Түсім, ₸", "Орт. салмақ, кг", "Кешіккен"], rows, text)


def _expenses(ctx: AppContext, start: str, end: str) -> Report:
    data = ctx.expenses.search(date_from=start, date_to=end)
    rows = [
        [e.code, utils.fmt_date(e.expense_date), e.category_name, e.vehicle_label, e.courier_name, e.amount, e.status]
        for e in data
    ]
    return Report(
        REPORT_EXPENSES,
        ["№", "Күні", "Санат", "Көлік", "Курьер", "Сомасы, ₸", "Мәртебе"],
        rows,
        f"Кезеңдегі шығын: {utils.fmt_money(sum(e.amount for e in data))} ({len(data)} жазба).",
    )


def _decisions(ctx: AppContext, start: str, end: str) -> Report:
    data = ctx.decisions.sessions(start, end)
    rows = [
        [
            utils.fmt_datetime(r["created_at"]),
            r["title"],
            r["winner"],
            round(r["winner_score"], 3),
            round(r["cr"], 3),
            r["created_by"],
        ]
        for r in data
    ]
    return Report(
        REPORT_DECISIONS,
        ["Күні", "Тапсырма", "Жеңімпаз", "C*", "CR", "Орындаған"],
        rows,
        f"Кезеңде {len(data)} шешім сақталды.",
    )


def _ai(ctx: AppContext, start: str, end: str) -> Report:
    rows = []
    for r in ctx.ai_log.recent(1000):
        if start <= r["created_at"][:10] <= end:
            route = json.loads(r["input_data"])
            rows.append(
                [
                    utils.fmt_datetime(r["created_at"]),
                    r["order_code"],
                    f"{route['city_from']} → {route['city_to']}",
                    round(r["predicted_hours"], 1),
                    round(r["late_probability"] * 100, 1),
                    r["risk_level"],
                    round(r["confidence"] * 100),
                ]
            )
    return Report(
        REPORT_AI,
        ["Күні", "Тапсырыс", "Бағыт", "Болжам, сағ", "Қауіп, %", "Деңгей", "Сенімділік, %"],
        rows,
        f"Кезеңде {len(rows)} ЖИ болжамы жасалды.",
    )


_BUILDERS = {
    REPORT_ORDERS: _orders,
    REPORT_COURIERS: _couriers,
    REPORT_DIRECTIONS: _directions,
    REPORT_EXPENSES: _expenses,
    REPORT_DECISIONS: _decisions,
    REPORT_AI: _ai,
}


def build_report(ctx: AppContext, kind: str, start: str, end: str) -> Report:
    """Сформировать отчёт выбранного типа за период."""
    return _BUILDERS[kind](ctx, start, end)
