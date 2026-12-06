"""Метод TOPSIS: близость к идеальному решению."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app import config


@dataclass(frozen=True)
class TopsisResult:
    """Все промежуточные таблицы расчёта."""

    matrix: np.ndarray
    normalized: np.ndarray
    weighted: np.ndarray
    ideal: np.ndarray
    anti_ideal: np.ndarray
    d_plus: np.ndarray
    d_minus: np.ndarray
    closeness: np.ndarray
    ranks: np.ndarray


def normalize_vector(matrix: np.ndarray) -> np.ndarray:
    """Векторная нормализация: r_ij = x_ij / sqrt(Σ_i x_ij²)."""
    norms = np.sqrt(np.sum(matrix**2, axis=0))
    norms[norms == 0] = 1.0  # столбец из нулей не должен давать деление на ноль
    return matrix / norms


def rank_descending(scores: np.ndarray) -> np.ndarray:
    """Ранги: 1 — наибольшее значение."""
    order = np.argsort(-scores, kind="stable")
    ranks = np.empty(len(scores), dtype=int)
    ranks[order] = np.arange(1, len(scores) + 1)
    return ranks


def topsis(matrix: np.ndarray, weights: Sequence[float], benefit: Sequence[bool]) -> TopsisResult:
    """Выполнить TOPSIS; benefit[j] = True, если критерий максимизируется."""
    x = np.asarray(matrix, dtype=float)
    w = np.asarray(weights, dtype=float)
    is_benefit = np.asarray(benefit, dtype=bool)
    if x.shape[1] != len(w) or len(w) != len(is_benefit):
        raise ValueError("Размеры матрицы, весов и типов критериев не совпадают")
    normalized = normalize_vector(x)
    weighted = normalized * w
    ideal = np.where(is_benefit, weighted.max(axis=0), weighted.min(axis=0))
    anti_ideal = np.where(is_benefit, weighted.min(axis=0), weighted.max(axis=0))
    d_plus = np.sqrt(np.sum((weighted - ideal) ** 2, axis=1))
    d_minus = np.sqrt(np.sum((weighted - anti_ideal) ** 2, axis=1))
    total = d_plus + d_minus
    closeness = np.divide(d_minus, total, out=np.zeros_like(d_minus), where=total > 0)
    return TopsisResult(
        x, normalized, weighted, ideal, anti_ideal, d_plus, d_minus, closeness, rank_descending(closeness)
    )


def shift_weight(weights: Sequence[float], index: int, value: float) -> np.ndarray:
    """Задать вес одного критерия, пропорционально пересчитав остальные."""
    w = np.asarray(weights, dtype=float).copy()
    rest = 1.0 - w[index]
    if rest <= 0:
        factors = np.ones_like(w) / (len(w) - 1)
    else:
        factors = w / rest
    w = factors * (1.0 - value)
    w[index] = value
    return w


def sensitivity(
    matrix: np.ndarray,
    weights: Sequence[float],
    benefit: Sequence[bool],
    index: int,
    points: int = config.SENSITIVITY_POINTS,
) -> tuple[np.ndarray, np.ndarray]:
    """Коэффициенты близости при изменении веса критерия index от 0 до 1."""
    grid = np.linspace(0.0, 1.0, points)
    scores = np.array([topsis(matrix, shift_weight(weights, index, v), benefit).closeness for v in grid])
    return grid, scores
