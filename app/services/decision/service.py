"""Постановка и решение задач выбора: курьер и вариант доставки."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app import config, utils
from app.context import AppContext
from app.models import Courier
from app.services import pricing_service, route_service
from app.services.ai.predictor import OrderInput, get_predictor
from app.services.decision import ahp, saw, topsis

TASK_COURIER = "courier"
TASK_ROUTE = "route"
MAX_COURIER_ALTERNATIVES = 12
HUB_CITIES = ("Алматы", "Астана", "Қарағанды")
DEFAULT_ON_TIME_RISK = 0.3

# (название, максимизируется ли)
COURIER_CRITERIA = (
    ("Қашықтық, км", False),
    ("Жүктеме, тапсырыс", False),
    ("Рейтинг", True),
    ("Уақытында, %", True),
    ("Сыйымдылық қоры, кг", True),
    ("Кешігу қаупі (ЖИ), %", False),
)
ROUTE_CRITERIA = (("Құны, ₸", False), ("Уақыт, сағ", False), ("Тәуекел, %", False), ("Көлік жүктемесі, %", True))

# Баллы важности критериев для пресетов (порядок как в кортежах выше)
PRESETS = {
    TASK_COURIER: {
        "Жылдамдық басым": (5, 3, 2, 4, 1, 4),
        "Үнемділік басым": (5, 4, 1, 2, 3, 2),
        "Теңгерімді": (3, 3, 2, 3, 1, 4),
    },
    TASK_ROUTE: {
        "Жылдамдық басым": (2, 6, 4, 1),
        "Үнемділік басым": (6, 2, 3, 3),
        "Теңгерімді": (4, 4, 4, 2),
    },
}
DEFAULT_PRESET = "Теңгерімді"

STANDARD_CAPACITY_KG = 1200.0
EXPRESS_SPEED_KMH = 95.0
STANDARD_HANDLING_H = 6.0
EXPRESS_HANDLING_H = 3.0
HUB_HANDLING_H = 12.0
HUB_COST_FACTOR = 0.85
HUB_RISK_FACTOR = 1.25
EXPRESS_RISK_FACTOR = 0.75
BASE_LOAD_DIRECT = 30.0
BASE_LOAD_EXPRESS = 18.0
BASE_LOAD_HUB = 62.0
BASE_LOAD_COMBINED = 45.0
MAX_LOAD_PCT = 100.0
PERCENT = 100.0


@dataclass
class Problem:
    """Задача многокритериального выбора."""

    kind: str
    title: str
    alternatives: list[str]
    ids: list[int | None]
    criteria: list[str]
    benefit: list[bool]
    matrix: np.ndarray
    order_id: int | None = None


@dataclass
class Solution:
    """Решение задачи при заданных весах."""

    problem: Problem
    weights: np.ndarray
    cr: float
    result: topsis.TopsisResult
    saw_scores: np.ndarray
    saw_ranks: np.ndarray
    winner: int
    explanation: str

    @property
    def headline(self) -> str:
        """Формулировка итоговой рекомендации."""
        name = self.problem.alternatives[self.winner]
        return f"Ұсынылатын нұсқа: {name} (C* = {utils.fmt_score(self.result.closeness[self.winner])})"

    def records(self) -> list[dict]:
        """Строки рейтинга для сохранения в БД."""
        return [
            {
                "alternative": name,
                "topsis": float(self.result.closeness[i]),
                "saw": float(self.saw_scores[i]),
                "rank": int(self.result.ranks[i]),
            }
            for i, name in enumerate(self.problem.alternatives)
        ]


@dataclass(frozen=True)
class BestCourier:
    """Результат автоматического назначения."""

    courier_id: int
    name: str
    score: float


def preset_weights(kind: str, preset: str = DEFAULT_PRESET) -> ahp.AhpResult:
    """Рассчитать веса пресета методом AHP."""
    return ahp.analyse(ahp.matrix_from_importance(PRESETS[kind][preset]))


def explain(
    problem: Problem, weights: np.ndarray, result: topsis.TopsisResult, saw_ranks: np.ndarray, winner: int
) -> str:
    """Сформировать текстовый вывод: какие критерии обеспечили победу."""
    span = np.abs(result.ideal - result.anti_ideal)
    span[span == 0] = 1.0
    closeness_by_criterion = 1 - np.abs(result.weighted[winner] - result.ideal) / span
    contribution = closeness_by_criterion * weights
    strong = np.argsort(-contribution)[:3]
    weak = int(np.argmin(closeness_by_criterion))
    parts = [f"{problem.criteria[j]} — {utils.fmt_float(result.matrix[winner, j], 1)}" for j in strong]
    name = problem.alternatives[winner]
    text = (
        f"«{name}» идеал шешімге ең жақын: C* = {utils.fmt_score(result.closeness[winner])}. "
        f"Негізгі артықшылықтары: {'; '.join(parts)}. "
        f"Салыстырмалы әлсіз көрсеткіші: {problem.criteria[weak]} "
        f"({utils.fmt_float(result.matrix[winner, weak], 1)})."
    )
    saw_best = int(np.argmin(saw_ranks))
    if saw_best == winner:
        text += " SAW әдісі де осы нұсқаны бірінші орынға қойды, сондықтан шешім тұрақты."
    else:
        text += f" SAW әдісі бойынша бірінші орында: «{problem.alternatives[saw_best]}», шешімді мұқият қарастырыңыз."
    return text


def solve(problem: Problem, weights: np.ndarray, cr: float = 0.0) -> Solution:
    """Решить задачу методами TOPSIS и SAW."""
    result = topsis.topsis(problem.matrix, weights, problem.benefit)
    saw_scores = saw.saw(problem.matrix, weights, problem.benefit)
    saw_ranks = topsis.rank_descending(saw_scores)
    winner = int(np.argmin(result.ranks))
    return Solution(
        problem,
        np.asarray(weights),
        cr,
        result,
        saw_scores,
        saw_ranks,
        winner,
        explain(problem, np.asarray(weights), result, saw_ranks, winner),
    )


class DecisionService:
    """Подготовка альтернатив из БД; ИИ участвует как критерий риска."""

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    def _candidates(self, city_from: int, weight: float) -> list[Courier]:
        """Доступные курьеры с запасом грузоподъёмности, ближайшие к отправке."""
        fitting = [c for c in self.ctx.couriers.available() if c.capacity_kg - c.active_weight >= weight]
        fitting.sort(key=lambda c: self.ctx.cities.distance(c.city_id, city_from))
        return fitting[:MAX_COURIER_ALTERNATIVES]

    def courier_problem(
        self, city_from: int, city_to: int, weight: float, title: str, order_id: int | None = None
    ) -> Problem | None:
        """Сформировать матрицу решений для выбора курьера."""
        candidates = self._candidates(city_from, weight)
        if not candidates:
            return None
        risks = self._risks(candidates, city_from, city_to, weight)
        rows = []
        for courier, risk in zip(candidates, risks, strict=True):
            rows.append(
                [
                    self.ctx.cities.distance(courier.city_id, city_from),
                    self.ctx.couriers.active_order_count(courier.id),
                    courier.rating,
                    courier.on_time_pct,
                    courier.capacity_kg - courier.active_weight - weight,
                    risk * PERCENT,
                ]
            )
        return Problem(
            TASK_COURIER,
            title,
            [c.full_name for c in candidates],
            [c.id for c in candidates],
            [c[0] for c in COURIER_CRITERIA],
            [c[1] for c in COURIER_CRITERIA],
            np.array(rows, dtype=float),
            order_id,
        )

    def _risks(self, couriers: list[Courier], city_from: int, city_to: int, weight: float) -> list[float]:
        """Прогноз риска опоздания ИИ для каждого кандидата."""
        predictor = get_predictor()
        if predictor.available:
            inputs = [OrderInput.from_courier(self.ctx, city_from, city_to, weight, c) for c in couriers]
            return [float(p) for p in predictor.late_probabilities(inputs)]
        # Запасной вариант без модели: доля опозданий курьера по истории
        return [1 - c.on_time_pct / PERCENT if c.on_time_pct else DEFAULT_ON_TIME_RISK for c in couriers]

    def route_problem(
        self, city_from: int, city_to: int, weight: float, title: str, order_id: int | None = None
    ) -> Problem:
        """Сформировать варианты доставки: прямой, экспресс, через хаб, комбинированный."""
        cities = self.ctx.cities
        tariffs = {t.name: t for t in self.ctx.tariffs.list()}
        standard, express = tariffs[config.TARIFF_STANDARD], tariffs[config.TARIFF_EXPRESS]
        distance = cities.distance(city_from, city_to)
        base_risk = self._route_risk(city_from, city_to, weight)
        std_price = pricing_service.calculate_price(distance, weight, standard)
        exp_price = pricing_service.calculate_price(distance, weight, express)
        std_time = route_service.metrics_for_distance(distance).duration_min / 60 + STANDARD_HANDLING_H
        exp_time = distance / EXPRESS_SPEED_KMH + EXPRESS_HANDLING_H
        share = weight / STANDARD_CAPACITY_KG * PERCENT
        hub_name, hub_km = self._best_hub(city_from, city_to)
        hub_time = hub_km / config.AVG_SPEED_KMH + HUB_HANDLING_H
        rows = [
            [std_price, std_time, base_risk, min(MAX_LOAD_PCT, BASE_LOAD_DIRECT + share)],
            [exp_price, exp_time, base_risk * EXPRESS_RISK_FACTOR, min(MAX_LOAD_PCT, BASE_LOAD_EXPRESS + share)],
            [
                std_price * HUB_COST_FACTOR,
                hub_time,
                min(PERCENT, base_risk * HUB_RISK_FACTOR),
                min(MAX_LOAD_PCT, BASE_LOAD_HUB + share),
            ],
            [
                (std_price * HUB_COST_FACTOR + exp_price) / 2,
                (hub_time + exp_time) / 2,
                base_risk,
                min(MAX_LOAD_PCT, BASE_LOAD_COMBINED + share),
            ],
        ]
        names = ["Тікелей · Стандарт", "Тікелей · Жедел", f"{hub_name} хабы арқылы", "Құрама (хаб + жедел)"]
        return Problem(
            TASK_ROUTE,
            title,
            names,
            [None] * 4,
            [c[0] for c in ROUTE_CRITERIA],
            [c[1] for c in ROUTE_CRITERIA],
            np.array(rows, dtype=float),
            order_id,
        )

    def _route_risk(self, city_from: int, city_to: int, weight: float) -> float:
        predictor = get_predictor()
        if not predictor.available:
            return DEFAULT_ON_TIME_RISK * PERCENT
        data = OrderInput.from_ids(self.ctx, city_from, city_to, weight, None)
        return float(predictor.late_probabilities([data])[0]) * PERCENT

    def _best_hub(self, city_from: int, city_to: int) -> tuple[str, float]:
        """Хаб с минимальным суммарным пробегом, не совпадающий с концами маршрута."""
        cities = self.ctx.cities
        best: tuple[str, float] | None = None
        for name in HUB_CITIES:
            hub = cities.by_name(name)
            if hub.id in (city_from, city_to):
                continue
            km = cities.distance(city_from, hub.id) + cities.distance(hub.id, city_to)
            if best is None or km < best[1]:
                best = (name, km)
        return best

    def best_courier(self, city_from: int, city_to: int, weight: float) -> BestCourier | None:
        """Автоматически выбрать курьера при весах по умолчанию."""
        problem = self.courier_problem(city_from, city_to, weight, "Автоматты тағайындау")
        if problem is None:
            return None
        weights = preset_weights(TASK_COURIER)
        solution = solve(problem, weights.weights, weights.cr)
        return BestCourier(
            problem.ids[solution.winner],
            problem.alternatives[solution.winner],
            float(solution.result.closeness[solution.winner]),
        )
