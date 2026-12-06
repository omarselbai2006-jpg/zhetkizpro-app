"""Обучение моделей ИИ на данных БД, метрики и сохранение."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    GradientBoostingRegressor,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app import config, utils
from app.db.connection import Database
from app.services.ai import expense_ai
from app.services.ai.features import (
    CATEGORICAL_FEATURES,
    FEATURES,
    NUMERIC_FEATURES,
    TARGET_HOURS,
    TARGET_LATE,
    load_training_frame,
)

logger = logging.getLogger(__name__)

TIME_MODEL = "delivery_time.joblib"
RISK_MODEL = "late_risk.joblib"
ANOMALY_MODEL = "expense_anomaly.joblib"
METRICS_FILE = "metrics.json"
REFERENCE_COLUMNS = ["distance_km", "weight_kg", "city_from", "city_to", "season"]
PERMUTATION_REPEATS = 5
Progress = Callable[[int, str], None]


def model_path(name: str, directory: Path | None = None) -> Path:
    """Путь к файлу модели."""
    return (directory or config.ML_DIR) / name


def models_exist(directory: Path | None = None) -> bool:
    """Проверить наличие всех файлов моделей и метрик."""
    return all(model_path(n, directory).exists() for n in (TIME_MODEL, RISK_MODEL, ANOMALY_MODEL, METRICS_FILE))


def make_preprocessor() -> ColumnTransformer:
    """Кодирование признаков: OneHot для категорий, StandardScaler для чисел."""
    return ColumnTransformer(
        [
            ("num", StandardScaler(), NUMERIC_FEATURES),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL_FEATURES),
        ]
    )


def _regressors() -> dict[str, object]:
    return {
        "RandomForestRegressor": RandomForestRegressor(
            n_estimators=config.ML_N_ESTIMATORS, min_samples_leaf=2, random_state=config.ML_RANDOM_STATE, n_jobs=-1
        ),
        "GradientBoostingRegressor": GradientBoostingRegressor(
            n_estimators=config.ML_N_ESTIMATORS, max_depth=3, learning_rate=0.08, random_state=config.ML_RANDOM_STATE
        ),
    }


def _classifier() -> RandomForestClassifier:
    return RandomForestClassifier(
        n_estimators=config.ML_N_ESTIMATORS,
        class_weight="balanced",
        min_samples_leaf=3,
        max_depth=14,
        random_state=config.ML_RANDOM_STATE,
        n_jobs=-1,
    )


def regression_metrics(actual, predicted) -> dict[str, float]:
    """MAE, RMSE и R²."""
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "r2": float(r2_score(actual, predicted)),
    }


def classification_metrics(actual, predicted) -> dict:
    """Accuracy, Precision, Recall, F1 и матрица ошибок."""
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "precision": float(precision_score(actual, predicted, zero_division=0)),
        "recall": float(recall_score(actual, predicted, zero_division=0)),
        "f1": float(f1_score(actual, predicted, zero_division=0)),
        "confusion": confusion_matrix(actual, predicted, labels=[0, 1]).tolist(),
    }


def _importance(pipeline: Pipeline, x_test: pd.DataFrame, y_test, scoring: str) -> dict[str, float]:
    """Глобальная важность признаков (permutation importance на тесте)."""
    result = permutation_importance(
        pipeline,
        x_test,
        y_test,
        scoring=scoring,
        n_repeats=PERMUTATION_REPEATS,
        random_state=config.ML_RANDOM_STATE,
        n_jobs=1,
    )
    return {name: float(value) for name, value in zip(FEATURES, result.importances_mean, strict=True)}


def _metadata(frame: pd.DataFrame) -> dict:
    """Сведения об обучающей выборке для объяснения прогнозов."""
    baseline = {c: float(frame[c].median()) for c in NUMERIC_FEATURES}
    baseline |= {c: str(frame[c].mode().iloc[0]) for c in CATEGORICAL_FEATURES}
    return {
        "rows": len(frame),
        "period": (str(frame["created_ts"].min().date()), str(frame["created_ts"].max().date())),
        "ranges": {c: (float(frame[c].min()), float(frame[c].max())) for c in NUMERIC_FEATURES},
        "categories": {c: sorted(frame[c].unique().tolist()) for c in CATEGORICAL_FEATURES},
        "baseline": baseline,
        "reference": frame[REFERENCE_COLUMNS].copy(),
    }


def train_time_model(frame: pd.DataFrame) -> tuple[dict, dict]:
    """Сравнить регрессоры по CV, обучить лучший и вернуть (bundle, метрики)."""
    x, y = frame[FEATURES], frame[TARGET_HOURS]
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=config.ML_TEST_SIZE, random_state=config.ML_RANDOM_STATE
    )
    comparison: dict[str, dict] = {}
    best_name, best_score = "", float("inf")
    for name, model in _regressors().items():
        pipeline = Pipeline([("prep", make_preprocessor()), ("model", model)])
        scores = -cross_val_score(pipeline, x_train, y_train, cv=config.ML_CV_FOLDS, scoring="neg_mean_absolute_error")
        comparison[name] = {"cv_mae": float(scores.mean()), "cv_std": float(scores.std())}
        if scores.mean() < best_score:
            best_name, best_score = name, float(scores.mean())
    pipeline = Pipeline([("prep", make_preprocessor()), ("model", _regressors()[best_name])])
    pipeline.fit(x_train, y_train)
    metrics = regression_metrics(y_test, pipeline.predict(x_test))
    metrics |= {
        "best_model": best_name,
        "comparison": comparison,
        "importance": _importance(pipeline, x_test, y_test, "neg_mean_absolute_error"),
    }
    return {"pipeline": pipeline, "meta": _metadata(frame)}, metrics


def train_risk_model(frame: pd.DataFrame) -> tuple[dict, dict]:
    """Обучить классификатор риска опоздания и вернуть (bundle, метрики)."""
    x, y = frame[FEATURES], frame[TARGET_LATE]
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=config.ML_TEST_SIZE, random_state=config.ML_RANDOM_STATE, stratify=y
    )
    pipeline = Pipeline([("prep", make_preprocessor()), ("model", _classifier())])
    cv_f1 = cross_val_score(pipeline, x_train, y_train, cv=config.ML_CV_FOLDS, scoring="f1")
    pipeline.fit(x_train, y_train)
    metrics = classification_metrics(y_test, pipeline.predict(x_test))
    metrics |= {
        "cv_f1": float(cv_f1.mean()),
        "cv_std": float(cv_f1.std()),
        "late_share": float(y.mean()),
        "importance": _importance(pipeline, x_test, y_test, "f1"),
    }
    return {"pipeline": pipeline, "meta": _metadata(frame)}, metrics


def train_anomaly_model(db: Database) -> tuple[Pipeline, dict]:
    """Обучить IsolationForest на журнале расходов."""
    frame = expense_ai.load_expenses(db)
    x = expense_ai.expense_features(frame)
    model = Pipeline(
        [
            ("scale", StandardScaler()),
            (
                "model",
                IsolationForest(
                    n_estimators=config.ML_N_ESTIMATORS,
                    contamination=config.ANOMALY_CONTAMINATION,
                    random_state=config.ML_RANDOM_STATE,
                ),
            ),
        ]
    )
    model.fit(x)
    flagged = int((model.predict(x) == -1).sum())
    return model, {"rows": len(frame), "flagged": flagged, "contamination": config.ANOMALY_CONTAMINATION}


def train_all(db: Database, progress: Progress | None = None, directory: Path | None = None) -> dict:
    """Обучить все модели на текущих данных и сохранить их."""
    notify = progress or (lambda _value, _text: None)
    target = directory or config.ML_DIR
    target.mkdir(parents=True, exist_ok=True)
    notify(5, "Деректер дайындалуда...")
    frame = load_training_frame(db)
    if len(frame) < config.ML_MIN_TRAIN_ROWS:
        raise ValueError(f"Оқыту үшін деректер жеткіліксіз: {len(frame)} жазба")
    notify(15, "Жеткізу уақыты моделі оқытылуда...")
    time_bundle, time_metrics = train_time_model(frame)
    notify(55, "Кешігу қаупі моделі оқытылуда...")
    risk_bundle, risk_metrics = train_risk_model(frame)
    notify(85, "Шығындар моделі оқытылуда...")
    anomaly, anomaly_metrics = train_anomaly_model(db)
    joblib.dump(time_bundle, model_path(TIME_MODEL, target))
    joblib.dump(risk_bundle, model_path(RISK_MODEL, target))
    joblib.dump(anomaly, model_path(ANOMALY_MODEL, target))
    metrics = {
        "trained_at": utils.now_str(),
        "rows": len(frame),
        "period": time_bundle["meta"]["period"],
        "time_model": time_metrics,
        "risk_model": risk_metrics,
        "anomaly_model": anomaly_metrics,
    }
    model_path(METRICS_FILE, target).write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    notify(100, "Дайын")
    logger.info("Модели обучены: MAE=%.2f, F1=%.2f", time_metrics["mae"], risk_metrics["f1"])
    return metrics


def load_metrics(directory: Path | None = None) -> dict | None:
    """Прочитать сохранённые метрики."""
    path = model_path(METRICS_FILE, directory)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
