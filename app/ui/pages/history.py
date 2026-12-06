"""Әрекеттер тарихы: журнал действий, сохранённые решения и прогнозы ИИ."""

from __future__ import annotations

import json
from datetime import date, timedelta

from PySide6.QtWidgets import QHeaderView, QTableWidget, QTabWidget, QVBoxLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.db.repositories.action_log import CATEGORIES
from app.services import validation
from app.ui.pages.base import PAGE_MARGIN, Page
from app.ui.widgets.base import Card, SearchBar, button, hbox, label, vbox
from app.ui.widgets.form import Field, combo, date_edit, from_qdate
from app.ui.widgets.simple_table import fill, read_only_table

DEFAULT_PERIOD_DAYS = 30
ALL = "Барлығы"
LOG_HEADERS = ["Уақыты", "Пайдаланушы", "Санат", "Әрекет", "Толығырақ"]
SESSION_HEADERS = ["Уақыты", "Есеп", "Тақырып", "Жеңімпаз", "TOPSIS", "CR", "Кім сақтады"]
RESULT_HEADERS = ["Орын", "Балама", "TOPSIS", "SAW"]
AI_HEADERS = ["Уақыты", "Тапсырыс", "Болжам, сағ", "Кешігу ықт.", "Қауіп", "Сенімділік"]
TASK_NAMES = {"courier": "Курьер таңдау", "route": "Маршрут таңдау"}


class HistoryPage(Page):
    """История операций; обычный пользователь видит только свои действия, Әкімші — все."""

    title = "Әрекеттер тарихы"
    subtitle = "Орындалған әрекеттер, сақталған шешімдер және ЖИ болжамдары"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, 12, PAGE_MARGIN, PAGE_MARGIN)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._log_tab(), "Әрекеттер журналы")
        self.tabs.addTab(self._decisions_tab(), "Шешімдер тарихы")
        self.tabs.addTab(self._ai_tab(), "ЖИ болжамдары")
        self.tabs.tabBar().setUsesScrollButtons(False)
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        root.addWidget(self.tabs)

    @staticmethod
    def fit_columns(table: QTableWidget) -> None:
        """Ширина по содержимому, последний столбец занимает остаток."""
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(table.columnCount() - 1, QHeaderView.ResizeMode.Stretch)

    @property
    def is_admin(self) -> bool:
        return self.ctx.user is not None and self.ctx.user.role_name == config.ROLE_ADMIN

    # --- Журнал действий ------------------------------------------------
    def _log_tab(self) -> QWidget:
        tab = QWidget()
        self.search = SearchBar("Әрекет, пайдаланушы немесе мәтін бойынша іздеу...")
        self.search.textChanged.connect(lambda _t: self.load_log())
        self.category = combo([(ALL, None)] + [(c, c) for c in CATEGORIES], "filter")
        self.category.currentIndexChanged.connect(lambda _i: self.load_log())
        self.scope = combo([("Менің әрекеттерім", "mine"), ("Барлық пайдаланушылар", "all")], "users")
        self.scope.currentIndexChanged.connect(lambda _i: self.load_log())
        self.scope_field = Field("Кімнің", self.scope)
        self.date_from = date_edit(date.today() - timedelta(days=DEFAULT_PERIOD_DAYS))
        self.date_to = date_edit(date.today())
        self.period_field = Field("Кезең соңы", self.date_to)
        show = button("Көрсету", "primary", "search")
        show.clicked.connect(self.load_log)
        filters = hbox(
            Field("Іздеу", self.search),
            Field("Санат", self.category),
            self.scope_field,
            Field("Кезең басы", self.date_from),
            self.period_field,
            vbox(None, show),
            spacing=12,
        )
        filters.setStretch(0, 3)
        card = Card(margins=14)
        self.log_info = label("", "muted")
        card.body.addLayout(filters)
        card.body.addLayout(hbox(label("Журнал", "h2"), None, self.log_info))
        self.log_table = read_only_table()
        card.body.addWidget(self.log_table, 1)
        tab.setLayout(vbox(card, margins=(0, 12, 0, 0)))
        return tab

    def load_log(self) -> None:
        """Перечитать журнал с учётом фильтров."""
        start, end = from_qdate(self.date_from.date()), from_qdate(self.date_to.date())
        if not self.period_field.set_error(validation.validate_date_range(start, end)):
            return
        only_mine = not self.is_admin or self.scope.currentData() == "mine"
        rows = self.ctx.actions.search(
            self.search.text(),
            self.category.currentData(),
            self.ctx.user.id if only_mine else None,
            start.isoformat(),
            end.isoformat(),
        )
        fill(
            self.log_table,
            LOG_HEADERS,
            [[utils.fmt_datetime(r["created_at"]), r["actor"], r["category"], r["action"], r["details"]] for r in rows],
            stretch_first=False,
        )
        self.fit_columns(self.log_table)
        self.log_info.setText(f"Табылды: {len(rows)} жазба")

    # --- Сохранённые решения --------------------------------------------
    def _decisions_tab(self) -> QWidget:
        tab = QWidget()
        sessions = Card(margins=14)
        sessions.body.addWidget(label("Сақталған есептеулер (AHP + TOPSIS)", "h2"))
        self.sessions_table = read_only_table()
        self.sessions_table.itemSelectionChanged.connect(self._show_results)
        sessions.body.addWidget(self.sessions_table, 1)
        results = Card(margins=14)
        self.results_title = label("Таңдалған есептеудің рейтингі", "h2")
        results.body.addWidget(self.results_title)
        self.results_table = read_only_table()
        results.body.addWidget(self.results_table, 1)
        layout = hbox(sessions, results, spacing=16)
        layout.setStretch(0, 3)
        layout.setStretch(1, 2)
        tab.setLayout(vbox(layout, margins=(0, 12, 0, 0)))
        return tab

    def load_decisions(self) -> None:
        """Показать сохранённые сеансы принятия решений."""
        self._sessions = list(self.ctx.decisions.sessions())
        fill(
            self.sessions_table,
            SESSION_HEADERS,
            [
                [
                    utils.fmt_datetime(s["created_at"]),
                    TASK_NAMES.get(s["task_type"], s["task_type"]),
                    s["title"],
                    s["winner"],
                    utils.fmt_float(s["winner_score"], 3),
                    utils.fmt_float(s["cr"], 3),
                    s["created_by"],
                ]
                for s in self._sessions
            ],
            stretch_first=False,
        )
        self.fit_columns(self.sessions_table)
        if self._sessions:
            self.sessions_table.selectRow(0)
        else:
            fill(self.results_table, RESULT_HEADERS, [])

    def _show_results(self) -> None:
        row = self.sessions_table.currentRow()
        if not 0 <= row < len(getattr(self, "_sessions", [])):
            return
        session = self._sessions[row]
        criteria = ", ".join(json.loads(session["criteria"]))
        self.results_title.setText(f"Рейтинг · {session['title']}")
        self.results_title.setToolTip(f"Критерийлер: {criteria}")
        results = self.ctx.decisions.results(session["id"])
        fill(
            self.results_table,
            RESULT_HEADERS,
            [[r["rank"], r["alternative"], utils.fmt_float(r["topsis_score"], 3), utils.fmt_float(r["saw_score"], 3)] for r in results],
            highlight_row=0 if results else None,
            stretch_first=False,
        )
        self.fit_columns(self.results_table)

    # --- Прогнозы ИИ ----------------------------------------------------
    def _ai_tab(self) -> QWidget:
        tab = QWidget()
        card = Card(margins=14)
        card.body.addWidget(label("ЖИ болжамдарының журналы (ai_predictions)", "h2"))
        self.ai_table = read_only_table()
        card.body.addWidget(self.ai_table, 1)
        tab.setLayout(vbox(card, margins=(0, 12, 0, 0)))
        return tab

    def load_ai(self) -> None:
        """Показать последние прогнозы ИИ."""
        rows = self.ctx.ai_log.recent()
        fill(
            self.ai_table,
            AI_HEADERS,
            [
                [
                    utils.fmt_datetime(r["created_at"]),
                    r["order_code"],
                    utils.fmt_float(r["predicted_hours"], 1),
                    f"{r['late_probability'] * 100:.0f}%",
                    r["risk_level"],
                    f"{r['confidence'] * 100:.0f}%",
                ]
                for r in rows
            ],
            stretch_first=False,
        )
        self.fit_columns(self.ai_table)

    def refresh(self) -> None:
        """Обновить текущую вкладку."""
        self.scope_field.setVisible(self.is_admin)
        loaders = (self.load_log, self.load_decisions, self.load_ai)
        loaders[self.tabs.currentIndex()]()


__all__ = ["HistoryPage"]
