"""Расходы (макет, окно 9)."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QMenu, QSizePolicy

from app import config, utils
from app.context import AppContext
from app.models import Expense
from app.services import export_service
from app.services.ai import expense_ai
from app.ui.dialogs.expense_dialog import ExpenseDialog
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog
from app.ui.pages.base import EXCEL_FILTER, PDF_FILTER, Page
from app.ui.widgets.base import Banner, Card, EmptyState, Paginator, SearchBar, button, hbox, label, link_button
from app.ui.widgets.charts import DonutChart, bar_chart, update_bars
from app.ui.widgets.form import combo, select_value
from app.ui.widgets.kpi import KpiCard
from app.ui.widgets.table import Column, DataTable

C = config.COLORS
COLUMNS = [
    Column("code", "№", "mono", 96),
    Column("date", "КҮНІ", "text", 106, "expense_date"),
    Column("category", "САНАТ", "text", 160),
    Column("vehicle", "КӨЛІК", "text", 0),
    Column("courier", "КУРЬЕР", "text", 170),
    Column("amount", "СОМАСЫ", "bold", 104, "amount_num"),
    Column("status", "МӘРТЕБЕ", "badge", 112),
    Column("actions", "", "actions", 80),
]
CATEGORY_COLORS = {
    "Жанармай": "#2563EB",
    "Техникалық қызмет": "#8B5CF6",
    "Жол ақысы": "#0EA5E9",
    "Сақтандыру": "#16A34A",
    "Айыппұлдар": "#EF4444",
    "Басқа": "#94A3B8",
}
CHART_MONTHS = 6
MILLION = 1_000_000
CHART_HEIGHT = 210
ROW_HEIGHT = 44
FINES = "Айыппұлдар"
FUEL = "Жанармай"
EXPORT_HEADERS = ["№", "Күні", "Санат", "Көлік", "Курьер", "Сомасы, ₸", "Мәртебе"]


class ExpensesPage(Page):
    """Показатели, диаграммы и журнал расходов."""

    title = "Шығындар"
    subtitle = "Жанармай, жөндеу, жол ақысы және басқа шығындарды есепке алу"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        layout = self.scrollable()
        self.kpi_total = KpiCard("ШЫҒЫН", "wallet", C["violet"], C["violet_soft"])
        self.kpi_fuel = KpiCard("ЖАНАРМАЙ", "fuel", C["primary"], C["blue_soft"])
        self.kpi_delivery = KpiCard("БІР ЖЕТКІЗУДІҢ ҚҰНЫ", "truck", C["cyan"], C["cyan_soft"])
        self.kpi_fines = KpiCard("АЙЫППҰЛДАР", "alert-triangle", C["red"], C["red_soft"], "Толығырақ")
        self.kpi_fines.link_clicked.connect(self._show_fines)
        layout.addLayout(hbox(self.kpi_total, self.kpi_fuel, self.kpi_delivery, self.kpi_fines, spacing=16))
        layout.addLayout(hbox(self._bars_card(), self._donut_card(), spacing=16))
        self.ai_banner = Banner("", "info", "sparkles")
        layout.addWidget(self.ai_banner)
        layout.addWidget(self._journal_card(), 1)

    def _bars_card(self) -> Card:
        card = Card(margins=18, spacing=6)
        card.body.addLayout(hbox(label("Айлық шығын динамикасы", "h2"), None, label("млн ₸ · соңғы 6 ай", "muted")))
        self.bars = bar_chart()
        self.bars.setMinimumHeight(CHART_HEIGHT)
        card.body.addWidget(self.bars)
        return card

    def _donut_card(self) -> Card:
        card = Card(margins=18, spacing=6)
        self.donut_title = label("", "h2")
        card.body.addWidget(self.donut_title)
        self.donut = DonutChart()
        self.donut.setFixedSize(190, 190)
        self.legend = QGridLayout()
        self.legend.setVerticalSpacing(6)
        self.legend.setHorizontalSpacing(14)
        self.legend.setColumnStretch(1, 1)
        card.body.addLayout(hbox(self.donut, self.legend, spacing=18))
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return card

    def _journal_card(self) -> Card:
        card = Card(margins=0, spacing=0)
        self.search = SearchBar("Көлік, курьер немесе санат бойынша іздеу")
        self.search.setMinimumWidth(220)
        self.search.search_changed.connect(lambda _t: self._reload_first())
        categories = [("Санат: Барлығы", None)] + [
            (f"Санат: {r['name']}", r["id"]) for r in self.ctx.expenses.categories()
        ]
        self.category = combo(categories, "filter")
        self.category.currentIndexChanged.connect(lambda _i: self._reload_first())
        self.export_button = button("Есепті жүктеу", "", "download")
        self.export_button.clicked.connect(self._export_menu)
        add = button("Шығын қосу", "primary", "plus")
        add.clicked.connect(self.add_expense)
        card.body.addLayout(
            hbox(
                label("Шығындар журналы", "h2"),
                self.search,
                self.category,
                self.export_button,
                add,
                spacing=10,
                margins=(18, 14, 18, 12),
            )
        )
        self.table = DataTable(COLUMNS, row_height=ROW_HEIGHT)
        self.table.setFixedHeight(ROW_HEIGHT * config.EXPENSE_PAGE_SIZE + 46)
        self.table.action_triggered.connect(self._on_action)
        self.table.row_activated.connect(lambda row: self.edit_expense(row["id"]))
        self.empty = EmptyState("Шығын табылмады", "wallet")
        self.empty.hide()
        card.body.addWidget(self.table)
        card.body.addWidget(self.empty)
        self.info = label("", "muted")
        self.pager = Paginator(config.EXPENSE_PAGE_SIZE)
        self.pager.page_changed.connect(lambda _p: self.load_journal())
        card.body.addLayout(hbox(self.info, None, self.pager, margins=(18, 10, 18, 10)))
        return card

    # --- Данные ---------------------------------------------------------
    def refresh(self) -> None:
        """Обновить показатели, диаграммы и журнал."""
        self._refresh_kpis()
        self._refresh_charts()
        self._refresh_ai()
        self.load_journal()

    def _refresh_kpis(self) -> None:
        repo = self.ctx.expenses
        start, end = utils.last_complete_month()
        previous = utils.shift_months(start, -1)
        s, e, ps, pe = start.isoformat(), end.isoformat(), previous.isoformat(), start.isoformat()
        total, prev_total = repo.month_total(s, e), repo.month_total(ps, pe)
        change = utils.pct_change(total, prev_total)
        self.kpi_total.findChild(type(self.kpi_total.value), "kpiTitle").setText(
            f"{utils.MONTHS_GENITIVE[start.month - 1].upper()} АЙЫНДАҒЫ ШЫҒЫН"
        )
        share = total / config.MONTHLY_BUDGET * 100
        self.kpi_total.set_data(
            utils.fmt_money(total),
            f"{abs(change):.0f}% {self._month_name(previous)}пен",
            change <= 0,
            change > 0,
            f"Бюджет: {utils.fmt_money(config.MONTHLY_BUDGET)} ({share:.0f}%)",
        )
        fuel, prev_fuel = repo.month_total(s, e, FUEL), repo.month_total(ps, pe, FUEL)
        fuel_change = utils.pct_change(fuel, prev_fuel)
        self.kpi_fuel.set_data(
            utils.fmt_money(fuel),
            f"{abs(fuel_change):.0f}% {self._month_name(previous)}пен",
            fuel_change <= 0,
            fuel_change > 0,
            f"{utils.fmt_int(fuel / config.FUEL_PRICE_PER_L)} литр · {config.FUEL_PRICE_PER_L:.0f} ₸/л",
        )
        count = self._delivered(s, e)
        prev_count = self._delivered(ps, pe)
        cost, prev_cost = total / count if count else 0.0, prev_total / prev_count if prev_count else 0.0
        self.kpi_delivery.set_data(
            utils.fmt_money(cost),
            f"{utils.fmt_int(abs(cost - prev_cost))} ₸ {self._month_name(previous)}пен",
            cost <= prev_cost,
            cost > prev_cost,
            f"{utils.fmt_int(count)} жеткізу",
        )
        fines, prev_fines = repo.month_total(s, e, FINES), repo.month_total(ps, pe, FINES)
        self.kpi_fines.set_data(
            utils.fmt_money(fines),
            f"{utils.fmt_money(abs(fines - prev_fines))} {self._month_name(previous)}пен",
            fines <= prev_fines,
            fines > prev_fines,
            f"{repo.month_count(s, e, FINES)} айыппұл",
        )

    @staticmethod
    def _month_name(month) -> str:
        return utils.MONTHS_GENITIVE[month.month - 1]

    def _delivered(self, start: str, end: str) -> int:
        return int(
            self.ctx.db.scalar(
                "SELECT COUNT(*) FROM orders WHERE status='Жеткізілді' AND date(delivered_at) >= ? AND date(delivered_at) < ?",
                (start, end),
            )
        )

    def _refresh_charts(self) -> None:
        start, end = utils.last_complete_month()
        names, values = [], []
        for offset in range(CHART_MONTHS - 1, -1, -1):
            month = utils.shift_months(start, -offset)
            s, e = utils.month_bounds(month)
            names.append(utils.MONTHS_SHORT[month.month - 1])
            values.append(self.ctx.expenses.month_total(s, e) / MILLION)
        update_bars(self.bars, names, values)
        rows = self.ctx.expenses.by_category(start.isoformat(), end.isoformat())
        total = sum(r["total"] for r in rows) or 1
        month_name = utils.MONTHS_GENITIVE[start.month - 1].capitalize()
        self.donut_title.setText(f"Санаттар бойынша ({month_name})")
        slices = [(r["name"], r["total"], CATEGORY_COLORS.get(r["name"], C["gray"])) for r in rows]
        center = (
            f'<div align="center"><span style="color:#6B7280">{month_name}</span><br>'
            f'<b style="font-size:15px">{utils.fmt_float(total / MILLION, 2)} млн ₸</b></div>'
        )
        self.donut.set_data(slices, center)
        while self.legend.count():
            item = self.legend.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for i, r in enumerate(rows):
            color = CATEGORY_COLORS.get(r["name"], C["gray"])
            self.legend.addWidget(label(f'<span style="color:{color}">■</span>&nbsp;&nbsp;{r["name"]}'), i, 0)
            value = label(utils.fmt_money(r["total"]))
            value.setStyleSheet("font-weight: 600;")
            self.legend.addWidget(value, i, 2)
            self.legend.addWidget(label(f"{r['total'] / total * 100:.0f}%", "muted"), i, 3)

    def _refresh_ai(self) -> None:
        anomalies = expense_ai.find_anomalies(self.ctx.db)
        forecast = expense_ai.forecast_next_month(self.ctx.db)
        parts = []
        if anomalies:
            parts.append(f"<b>{len(anomalies)}</b> аномалды шығын анықталды")
        if forecast:
            parts.append(f"келесі ай болжамы: <b>{utils.fmt_money(forecast.next_value)}</b>")
        self.ai_banner.setVisible(bool(parts))
        self.ai_banner.set_text("ЖИ: " + ", ".join(parts) + ". Толығырақ «ЖИ талдау» бетінде.")

    def _reload_first(self) -> None:
        self.pager.reset()
        self.load_journal()

    def load_journal(self) -> None:
        """Загрузить страницу журнала."""
        repo = self.ctx.expenses
        text, category = self.search.text(), self.category.currentData()
        total = repo.count(text, category)
        self.pager.set_total(total)
        rows = repo.search(text, category, limit=config.EXPENSE_PAGE_SIZE, offset=self.pager.offset)
        self.table.set_rows([self._row(e) for e in rows])
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.info.setText(f"Көрсетілді: {len(rows)} / {total} жазба")

    @staticmethod
    def _row(e: Expense) -> dict:
        return {
            "id": e.id,
            "code": e.code,
            "date": utils.fmt_date(e.expense_date),
            "expense_date": e.expense_date,
            "category": e.category_name,
            "vehicle": e.vehicle_label,
            "courier": e.courier_name,
            "amount": utils.fmt_money(e.amount),
            "amount_num": e.amount,
            "status": e.status,
        }

    # --- Действия -------------------------------------------------------
    def _show_fines(self) -> None:
        index = self.category.findText(f"Санат: {FINES}")
        select_value(self.category, self.category.itemData(index))

    def _on_action(self, action: str, row: dict) -> None:
        if action == "edit":
            self.edit_expense(row["id"])
        else:
            self.delete_expense(row)

    def add_expense(self) -> None:
        """Добавить расход."""
        if ExpenseDialog(self, self.ctx).exec():
            self.toast("Сақталды", "Жаңа шығын қосылды")
            self.data_changed.emit()
            self.refresh()

    def edit_expense(self, expense_id: int) -> None:
        """Изменить расход."""
        expense = self.ctx.expenses.get(expense_id)
        if expense and ExpenseDialog(self, self.ctx, expense).exec():
            self.toast("Сақталды", f"{expense.code} шығыны жаңартылды")
            self.data_changed.emit()
            self.refresh()

    def delete_expense(self, row: dict) -> None:
        """Удалить расход после подтверждения."""
        text = f"<b>{row['code']}</b> шығыны дерекқордан біржола жойылады. Бұл әрекетті қайтару мүмкін емес."
        if ConfirmDeleteDialog(self, "Шығынды жою керек пе?", text).exec():
            if self.safely(lambda: self.ctx.expenses.delete(row["id"]), "Жойылды", f"{row['code']} шығыны жойылды"):
                self.refresh()

    def _export_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Excel (.xlsx)", lambda: self._export("xlsx"))
        menu.addAction("PDF (.pdf)", lambda: self._export("pdf"))
        menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))

    def _export(self, kind: str) -> None:
        path = self.save_path("Есепті жүктеу", f"shygyndar.{kind}", EXCEL_FILTER if kind == "xlsx" else PDF_FILTER)
        if not path:
            return
        rows = self.ctx.expenses.search(self.search.text(), self.category.currentData())
        data = [
            [
                e.code,
                utils.fmt_date(e.expense_date),
                e.category_name,
                e.vehicle_label,
                e.courier_name,
                e.amount,
                e.status,
            ]
            for e in rows
        ]
        export_service.export_table(path, "Шығындар", EXPORT_HEADERS, data)
        self.toast("Экспорт дайын", f"{len(data)} жазба сақталды")


__all__ = ["ExpensesPage", "link_button"]
