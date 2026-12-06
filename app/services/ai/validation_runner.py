"""Проверка моделей на трёх независимо сгенерированных наборах данных."""

from __future__ import annotations

import json
import logging
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from app import config, utils
from app.db.connection import Database
from app.db.seed import CITIES, RARE_CITIES
from app.db.simulation import ROAD_SPEEDS, simulate
from app.services.ai.features import FEATURES, TARGET_HOURS, TARGET_LATE
from app.services.ai.predictor import Predictor
from app.services.ai.trainer import classification_metrics, model_path, regression_metrics

logger = logging.getLogger(__name__)
VALIDATION_FILE = "validation.json"
SCATTER_POINTS = 150
SEEDS = {"normal_season": 101, "winter_peak": 202, "new_routes": 303}
TITLES = {
    "normal_season": "Қалыпты маусым",
    "winter_peak": "Қыс + шыңды жүктеме",
    "new_routes": "Жаңа бағыттар / курьерлер",
}
NORMAL_MONTHS = (4, 5, 6, 7, 8, 9)
WINTER_MONTHS = (12, 1, 2)
SIZES = {"normal_season": 500, "winter_peak": 500, "new_routes": 300}
MAX_WEIGHT = 1000.0
DATASET_YEAR = 2026


def _distance_lookup(db: Database) -> dict[tuple[str, str], float]:
    """Расстояния между всеми городами по названиям."""
    rows = db.query("""SELECT a.name AS x, b.name AS y, d.distance_km AS km FROM city_distances d
                       JOIN cities a ON a.id = d.city_from JOIN cities b ON b.id = d.city_to""")
    table: dict[tuple[str, str], float] = {}
    for row in rows:
        table[(row["x"], row["y"])] = table[(row["y"], row["x"])] = float(row["km"])
    return table


def _row(
    rng: random.Random,
    created: datetime,
    origin: str,
    target: str,
    km: float,
    vehicle: str,
    rating: float,
    years: float,
    load: int,
) -> dict:
    weight = round(min(rng.lognormvariate(2.6, 1.05), MAX_WEIGHT), 1)
    outcome = simulate(rng, created, km, weight, vehicle, rating, years, load)
    return {
        "distance_km": km,
        "weight_kg": weight,
        "experience_years": round(years, 2),
        "rating": rating,
        "load": load,
        "month": created.month,
        "day_of_week": created.weekday(),
        "hour": created.hour,
        "city_from": origin,
        "city_to": target,
        "vehicle": vehicle,
        "season": utils.season_of(created.month),
        TARGET_HOURS: round(outcome.hours, 2),
        TARGET_LATE: int(outcome.is_late),
    }


def _moment(rng: random.Random, months: tuple[int, ...]) -> datetime:
    return datetime(DATASET_YEAR, rng.choice(months), rng.randint(1, 28), rng.randint(8, 19), rng.randint(0, 59))


def generate(name: str, db: Database) -> pd.DataFrame:
    """Сгенерировать набор по его сценарию."""
    rng = random.Random(SEEDS[name])
    distances = _distance_lookup(db)
    usual = [c[0] for c in CITIES if c[0] not in RARE_CITIES]
    vehicles = list(ROAD_SPEEDS)
    rows: list[dict] = []
    pairs = [(a, b) for a in usual for b in usual if a != b]
    weights = [1 / distances[p] ** 2.2 for p in pairs]
    for _ in range(SIZES[name]):
        vehicle = rng.choice(vehicles)
        if name == "new_routes":
            origin = rng.choice(RARE_CITIES)
            target = rng.choice([c for c in usual if c != origin])
            if rng.random() < 0.5:
                origin, target = target, origin
            created = _moment(rng, tuple(range(1, 13)))
            rows.append(
                _row(
                    rng,
                    created,
                    origin,
                    target,
                    distances[(origin, target)],
                    vehicle,
                    round(rng.uniform(3.4, 4.4), 1),
                    rng.uniform(0.1, 1.0),
                    rng.randint(0, 4),
                )
            )
            continue
        origin, target = rng.choices(pairs, weights=weights, k=1)[0]
        if name == "normal_season":
            created = _moment(rng, NORMAL_MONTHS)
            load = rng.randint(0, 3)
        else:
            created = _moment(rng, WINTER_MONTHS)
            load = rng.randint(3, 9)
        rows.append(
            _row(
                rng,
                created,
                origin,
                target,
                distances[(origin, target)],
                vehicle,
                round(rng.uniform(3.9, 5.0), 1),
                rng.uniform(0.5, 9.0),
                load,
            )
        )
    return pd.DataFrame(rows)


def conclude(name: str, reg: dict, clf: dict) -> str:
    """Сформировать текстовый вывод по набору."""
    quality = "жоғары" if reg["r2"] > 0.8 else "орташа" if reg["r2"] > 0.5 else "төмен"
    text = (
        f"Уақыт болжамының сапасы {quality}: орташа қате {utils.fmt_float(reg['mae'])} сағ, "
        f"R² = {utils.fmt_float(reg['r2'], 2)}. Кешігуді анықтау: Recall = {utils.fmt_float(clf['recall'], 2)}, "
        f"F1 = {utils.fmt_float(clf['f1'], 2)}."
    )
    if name == "new_routes":
        text += " Тарихы аз бағыттарда модель сақтықпен қолданылуы тиіс."
    elif name == "winter_peak":
        text += " Қыста кешігу үлесі жоғары, сондықтан қауіп уақытылы көрсетіледі."
    return text


def run_validation(
    db: Database, predictor: Predictor | None = None, directory: Path | None = None, progress=None
) -> dict:
    """Сгенерировать CSV, посчитать метрики и сохранить результат."""
    predictor = predictor or Predictor(directory)
    if not predictor.available:
        raise ValueError("Алдымен модельдерді оқыту қажет")
    config.DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    results: dict = {"created_at": utils.now_str(), "datasets": {}}
    for index, name in enumerate(SEEDS):
        if progress:
            progress(int(index / len(SEEDS) * 100), TITLES[name])
        frame = generate(name, db)
        frame.to_csv(config.DATASETS_DIR / f"{name}.csv", index=False, encoding="utf-8")
        x = frame[FEATURES]
        predicted_hours = predictor.time_bundle["pipeline"].predict(x)
        predicted_late = predictor.risk_bundle["pipeline"].predict(x)
        reg = regression_metrics(frame[TARGET_HOURS], predicted_hours)
        clf = classification_metrics(frame[TARGET_LATE], predicted_late)
        step = max(1, len(frame) // SCATTER_POINTS)
        results["datasets"][name] = {
            "title": TITLES[name],
            "rows": len(frame),
            "late_share": float(frame[TARGET_LATE].mean()),
            "regression": reg,
            "classification": clf,
            "actual": frame[TARGET_HOURS].iloc[::step].round(2).tolist(),
            "predicted": [round(float(v), 2) for v in predicted_hours[::step]],
            "conclusion": conclude(name, reg, clf),
        }
    path = model_path(VALIDATION_FILE, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(results, directory)
    if progress:
        progress(100, "Дайын")
    return results


def load_validation(directory: Path | None = None) -> dict | None:
    """Прочитать сохранённые результаты проверки."""
    path = model_path(VALIDATION_FILE, directory)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_report(results: dict, directory: Path | None = None) -> None:
    """Записать docs/AI_REPORT.md с фактическими метриками."""
    from app.services.ai.trainer import load_metrics

    metrics = load_metrics(directory) or {}
    lines = _report_header(metrics)
    lines += [
        "## Проверка на трёх наборах данных",
        "",
        "| Набор | Строк | Доля опозданий | MAE, ч | RMSE, ч | R² | Accuracy | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, data in results["datasets"].items():
        reg, clf = data["regression"], data["classification"]
        lines.append(
            f"| {name}.csv | {data['rows']} | {data['late_share']:.1%} | {reg['mae']:.2f} | {reg['rmse']:.2f} | "
            f"{reg['r2']:.3f} | {clf['accuracy']:.3f} | {clf['precision']:.3f} | {clf['recall']:.3f} | {clf['f1']:.3f} |"
        )
    lines += ["", "### Матрицы ошибок (строки — факт, столбцы — прогноз; порядок: вовремя, опоздание)", ""]
    for name, data in results["datasets"].items():
        lines.append(f"- `{name}`: {data['classification']['confusion']}")
    lines += ["", "### Выводы", ""]
    lines += [f"- **{data['title']}.** {data['conclusion']}" for data in results["datasets"].values()]
    lines += _report_limits()
    config.DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (config.DOCS_DIR / "AI_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _report_header(metrics: dict) -> list[str]:
    time_m, risk_m = metrics.get("time_model", {}), metrics.get("risk_model", {})
    lines = [
        "# Отчёт об ИИ-моделях ЖеткізПро",
        "",
        "> Файл формируется автоматически при запуске проверки (страница «ЖИ талдау» → «ЖИ тексеру»).",
        "",
        "## Модели",
        "",
        "| Задача | Модель | Вход |",
        "|---|---|---|",
        f"| Время доставки (регрессия) | {time_m.get('best_model', '—')} | признаки заказа, курьера, календаря |",
        "| Риск опоздания (классификация) | RandomForestClassifier, class_weight=balanced | те же признаки |",
        "| Аномалии расходов | IsolationForest | log(сумма), отношение к медиане категории |",
        "| Прогноз расходов | LinearRegression по месячному тренду | номер месяца |",
        "",
        "## Признаки",
        "",
        f"`{', '.join(FEATURES)}`",
        "",
        "## Обучение",
        "",
        f"- Источник: таблица `orders` (доставленные заказы), строк: **{metrics.get('rows', '—')}**, "
        f"период: {metrics.get('period', '—')}.",
        "- Pipeline: `ColumnTransformer(StandardScaler + OneHotEncoder)` → модель.",
        f"- Разбиение train/test {1 - config.ML_TEST_SIZE:.0%}/{config.ML_TEST_SIZE:.0%}, {config.ML_CV_FOLDS}-fold CV.",
        "",
    ]
    if time_m:
        lines += [
            "### Сравнение регрессоров (5-fold CV, MAE в часах)",
            "",
            "| Модель | CV MAE | Std |",
            "|---|---|---|",
        ]
        lines += [f"| {k} | {v['cv_mae']:.3f} | {v['cv_std']:.3f} |" for k, v in time_m["comparison"].items()]
        lines += ["", f"Тест: MAE={time_m['mae']:.2f} ч, RMSE={time_m['rmse']:.2f} ч, R²={time_m['r2']:.3f}.", ""]
    if risk_m:
        lines += [
            f"Риск опоздания на тесте: Accuracy={risk_m['accuracy']:.3f}, Precision={risk_m['precision']:.3f}, "
            f"Recall={risk_m['recall']:.3f}, F1={risk_m['f1']:.3f}, CV F1={risk_m['cv_f1']:.3f}.",
            "",
        ]
    return lines


def _report_limits() -> list[str]:
    return [
        "",
        "## Ограничения",
        "",
        "- Модели обучены на синтетических демонстрационных данных, поэтому метрики показывают способность "
        "восстанавливать заложенные зависимости, а не точность на реальной службе доставки.",
        "- Трафик, погода и поломки в признаки не входят, они остаются источником ошибки.",
        "- Для новых городов и курьеров история мала: интерфейс показывает предупреждение о низкой уверенности.",
        "- Локальные факторы рассчитаны методом «что если» и не доказывают причинно-следственную связь.",
        "- Прогноз расходов построен линейным трендом и не учитывает разовые события.",
        "",
        f"_Порог риска: Төмен ≤ {config.RISK_LOW_MAX:.0%} < Орташа ≤ {config.RISK_MEDIUM_MAX:.0%} < Жоғары._",
        "",
        f"_Дата формирования: {datetime.now():%d.%m.%Y %H:%M}, горизонт данных: {timedelta(days=365).days} дней._",
    ]
