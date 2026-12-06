"""Анализ расходов: аномалии (IsolationForest) и прогноз на следующий месяц."""

from __future__ import annotations

from dataclasses import dataclass

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from app import config, utils
from app.db.connection import Database

_SQL = """
    SELECT e.id, e.code, e.expense_date, e.amount, ec.name AS category,
           COALESCE(c.full_name, '—') AS courier
    FROM expenses e
    JOIN expense_categories ec ON ec.id = e.category_id
    LEFT JOIN couriers c ON c.id = e.courier_id
    ORDER BY e.expense_date
"""


@dataclass(frozen=True)
class Anomaly:
    """Подозрительный расход."""

    id: int
    code: str
    date: str
    category: str
    courier: str
    amount: float
    ratio: float
    score: float


@dataclass(frozen=True)
class ExpenseForecast:
    """Прогноз расходов по линейному тренду."""

    months: list[str]
    actual: list[float]
    fitted: list[float]
    next_value: float
    slope: float
    r2: float
    reliable: bool


def load_expenses(db: Database) -> pd.DataFrame:
    """Загрузить журнал расходов."""
    return pd.DataFrame([dict(r) for r in db.query(_SQL)])


def expense_features(frame: pd.DataFrame) -> np.ndarray:
    """Признаки: log(сумма) и отношение суммы к медиане своей категории."""
    medians = frame.groupby("category")["amount"].transform("median")
    return np.column_stack([np.log1p(frame["amount"]), frame["amount"] / medians])


def find_anomalies(db: Database, model=None) -> list[Anomaly]:
    """Найти аномальные расходы, самые подозрительные — первыми."""
    frame = load_expenses(db)
    if frame.empty:
        return []
    if model is None:
        from app.services.ai.trainer import ANOMALY_MODEL, model_path

        path = model_path(ANOMALY_MODEL)
        if not path.exists():
            return []
        model = joblib.load(path)
    x = expense_features(frame)
    frame["ratio"] = x[:, 1]
    frame["flag"] = model.predict(x)
    frame["score"] = model.decision_function(x)
    flagged = frame[(frame["flag"] == -1) & (frame["ratio"] > 1)].sort_values("score")
    return [
        Anomaly(
            int(r.id), r.code, r.expense_date, r.category, r.courier, float(r.amount), float(r.ratio), float(r.score)
        )
        for r in flagged.itertuples()
    ]


def forecast_next_month(db: Database) -> ExpenseForecast | None:
    """Построить линейный тренд по завершённым месяцам."""
    rows = db.query(
        "SELECT substr(expense_date, 1, 7) AS month, SUM(amount) AS total FROM expenses GROUP BY month ORDER BY month"
    )
    current = utils.today_iso()[:7]
    series = [(r["month"], float(r["total"])) for r in rows if r["month"] < current]
    if len(series) < config.EXPENSE_FORECAST_MIN_MONTHS:
        return None
    x = np.arange(len(series)).reshape(-1, 1)
    y = np.array([v for _m, v in series])
    model = LinearRegression().fit(x, y)
    fitted = model.predict(x)
    next_value = float(model.predict(np.array([[len(series)]]))[0])
    r2 = float(model.score(x, y))
    return ExpenseForecast(
        [m for m, _v in series],
        y.tolist(),
        fitted.tolist(),
        max(next_value, 0.0),
        float(model.coef_[0]),
        r2,
        len(series) >= config.EXPENSE_FORECAST_MIN_MONTHS + 3,
    )
