"""Расчёт стоимости и срока доставки по тарифу."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from app import config
from app.models import Tariff


@dataclass(frozen=True)
class Quote:
    """Результат расчёта стоимости."""

    price: float
    distance_km: float
    tariff_name: str
    days: int
    eta_text: str


def calculate_price(distance_km: float, weight_kg: float, tariff: Tariff) -> float:
    """Цена = база + км × ставка + кг × ставка, округлённая до 100 ₸."""
    raw = tariff.base_price + distance_km * tariff.price_per_km + weight_kg * tariff.price_per_kg
    return float(round(raw / config.PRICE_ROUND_TO) * config.PRICE_ROUND_TO)


def delivery_days(distance_km: float, tariff_name: str) -> int:
    """Срок в днях исходя из суточного пробега по тарифу."""
    daily = config.DAILY_KM_EXPRESS if tariff_name == config.TARIFF_EXPRESS else config.DAILY_KM_STANDARD
    return max(1, ceil(distance_km / daily))


def eta_text(days: int) -> str:
    """Подпись срока: «1 күн» или «1–2 күн»."""
    return "1 күн" if days == 1 else f"{days - 1}–{days} күн"


def quote(distance_km: float, weight_kg: float, tariff: Tariff) -> Quote:
    """Полный расчёт для формы заказа."""
    days = delivery_days(distance_km, tariff.name)
    return Quote(
        price=calculate_price(distance_km, weight_kg, tariff),
        distance_km=distance_km,
        tariff_name=tariff.name,
        days=days,
        eta_text=eta_text(days),
    )


def reprice_for_weight(price: float, old_weight: float, new_weight: float, tariff: Tariff) -> float:
    """Пересчитать цену существующего заказа при изменении веса."""
    return max(0.0, price + (new_weight - old_weight) * tariff.price_per_kg)
