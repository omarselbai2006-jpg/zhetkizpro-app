"""ИИ: обучение, прогноз, объяснение, проверка на трёх наборах, запасной режим LLM."""

from __future__ import annotations

import shutil

import pytest

from app import config
from app.context import AppContext
from app.db.connection import Database
from app.services.ai import expense_ai, recommender, trainer, validation_runner
from app.services.ai.features import FEATURES, load_training_frame
from app.services.ai.predictor import OrderInput, Predictor, risk_level


@pytest.fixture(scope="module")
def model_dir(seeded_path, tmp_path_factory):
    """Обучить модели на шаблонной БД один раз на модуль."""
    directory = tmp_path_factory.mktemp("models")
    copy = directory / "db.db"
    shutil.copy(seeded_path, copy)
    db = Database(copy)
    trainer.train_all(db, directory=directory)
    db.close()
    return directory


@pytest.fixture
def predictor(model_dir):
    return Predictor(model_dir)


@pytest.fixture
def ctx(db):
    return AppContext(db)


def _input(ctx, start="Алматы", end="Астана", weight=10.0):
    return OrderInput.from_ids(ctx, ctx.cities.by_name(start).id, ctx.cities.by_name(end).id, weight, None)


def test_training_frame_has_features(db):
    frame = load_training_frame(db)
    assert len(frame) > 1000
    assert set(FEATURES) <= set(frame.columns)
    assert frame["hours"].gt(0).all()


def test_winter_has_more_late_orders(db):
    frame = load_training_frame(db)
    winter = frame[frame["season"] == "қыс"]["is_late"].mean()
    summer = frame[frame["season"] == "жаз"]["is_late"].mean()
    assert winter > summer


def test_models_saved(model_dir):
    assert trainer.models_exist(model_dir)


def test_metrics_reasonable(model_dir):
    metrics = trainer.load_metrics(model_dir)
    assert metrics["time_model"]["r2"] > 0.6
    assert metrics["risk_model"]["recall"] > 0.5
    assert set(metrics["time_model"]["comparison"]) == {"RandomForestRegressor", "GradientBoostingRegressor"}


def test_prediction_in_sensible_range(ctx, predictor):
    result = predictor.predict(_input(ctx))
    assert 5 < result.hours < 72
    assert 0 <= result.late_probability <= 1
    assert 0 <= result.confidence <= 1


def test_longer_route_takes_longer(ctx, predictor):
    near = predictor.predict(_input(ctx, "Шымкент", "Тараз"))
    far = predictor.predict(_input(ctx, "Алматы", "Ақтөбе"))
    assert far.hours > near.hours


def test_explanation_has_top_factors(ctx, predictor):
    result = predictor.predict(_input(ctx))
    assert len(result.factors) == config.TOP_FACTORS
    assert result.train_rows > 1000
    assert result.train_period[0] < result.train_period[1]
    assert "ЖИ болжамы" in result.headline()


def test_unknown_city_gives_low_confidence_warning(ctx, predictor):
    result = predictor.predict(_input(ctx, "Балқаш", "Алматы"))
    assert any("сенімділігі төмен" in w for w in result.warnings)
    assert result.confidence < config.MIN_CONFIDENCE


def test_out_of_range_weight_warning(ctx, predictor):
    data = _input(ctx)
    data.weight_kg = 5000.0
    assert any("диапазон" in w for w in predictor.predict(data).warnings)


@pytest.mark.parametrize("probability,level", [(0.1, "Төмен"), (0.5, "Орташа"), (0.9, "Жоғары")])
def test_risk_levels(probability, level):
    assert risk_level(probability) == level


def test_batch_probabilities_match_single(ctx, predictor):
    data = _input(ctx)
    batch = predictor.late_probabilities([data, data])
    assert batch[0] == pytest.approx(predictor.predict(data).late_probability)


def test_predictor_unavailable_without_files(tmp_path):
    assert not Predictor(tmp_path).available


@pytest.mark.parametrize("name", list(validation_runner.SEEDS))
def test_generate_datasets(db, name):
    frame = validation_runner.generate(name, db)
    assert len(frame) == validation_runner.SIZES[name]
    assert set(FEATURES) <= set(frame.columns)


def test_winter_dataset_is_harder(db):
    normal = validation_runner.generate("normal_season", db)["is_late"].mean()
    winter = validation_runner.generate("winter_peak", db)["is_late"].mean()
    assert winter > normal


def test_validation_on_three_datasets(db, model_dir, monkeypatch):
    monkeypatch.setattr(validation_runner, "write_report", lambda *a, **k: None)
    monkeypatch.setattr(config, "DATASETS_DIR", model_dir / "datasets")
    result = validation_runner.run_validation(db, directory=model_dir)
    assert len(result["datasets"]) == 3
    for item in result["datasets"].values():
        assert item["regression"]["mae"] > 0
        assert 0 <= item["classification"]["f1"] <= 1
        assert item["conclusion"]


def test_anomalies_find_injected_outliers(db, model_dir):
    import joblib

    model = joblib.load(model_dir / trainer.ANOMALY_MODEL)
    found = expense_ai.find_anomalies(db, model)
    assert found
    assert max(a.ratio for a in found) > 3


def test_expense_forecast(db):
    forecast = expense_ai.forecast_next_month(db)
    assert forecast.next_value > 0
    assert len(forecast.months) >= 6


def test_template_advice_without_key(ctx, predictor, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(recommender, "get_predictor", lambda: predictor)
    order = ctx.orders.get_by_code("ТП-1041")
    result = predictor.predict(_input(ctx))
    advice = recommender.get_advice(ctx, order, result)
    assert advice.source == recommender.SOURCE_ML
    assert advice.lines


def test_llm_failure_falls_back_to_template(ctx, predictor, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    def fail(_summary):
        raise recommender.LlmUnavailableError("сеть")

    monkeypatch.setattr(recommender, "ask_llm", fail)
    order = ctx.orders.get_by_code("ТП-1041")
    advice = recommender.get_advice(ctx, order, predictor.predict(_input(ctx)))
    assert advice.source == recommender.SOURCE_ML
    assert "сеть" in advice.note


def test_ask_llm_requires_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(recommender.LlmUnavailableError):
        recommender.ask_llm({})
