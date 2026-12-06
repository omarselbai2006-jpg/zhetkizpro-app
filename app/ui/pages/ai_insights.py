"""ЖИ талдау: риски заказов, расходы, проверка моделей, ограничения."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QMenu, QProgressBar, QTabWidget, QVBoxLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.services import export_service
from app.services.ai import expense_ai, recommender, trainer, validation_runner
from app.services.ai.features import FEATURE_LABELS
from app.services.ai.predictor import get_predictor
from app.ui import worker
from app.ui.pages.base import EXCEL_FILTER, PAGE_MARGIN, PDF_FILTER, Page
from app.ui.widgets.ai_panel import ExplanationPanel
from app.ui.widgets.base import Banner, Card, EmptyState, button, hbox, label, vbox
from app.ui.widgets.charts import bar_chart, line_chart, update_bars, update_lines, update_scatter
from app.ui.widgets.form import combo
from app.ui.widgets.simple_table import fill, read_only_table
from app.ui.widgets.table import Column, DataTable

COLUMNS = [
    Column("code", "№", "mono", 84, "id"),
    Column("route", "БАҒЫТ", "route", 0),
    Column("courier", "КУРЬЕР", "text", 150),
    Column("eta", "БОЛЖАМ", "text", 78, "hours"),
    Column("risk", "ҚАУІП", "progress", 120, "probability"),
    Column("level", "ДЕҢГЕЙ", "badge", 112),
]
LEVEL_ALL = "all"
PERCENT = 100
MILLION = 1_000_000
MAX_RISK_ROWS = 200
LIMITATIONS = (
    "Модельдер демонстрациялық (синтетикалық) деректерде оқытылған, нақты компанияда қайта оқыту қажет.",
    "Кептеліс, ауа райы және техникалық ақаулар белгілер қатарына кірмейді.",
    "Тарихы аз қала мен курьер үшін сенімділік төмен болады, бұл интерфейсте ескертіледі.",
    "Фактор әсері «не болар еді» әдісімен есептеледі және себеп-салдарды дәлелдемейді.",
    "Шығын болжамы сызықтық трендке сүйенеді, бір реттік оқиғаларды ескермейді.",
    "Соңғы шешімді әрқашан диспетчер қабылдайды, ЖИ тек ұсыныс береді.",
)


class AiInsightsPage(Page):
    """Результаты работы ИИ в интерфейсе приложения."""

    title = "ЖИ талдау"
    subtitle = "Кешігу қаупі, шығын талдауы, ұсыныстар және модельдерді тексеру"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.scored: list[recommender.ScoredOrder] = []
        self.selected: recommender.ScoredOrder | None = None
        self.prediction = None
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, 12, PAGE_MARGIN, PAGE_MARGIN)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._risk_tab(), "Қауіпті тапсырыстар")
        self.tabs.addTab(self._expense_tab(), "Шығындар талдауы")
        self.tabs.addTab(self._validation_tab(), "ЖИ тексеру")
        self.tabs.addTab(self._limits_tab(), "Шектеулер")
        root.addWidget(self.tabs)

    # --- Вкладка 1 ------------------------------------------------------
    def _risk_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(16)
        left = Card(margins=0, spacing=0)
        self.level = combo(
            [
                ("Деңгей: Барлығы", LEVEL_ALL),
                (f"Деңгей: {config.RISK_HIGH}", config.RISK_HIGH),
                (f"Деңгей: {config.RISK_MEDIUM}", config.RISK_MEDIUM),
                (f"Деңгей: {config.RISK_LOW}", config.RISK_LOW),
            ],
            "filter",
        )
        self.level.currentIndexChanged.connect(lambda _i: self._fill_risk())
        self.risk_info = label("", "muted")
        self.export_button = button("Экспорт", "", "download")
        self.export_button.clicked.connect(self._export_menu)
        left.body.addLayout(
            hbox(
                label("Белсенді тапсырыстар", "h2"),
                self.risk_info,
                None,
                self.level,
                self.export_button,
                spacing=10,
                margins=(16, 14, 16, 12),
            )
        )
        self.risk_table = DataTable(COLUMNS, row_height=50, actions=())
        self.risk_table.row_selected.connect(self._on_select)
        left.body.addWidget(self.risk_table, 1)
        self.not_ready = EmptyState("Модель дайын емес. «Баптаулар» бөлімінде оқытыңыз.", "sparkles")
        self.not_ready.hide()
        left.body.addWidget(self.not_ready, 1)
        layout.addWidget(left, 58)
        right = QVBoxLayout()
        right.setSpacing(16)
        explain = Card(margins=18, spacing=8)
        self.order_title = label("Тапсырысты таңдаңыз", "h2")
        explain.body.addWidget(self.order_title)
        self.panel = ExplanationPanel()
        explain.body.addWidget(self.panel)
        self.panel.hide()
        right.addWidget(explain)
        advice = Card(margins=18, spacing=8)
        self.advice_button = button("Ұсыныс алу", "primary", "sparkles")
        self.advice_button.clicked.connect(self.get_advice)
        self.advice_button.setEnabled(False)
        advice.body.addLayout(hbox(label("Ұсыныстар", "h2"), None, self.advice_button))
        self.advice_text = label("Ұсыныс алу үшін тапсырысты таңдап, батырманы басыңыз.", "muted", wrap=True)
        self.advice_source = label("", "small")
        advice.body.addWidget(self.advice_text)
        advice.body.addWidget(self.advice_source)
        right.addWidget(advice)
        right.addStretch(1)
        layout.addLayout(right, 42)
        return tab

    def _fill_risk(self) -> None:
        level = self.level.currentData()
        data = [s for s in self.scored if level in (LEVEL_ALL, s.level)]
        rows = [
            {
                "id": s.order.id,
                "code": s.order.code,
                "route": (s.order.city_from_name, s.order.city_to_name),
                "courier": s.order.courier_name or "—",
                "eta": f"~{s.hours:.0f} сағ",
                "hours": s.hours,
                "risk": (f"{s.probability * PERCENT:.0f}%", s.probability),
                "probability": s.probability,
                "level": s.level,
            }
            for s in data[:MAX_RISK_ROWS]
        ]
        self.risk_table.set_rows(rows)
        high = sum(s.level == config.RISK_HIGH for s in self.scored)
        self.risk_info.setText(f"{len(self.scored)} тапсырыс, жоғары қауіп: {high}")
        self.risk_table.select_first()

    def _on_select(self, row: dict) -> None:
        self.selected = next(s for s in self.scored if s.order.id == row["id"])
        self.prediction = recommender.predict_order(self.ctx, self.selected.order)
        self.order_title.setText(
            f"{self.selected.order.code} · {self.selected.order.city_from_name} → {self.selected.order.city_to_name}"
        )
        self.panel.show()
        self.panel.show_prediction(self.prediction)
        self.advice_button.setEnabled(True)
        self.advice_text.setText("Ұсыныс алу үшін батырманы басыңыз.")
        self.advice_source.clear()

    def get_advice(self) -> None:
        """Запросить рекомендации в отдельном потоке."""
        if self.selected is None:
            return
        self.advice_button.setEnabled(False)
        self.advice_text.setText("Ұсыныс дайындалуда...")
        worker.run_async(
            lambda: recommender.get_advice(self.ctx, self.selected.order, self.prediction),
            self._on_advice,
            self._on_advice_error,
        )

    def _on_advice(self, advice: recommender.Advice) -> None:
        self.advice_button.setEnabled(True)
        self.advice_text.setText("\n".join(f"• {line}" for line in advice.lines))
        note = f" · {advice.note}" if advice.note else ""
        self.advice_source.setText(f"Дереккөз: {advice.source}{note}")

    def _on_advice_error(self, message: str) -> None:
        self.advice_button.setEnabled(True)
        self.advice_text.setText(f"Ұсынысты алу мүмкін болмады: {message}")

    def _export_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Excel (.xlsx)", lambda: self._export("xlsx"))
        menu.addAction("PDF (.pdf)", lambda: self._export("pdf"))
        menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))

    def _export(self, kind: str) -> None:
        path = self.save_path("Экспорт", f"zhi_qauip.{kind}", EXCEL_FILTER if kind == "xlsx" else PDF_FILTER)
        if not path:
            return
        rows = [
            [
                s.order.code,
                f"{s.order.city_from_name} → {s.order.city_to_name}",
                s.order.courier_name,
                round(s.hours, 1),
                round(s.probability * PERCENT, 1),
                s.level,
            ]
            for s in self.scored
        ]
        high = sum(s.level == config.RISK_HIGH for s in self.scored)
        export_service.export_table(
            path,
            "ЖИ: кешігу қаупі",
            ["№", "Бағыт", "Курьер", "Болжам, сағ", "Қауіп, %", "Деңгей"],
            rows,
            f"{len(rows)} белсенді тапсырыстың {high} жоғары қауіпті.",
        )
        self.toast("Экспорт дайын", f"{len(rows)} жазба сақталды")

    # --- Вкладка 2 ------------------------------------------------------
    def _expense_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(16)
        left = Card(margins=16, spacing=8)
        left.body.addWidget(label("Аномалды шығындар (IsolationForest)", "h2"))
        self.anomaly_text = label("", "muted", wrap=True)
        left.body.addWidget(self.anomaly_text)
        self.anomaly_table = read_only_table()
        left.body.addWidget(self.anomaly_table, 1)
        layout.addWidget(left, 55)
        right = Card(margins=16, spacing=8)
        right.body.addWidget(label("Келесі ай шығынының болжамы", "h2"))
        self.forecast_value = label("—", "kpiValue")
        self.forecast_text = label("", "muted", wrap=True)
        self.forecast_chart = line_chart()
        self.forecast_chart.setMinimumHeight(300)
        right.body.addWidget(self.forecast_value)
        right.body.addWidget(self.forecast_text)
        right.body.addWidget(self.forecast_chart, 1)
        layout.addWidget(right, 45)
        return tab

    def _refresh_expenses(self) -> None:
        anomalies = expense_ai.find_anomalies(self.ctx.db)
        fill(
            self.anomaly_table,
            ["№", "Күні", "Санат", "Курьер", "Сомасы", "Медианадан"],
            [
                [
                    a.code,
                    utils.fmt_date(a.date),
                    a.category,
                    a.courier,
                    utils.fmt_money(a.amount),
                    f"×{utils.fmt_float(a.ratio)}",
                ]
                for a in anomalies
            ],
        )
        total = sum(a.amount for a in anomalies)
        self.anomaly_text.setText(
            f"Модель {len(anomalies)} күдікті жазбаны белгіледі, жалпы сомасы {utils.fmt_money(total)}. "
            "Негіз: сома және оның өз санатының медианасына қатынасы. Құжаттарды тексеріңіз."
        )
        forecast = expense_ai.forecast_next_month(self.ctx.db)
        if forecast is None:
            self.forecast_value.setText("—")
            self.forecast_text.setText("Болжам үшін кемінде 3 толық ай қажет.")
            return
        self.forecast_value.setText(utils.fmt_money(forecast.next_value))
        trend = "өсуде" if forecast.slope > 0 else "азаюда"
        note = "" if forecast.reliable else " Деректер аз, болжамды сақтықпен қолданыңыз."
        self.forecast_text.setText(
            f"Тренд {trend}: айына {utils.fmt_money(abs(forecast.slope))}, R² = {utils.fmt_float(forecast.r2, 2)}.{note}"
        )
        x = list(range(1, len(forecast.months) + 1))
        update_lines(
            self.forecast_chart,
            x,
            [
                ("Факт, млн ₸", [v / MILLION for v in forecast.actual]),
                ("Тренд, млн ₸", [v / MILLION for v in forecast.fitted]),
            ],
            "Ай нөмірі",
            "млн ₸",
        )

    # --- Вкладка 3 ------------------------------------------------------
    def _validation_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 12, 0, 0)
        outer.setSpacing(12)
        card = Card(margins=16, spacing=10)
        self.validate_button = button("Тексеруді іске қосу", "primary", "shield-check")
        self.validate_button.clicked.connect(self.run_validation)
        self.validation_progress = QProgressBar()
        self.validation_progress.setRange(0, PERCENT)
        self.validation_progress.setFixedWidth(220)
        self.validation_progress.hide()
        self.validation_stamp = label("", "muted")
        card.body.addLayout(
            hbox(
                label("3 деректер жинағында тексеру", "h2"),
                self.validation_stamp,
                None,
                self.validation_progress,
                self.validate_button,
                spacing=12,
            )
        )
        self.metrics_table = read_only_table()
        self.metrics_table.setFixedHeight(160)
        card.body.addWidget(self.metrics_table)
        outer.addWidget(card)
        row = QHBoxLayout()
        row.setSpacing(16)
        chart_card = Card(margins=16, spacing=8)
        self.dataset = combo()
        self.dataset.currentIndexChanged.connect(self._show_dataset)
        chart_card.body.addLayout(hbox(label("Факт және болжам", "h2"), None, self.dataset))
        self.scatter = line_chart()
        self.scatter.setMinimumHeight(250)
        chart_card.body.addWidget(self.scatter, 1)
        row.addWidget(chart_card, 58)
        conclusions = Card(margins=16, spacing=8)
        conclusions.body.addWidget(label("Қорытындылар", "h2"))
        self.conclusions = label("", "", wrap=True)
        conclusions.body.addWidget(self.conclusions)
        conclusions.body.addStretch(1)
        row.addWidget(conclusions, 42)
        outer.addLayout(row, 1)
        return tab

    def _refresh_validation(self) -> None:
        data = validation_runner.load_validation()
        self.validation = data
        if data is None:
            self.validation_stamp.setText("Тексеру әлі жүргізілмеген")
            return
        self.validation_stamp.setText(f"Соңғы тексеру: {utils.fmt_datetime(data['created_at'])}")
        rows = []
        for item in data["datasets"].values():
            r, c = item["regression"], item["classification"]
            rows.append(
                [
                    item["title"],
                    item["rows"],
                    f"{item['late_share'] * PERCENT:.0f}%",
                    utils.fmt_float(r["mae"], 2),
                    utils.fmt_float(r["rmse"], 2),
                    utils.fmt_float(r["r2"], 3),
                    utils.fmt_float(c["accuracy"], 3),
                    utils.fmt_float(c["precision"], 3),
                    utils.fmt_float(c["recall"], 3),
                    utils.fmt_float(c["f1"], 3),
                    "/".join(str(v) for line in c["confusion"] for v in line),
                ]
            )
        fill(
            self.metrics_table,
            ["Жинақ", "Жол", "Кешігу", "MAE", "RMSE", "R²", "Accuracy", "Precision", "Recall", "F1", "TN/FP/FN/TP"],
            rows,
        )
        self.dataset.blockSignals(True)
        self.dataset.clear()
        for key, item in data["datasets"].items():
            self.dataset.addItem(item["title"], key)
        self.dataset.blockSignals(False)
        self.conclusions.setText("\n\n".join(f"{i['title']}: {i['conclusion']}" for i in data["datasets"].values()))
        self._show_dataset()

    def _show_dataset(self) -> None:
        data = getattr(self, "validation", None)
        key = self.dataset.currentData()
        if data and key:
            item = data["datasets"][key]
            update_scatter(self.scatter, item["actual"], item["predicted"])

    def run_validation(self) -> None:
        """Запустить проверку на трёх наборах в потоке."""
        self.validate_button.setEnabled(False)
        self.validation_progress.show()

        def job(progress):
            return validation_runner.run_validation(self.ctx.db, progress=progress)

        worker.run_async(job, self._on_validated, self._on_validation_error, self.validation_progress_changed)

    def validation_progress_changed(self, value: int, _text: str) -> None:
        """Показать ход проверки."""
        self.validation_progress.setValue(value)

    def _on_validated(self, _result) -> None:
        self.validate_button.setEnabled(True)
        self.validation_progress.hide()
        self._refresh_validation()
        self.toast("Дайын", "3 деректер жинағында тексеру аяқталды")

    def _on_validation_error(self, message: str) -> None:
        self.validate_button.setEnabled(True)
        self.validation_progress.hide()
        self.toast("Қате", message, True)

    # --- Вкладка 4 ------------------------------------------------------
    def _limits_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(16)
        left = Card(margins=16, spacing=8)
        left.body.addWidget(label("Модель туралы", "h2"))
        self.model_info = label("", "", wrap=True)
        left.body.addWidget(self.model_info)
        left.body.addWidget(label("Шектеулер", "h2"))
        left.body.addWidget(Banner("<br><br>".join(f"• {t}" for t in LIMITATIONS), "warn"))
        left.body.addStretch(1)
        layout.addWidget(left, 50)
        right = Card(margins=16, spacing=8)
        right.body.addWidget(label("Белгілердің жалпы маңыздылығы (permutation importance)", "h2"))
        self.importance_chart = bar_chart()
        self.importance_chart.setMinimumHeight(340)
        right.body.addWidget(self.importance_chart, 1)
        layout.addWidget(right, 50)
        return tab

    def _refresh_limits(self) -> None:
        metrics = trainer.load_metrics()
        if metrics is None:
            self.model_info.setText("Модельдер әлі оқытылмаған.")
            return
        t, r = metrics["time_model"], metrics["risk_model"]
        start, end = metrics["period"]
        self.model_info.setText(
            f"Оқыту деректері: {utils.fmt_int(metrics['rows'])} тапсырыс ({utils.fmt_date(start)} – {utils.fmt_date(end)}).\n"
            f"Уақыт моделі: {t['best_model']}, MAE = {utils.fmt_float(t['mae'], 2)} сағ, R² = {utils.fmt_float(t['r2'], 3)}.\n"
            f"Қауіп моделі: RandomForestClassifier, F1 = {utils.fmt_float(r['f1'], 3)}, Recall = {utils.fmt_float(r['recall'], 3)}.\n"
            f"Оқытылған уақыты: {utils.fmt_datetime(metrics['trained_at'])}."
        )
        items = sorted(r["importance"].items(), key=lambda kv: kv[1], reverse=True)[: config.TOP_FACTORS + 1]
        update_bars(
            self.importance_chart,
            [FEATURE_LABELS[k] for k, _v in items],
            [max(v, 0.0) for _k, v in items],
            highlight=None,
        )

    # --- Общее ----------------------------------------------------------
    def refresh(self) -> None:
        """Оценить заказы и обновить все вкладки."""
        ready = get_predictor().available
        self.risk_table.setVisible(ready)
        self.not_ready.setVisible(not ready)
        self.scored = recommender.score_active_orders(self.ctx) if ready else []
        self._fill_risk()
        self._refresh_expenses()
        self._refresh_validation()
        self._refresh_limits()


__all__ = ["AiInsightsPage", "vbox"]
