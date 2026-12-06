"""Подготовка признаков из БД для обучения и прогноза."""

from __future__ import annotations

import pandas as pd

from app import utils
from app.db.connection import Database

NUMERIC_FEATURES = ["distance_km", "weight_kg", "experience_years", "rating", "load", "month", "day_of_week", "hour"]
CATEGORICAL_FEATURES = ["city_from", "city_to", "vehicle", "season"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
TARGET_HOURS = "hours"
TARGET_LATE = "is_late"
DAYS_PER_YEAR = 365.0

FEATURE_LABELS = {
    "distance_km": "Қашықтық",
    "weight_kg": "Салмақ",
    "experience_years": "Курьер тәжірибесі",
    "rating": "Курьер рейтингі",
    "load": "Курьер жүктемесі",
    "month": "Ай",
    "day_of_week": "Апта күні",
    "hour": "Қабылдау сағаты",
    "city_from": "Жөнелту қаласы",
    "city_to": "Жеткізу қаласы",
    "vehicle": "Көлік түрі",
    "season": "Маусым",
}

_TRAINING_SQL = """
    SELECT o.created_at, o.delivered_at, o.planned_date, o.weight_kg, o.courier_id,
           cf.name AS city_from, ct.name AS city_to, d.distance_km,
           v.model AS vehicle, c.rating, c.hired_at
    FROM orders o
    JOIN cities cf ON cf.id = o.city_from
    JOIN cities ct ON ct.id = o.city_to
    JOIN city_distances d ON d.city_from = MIN(o.city_from, o.city_to) AND d.city_to = MAX(o.city_from, o.city_to)
    JOIN couriers c ON c.id = o.courier_id
    JOIN vehicles v ON v.id = c.vehicle_id
    WHERE o.status = 'Жеткізілді' AND o.delivered_at IS NOT NULL
    ORDER BY o.created_at
"""


def add_calendar_features(frame: pd.DataFrame, created: pd.Series) -> pd.DataFrame:
    """Добавить месяц, день недели, час и сезон по дате создания."""
    frame["month"] = created.dt.month
    frame["day_of_week"] = created.dt.dayofweek
    frame["hour"] = created.dt.hour
    frame["season"] = frame["month"].map(utils.season_of)
    return frame


def load_training_frame(db: Database) -> pd.DataFrame:
    """Собрать обучающую выборку из доставленных заказов."""
    rows = db.query(_TRAINING_SQL)
    frame = pd.DataFrame([dict(r) for r in rows])
    if frame.empty:
        return frame
    created = pd.to_datetime(frame["created_at"])
    delivered = pd.to_datetime(frame["delivered_at"])
    frame["created_ts"] = created
    frame[TARGET_HOURS] = (delivered - created).dt.total_seconds() / 3600.0
    frame[TARGET_LATE] = (delivered.dt.normalize() > pd.to_datetime(frame["planned_date"])).astype(int)
    frame["experience_years"] = ((created - pd.to_datetime(frame["hired_at"])).dt.days / DAYS_PER_YEAR).clip(lower=0.1)
    # Загрузка = сколько заказов курьер уже принял в этот день к моменту нового заказа
    frame["load"] = frame.groupby(["courier_id", created.dt.date]).cumcount()
    return add_calendar_features(frame, created)
