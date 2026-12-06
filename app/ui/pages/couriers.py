"""Курьеры (макет, окно 8)."""

from __future__ import annotations

from datetime import date

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout

from app import config, utils
from app.context import AppContext
from app.models import Courier
from app.ui.dialogs.add_order import AddOrderDialog
from app.ui.dialogs.courier_dialog import CourierDialog
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog, MessageDialog
from app.ui.pages.base import PAGE_MARGIN, Page
from app.ui.widgets.base import (
    Avatar,
    Card,
    EmptyState,
    Paginator,
    SearchBar,
    StatusBadge,
    button,
    divider,
    hbox,
    icon_label,
    label,
    vbox,
)
from app.ui.widgets.form import combo
from app.ui.widgets.table import Column, DataTable

C = config.COLORS
FILTER_MAX_WIDTH = 160
COLUMNS = [
    Column("courier", "КУРЬЕР", "avatar", 0),
    Column("vehicle", "КӨЛІК", "vehicle", 150),
    Column("city", "ҚАЛА", "text", 100),
    Column("status", "МӘРТЕБЕ", "badge", 124),
    Column("load", "БҮГІНГІ ТАПСЫРЫС", "progress", 150, "today"),
    Column("rating", "РЕЙТИНГ", "rating", 86),
    Column("actions", "", "actions", 80),
]


class CouriersPage(Page):
    """Таблица курьеров и профиль выбранного курьера."""

    title = "Курьерлер"
    subtitle = "Курьерлер мен көліктер тізімі, жүктемесі және мәртебесі"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.current: Courier | None = None
        self._by_id: dict[int, Courier] = {}
        root = QHBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        root.setSpacing(16)
        root.addWidget(self._table_card(), 70)
        root.addWidget(self._profile_card(), 30)

    def _table_card(self) -> Card:
        card = Card(margins=0, spacing=0)
        self.search = SearchBar("Аты-жөні, телефон немесе көлік нөмірі")
        self.search.search_changed.connect(lambda _t: self._reload_first())
        self.city = combo(
            [("Қала: Барлығы", None)] + [(f"Қала: {c.name}", c.id) for c in self.ctx.cities.list()], "pin"
        )
        self.city.currentIndexChanged.connect(lambda _i: self._reload_first())
        self.status = combo(
            [("Мәртебе: Барлығы", None)] + [(f"Мәртебе: {s}", s) for s in config.COURIER_STATUSES], "filter"
        )
        self.status.currentIndexChanged.connect(lambda _i: self._reload_first())
        self.city.setMaximumWidth(FILTER_MAX_WIDTH)
        self.status.setMaximumWidth(FILTER_MAX_WIDTH)
        add = button("Курьер қосу", "primary", "plus")
        add.clicked.connect(self.add_courier)
        card.body.addLayout(hbox(self.search, self.city, self.status, add, spacing=10, margins=(18, 16, 18, 14)))
        self.table = DataTable(COLUMNS, row_height=64)
        self.table.row_selected.connect(self._on_select)
        self.table.action_triggered.connect(self._on_action)
        self.table.row_activated.connect(lambda row: self.edit_courier(self._by_id[row["id"]]))
        self.empty = EmptyState("Курьер табылмады", "users")
        self.empty.hide()
        card.body.addWidget(self.table, 1)
        card.body.addWidget(self.empty, 1)
        self.info = label("", "muted")
        self.pager = Paginator(config.COURIER_PAGE_SIZE)
        self.pager.page_changed.connect(lambda _p: self.load())
        card.body.addLayout(hbox(self.info, None, self.pager, margins=(18, 14, 18, 14)))
        return card

    def _profile_card(self) -> Card:
        card = Card(margins=20, spacing=10)
        self.avatar = Avatar("", 56)
        self.name = label("", "h2", wrap=True)
        self.since = label("", "small", wrap=True)
        self.badge = StatusBadge()
        card.body.addLayout(hbox(self.avatar, vbox(self.name, self.since, spacing=2), None, self.badge, spacing=12))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        self.fields: dict[str, object] = {}
        for i, title in enumerate(("Телефон", "Көлік", "Базасы", "Жүргізуші куәлігі")):
            value = label("", "h3", wrap=True)
            self.fields[title] = value
            grid.addLayout(vbox(label(title, "small"), value, spacing=1), i // 2, i % 2)
        card.body.addLayout(grid)
        self.stats: dict[str, object] = {}
        box = QFrame()
        box.setObjectName("subCard")
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 8, 8, 8)
        for title in ("Бүгін", "Осы айда", "Уақытында"):
            value = label("0", "metricBig")
            caption = label(title, "small")
            self.stats[title] = value
            row.addLayout(vbox(value, caption, spacing=0))
            row.addStretch(1)
        card.body.addWidget(box)
        card.body.addWidget(label("АҒЫМДАҒЫ ТАПСЫРМА", "section"))
        self.task_box = QFrame()
        self.task_box.setObjectName("infoBanner")
        self.task_title = label("", "h3", wrap=True)
        self.task_title.setStyleSheet(f"color: {C['primary_dark']};")
        self.task_text = label("", "small", wrap=True)
        self.task_text.setStyleSheet(f"color: {C['primary']};")
        self.task_box.setLayout(
            hbox(
                icon_label("route", C["primary"], 18),
                vbox(self.task_title, self.task_text, spacing=2),
                spacing=10,
                margins=(12, 10, 12, 10),
            )
        )
        card.body.addWidget(self.task_box)
        card.body.addStretch(1)
        card.body.addWidget(divider())
        call = button("Қоңырау шалу", "", "phone")
        call.clicked.connect(self.call)
        assign = button("Тапсырыс беру", "primary", "package")
        assign.clicked.connect(self.assign_order)
        card.body.addLayout(hbox(call, assign, spacing=10))
        self.profile_card = card
        return card

    # --- Данные ---------------------------------------------------------
    def on_enter(self, params: dict) -> None:
        """Показать курьера, найденного глобальным поиском."""
        courier_id = params.get("courier_id")
        if courier_id:
            courier = self.ctx.couriers.get(courier_id)
            if courier:
                self.search.blockSignals(True)
                self.search.setText(courier.full_name)
                self.search.blockSignals(False)
                self.pager.reset()
        self.load()

    def refresh(self) -> None:
        """Перечитать страницу."""
        self.load()

    def _reload_first(self) -> None:
        self.pager.reset()
        self.load()

    def load(self) -> None:
        """Загрузить текущую страницу списка."""
        repo = self.ctx.couriers
        text, city, status = self.search.text(), self.city.currentData(), self.status.currentData()
        total = repo.count(text, city, status)
        self.pager.set_total(total)
        couriers = repo.search(text, city, status, config.COURIER_PAGE_SIZE, self.pager.offset)
        self._by_id = {c.id: c for c in couriers}
        self.table.set_rows([self._row(c) for c in couriers])
        self.table.setVisible(bool(couriers))
        self.empty.setVisible(not couriers)
        self.info.setText(f"Көрсетілді: {len(couriers)} / {total} курьер")
        if self.current and self.current.id in self._by_id:
            self.table.select_id(self.current.id)
        else:
            self.table.select_first()

    @staticmethod
    def _row(c: Courier) -> dict:
        return {
            "id": c.id,
            "courier": (c.full_name, utils.fmt_phone_list(c.phone)),
            "vehicle": (c.vehicle_model or "—", c.plate_number),
            "city": c.city_name,
            "status": c.status,
            "load": (str(c.today_orders), c.today_orders / config.MAX_DAILY_ORDERS),
            "today": c.today_orders,
            "rating": c.rating,
        }

    def _on_select(self, row: dict) -> None:
        courier = self.ctx.couriers.get(row["id"])
        if courier:
            self.current = courier
            self._show_profile(courier)

    def _show_profile(self, c: Courier) -> None:
        self.avatar.set_name(c.full_name)
        self.name.setText(c.full_name)
        self.since.setText(f"Курьер-жүргізуші · {date.fromisoformat(c.hired_at).year} жылдан бері")
        self.badge.set_status(c.status)
        self.fields["Телефон"].setText(utils.fmt_phone_list(c.phone))
        self.fields["Көлік"].setText(f"{c.vehicle_model} · {c.plate_number}")
        self.fields["Базасы"].setText(c.city_name)
        self.fields["Жүргізуші куәлігі"].setText(f"{c.license_category} санаты")
        self.stats["Бүгін"].setText(str(c.today_orders))
        self.stats["Осы айда"].setText(str(c.month_orders))
        self.stats["Уақытында"].setText(f"{c.on_time_pct:.0f}%")
        route = self.ctx.routes.current_for_courier(c.id)
        if route:
            self.task_title.setText(f"{route.code} · {route.title}")
            next_stop = next((s for s in route.stops if not s.is_passed), None)
            detail = f"Келесі аялдама: {next_stop.city_name}" if next_stop else "Барлық аялдама өтті"
            if next_stop and next_stop.planned_time:
                detail += f" · Болжам {next_stop.planned_time}"
            self.task_text.setText(detail)
        else:
            self.task_title.setText("Ағымдағы маршрут жоқ")
            self.task_text.setText("Курьерге жаңа тапсырыс беруге болады")

    # --- Действия -------------------------------------------------------
    def _on_action(self, action: str, row: dict) -> None:
        courier = self._by_id[row["id"]]
        if action == "edit":
            self.edit_courier(courier)
        else:
            self.delete_courier(courier)

    def add_courier(self) -> None:
        """Добавить курьера."""
        if CourierDialog(self, self.ctx).exec():
            self.toast("Сақталды", "Жаңа курьер қосылды")
            self.data_changed.emit()
            self.load()

    def edit_courier(self, courier: Courier) -> None:
        """Изменить курьера."""
        if CourierDialog(self, self.ctx, courier).exec():
            self.toast("Сақталды", f"{courier.full_name} деректері жаңартылды")
            self.data_changed.emit()
            self.load()

    def delete_courier(self, courier: Courier) -> None:
        """Удалить курьера после подтверждения."""
        text = f"<b>{courier.full_name}</b> дерекқордан біржола жойылады. Оның тапсырыстары курьерсіз қалады."
        if ConfirmDeleteDialog(self, "Курьерді жою керек пе?", text).exec():
            if self.safely(lambda: self.ctx.couriers.delete(courier.id), "Жойылды", f"{courier.full_name} жойылды"):
                self.current = None
                self.load()

    def call(self) -> None:
        """Показать номер и скопировать его в буфер обмена."""
        if self.current is None:
            return
        QGuiApplication.clipboard().setText(self.current.phone)
        MessageDialog(
            self, self.current.full_name, f"{self.current.phone}\nНөмір алмасу буферіне көшірілді.", "phone"
        ).exec()

    def assign_order(self) -> None:
        """Открыть форму заказа с выбранным курьером."""
        if self.current is None:
            return
        dialog = AddOrderDialog(self, self.ctx, self.current.id)
        dialog.saved.connect(self._on_order_saved)
        dialog.exec()

    def _on_order_saved(self, code: str) -> None:
        self.toast("Сақталды", f"{code} тапсырысы курьерге берілді")
        self.data_changed.emit()
        self.load()
