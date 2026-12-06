"""Просмотр и поиск заказов (макет, окно 3)."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import QGridLayout, QMenu, QTabBar, QWidget

from app import config, utils
from app.context import AppContext
from app.models import Order, OrderFilters
from app.services import export_service
from app.ui.dialogs.add_order import AddOrderDialog
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog, order_delete_text
from app.ui.pages.base import EXCEL_FILTER, PDF_FILTER, Page
from app.ui.widgets.base import Card, EmptyState, Paginator, SearchBar, button, hbox, label
from app.ui.widgets.form import DateRangeButton, combo, select_value
from app.ui.widgets.table import Column, DataTable

COLUMNS = [
    Column("check", "", "check", 44),
    Column("code", "№", "mono", 80, "id"),
    Column("client", "КЛИЕНТ", "two_line", 0),
    Column("route", "БАҒЫТ", "route", 200),
    Column("weight", "САЛМАҚ", "text", 90, "weight_kg"),
    Column("price", "ҚҰНЫ", "bold", 90, "price_num"),
    Column("courier", "КУРЬЕР", "text", 150),
    Column("status", "МӘРТЕБЕ", "badge", 136),
    Column("date", "КҮНІ", "text", 96, "created_at"),
    Column("actions", "", "actions", 84),
]
EXPORT_HEADERS = ["№", "Клиент", "Телефон", "Бағыт", "Салмақ, кг", "Құны, ₸", "Курьер", "Мәртебе", "Күні"]
NARROW_WIDTH = 1260
TABS = (
    ("Барлығы", None),
    ("Жаңа", config.ORDER_NEW),
    ("Жолда", config.ORDER_ON_WAY),
    ("Жеткізілді", config.ORDER_DELIVERED),
    ("Кешіктірілді", config.ORDER_LATE),
    ("Бас тартылды", config.ORDER_CANCELLED),
)
DEFAULT_DAYS_BACK = 2


class OrdersPage(Page):
    """Таблица заказов с поиском, фильтрами, вкладками и пагинацией."""

    title = "Тапсырыстар"
    subtitle = "Барлық тапсырыстарды қарау, іздеу және сүзу"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.sort_key = "code"
        self.sort_desc = True
        self.status: str | None = None
        layout = self.scrollable()
        card = Card(margins=0, spacing=0)
        card.body.addLayout(self._toolbar())
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        for text, _status in TABS:
            self.tabs.addTab(text)
        self.tabs.currentChanged.connect(self._on_tab)
        tab_row = hbox(self.tabs, None, margins=(16, 0, 16, 0))
        card.body.addLayout(tab_row)
        self.table = DataTable(COLUMNS)
        self.table.setMinimumHeight(self.table.verticalHeader().defaultSectionSize() * config.DEFAULT_PAGE_SIZE + 46)
        self.table.action_triggered.connect(self._on_action)
        self.table.row_activated.connect(lambda row: self._edit(row["id"]))
        self.table.checked_changed.connect(self._update_info)
        self.table.sort_requested.connect(self._on_sort)
        self.empty = EmptyState("Сүзгіге сәйкес тапсырыс табылмады", "package")
        self.empty.hide()
        card.body.addWidget(self.table, 1)
        card.body.addWidget(self.empty, 1)
        self.info = label("", "muted")
        self.pager = Paginator(config.DEFAULT_PAGE_SIZE)
        self.pager.page_changed.connect(lambda _p: self.load())
        card.body.addLayout(hbox(self.info, None, self.pager, margins=(18, 14, 18, 14)))
        layout.addWidget(card, 1)

    def _toolbar(self) -> QGridLayout:
        self.search = SearchBar("Нөмір, клиент, телефон...")
        self.search.setMinimumWidth(170)
        self.search.search_changed.connect(lambda _t: self._reload_first())
        cities = [("Қала: Барлығы", None)] + [(f"Қала: {c.name}", c.id) for c in self.ctx.cities.list()]
        self.city = combo(cities, "pin")
        self.city.currentIndexChanged.connect(lambda _i: self._reload_first())
        statuses = [("Мәртебе: Барлығы", None)] + [(f"Мәртебе: {s}", s) for s in config.ORDER_STATUSES]
        self.status_combo = combo(statuses, "filter")
        self.status_combo.currentIndexChanged.connect(self._on_status_combo)
        today = date.today()
        self.dates = DateRangeButton(today - timedelta(days=DEFAULT_DAYS_BACK), today)
        self.dates.range_changed.connect(self._reload_first)
        self.export_button = button("Экспорт", "", "download")
        self.export_button.clicked.connect(self._export_menu)
        edit = button("Өңдеу", "", "pencil")
        edit.clicked.connect(self._edit_selected)
        delete = button("Жою", "dangerOutline", "trash")
        delete.clicked.connect(self._delete_selected)
        add = button("Жаңа", "primary", "plus")
        add.clicked.connect(self.add_order)
        self.filters = [self.search, self.city, self.status_combo, self.dates]
        self.actions_ = [self.export_button, edit, delete, add]
        self.toolbar = QGridLayout()
        self.toolbar.setContentsMargins(18, 16, 18, 8)
        self.toolbar.setHorizontalSpacing(10)
        self.toolbar.setVerticalSpacing(10)
        self._layout_toolbar(False)
        return self.toolbar

    def _layout_toolbar(self, narrow: bool) -> None:
        """Разместить кнопки в одну или две строки в зависимости от ширины."""
        self._narrow = narrow
        for i, widget in enumerate(self.filters):
            self.toolbar.addWidget(widget, 0, i)
        self.toolbar.setColumnStretch(0, 1)
        row, start = (1, 0) if narrow else (0, len(self.filters))
        if narrow:
            holder = hbox(None, *self.actions_, spacing=10)
            container = QWidget()
            container.setLayout(holder)
            self.toolbar.addWidget(container, 1, 0, 1, len(self.filters))
        else:
            for i, widget in enumerate(self.actions_):
                self.toolbar.addWidget(widget, row, start + i)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Перестроить панель инструментов при смене ширины."""
        super().resizeEvent(event)
        narrow = self.width() < NARROW_WIDTH
        if narrow != self._narrow:
            self._layout_toolbar(narrow)

    # --- Загрузка -------------------------------------------------------
    def on_enter(self, params: dict) -> None:
        """Применить параметры перехода (например, статус с панели)."""
        if "status" in params:
            self.dates.start, self.dates.end = None, None
            self.dates._refresh()
            statuses = [s for _t, s in TABS]
            self.tabs.setCurrentIndex(statuses.index(params["status"]))
            self.status = params["status"]
        self._reload_first()

    def refresh(self) -> None:
        """Перечитать текущую страницу."""
        self.load()

    def _filters(self) -> OrderFilters:
        start, end = self.dates.start, self.dates.end
        return OrderFilters(
            text=self.search.text(),
            city_id=self.city.currentData(),
            status=self.status,
            date_from=start.isoformat() if start else None,
            date_to=end.isoformat() if end else None,
        )

    def _reload_first(self) -> None:
        self.pager.reset()
        self.load()

    def load(self) -> None:
        """Загрузить страницу заказов и обновить счётчики."""
        filters = self._filters()
        repo = self.ctx.orders
        total = repo.count(filters)
        self.pager.set_total(total)
        orders = repo.search(filters, config.DEFAULT_PAGE_SIZE, self.pager.offset, self.sort_key, self.sort_desc)
        self.table.set_rows([self._row(o) for o in orders])
        self.table.setVisible(bool(orders))
        self.empty.setVisible(not orders)
        counts = repo.status_counts(filters)
        for index, (text, status) in enumerate(TABS):
            count = sum(counts.values()) if status is None else counts.get(status, 0)
            self.tabs.setTabText(index, f"{text}   {count}")
        self._total = total
        self._update_info()

    @staticmethod
    def _row(order: Order) -> dict:
        return {
            "id": order.id,
            "code": order.code,
            "client": (order.client_name, utils.fmt_phone_list(order.phone)),
            "route": (order.city_from_name, order.city_to_name),
            "weight": f"{utils.fmt_float(order.weight_kg)} кг",
            "weight_kg": order.weight_kg,
            "price": utils.fmt_money(order.price),
            "price_num": order.price,
            "courier": order.courier_name or "—",
            "status": order.status,
            "date": utils.fmt_date(order.created_at),
            "created_at": order.created_at,
            "client_name": order.client_name,
        }

    def _update_info(self) -> None:
        total = getattr(self, "_total", 0)
        first = self.pager.offset + 1 if total else 0
        last = min(self.pager.offset + config.DEFAULT_PAGE_SIZE, total)
        selected = len(self.table.model_.checked)
        self.info.setText(f"Көрсетілді: {first}–{last} / {total} жазба · Таңдалды: {selected}")

    # --- События --------------------------------------------------------
    def _on_tab(self, index: int) -> None:
        self.status = TABS[index][1]
        self.status_combo.blockSignals(True)
        select_value(self.status_combo, self.status)
        self.status_combo.blockSignals(False)
        self._reload_first()

    def _on_status_combo(self, _index: int) -> None:
        status = self.status_combo.currentData()
        self.tabs.setCurrentIndex([s for _t, s in TABS].index(status))

    def _on_sort(self, key: str, descending: bool) -> None:
        self.sort_key, self.sort_desc = key, descending
        self.load()

    def _on_action(self, action: str, row: dict) -> None:
        if action == "edit":
            self._edit(row["id"])
        else:
            self._confirm_delete([row])

    def _edit(self, order_id: int) -> None:
        self.go(config.PAGE_EDIT_ORDER, order_id=order_id)

    def _selection(self) -> list[dict]:
        rows = self.table.checked_rows()
        if rows:
            return rows
        current = self.table.current_row()
        return [current] if current else []

    def _edit_selected(self) -> None:
        rows = self._selection()
        if not rows:
            self.toast("Таңдалмады", "Алдымен тапсырысты таңдаңыз", True)
            return
        self._edit(rows[0]["id"])

    def _delete_selected(self) -> None:
        rows = self._selection()
        if not rows:
            self.toast("Таңдалмады", "Алдымен тапсырысты таңдаңыз", True)
            return
        self._confirm_delete(rows)

    def _confirm_delete(self, rows: list[dict]) -> None:
        if len(rows) == 1:
            text = order_delete_text(rows[0]["code"], rows[0]["client_name"])
            message = f"{rows[0]['code']} тапсырысы жойылды"
        else:
            text = (
                f"Таңдалған <b>{len(rows)}</b> тапсырыс дерекқордан біржола жойылады. Бұл әрекетті қайтару мүмкін емес."
            )
            message = f"{len(rows)} тапсырыс жойылды"
        dialog = ConfirmDeleteDialog(self, "Тапсырысты жою керек пе?", text)
        if dialog.exec():
            ids = [r["id"] for r in rows]
            if self.safely(lambda: self.ctx.orders.delete_many(ids), "Жойылды", message):
                self.load()

    def add_order(self, courier_id: int | None = None) -> None:
        """Открыть диалог нового заказа."""
        dialog = AddOrderDialog(self, self.ctx, courier_id if isinstance(courier_id, int) else None)
        dialog.saved.connect(self._on_saved)
        dialog.exec()

    def _on_saved(self, code: str) -> None:
        self.toast("Сақталды", f"{code} тапсырысы сәтті қосылды")
        self.data_changed.emit()
        self.load()

    def _export_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Excel (.xlsx)", lambda: self._export("xlsx"))
        menu.addAction("PDF (.pdf)", lambda: self._export("pdf"))
        menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))

    def _export(self, kind: str) -> None:
        rows = self.ctx.orders.search(self._filters(), descending=True)
        data = [
            [
                o.code,
                o.client_name,
                o.phone,
                f"{o.city_from_name} → {o.city_to_name}",
                o.weight_kg,
                o.price,
                o.courier_name,
                o.status,
                utils.fmt_date(o.created_at),
            ]
            for o in rows
        ]
        file_filter = EXCEL_FILTER if kind == "xlsx" else PDF_FILTER
        path = self.save_path("Экспорт", f"tapsyrystar.{kind}", file_filter)
        if not path:
            return
        export_service.export_table(path, "Тапсырыстар", EXPORT_HEADERS, data)
        self.toast("Экспорт дайын", f"{len(data)} жазба сақталды")
