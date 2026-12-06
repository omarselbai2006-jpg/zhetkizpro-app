"""AHP, TOPSIS, SAW и оптимизация маршрута: сверка с ручным расчётом."""

from __future__ import annotations

import numpy as np
import pytest

from app.services.decision import ahp, route_optimizer, saw, topsis
from app.services.decision.service import TASK_COURIER, TASK_ROUTE, DecisionService, preset_weights, solve

# Классический пример Саати: выбор по 3 критериям
SAATY_3 = np.array([[1, 1 / 3, 1 / 2], [3, 1, 3], [2, 1 / 3, 1]], dtype=float)


def test_ahp_weights_sum_to_one():
    assert ahp.analyse(SAATY_3).weights.sum() == pytest.approx(1.0)


def test_ahp_known_example():
    """Для этой матрицы в литературе w ≈ (0,16; 0,59; 0,25), CR ≈ 0,05."""
    result = ahp.analyse(SAATY_3)
    assert result.weights == pytest.approx([0.157, 0.594, 0.249], abs=0.01)
    assert result.lambda_max == pytest.approx(3.054, abs=0.01)
    assert result.cr == pytest.approx(0.046, abs=0.01)
    assert result.consistent


def test_ahp_consistent_matrix_has_zero_cr():
    matrix = ahp.matrix_from_importance((4, 2, 1))
    result = ahp.analyse(matrix)
    assert result.cr == pytest.approx(0, abs=1e-9)
    assert result.weights == pytest.approx([4 / 7, 2 / 7, 1 / 7])


def test_ahp_inconsistent_detected():
    bad = np.array([[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]], dtype=float)
    assert not ahp.analyse(bad).consistent


def test_ahp_rejects_non_reciprocal():
    with pytest.raises(ValueError):
        ahp.analyse(np.array([[1, 2], [2, 1]], dtype=float))


def test_ahp_rejects_non_square():
    with pytest.raises(ValueError):
        ahp.analyse(np.ones((2, 3)))


@pytest.mark.parametrize("kind", [TASK_COURIER, TASK_ROUTE])
def test_presets_are_consistent(kind):
    from app.services.decision.service import PRESETS

    for name in PRESETS[kind]:
        assert preset_weights(kind, name).consistent, name


def test_topsis_hand_calculation():
    """Матрица 2×2, веса 0,5: значения посчитаны вручную."""
    x = np.array([[3.0, 4.0], [4.0, 3.0]])
    result = topsis.topsis(x, [0.5, 0.5], [True, False])
    assert result.normalized[0] == pytest.approx([0.6, 0.8])
    assert result.weighted[1] == pytest.approx([0.4, 0.3])
    assert result.ideal == pytest.approx([0.4, 0.3])
    assert result.anti_ideal == pytest.approx([0.3, 0.4])
    assert result.closeness == pytest.approx([0.0, 1.0])
    assert result.ranks.tolist() == [2, 1]


def test_topsis_dominant_alternative_wins():
    x = np.array([[10.0, 1.0, 9.0], [5.0, 5.0, 5.0], [1.0, 9.0, 1.0]])
    result = topsis.topsis(x, [0.4, 0.3, 0.3], [True, False, True])
    assert result.closeness[0] == pytest.approx(1.0)
    assert result.closeness[2] == pytest.approx(0.0)


def test_topsis_handles_zero_column():
    x = np.array([[0.0, 1.0], [0.0, 2.0]])
    result = topsis.topsis(x, [0.5, 0.5], [False, True])
    assert np.isfinite(result.closeness).all()


def test_topsis_size_mismatch():
    with pytest.raises(ValueError):
        topsis.topsis(np.ones((2, 2)), [1.0], [True, True])


def test_shift_weight_keeps_sum():
    w = topsis.shift_weight([0.5, 0.3, 0.2], 0, 0.8)
    assert w.sum() == pytest.approx(1.0)
    assert w[0] == 0.8
    assert w[1] / w[2] == pytest.approx(1.5)


def test_sensitivity_shape_and_extremes():
    x = np.array([[1.0, 9.0], [9.0, 1.0]])
    grid, scores = topsis.sensitivity(x, [0.5, 0.5], [True, True], 0, points=11)
    assert grid.shape == (11,) and scores.shape == (11, 2)
    assert scores[-1, 1] > scores[-1, 0]
    assert scores[0, 0] > scores[0, 1]


def test_saw_hand_calculation():
    x = np.array([[10.0, 2.0], [20.0, 4.0]])
    assert saw.saw(x, [0.5, 0.5], [True, False]) == pytest.approx([0.5, 0.5])
    assert saw.saw(x, [1.0, 0.0], [True, False]) == pytest.approx([0.0, 1.0])


def test_saw_constant_column():
    assert saw.normalize_min_max(np.array([[5.0], [5.0]]), [True]).tolist() == [[1.0], [1.0]]


def _line_points(order):
    coords = np.array(order, dtype=float)
    return np.abs(coords[:, None] - coords[None, :])


def test_nearest_neighbor_on_line():
    dist = _line_points([0, 1, 2, 3])
    assert route_optimizer.nearest_neighbor(dist) == [0, 1, 2, 3]


def test_two_opt_removes_crossing():
    square = np.array([[0, 0], [1, 1], [1, 0], [0, 1]], dtype=float)
    dist = np.linalg.norm(square[:, None] - square[None, :], axis=2)
    improved = route_optimizer.two_opt([0, 1, 2, 3], dist)
    assert route_optimizer.path_length(improved, dist) < route_optimizer.path_length([0, 1, 2, 3], dist)


def test_optimize_never_worse_and_keeps_start():
    rng = np.random.default_rng(1)
    for _ in range(25):
        points = rng.random((7, 2))
        dist = np.linalg.norm(points[:, None] - points[None, :], axis=2)
        result = route_optimizer.optimize(dist)
        assert result.order[0] == 0
        assert sorted(result.order) == list(range(7))
        assert result.length_after <= result.length_before + 1e-9


def test_optimize_fix_end():
    dist = _line_points([0, 5, 2, 9, 1])
    result = route_optimizer.optimize(dist, fix_end=True)
    assert result.order[0] == 0 and result.order[-1] == 4


def test_courier_problem_contains_ai_risk(db):
    from app.context import AppContext
    from app.db.repositories.cities import CityRepository

    ctx = AppContext(db)
    cities = CityRepository(db)
    problem = DecisionService(ctx).courier_problem(cities.by_name("Алматы").id, cities.by_name("Астана").id, 10, "тест")
    assert problem.matrix.shape == (len(problem.alternatives), 6)
    assert "Кешігу қаупі (ЖИ), %" in problem.criteria
    weights = preset_weights(TASK_COURIER)
    solution = solve(problem, weights.weights, weights.cr)
    assert "Ұсынылатын нұсқа" in solution.headline
    assert solution.explanation


def test_heavy_order_excludes_small_vehicles(db):
    from app.context import AppContext
    from app.db.repositories.cities import CityRepository

    ctx = AppContext(db)
    cities = CityRepository(db)
    problem = DecisionService(ctx).courier_problem(
        cities.by_name("Алматы").id, cities.by_name("Астана").id, 1000, "тест"
    )
    assert (problem.matrix[:, 4] >= 0).all()


def test_route_problem_has_four_variants(db):
    from app.context import AppContext
    from app.db.repositories.cities import CityRepository

    ctx = AppContext(db)
    cities = CityRepository(db)
    problem = DecisionService(ctx).route_problem(cities.by_name("Шымкент").id, cities.by_name("Тараз").id, 5, "тест")
    assert len(problem.alternatives) == 4
    assert problem.matrix[0, 0] < problem.matrix[1, 0]  # стандарт дешевле экспресса


def test_route_optimization_real_route_saves_km(db):
    from app.db.repositories.cities import CityRepository
    from app.db.repositories.routes import RouteRepository
    from app.services import route_service

    route = RouteRepository(db).search("М-07")[0]
    plan = route_service.optimize_route(CityRepository(db), route.stops, 11.0)
    assert plan.after.distance_km < plan.before.distance_km
    assert plan.stops[0].title == route.stops[0].title


def test_route_optimization_keeps_passed_stops(db):
    from app.db.repositories.cities import CityRepository
    from app.db.repositories.routes import RouteRepository
    from app.services import route_service

    route = RouteRepository(db).search("М-01")[0]
    before = [s.title for s in route.stops[:2]]
    plan = route_service.optimize_route(CityRepository(db), route.stops, 12.0)
    assert [s.title for s in plan.stops[:2]] == before
