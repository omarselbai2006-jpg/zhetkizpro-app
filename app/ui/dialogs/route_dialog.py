"""Создание и редактирование маршрута; показ результата оптимизации."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHeaderView, QLineEdit, QSpinBox, QTableWidget, QWidget

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import Route, RouteStop
from app.services import route_service, validation
from app.services.route_service import RoutePlan
from app.ui.widgets.base import Banner, button, hbox, label, vbox
from app.ui.widgets.form import Field, combo, select_value
from app.ui.widgets.modal import ModalDialog
from app.ui.widgets.simple_table import fill, read_only_table

NO_COURIER = 0
MIN_STOPS = 2
MAX_ORDERS_PER_STOP = 999
ROW_HEIGHT = 44
COL_CITY, COL_TITLE, COL_ADDRESS, COL_COUNT, COL_TIME, COL_DELETE = range(6)
STOP_HEADERS = ("Қала", "Атауы", "Мекенжайы", "Тапсырыс", "Уақыты", "")


class RouteDialog(ModalDialog):
    """Форма маршрута со списком остановок."""

    DELETE_RESULT = 2

    def __init__(self, parent: QWidget | None, ctx: AppContext, route: Route | None = None) -> None:
        super().__init__(parent, 920)
        self.ctx = ctx
        self.route = route
        self.add_header(
            f"Маршрутты өзгерту — {route.code}" if route else "Маршрут құру", "Аялдамаларды ретімен енгізіңіз", "route"
        )
        self.courier = combo(
            [("Тағайындалмаған", NO_COURIER)] + [(c.full_name, c.id) for c in ctx.couriers.search()], "truck"
        )
        self.status = combo([(s, s) for s in config.ROUTE_STATUSES])
        self.table = QTableWidget(0, len(STOP_HEADERS))
        self.table.setHorizontalHeaderLabels(STOP_HEADERS)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.setMinimumHeight(250)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(COL_DELETE, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(COL_DELETE, 54)
        add = button("Аялдама қосу", "", "plus")
        add.clicked.connect(lambda: self._add_row())
        self.summary = label("", "muted")
        self.error = label("", "error")
        self.error.hide()
        self.content.addLayout(
            vbox(
                hbox(Field("Курьер", self.courier), Field("Мәртебе", self.status), spacing=18),
                self.table,
                hbox(add, None, self.summary),
                self.error,
                spacing=10,
                margins=(24, 16, 24, 16),
            )
        )
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        save = button("Сақтау", "primary", "check")
        save.clicked.connect(self.save)
        if route:
            delete = button("Маршрутты жою", "dangerSoft", "trash")
            delete.clicked.connect(lambda: self.done(self.DELETE_RESULT))
            self.add_footer(delete, cancel, save)
            self._load(route)
        else:
            self.add_footer(cancel, save)
            self._add_row()
            self._add_row()

    def _load(self, route: Route) -> None:
        select_value(self.courier, route.courier_id or NO_COURIER)
        select_value(self.status, route.status)
        for stop in route.stops:
            self._add_row(stop)

    def _add_row(self, stop: RouteStop | None = None) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        city = combo([(c.name, c.id) for c in self.ctx.cities.list()])
        title = QLineEdit(stop.title if stop else "")
        address = QLineEdit(stop.address if stop else "")
        count = QSpinBox()
        count.setRange(0, MAX_ORDERS_PER_STOP)
        time = QLineEdit(stop.planned_time if stop else "")
        time.setPlaceholderText("ЧЧ:ММ")
        remove = button("", "plainIcon", "trash")
        remove.clicked.connect(lambda: self._remove_row(remove))
        if stop:
            select_value(city, stop.city_id)
            count.setValue(stop.orders_count)
        city.currentIndexChanged.connect(self._update_summary)
        for column, widget in (
            (COL_CITY, city),
            (COL_TITLE, title),
            (COL_ADDRESS, address),
            (COL_COUNT, count),
            (COL_TIME, time),
            (COL_DELETE, remove),
        ):
            self.table.setCellWidget(row, column, widget)
        self._update_summary()

    def _remove_row(self, sender: QWidget) -> None:
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, COL_DELETE) is sender:
                self.table.removeRow(row)
                break
        self._update_summary()

    def _fuel_rate(self) -> float:
        courier_id = self.courier.currentData()
        courier = self.ctx.couriers.get(courier_id) if courier_id else None
        return courier.fuel_l_per_100km if courier and courier.fuel_l_per_100km else route_service.DEFAULT_FUEL_RATE

    def _city_ids(self) -> list[int]:
        return [self.table.cellWidget(r, COL_CITY).currentData() for r in range(self.table.rowCount())]

    def _update_summary(self) -> None:
        m = route_service.metrics_for_stops(self.ctx.cities, self._city_ids(), self._fuel_rate())
        self.summary.setText(
            f"{utils.fmt_int(m.distance_km)} км · {utils.fmt_duration(m.duration_min)} · "
            f"{utils.fmt_money(m.fuel_cost)} жанармай"
        )

    def _stops(self) -> list[RouteStop]:
        stops = []
        passed = {s.stop_order: s.is_passed for s in self.route.stops} if self.route else {}
        for r in range(self.table.rowCount()):
            cell = self.table.cellWidget
            city: QComboBox = cell(r, COL_CITY)
            title = cell(r, COL_TITLE).text().strip() or city.currentText()
            stops.append(
                RouteStop(
                    city_id=city.currentData(),
                    title=title,
                    address=cell(r, COL_ADDRESS).text().strip(),
                    orders_count=cell(r, COL_COUNT).value(),
                    planned_time=cell(r, COL_TIME).text().strip(),
                    is_passed=passed.get(r + 1, 0),
                )
            )
        return stops

    def validate(self, stops: list[RouteStop]) -> str | None:
        """Проверить остановки."""
        if len(stops) < MIN_STOPS:
            return "Маршрутта кемінде 2 аялдама болуы тиіс"
        if len({s.city_id for s in stops}) < MIN_STOPS:
            return "Маршрут кемінде екі қаланы қамтуы тиіс"
        return next((e for e in (validation.validate_time(s.planned_time) for s in stops) if e), None)

    def save(self) -> None:
        """Сохранить маршрут с автоматическим расчётом показателей."""
        stops = self._stops()
        message = self.validate(stops)
        self.error.setVisible(bool(message))
        self.error.setText(message or "")
        if message:
            return
        route = self.route or Route()
        route.courier_id = self.courier.currentData() or None
        route.status = self.status.currentData()
        route.stops = stops
        m = route_service.metrics_for_stops(self.ctx.cities, [s.city_id for s in stops], self._fuel_rate())
        route.distance_km, route.duration_min, route.fuel_liters = m.distance_km, m.duration_min, m.fuel_liters
        route.fuel_cost, route.road_fee = m.fuel_cost, m.road_fee
        try:
            if route.id:
                self.ctx.routes.update(route)
            else:
                self.ctx.routes.create(route)
        except DatabaseError as error:
            self.error.setText(str(error))
            self.error.show()
            return
        self.accept()


class OptimizeDialog(ModalDialog):
    """Сравнение маршрута до и после оптимизации."""

    def __init__(self, parent: QWidget | None, ctx: AppContext, route: Route, fuel_rate: float) -> None:
        super().__init__(parent, 700)
        self.ctx, self.route, self.fuel_rate = ctx, route, fuel_rate
        self.add_header(f"Маршрутты оңтайландыру — {route.code}", "Ең жақын көрші + 2-opt әдісі", "route")
        self.fix_end = QCheckBox("Соңғы аялдаманы бекіту")
        self.fix_end.toggled.connect(self._calculate)
        self.table = read_only_table()
        self.table.setFixedHeight(170)
        self.order_label = label("", "", wrap=True)
        self.banner = Banner("", "success")
        self.content.addLayout(
            vbox(
                self.fix_end,
                self.table,
                label("Жаңа рет", "h3"),
                self.order_label,
                self.banner,
                spacing=10,
                margins=(24, 16, 24, 16),
            )
        )
        cancel = button("Жабу")
        cancel.clicked.connect(self.reject)
        self.apply_button = button("Қолдану", "primary", "check")
        self.apply_button.clicked.connect(self.accept)
        self.add_footer(cancel, self.apply_button)
        self._calculate()

    def _calculate(self) -> None:
        self.plan: RoutePlan = route_service.optimize_route(
            self.ctx.cities, [*self.route.stops], self.fuel_rate, self.fix_end.isChecked()
        )
        b, a = self.plan.before, self.plan.after
        fill(
            self.table,
            ["Көрсеткіш", "Дейін", "Кейін", "Үнем"],
            [
                [
                    "Қашықтық",
                    f"{utils.fmt_int(b.distance_km)} км",
                    f"{utils.fmt_int(a.distance_km)} км",
                    f"{utils.fmt_int(b.distance_km - a.distance_km)} км",
                ],
                [
                    "Уақыт",
                    utils.fmt_duration(b.duration_min),
                    utils.fmt_duration(a.duration_min),
                    utils.fmt_duration(max(b.duration_min - a.duration_min, 0)),
                ],
                [
                    "Жанармай құны",
                    utils.fmt_money(b.fuel_cost),
                    utils.fmt_money(a.fuel_cost),
                    utils.fmt_money(b.fuel_cost - a.fuel_cost),
                ],
            ],
            stretch_first=False,
        )
        self.order_label.setText(" → ".join(s.title for s in self.plan.stops))
        saved = b.distance_km - a.distance_km
        self.apply_button.setEnabled(saved > 0)
        if saved > 0:
            self.banner.set_text(
                f"Жаңа рет {utils.fmt_int(saved)} км және {utils.fmt_money(b.fuel_cost - a.fuel_cost)} үнемдейді."
            )
        else:
            self.banner.set_text("Ағымдағы рет оңтайлы: қысқарту табылмады.")


__all__ = ["RouteDialog", "OptimizeDialog", "Qt"]
