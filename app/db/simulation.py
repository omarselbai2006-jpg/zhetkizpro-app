"""Имитация исхода доставки.

Формула задаёт осмысленные зависимости, которые затем должна обнаружить
ML-модель: зимой и при большой загрузке доставка дольше, опытные курьеры с
высоким рейтингом быстрее. Используется и в seed.py, и при генерации трёх
проверочных наборов (validation_runner.py).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

WINTER_MONTHS = (12, 1, 2)
WINTER_SPEED_FACTOR = 1.38
WEEKEND_DELAY_H = 2.5
BASE_HANDLING_H = 3.0
WEIGHT_HANDLING_H = 0.012
LOAD_DELAY_H = 0.8
RATING_REFERENCE = 4.9
RATING_DELAY_H = 3.0
JUNIOR_YEARS = 2.0
JUNIOR_DELAY_H = 1.5
NOISE_SHAPE = 2.0
NOISE_BASE_SCALE = 1.5
NOISE_KM_SCALE = 1500.0
PLAN_SPEED_KMH = 72.0
PLAN_BUFFER_H = 8.0
ROAD_SPEEDS = {
    "Ford Transit": 74.0,
    "Hyundai Porter": 70.0,
    "ГАЗель Next": 66.0,
    "Isuzu NMR": 64.0,
    "Mercedes Sprinter": 76.0,
    "КамАЗ Компас": 58.0,
}
DEFAULT_SPEED = 68.0


@dataclass(frozen=True)
class Outcome:
    """Итог доставки: фактические часы, дата плана, момент вручения."""

    hours: float
    planned_date: datetime
    delivered_at: datetime
    is_late: bool


def simulate(
    rng: random.Random,
    created: datetime,
    distance_km: float,
    weight_kg: float,
    vehicle: str,
    rating: float,
    experience_years: float,
    load: int,
) -> Outcome:
    """Смоделировать одну доставку."""
    speed = ROAD_SPEEDS.get(vehicle, DEFAULT_SPEED)
    winter = created.month in WINTER_MONTHS
    drive = distance_km / speed * (WINTER_SPEED_FACTOR if winter else 1.0)
    handling = BASE_HANDLING_H + weight_kg * WEIGHT_HANDLING_H + load * LOAD_DELAY_H
    if created.weekday() >= 5:
        handling += WEEKEND_DELAY_H
    skill = max(0.0, RATING_REFERENCE - rating) * RATING_DELAY_H
    skill += max(0.0, JUNIOR_YEARS - experience_years) * JUNIOR_DELAY_H
    noise = rng.gammavariate(NOISE_SHAPE, NOISE_BASE_SCALE + distance_km / NOISE_KM_SCALE)
    hours = drive + handling + skill + noise
    planned = created + timedelta(hours=distance_km / PLAN_SPEED_KMH + PLAN_BUFFER_H)
    delivered = created + timedelta(hours=hours)
    return Outcome(hours, planned, delivered, delivered.date() > planned.date())
