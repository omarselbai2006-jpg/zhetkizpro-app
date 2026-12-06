"""Шешім қабылдау: AHP, TOPSIS, SAW и анализ чувствительности."""

from __future__ import annotations

from fractions import Fraction

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QWidget,
)

from app import config, utils
from app.context import AppContext
from app.db.repositories.action_log import CAT_DECISION
from app.services import export_service
from app.services.decision import ahp, topsis
from app.services.decision.service import (
    COURIER_CRITERIA,
    DEFAULT_PRESET,
    PRESETS,
    ROUTE_CRITERIA,
    TASK_COURIER,
    TASK_ROUTE,
    DecisionService,
    Problem,
    Solution,
    solve,
)
from app.ui.pages.base import EXCEL_FILTER, PDF_FILTER, Page
from app.ui.widgets.base import Banner, Card, button, hbox, label, vbox
from app.ui.widgets.charts import bar_chart, line_chart, update_bars, update_lines
from app.ui.widgets.form import Field, combo
from app.ui.widgets.simple_table import fill, read_only_table

C = config.COLORS
SAATY_VALUES = [Fraction(1, n) for n in range(9, 1, -1)] + [Fraction(n) for n in range(1, 10)]
SENSITIVITY_SERIES = 5
ORDER_LIMIT = 300
PERCENT = 100
MATRIX_ROW_HEIGHT = 38
MATRIX_HEADER_HEIGHT = 46
CR_WARNING = "Сәйкестік қатынасы 0,10-нан жоғары, бағалауларды қайта қараңыз"


def fraction_text(value: Fraction) -> str:
    """Подпись значения шкалы Саати."""
    return str(value.numerator) if value.denominator == 1 else f"1/{value.denominator}"


def num(value: float, digits: int = 3) -> str:
    """Число с запятой."""
    return utils.fmt_float(float(value), digits)


class DecisionPage(Page):
    """Многокритериальный выбор курьера или варианта доставки."""

    log_category = CAT_DECISION

    title = "Шешім қабылдау"
    subtitle = "AHP салмақтары, TOPSIS рейтингі, SAW салыстыруы және сезімталдық талдауы"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.service = DecisionService(ctx)
        self.problem: Problem | None = None
        self.solution: Solution | None = None
        self.ahp_result: ahp.AhpResult | None = None
        self.criteria: tuple = COURIER_CRITERIA
        self._updating = False
        layout = self.scrollable()
        layout.addWidget(self._controls())
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self._ahp_card(), 56)
        row.addWidget(self._result_card(), 44)
        layout.addLayout(row)
        layout.addWidget(self._tabs_card(), 1)

    # --- Построение -----------------------------------------------------
    def _controls(self) -> Card:
        card = Card(margins=16)
        self.task = combo([("Курьер таңдау", TASK_COURIER), ("Жеткізу нұсқасын таңдау", TASK_ROUTE)], "scale")
        self.order = combo(icon_name="package")
        self.preset = combo([(name, name) for name in PRESETS[TASK_COURIER]])
        self.preset.setCurrentText(DEFAULT_PRESET)
        run = button("Есептеу", "primary", "scale")
        run.clicked.connect(self.calculate)
        self.task.currentIndexChanged.connect(self._on_task)
        self.order.currentIndexChanged.connect(lambda _i: self.calculate())
        self.preset.currentIndexChanged.connect(self._apply_preset)
        layout = hbox(
            Field("Тапсырма", self.task),
            Field("Тапсырыс", self.order),
            Field("Салмақ пресеті", self.preset),
            vbox(None, run),
            spacing=14,
        )
        layout.setStretch(1, 2)
        card.body.addLayout(layout)
        return card

    def _ahp_card(self) -> Card:
        card = Card(margins=16, spacing=10)
        card.body.addWidget(label("AHP: жұптық салыстыру матрицасы (Саати шкаласы 1–9)", "h2"))
        self.matrix = QTableWidget()
        self.matrix.verticalHeader().setDefaultSectionSize(MATRIX_ROW_HEIGHT)
        self.matrix.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.matrix.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.matrix.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.matrix.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        card.body.addWidget(self.matrix)
        self.weights_label = label("", "", wrap=True)
        self.cr_label = label("", "h3")
        card.body.addWidget(self.weights_label)
        card.body.addWidget(self.cr_label)
        self.cr_banner = Banner(CR_WARNING, "danger")
        card.body.addWidget(self.cr_banner)
        return card

    def _result_card(self) -> Card:
        card = Card(margins=16, spacing=10)
        card.body.addWidget(label("Нәтиже", "h2"))
        self.headline = label("", "metricBig", wrap=True)
        self.headline.setStyleSheet(f"color: {C['primary_dark']};")
        card.body.addWidget(self.headline)
        self.explanation = label("", "muted", wrap=True)
        card.body.addWidget(self.explanation)
        self.ranking = bar_chart()
        self.ranking.setMinimumHeight(220)
        card.body.addWidget(self.ranking, 1)
        self.assign_button = button("Тағайындау", "primary", "check")
        self.assign_button.clicked.connect(self.assign)
        save = button("Сақтау", "", "save")
        save.clicked.connect(self.save)
        self.export_button = button("Экспорт", "", "download")
        self.export_button.clicked.connect(self._export_menu)
        card.body.addLayout(hbox(self.assign_button, save, self.export_button, None, spacing=10))
        return card

    def _tabs_card(self) -> Card:
        card = Card(margins=14, spacing=6)
        self.tabs = QTabWidget()
        self.tables: dict[str, QTableWidget] = {}
        for title in (
            "Рейтинг",
            "Бастапқы матрица",
            "Нормаланған",
            "Салмақталған",
            "A⁺ және A⁻",
            "D⁺, D⁻, C*",
            "SAW салыстыру",
        ):
            table = read_only_table()
            self.tables[title] = table
            self.tabs.addTab(table, title)
        self.tabs.addTab(self._sensitivity_tab(), "Сезімталдық")
        self.tabs.setMinimumHeight(390)
        card.body.addWidget(self.tabs, 1)
        return card

    def _sensitivity_tab(self) -> QWidget:
        tab = QWidget()
        self.sens_criterion = QComboBox()
        self.sens_criterion.currentIndexChanged.connect(self._on_sens_criterion)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, PERCENT)
        self.slider.valueChanged.connect(self._on_slider)
        self.slider_value = label("", "h3")
        self.sens_text = label("", "muted", wrap=True)
        self.sens_chart = line_chart()
        self.sens_chart.setMinimumHeight(260)
        tab.setLayout(
            vbox(
                hbox(
                    label("Критерий:", "muted"),
                    self.sens_criterion,
                    label("Салмағы:", "muted"),
                    self.slider,
                    self.slider_value,
                    spacing=10,
                ),
                self.sens_text,
                self.sens_chart,
                spacing=8,
                margins=(4, 10, 4, 4),
            )
        )
        return tab

    # --- Матрица AHP ----------------------------------------------------
    def _build_matrix(self, importance: tuple[float, ...]) -> None:
        """Заполнить таблицу значениями пресета; верхний треугольник редактируется."""
        names = [c[0] for c in self.criteria]
        n = len(names)
        values = ahp.matrix_from_importance(importance)
        self.matrix.clear()
        self.matrix.setRowCount(n)
        self.matrix.setColumnCount(n)
        self.matrix.setHorizontalHeaderLabels([f"К{i + 1}" for i in range(n)])
        self.matrix.setVerticalHeaderLabels([f"К{i + 1} · {name}" for i, name in enumerate(names)])
        self.matrix.setFixedHeight(MATRIX_ROW_HEIGHT * n + MATRIX_HEADER_HEIGHT)
        for i in range(n):
            for j in range(n):
                if i < j:
                    self.matrix.setCellWidget(i, j, self._saaty_combo(Fraction(values[i, j]).limit_denominator(9)))
                else:
                    item = QTableWidgetItem("1" if i == j else "")
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.matrix.setItem(i, j, item)
        self._sync_lower()

    def _saaty_combo(self, value: Fraction) -> QComboBox:
        widget = QComboBox()
        widget.setStyleSheet(
            "QComboBox { padding: 2px 4px; border-radius: 6px; min-height: 18px; }QComboBox::drop-down { width: 16px; }"
        )
        for option in SAATY_VALUES:
            widget.addItem(fraction_text(option), option)
        widget.setCurrentIndex(SAATY_VALUES.index(value))
        widget.currentIndexChanged.connect(self._on_matrix_edit)
        return widget

    def _sync_lower(self) -> None:
        """Обратная симметрия: нижний треугольник заполняется автоматически."""
        n = self.matrix.rowCount()
        for i in range(n):
            for j in range(i + 1, n):
                value: Fraction = self.matrix.cellWidget(i, j).currentData()
                self.matrix.item(j, i).setText(fraction_text(1 / value))

    def _matrix_values(self) -> np.ndarray:
        n = self.matrix.rowCount()
        result = np.ones((n, n))
        for i in range(n):
            for j in range(i + 1, n):
                value = float(self.matrix.cellWidget(i, j).currentData())
                result[i, j], result[j, i] = value, 1 / value
        return result

    def _on_matrix_edit(self, _index: int) -> None:
        if not self._updating:
            self._sync_lower()
            self.calculate()

    def _apply_preset(self, _index: int = 0) -> None:
        kind = self.task.currentData()
        self._updating = True
        self._build_matrix(PRESETS[kind][self.preset.currentData()])
        self._updating = False
        self.calculate()

    # --- Расчёт ---------------------------------------------------------
    def on_enter(self, _params: dict) -> None:
        """Обновить список заказов и пересчитать."""
        self._load_orders()
        self._apply_preset()

    def _load_orders(self) -> None:
        current = self.order.currentData()
        self.order.blockSignals(True)
        self.order.clear()
        for o in self.ctx.orders.active(ORDER_LIMIT):
            self.order.addItem(
                f"{o.code} · {o.city_from_name} → {o.city_to_name} · {utils.fmt_float(o.weight_kg)} кг", o.id
            )
        index = self.order.findData(current)
        self.order.setCurrentIndex(max(index, 0))
        self.order.blockSignals(False)

    def _on_task(self, _index: int) -> None:
        self.criteria = COURIER_CRITERIA if self.task.currentData() == TASK_COURIER else ROUTE_CRITERIA
        self.assign_button.setVisible(self.task.currentData() == TASK_COURIER)
        self._apply_preset()

    def _make_problem(self) -> Problem | None:
        order = self.ctx.orders.get(self.order.currentData()) if self.order.currentData() else None
        if order is None:
            return None
        title = f"{order.code}: {order.city_from_name} → {order.city_to_name}"
        if self.task.currentData() == TASK_COURIER:
            return self.service.courier_problem(order.city_from, order.city_to, order.weight_kg, title, order.id)
        return self.service.route_problem(order.city_from, order.city_to, order.weight_kg, title, order.id)

    def calculate(self) -> None:
        """Пересчитать веса, рейтинг и все таблицы."""
        if self._updating or self.matrix.rowCount() == 0:
            return
        self.ahp_result = ahp.analyse(self._matrix_values())
        self._show_ahp()
        self.problem = self._make_problem()
        if self.problem is None:
            self.solution = None
            self.headline.setText("Таңдауға қолжетімді нұсқа жоқ")
            self.explanation.setText("Белсенді тапсырыс немесе бос сыйымдылығы бар курьер табылмады.")
            return
        self.solution = solve(self.problem, self.ahp_result.weights, self.ahp_result.cr)
        self._show_solution()

    def _show_ahp(self) -> None:
        r = self.ahp_result
        parts = [f"{c[0]}: <b>{num(w)}</b>" for c, w in zip(self.criteria, r.weights, strict=True)]
        self.weights_label.setText("Салмақтар — " + " · ".join(parts))
        self.cr_label.setText(f"λmax = {num(r.lambda_max)}   CI = {num(r.ci)}   RI = {num(r.ri, 2)}   CR = {num(r.cr)}")
        self.cr_label.setStyleSheet(f"color: {C['green_text'] if r.consistent else C['red']};")
        self.cr_banner.setVisible(not r.consistent)

    def _show_solution(self) -> None:
        s = self.solution
        self.headline.setText(s.headline)
        self.explanation.setText(s.explanation)
        order = np.argsort(s.result.ranks)
        update_bars(
            self.ranking,
            [self._short(s.problem.alternatives[i]) for i in order],
            [float(s.result.closeness[i]) for i in order],
            digits=2,
            highlight=0,
        )
        self._fill_tables()
        self._reset_sensitivity()

    @staticmethod
    def _short(name: str) -> str:
        parts = name.split()
        return f"{parts[0]} {parts[1][0]}." if len(parts) > 1 and "·" not in name and "арқылы" not in name else name

    def _fill_tables(self) -> None:
        s, p, r = self.solution, self.problem, self.solution.result
        names, crit = p.alternatives, p.criteria
        best = s.winner
        order = np.argsort(r.ranks)
        fill(
            self.tables["Рейтинг"],
            ["Орын", "Нұсқа", "C* (TOPSIS)", "SAW", "SAW орны"],
            [
                [int(r.ranks[i]), names[i], num(r.closeness[i]), num(s.saw_scores[i]), int(s.saw_ranks[i])]
                for i in order
            ],
            0,
        )

        def matrix_rows(data, digits):
            return [[names[i]] + [num(v, digits) for v in row] for i, row in enumerate(data)]

        heads = ["Нұсқа", *crit]
        fill(self.tables["Бастапқы матрица"], heads, matrix_rows(r.matrix, 1), best)
        fill(self.tables["Нормаланған"], heads, matrix_rows(r.normalized, 4), best)
        fill(self.tables["Салмақталған"], heads, matrix_rows(r.weighted, 4), best)
        fill(
            self.tables["A⁺ және A⁻"],
            ["Шешім", *crit],
            [
                ["A⁺ (идеал)"] + [num(v, 4) for v in r.ideal],
                ["A⁻ (антиидеал)"] + [num(v, 4) for v in r.anti_ideal],
                ["Бағыты"] + ["max" if b else "min" for b in p.benefit],
                ["AHP салмағы"] + [num(w) for w in s.weights],
            ],
        )
        fill(
            self.tables["D⁺, D⁻, C*"],
            ["Нұсқа", "D⁺", "D⁻", "C* = D⁻ / (D⁺ + D⁻)", "Орын"],
            [
                [names[i], num(r.d_plus[i], 4), num(r.d_minus[i], 4), num(r.closeness[i], 4), int(r.ranks[i])]
                for i in range(len(names))
            ],
            best,
        )
        same = np.corrcoef(r.ranks, s.saw_ranks)[0, 1] if len(names) > 1 else 1.0
        fill(
            self.tables["SAW салыстыру"],
            ["Нұсқа", "C* (TOPSIS)", "TOPSIS орны", "S (SAW)", "SAW орны", "Айырма"],
            [
                [
                    names[i],
                    num(r.closeness[i]),
                    int(r.ranks[i]),
                    num(s.saw_scores[i]),
                    int(s.saw_ranks[i]),
                    int(r.ranks[i] - s.saw_ranks[i]),
                ]
                for i in order
            ],
            0,
        )
        self.tabs.setTabToolTip(6, f"Рейтингтер корреляциясы: {num(same, 2)}")

    # --- Чувствительность -----------------------------------------------
    def _reset_sensitivity(self) -> None:
        self.sens_criterion.blockSignals(True)
        current = max(self.sens_criterion.currentIndex(), 0)
        self.sens_criterion.clear()
        self.sens_criterion.addItems(self.problem.criteria)
        self.sens_criterion.setCurrentIndex(min(current, len(self.problem.criteria) - 1))
        self.sens_criterion.blockSignals(False)
        self._on_sens_criterion()

    def _on_sens_criterion(self) -> None:
        if self.solution is None or self.sens_criterion.currentIndex() < 0:
            return
        j = self.sens_criterion.currentIndex()
        self.slider.blockSignals(True)
        self.slider.setValue(round(self.solution.weights[j] * PERCENT))
        self.slider.blockSignals(False)
        self._update_sensitivity()

    def _on_slider(self, _value: int) -> None:
        if self.solution is not None:
            self._update_sensitivity()

    def _update_sensitivity(self) -> None:
        s, p = self.solution, self.problem
        j = self.sens_criterion.currentIndex()
        value = self.slider.value() / PERCENT
        self.slider_value.setText(num(value, 2))
        grid, scores = topsis.sensitivity(p.matrix, s.weights, p.benefit, j)
        top = np.argsort(s.result.ranks)[:SENSITIVITY_SERIES]
        update_lines(
            self.sens_chart,
            grid.tolist(),
            [(self._short(p.alternatives[i]), scores[:, i].tolist()) for i in top],
            f"«{p.criteria[j]}» салмағы",
            "C*",
            marker_x=value,
        )
        current = topsis.topsis(p.matrix, topsis.shift_weight(s.weights, j, value), p.benefit)
        winner = int(np.argmin(current.ranks))
        same = winner == s.winner
        self.sens_text.setText(
            f"Осы салмақта бірінші орында: {p.alternatives[winner]} (C* = {utils.fmt_score(current.closeness[winner])}). "
            + ("Жеңімпаз өзгерген жоқ, шешім тұрақты." if same else "Жеңімпаз өзгерді: шешім осы критерийге сезімтал.")
        )

    # --- Действия -------------------------------------------------------
    def assign(self) -> None:
        """Назначить рекомендованного курьера заказу."""
        if self.solution is None:
            return
        p = self.problem
        courier_id, name = p.ids[self.solution.winner], p.alternatives[self.solution.winner]
        if self.safely(
            lambda: self.ctx.orders.assign_courier(p.order_id, courier_id, self.ctx.actor),
            "Тағайындалды",
            f"{name} тапсырысқа тағайындалды",
        ):
            self.calculate()

    def save(self) -> None:
        """Сохранить расчёт в decision_sessions."""
        if self.solution is None:
            return
        s, p = self.solution, self.problem
        self.safely(
            lambda: self.ctx.decisions.save(
                p.kind, p.title, p.order_id, p.criteria, s.weights.tolist(), s.cr, s.records(), self.ctx.actor
            ),
            "Сақталды",
            "Шешім тарихқа жазылды",
        )

    def _export_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Excel (.xlsx)", lambda: self._export("xlsx"))
        menu.addAction("PDF (.pdf)", lambda: self._export("pdf"))
        menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))

    def _export(self, kind: str) -> None:
        if self.solution is None:
            return
        path = self.save_path("Экспорт", f"sheshim.{kind}", EXCEL_FILTER if kind == "xlsx" else PDF_FILTER)
        if not path:
            return
        s = self.solution
        rows = [
            [r["rank"], r["alternative"], round(r["topsis"], 4), round(r["saw"], 4)]
            for r in sorted(s.records(), key=lambda x: x["rank"])
        ]
        export_service.export_table(
            path, f"Шешім: {self.problem.title}", ["Орын", "Нұсқа", "C* (TOPSIS)", "SAW"], rows, s.explanation
        )
        self.toast("Экспорт дайын", "Нәтиже сақталды")
