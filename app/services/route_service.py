"""Расчёт показателей маршрута по списку городов."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from app import config
from app.db.repositories.cities import CityRepository
from app.models import RouteStop
from app.services.decision import route_optimizer

DEFAULT_FUEL_RATE = 12.0
DURATION_STEP_MIN = 10
FEE_STEP = 10


@dataclass(frozen=True)
class RouteMetrics:
    """Показатели маршрута: километры, минуты, литры, тенге."""

    distance_km: float
    duration_min: float
    fuel_liters: float
    fuel_cost: float
    road_fee: float


def metrics_for_distance(distance_km: float, fuel_rate: float = DEFAULT_FUEL_RATE) -> RouteMetrics:
    """Рассчитать время, топливо и дорожный сбор для заданного пробега."""
    minutes = distance_km / config.AVG_SPEED_KMH * 60
    minutes = round(minutes / DURATION_STEP_MIN) * DURATION_STEP_MIN
    liters = round(distance_km * fuel_rate / 100)
    fee = round(distance_km * config.ROAD_FEE_PER_KM / FEE_STEP) * FEE_STEP
    return RouteMetrics(distance_km, minutes, liters, liters * config.FUEL_PRICE_PER_L, fee)


@dataclass(frozen=True)
class RoutePlan:
    """Результат оптимизации: новый порядок остановок и показатели до/после."""

    stops: list[RouteStop]
    before: RouteMetrics
    after: RouteMetrics


def optimize_route(
    cities: CityRepository, stops: list[RouteStop], fuel_rate: float, fix_end: bool = False
) -> RoutePlan:
    """Переставить непройденные остановки; пройденные остаются на своих местах."""
    passed = sum(1 for stop in stops if stop.is_passed)
    anchor = max(passed - 1, 0)  # последняя пройденная точка (или склад) неподвижна
    tail = stops[anchor:]
    size = len(tail)
    matrix = np.array([[cities.distance(a.city_id, b.city_id) for b in tail] for a in tail], dtype=float)
    result = route_optimizer.optimize(matrix, fix_end)
    reordered = stops[:anchor] + [tail[i] for i in result.order] if size else list(stops)
    _retime(cities, reordered, anchor)
    return RoutePlan(
        reordered,
        metrics_for_stops(cities, [s.city_id for s in stops], fuel_rate),
        metrics_for_stops(cities, [s.city_id for s in reordered], fuel_rate),
    )


def _retime(cities: CityRepository, stops: list[RouteStop], anchor: int) -> None:
    """Пересчитать плановое время остановок после точки привязки."""
    try:
        moment = datetime.strptime(stops[anchor].planned_time, "%H:%M")
    except ValueError:
        return
    for previous, stop in zip(stops[anchor:], stops[anchor + 1 :], strict=False):
        moment += timedelta(hours=cities.distance(previous.city_id, stop.city_id) / config.AVG_SPEED_KMH)
        stop.planned_time = moment.strftime("%H:%M")


def path_distance(cities: CityRepository, city_ids: list[int]) -> float:
    """Суммарное расстояние по последовательности городов."""
    return sum(cities.distance(a, b) for a, b in zip(city_ids, city_ids[1:], strict=False))


def metrics_for_stops(
    cities: CityRepository, city_ids: list[int], fuel_rate: float = DEFAULT_FUEL_RATE
) -> RouteMetrics:
    """Показатели маршрута по последовательности городов."""
    return metrics_for_distance(path_distance(cities, city_ids), fuel_rate)
