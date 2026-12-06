"""Редактирование заказа (макет, окна 5–6)."""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QWidget

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import Order
from app.services import pricing_service, validation
from app.services.ai.predictor import OrderInput, get_predictor
from app.ui import icons
from app.ui.dialogs.explain_dialog import ExplainDialog
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog, order_delete_text
from app.ui.pages.base import Page
from app.ui.widgets.base import Banner, Card, StatusBadge, button, divider, hbox, label, link_button, vbox
from app.ui.widgets.form import Field, combo, line_edit, select_value
from app.ui.widgets.map_widget import MapRoute, MapWidget
from app.ui.widgets.timeline import CURRENT, DONE, PENDING, Timeline, TimelineItem

logger = logging.getLogger(__name__)
C = config.COLORS
NO_COURIER = 0


class EditOrderPage(Page):
    """Форма заказа, мини-карта и история статусов."""

    title = "Тапсырысты өңдеу"
    subtitle = "Тапсырыс деректерін өзгерту, мәртебесін жаңарту немесе жою"
    nav_key = config.PAGE_ORDERS

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.order: Order | None = None
        self._loading = False
        layout = self.scrollable()
        back = link_button("Тапсырыстар")
        back.setStyleSheet("color: #6B7280; font-weight: 400;")
        back.clicked.connect(lambda: self.go(config.PAGE_ORDERS))
        self.crumb_code = QLabel()
        self.crumb_code.setStyleSheet("font-weight: 700;")
        layout.addLayout(
            hbox(
                back,
                label(">", "muted"),
                self.crumb_code,
                label(">", "muted"),
                label("Өңдеу", "muted"),
                None,
                spacing=10,
            )
        )
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self._form_card(), 62)
        row.addLayout(self._side_column(), 38)
        layout.addLayout(row, 1)

    def _form_card(self) -> Card:
        card = Card(margins=22, spacing=10)
        self.heading = label("", "h2")
        self.badge = StatusBadge()
        card.body.addLayout(hbox(self.heading, None, self.badge))
        cities = [(c.name, c.id) for c in self.ctx.cities.list()]
        self.client = line_edit("", "user")
        self.phone = line_edit("+7 (7XX) XXX-XX-XX", "phone")
        self.city_from = combo(cities, "pin")
        self.city_to = combo(cities, "pin")
        self.address = line_edit()
        self.weight = line_edit()
        self.price = line_edit("", "dollar")
        self.courier = combo([("Тағайындалмаған", NO_COURIER)], "truck")
        self.status = combo([(s, s) for s in config.ORDER_STATUSES], "refresh")
        self.client_field = Field("Клиенттің аты-жөні / ұйым", self.client, True)
        self.phone_field = Field("Телефон нөмірі", self.phone, True)
        self.to_field = Field("Жеткізу қаласы", self.city_to, True)
        self.address_field = Field("Жеткізу мекенжайы", self.address, True)
        self.weight_field = Field("Салмағы (кг)", self.weight, True)
        self.price_field = Field("Құны (₸)", self.price)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(self.client_field, 0, 0)
        grid.addWidget(self.phone_field, 0, 1)
        grid.addWidget(Field("Жөнелту қаласы", self.city_from, True), 1, 0)
        grid.addWidget(self.to_field, 1, 1)
        grid.addWidget(self.address_field, 2, 0, 1, 2)
        grid.addWidget(self.weight_field, 3, 0)
        grid.addWidget(self.price_field, 3, 1)
        grid.addWidget(Field("Курьер", self.courier), 4, 0)
        grid.addWidget(Field("Мәртебе", self.status), 4, 1)
        card.body.addLayout(grid)
        self.changes = Banner("", "warn")
        card.body.addWidget(self.changes)
        self.ai_banner = Banner("", "info", "sparkles")
        card.body.addWidget(self.ai_banner)
        why = link_button("Неге осындай нәтиже?")
        why.clicked.connect(self._explain)
        self.why_link = why
        card.body.addWidget(why)
        card.body.addWidget(divider())
        delete = button("Тапсырысты жою", "dangerSoft", "trash")
        delete.clicked.connect(self.delete)
        cancel = button("Болдырмау")
        cancel.clicked.connect(lambda: self.go(config.PAGE_ORDERS))
        save = button("Өзгерістерді сақтау", "primary", "save")
        save.clicked.connect(self.save)
        self.save_button = save
        card.body.addLayout(hbox(delete, None, cancel, save, spacing=10))
        card.body.addStretch(1)
        self._connect_tracking()
        return card

    def _side_column(self):
        map_card = Card(margins=16, spacing=8)
        self.route_info = label("", "muted")
        map_card.body.addLayout(hbox(label("Маршрут", "h2"), None, self.route_info))
        self.map = MapWidget(self.ctx.cities.list(), controls=False)
        self.map.setFixedHeight(240)
        map_card.body.addWidget(self.map)
        history_card = Card(margins=18, spacing=10)
        history_card.body.addWidget(label("Мәртебе тарихы", "h2"))
        self.timeline = Timeline()
        history_card.body.addWidget(self.timeline, 1)
        return vbox(map_card, history_card, None, spacing=16)

    def _connect_tracking(self) -> None:
        for widget in (self.client, self.phone, self.address, self.price):
            widget.textChanged.connect(self._track)
        self.weight.textChanged.connect(self._on_weight)
        for widget in (self.city_from, self.city_to, self.courier, self.status):
            widget.currentIndexChanged.connect(self._track)

    # --- Загрузка -------------------------------------------------------
    def on_enter(self, params: dict) -> None:
        """Загрузить заказ, переданный при переходе."""
        order_id = params.get("order_id") or (self.order.id if self.order else None)
        if order_id is None:
            self.go(config.PAGE_ORDERS)
            return
        self.order = self.ctx.orders.get(order_id)
        if self.order is None:
            self.toast("Табылмады", "Тапсырыс дерекқорда жоқ", True)
            self.go(config.PAGE_ORDERS)
            return
        self._load_order()

    def _load_order(self) -> None:
        order = self.order
        self._loading = True
        self.courier.clear()
        qicon = icons.icon("truck", "#6B7280", 17)
        self.courier.addItem(qicon, "Тағайындалмаған", NO_COURIER)
        for courier in self.ctx.couriers.search():
            self.courier.addItem(qicon, f"{courier.full_name}", courier.id)
        self.client.setText(order.client_name)
        self.phone.setText(utils.fmt_phone(order.phone))
        select_value(self.city_from, order.city_from)
        select_value(self.city_to, order.city_to)
        self.address.setText(order.address)
        self.weight.setText(utils.fmt_float(order.weight_kg))
        self.price.setText(utils.fmt_int(order.price))
        select_value(self.courier, order.courier_id or NO_COURIER)
        select_value(self.status, order.status)
        self._loading = False
        self.crumb_code.setText(order.code)
        self.heading.setText(f"Тапсырысты өңдеу — {order.code}")
        self.badge.set_status(order.status)
        for field in (
            self.client_field,
            self.phone_field,
            self.to_field,
            self.address_field,
            self.weight_field,
            self.price_field,
        ):
            field.set_error(None)
        self._load_side()
        self._track()
        self._update_ai()

    def _load_side(self) -> None:
        order = self.order
        start, end = self.ctx.cities.get(order.city_from), self.ctx.cities.get(order.city_to)
        distance = self.ctx.cities.distance(order.city_from, order.city_to)
        self.route_info.setText(f"{start.name} → {end.name} · {utils.fmt_int(distance)} км")
        self.map.clear_routes()
        points = [(start.lat, start.lon), (end.lat, end.lon)]
        self.map.add_route(MapRoute(points, C["primary"], width=3, marker_at=0.5))
        self.map.highlight_cities([start.name, end.name])
        self.map.focus_on(points, margin=150)
        self.timeline.set_items(self._timeline_items())

    def _timeline_items(self) -> list[TimelineItem]:
        order = self.order
        events = self.ctx.orders.history(order.id)
        items = []
        for i, event in enumerate(events):
            last = i == len(events) - 1 and order.status not in (config.ORDER_DELIVERED, config.ORDER_CANCELLED)
            items.append(
                TimelineItem(
                    event.comment or event.status,
                    f"{utils.fmt_datetime(event.changed_at)} · {event.changed_by}",
                    CURRENT if last else DONE,
                )
            )
        if order.status not in (config.ORDER_DELIVERED, config.ORDER_CANCELLED):
            items.append(TimelineItem(config.ORDER_DELIVERED, f"Болжам: {utils.fmt_date(order.planned_date)}", PENDING))
        return items

    # --- Отслеживание изменений -----------------------------------------
    def _weight_num(self) -> float | None:
        return validation.parse_number(self.weight.text()) if self.weight.text().strip() else None

    def _on_weight(self) -> None:
        """Автоматически пересчитать цену при изменении веса."""
        if self._loading or self.order is None:
            return
        value = self._weight_num()
        if value is not None and validation.validate_weight(self.weight.text()) is None:
            tariff = self.ctx.tariffs.get(self.order.tariff_id)
            price = pricing_service.reprice_for_weight(self.order.price, self.order.weight_kg, value, tariff)
            self.price.blockSignals(True)
            self.price.setText(utils.fmt_int(price))
            self.price.blockSignals(False)
        self._track()
        self._update_ai()

    def _changes(self) -> list[str]:
        """Список изменённых полей в формате «Название (было → стало)»."""
        o = self.order
        out: list[str] = []

        def add(title: str, old: str, new: str) -> None:
            if old != new:
                out.append(f"<b>{title}</b> ({old} → {new})")

        add("Клиент", o.client_name, self.client.text().strip())
        add("Телефон", utils.fmt_phone(o.phone), utils.fmt_phone(self.phone.text()))
        add("Жөнелту", self.ctx.cities.get(o.city_from).name, self.city_from.currentText())
        add("Жеткізу", self.ctx.cities.get(o.city_to).name, self.city_to.currentText())
        add("Мекенжай", o.address, self.address.text().strip())
        weight = self._weight_num()
        if weight is not None and weight != o.weight_kg:
            out.append(f"<b>Салмағы</b> ({utils.fmt_float(o.weight_kg)} → {utils.fmt_float(weight)} кг)")
        price = validation.parse_number(self.price.text()) if self.price.text().strip() else None
        if price is not None and price != o.price:
            out.append(f"<b>Құны</b> ({utils.fmt_int(o.price)} → {utils.fmt_money(price)})")
        if (o.courier_id or NO_COURIER) != self.courier.currentData():
            add("Курьер", o.courier_name or "—", self.courier.currentText())
        add("Мәртебе", o.status, self.status.currentText())
        return out

    def _track(self) -> None:
        if self._loading or self.order is None:
            return
        changed = self._changes()
        self.changes.setVisible(bool(changed))
        self.changes.set_text("Өзгертілген өрістер: " + ", ".join(changed))
        self.save_button.setEnabled(bool(changed))

    def _prediction(self):
        predictor = get_predictor()
        weight = self._weight_num()
        if not predictor.available or self.order is None or self.city_from.currentData() == self.city_to.currentData():
            return None
        courier = self.courier.currentData() or None
        data = OrderInput.from_ids(
            self.ctx, self.city_from.currentData(), self.city_to.currentData(), weight or self.order.weight_kg, courier
        )
        return predictor.predict(data)

    def _update_ai(self) -> None:
        result = self._prediction()
        self.ai_banner.setVisible(result is not None)
        self.why_link.setVisible(result is not None)
        if result:
            self.ai_banner.set_text(result.headline())

    def _explain(self) -> None:
        result = self._prediction()
        if result:
            ExplainDialog(self, self.order.code, result).exec()

    # --- Действия -------------------------------------------------------
    def _validate(self) -> bool:
        checks = [
            self.client_field.set_error(validation.validate_name(self.client.text())),
            self.phone_field.set_error(validation.validate_phone(self.phone.text())),
            self.to_field.set_error(
                validation.validate_cities(self.city_from.currentData(), self.city_to.currentData())
            ),
            self.address_field.set_error(validation.validate_address(self.address.text())),
            self.weight_field.set_error(validation.validate_weight(self.weight.text())),
            self.price_field.set_error(validation.validate_non_negative(self.price.text())),
        ]
        return all(checks)

    def save(self) -> None:
        """Сохранить изменения заказа."""
        if not self._validate():
            return
        o = self.order
        o.client_name = self.client.text().strip()
        o.phone = utils.fmt_phone(self.phone.text())
        o.city_from, o.city_to = self.city_from.currentData(), self.city_to.currentData()
        o.city_to_name = self.city_to.currentText()
        o.address = self.address.text().strip()
        o.weight_kg = self._weight_num()
        o.price = validation.parse_number(self.price.text())
        o.courier_id = self.courier.currentData() or None
        o.status = self.status.currentText()
        try:
            self.ctx.orders.update(o, self.ctx.actor)
        except DatabaseError as error:
            self.toast("Қате", str(error), True)
            return
        self.toast("Сақталды", f"{o.code} тапсырысы сәтті жаңартылды")
        self.data_changed.emit()
        self.order = self.ctx.orders.get(o.id)
        self._load_order()

    def delete(self) -> None:
        """Удалить заказ после подтверждения."""
        o = self.order
        dialog = ConfirmDeleteDialog(
            self, "Тапсырысты жою керек пе?", order_delete_text(o.code, o.client_name), "Курьерге хабарлама жіберу"
        )
        if not dialog.exec():
            return
        notify = dialog.notify.isChecked() and o.courier_id
        if self.safely(lambda: self.ctx.orders.delete(o.id), "Жойылды", f"{o.code} тапсырысы жойылды"):
            if notify:
                logger.info("Уведомление курьеру %s: заказ %s удалён", o.courier_name, o.code)
            self.order = None
            self.go(config.PAGE_ORDERS)


__all__ = ["EditOrderPage", "QWidget"]
