"""Оптимизация порядка остановок: ближайший сосед + улучшение 2-opt."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MAX_PASSES = 100
EPSILON = 1e-9


@dataclass(frozen=True)
class OptimizationResult:
    """Порядок обхода (индексы остановок) и длина пути до и после."""

    order: list[int]
    length_before: float
    length_after: float

    @property
    def saved(self) -> float:
        """Сэкономленные километры."""
        return self.length_before - self.length_after


def path_length(order: list[int], dist: np.ndarray) -> float:
    """Длина незамкнутого пути."""
    return float(sum(dist[a, b] for a, b in zip(order, order[1:], strict=False)))


def nearest_neighbor(dist: np.ndarray, start: int = 0) -> list[int]:
    """Жадное построение: из текущей точки идём в ближайшую непосещённую."""
    n = dist.shape[0]
    order = [start]
    remaining = set(range(n)) - {start}
    while remaining:
        current = order[-1]
        following = min(remaining, key=lambda k: (dist[current, k], k))
        order.append(following)
        remaining.remove(following)
    return order


def two_opt(order: list[int], dist: np.ndarray, fix_end: bool = False) -> list[int]:
    """Улучшать путь разворотами участков, пока есть выигрыш.

    Первая точка (склад) всегда неподвижна; при fix_end неподвижна и последняя.
    """
    best = list(order)
    n = len(best)
    last_movable = n - 2 if fix_end else n - 1
    for _ in range(MAX_PASSES):
        improved = False
        for i in range(1, last_movable):
            for j in range(i + 1, last_movable + 1):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                if path_length(candidate, dist) + EPSILON < path_length(best, dist):
                    best = candidate
                    improved = True
        if not improved:
            break
    return best


def optimize(dist: np.ndarray, fix_end: bool = False) -> OptimizationResult:
    """Найти порядок обхода; при fix_end последняя точка остаётся финишем."""
    dist = np.asarray(dist, dtype=float)
    n = dist.shape[0]
    original = list(range(n))
    before = path_length(original, dist)
    if n <= 2:
        return OptimizationResult(original, before, before)
    if fix_end:
        inner = dist[: n - 1, : n - 1]
        draft = nearest_neighbor(inner, 0) + [n - 1]
    else:
        draft = nearest_neighbor(dist, 0)
    improved = two_opt(draft, dist, fix_end)
    # Эвристика не должна ухудшать исходный маршрут
    final = improved if path_length(improved, dist) < before else two_opt(original, dist, fix_end)
    return OptimizationResult(final, before, path_length(final, dist))
