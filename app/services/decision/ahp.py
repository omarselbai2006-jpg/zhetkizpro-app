"""Метод анализа иерархий (AHP, Т. Саати): веса критериев и согласованность."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app import config

SAATY_MIN = 1
SAATY_MAX = 9


@dataclass(frozen=True)
class AhpResult:
    """Результат AHP."""

    weights: np.ndarray
    lambda_max: float
    ci: float
    ri: float
    cr: float

    @property
    def consistent(self) -> bool:
        """Матрица считается согласованной при CR ≤ 0,10."""
        return self.cr <= config.AHP_CR_THRESHOLD


def validate_matrix(matrix: np.ndarray) -> None:
    """Проверить, что матрица квадратная, положительная и обратносимметричная."""
    if matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1]:
        raise ValueError("Матрица должна быть квадратной")
    if np.any(matrix <= 0):
        raise ValueError("Элементы матрицы должны быть положительными")
    if not np.allclose(matrix * matrix.T, 1.0, atol=1e-6):
        raise ValueError("Должно выполняться a_ij * a_ji = 1")


def geometric_mean_weights(matrix: np.ndarray) -> np.ndarray:
    """Вектор приоритетов: w_i = (Π_j a_ij)^(1/n) / Σ_k (Π_j a_kj)^(1/n)."""
    n = matrix.shape[0]
    means = np.prod(matrix, axis=1) ** (1.0 / n)
    return means / means.sum()


def lambda_max_of(matrix: np.ndarray, weights: np.ndarray) -> float:
    """λmax = среднее по строкам (A·w)_i / w_i."""
    return float(np.mean(matrix @ weights / weights))


def analyse(matrix: np.ndarray) -> AhpResult:
    """Вычислить веса, λmax, CI = (λmax - n)/(n - 1) и CR = CI / RI."""
    matrix = np.asarray(matrix, dtype=float)
    validate_matrix(matrix)
    n = matrix.shape[0]
    weights = geometric_mean_weights(matrix)
    lambda_max = lambda_max_of(matrix, weights)
    ci = (lambda_max - n) / (n - 1) if n > 1 else 0.0
    ri = config.AHP_RANDOM_INDEX.get(n, config.AHP_RANDOM_INDEX[10])
    cr = ci / ri if ri > 0 else 0.0
    return AhpResult(weights, lambda_max, ci, ri, cr)


def matrix_from_importance(levels: Sequence[float]) -> np.ndarray:
    """Построить матрицу сравнений по баллам важности (для пресетов).

    Отношение баллов округляется до ближайшего значения шкалы Саати 1–9.
    """
    n = len(levels)
    matrix = np.ones((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            ratio = levels[i] / levels[j]
            if ratio >= 1:
                value = float(np.clip(round(ratio), SAATY_MIN, SAATY_MAX))
            else:
                value = 1.0 / float(np.clip(round(1 / ratio), SAATY_MIN, SAATY_MAX))
            matrix[i, j] = value
            matrix[j, i] = 1.0 / value
    return matrix
