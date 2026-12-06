"""Прогноз времени и риска опоздания с объяснением результата."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app import config, utils
from app.context import AppContext
from app.models import Courier
from app.services.ai.features import CATEGORICAL_FEATURES, FEATURE_LABELS, FEATURES, NUMERIC_FEATURES
from app.services.ai.trainer import RISK_MODEL, TIME_MODEL, model_path

logger = logging.getLogger(__name__)
DEFAULT_RATING = 4.5
DEFAULT_EXPERIENCE = 3.0
DEFAULT_VEHICLE = "Ford Transit"
DAYS_PER_YEAR = 365.0
SIMILAR_DISTANCE_TOLERANCE = 0.25
SIMILAR_SATURATION = 25
VOTE_STD_SCALE = 1.2
SAMPLE_WEIGHT_VOTES = 0.6
SAMPLE_WEIGHT_SIMILAR = 0.4
LOW_CONFIDENCE_TEXT = "ЖИ сенімділігі төмен: ұқсас деректер аз"
PERCENT = 100.0


@dataclass
class OrderInput:
    """Входные данные прогноза."""

    distance_km: float
    weight_kg: float
    experience_years: float
    rating: float
    load: int
    month: int
    day_of_week: int
    hour: int
    city_from: str
    city_to: str
    vehicle: str
    season: str

    @classmethod
    def _calendar(cls, moment: datetime | None) -> dict:
        moment = moment or datetime.now()
        return {
            "month": moment.month,
            "day_of_week": moment.weekday(),
            "hour": moment.hour,
            "season": utils.season_of(moment.month),
        }

    @classmethod
    def from_courier(
        cls,
        ctx: AppContext,
        city_from: int,
        city_to: int,
        weight: float,
        courier: Courier | None,
        moment: datetime | None = None,
    ) -> OrderInput:
        """Собрать вход из идентификаторов городов и курьера."""
        if courier is not None and courier.hired_at:
            years = max(0.1, (date.today() - date.fromisoformat(courier.hired_at)).days / DAYS_PER_YEAR)
            rating, vehicle, load = courier.rating, courier.vehicle_model or DEFAULT_VEHICLE, courier.today_orders
        else:
            years, rating, vehicle, load = DEFAULT_EXPERIENCE, DEFAULT_RATING, DEFAULT_VEHICLE, 0
        return cls(
            distance_km=ctx.cities.distance(city_from, city_to),
            weight_kg=weight,
            experience_years=years,
            rating=rating,
            load=load,
            city_from=ctx.cities.get(city_from).name,
            city_to=ctx.cities.get(city_to).name,
            vehicle=vehicle,
            **cls._calendar(moment),
        )

    @classmethod
    def from_ids(
        cls,
        ctx: AppContext,
        city_from: int,
        city_to: int,
        weight: float,
        courier_id: int | None,
        moment: datetime | None = None,
    ) -> OrderInput:
        """Собрать вход, загрузив курьера по идентификатору."""
        courier = ctx.couriers.get(courier_id) if courier_id else None
        return cls.from_courier(ctx, city_from, city_to, weight, courier, moment)


@dataclass(frozen=True)
class Factor:
    """Вклад признака в прогноз риска."""

    feature: str
    label: str
    value: str
    effect: float  # изменение вероятности опоздания в процентных пунктах

    @property
    def text(self) -> str:
        """Подпись для интерфейса."""
        return f"{self.label}: {self.value}"


@dataclass
class Prediction:
    """Результат прогноза с объяснением."""

    hours: float
    late_probability: float
    risk_level: str
    confidence: float
    factors: list[Factor] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    similar_count: int = 0
    train_rows: int = 0
    train_period: tuple[str, str] = ("", "")
    source: str = "ML моделі"

    def headline(self) -> str:
        """Однострочный итог для форм."""
        text = (
            f"<b>ЖИ болжамы:</b> жеткізу ~{self.hours:.0f} сағ, кешігу қаупі "
            f"{self.late_probability * PERCENT:.0f}% ({self.risk_level}) · сенімділік {self.confidence * PERCENT:.0f}%"
        )
        if self.confidence < config.MIN_CONFIDENCE:
            text += f"<br>⚠ {LOW_CONFIDENCE_TEXT}"
        return text


def risk_level(probability: float) -> str:
    """Перевести вероятность в уровень риска."""
    if probability <= config.RISK_LOW_MAX:
        return config.RISK_LOW
    return config.RISK_MEDIUM if probability <= config.RISK_MEDIUM_MAX else config.RISK_HIGH


def format_feature(name: str, value) -> str:
    """Показать значение признака в понятном виде."""
    units = {"distance_km": " км", "weight_kg": " кг", "load": " тапсырыс", "experience_years": " жыл"}
    if name in units:
        return f"{utils.fmt_float(float(value), 1 if name != 'load' else 0)}{units[name]}"
    if name == "rating":
        return utils.fmt_float(float(value))
    if name == "month":
        return utils.MONTHS_GENITIVE[int(value) - 1]
    if name == "day_of_week":
        return ("дүйсенбі", "сейсенбі", "сәрсенбі", "бейсенбі", "жұма", "сенбі", "жексенбі")[int(value)]
    if name == "hour":
        return f"{int(value):02d}:00"
    return str(value)


class Predictor:
    """Загруженные модели и методы прогноза."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory
        self.time_bundle: dict | None = None
        self.risk_bundle: dict | None = None
        self.reload()

    def reload(self) -> None:
        """Загрузить модели с диска; при отсутствии остаётся режим «недоступно»."""
        try:
            self.time_bundle = joblib.load(model_path(TIME_MODEL, self.directory))
            self.risk_bundle = joblib.load(model_path(RISK_MODEL, self.directory))
            for bundle in (self.time_bundle, self.risk_bundle):
                model = bundle["pipeline"].named_steps["model"]
                if hasattr(model, "n_jobs"):
                    model.n_jobs = 1  # единичные прогнозы быстрее в одном потоке
        except (FileNotFoundError, EOFError, ValueError, KeyError) as error:
            logger.warning("Модели недоступны: %s", error)
            self.time_bundle = self.risk_bundle = None

    @property
    def available(self) -> bool:
        """Готовы ли модели к прогнозу."""
        return self.time_bundle is not None and self.risk_bundle is not None

    @staticmethod
    def _frame(inputs: list[OrderInput]) -> pd.DataFrame:
        return pd.DataFrame([asdict(i) for i in inputs])[FEATURES]

    def late_probabilities(self, inputs: list[OrderInput]) -> np.ndarray:
        """Вероятности опоздания для списка заказов (используется в TOPSIS)."""
        return self.risk_bundle["pipeline"].predict_proba(self._frame(inputs))[:, 1]

    def predict_hours(self, inputs: list[OrderInput]) -> np.ndarray:
        """Прогноз часов доставки для списка заказов."""
        return self.time_bundle["pipeline"].predict(self._frame(inputs))

    def _vote_std(self, x: pd.DataFrame) -> np.ndarray:
        """Разброс оценок деревьев: чем он меньше, тем согласованнее лес."""
        pipeline = self.risk_bundle["pipeline"]
        encoded = pipeline.named_steps["prep"].transform(x)
        votes = np.array([t.predict_proba(encoded)[:, 1] for t in pipeline.named_steps["model"].estimators_])
        return votes.std(axis=0)

    def similar_orders(self, data: OrderInput) -> int:
        """Сколько похожих заказов было в обучающей выборке."""
        ref: pd.DataFrame = self.risk_bundle["meta"]["reference"]
        low, high = (
            data.distance_km * (1 - SIMILAR_DISTANCE_TOLERANCE),
            data.distance_km * (1 + SIMILAR_DISTANCE_TOLERANCE),
        )
        same_distance = ref["distance_km"].between(low, high)
        same_route = (ref["city_from"] == data.city_from) | (ref["city_to"] == data.city_to)
        return int((same_distance & same_route).sum())

    def _warnings(self, data: OrderInput) -> list[str]:
        """Предупредить о значениях вне диапазона обучения."""
        meta = self.risk_bundle["meta"]
        out: list[str] = []
        for name in ("distance_km", "weight_kg", "load"):
            low, high = meta["ranges"][name]
            value = getattr(data, name)
            if not low <= value <= high:
                out.append(f"{FEATURE_LABELS[name]} оқыту диапазонынан тыс: {format_feature(name, value)}")
        for name in ("city_from", "city_to"):
            if getattr(data, name) not in meta["categories"][name]:
                out.append(f"{FEATURE_LABELS[name]} «{getattr(data, name)}» бойынша тарихи деректер жоқ")
        return out

    def _local_factors(self, data: OrderInput, base_probability: float) -> list[Factor]:
        """Локальный вклад: «что если заменить признак типичным значением»."""
        baseline = self.risk_bundle["meta"]["baseline"]
        row = asdict(data)
        variants = [row | {name: baseline[name]} for name in FEATURES]
        frame = pd.DataFrame(variants)[FEATURES]
        frame[NUMERIC_FEATURES] = frame[NUMERIC_FEATURES].astype(float)
        frame[CATEGORICAL_FEATURES] = frame[CATEGORICAL_FEATURES].astype(str)
        probabilities = self.risk_bundle["pipeline"].predict_proba(frame)[:, 1]
        factors = [
            Factor(name, FEATURE_LABELS[name], format_feature(name, row[name]), float((base_probability - p) * PERCENT))
            for name, p in zip(FEATURES, probabilities, strict=True)
        ]
        factors.sort(key=lambda f: abs(f.effect), reverse=True)
        return factors[: config.TOP_FACTORS]

    def predict(self, data: OrderInput) -> Prediction:
        """Полный прогноз с уверенностью, факторами и предупреждениями."""
        x = self._frame([data])
        probability = float(self.risk_bundle["pipeline"].predict_proba(x)[0, 1])
        hours = float(self.time_bundle["pipeline"].predict(x)[0])
        similar = self.similar_orders(data)
        agreement = max(0.0, 1.0 - float(self._vote_std(x)[0]) * VOTE_STD_SCALE)
        coverage = min(1.0, similar / SIMILAR_SATURATION)
        confidence = SAMPLE_WEIGHT_VOTES * agreement + SAMPLE_WEIGHT_SIMILAR * coverage
        warnings = self._warnings(data)
        if warnings:
            confidence = min(confidence, config.MIN_CONFIDENCE - 0.05)
        if confidence < config.MIN_CONFIDENCE or similar < config.MIN_SIMILAR_ORDERS:
            warnings.insert(0, LOW_CONFIDENCE_TEXT)
        meta = self.risk_bundle["meta"]
        return Prediction(
            hours=max(hours, 0.5),
            late_probability=probability,
            risk_level=risk_level(probability),
            confidence=confidence,
            factors=self._local_factors(data, probability),
            warnings=warnings,
            similar_count=similar,
            train_rows=meta["rows"],
            train_period=tuple(meta["period"]),
        )

    def global_importance(self) -> dict[str, float]:
        """Важность признаков из сохранённых метрик."""
        from app.services.ai.trainer import load_metrics

        metrics = load_metrics(self.directory) or {}
        return metrics.get("risk_model", {}).get("importance", {})


_predictor: Predictor | None = None


def get_predictor() -> Predictor:
    """Вернуть общий экземпляр (модели загружаются один раз)."""
    global _predictor
    if _predictor is None or not _predictor.available:
        _predictor = Predictor()
    return _predictor


def reset_predictor(directory: Path | None = None) -> Predictor:
    """Перечитать модели, например после переобучения."""
    global _predictor
    _predictor = Predictor(directory)
    return _predictor
