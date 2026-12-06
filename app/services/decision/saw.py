"""Простое взвешенное суммирование (SAW) для сравнения с TOPSIS."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def normalize_min_max(matrix: np.ndarray, benefit: Sequence[bool]) -> np.ndarray:
    """Линейная нормализация в [0; 1].

    Для max-критерия r = (x - min)/(max - min), для min-критерия r = (max - x)/(max - min).
    Такой вариант корректно работает с нулевыми значениями (загрузка 0, расстояние 0).
    Если все значения столбца равны, критерий не различает варианты и r = 1.
    """
    x = np.asarray(matrix, dtype=float)
    low, high = x.min(axis=0), x.max(axis=0)
    span = high - low
    result = np.ones_like(x)
    for j, is_benefit in enumerate(benefit):
        if span[j] > 0:
            result[:, j] = (x[:, j] - low[j]) / span[j] if is_benefit else (high[j] - x[:, j]) / span[j]
    return result


def saw(matrix: np.ndarray, weights: Sequence[float], benefit: Sequence[bool]) -> np.ndarray:
    """Итоговая оценка S_i = Σ_j w_j · r_ij."""
    return normalize_min_max(matrix, benefit) @ np.asarray(weights, dtype=float)
