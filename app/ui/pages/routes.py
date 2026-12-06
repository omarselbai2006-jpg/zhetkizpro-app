"""Маршруты (макет, окно 7)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.models import Route
from app.services import route_service
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog
from app.ui.dialogs.route_dialog import OptimizeDialog, RouteDialog
from app.ui.pages.base import PAGE_MARGIN, Page
from app.ui.widgets.base import (
    Card,
    EmptyState,
    SearchBar,
    StatusBadge,
    add_shadow,
    button,
    divider,
    hbox,
    icon_label,
    label,
    vbox,
)
from app.ui.widgets.form import combo
from app.ui.widgets.map_widget import MapRoute, MapWidget
from app.ui.widgets.timeline import CURRENT, DONE, PENDING, Timeline, TimelineItem

C = config.COLORS
ROUTE_COLORS = {
    config.ROUTE_ON_WAY: C["primary"],
    config.ROUTE_LATE: C["amber"],
    config.ROUTE_NEW: C["indigo"],
    config.ROUTE_DONE: C["gray"],
}
FILTER_ACTIVE = "active"
FILTER_ALL = "all"


class RouteItem(QFrame):
    """Карточка маршрута в списке."""

    clicked = Signal(int)

    def __init__(self, route: Route) -> None:
        super().__init__()
        self.route_id = route.id
        self.setObjectName("routeItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        badge = StatusBadge(route.status)
        title = label(route.title, "h3", wrap=True)
        courier = route.courier_name or "Тағайындалмаған"
        info = label(
            f"{courier} · {utils.fmt_int(route.distance_km)} км · {len(route.stops)} аялдама", "small", wrap=True
        )
        self.setLayout(
            vbox(
                hbox(label(route.code, "mono"), None, badge),
                title,
                hbox(icon_label("truck", C["muted"], 14), info, spacing=6),
                spacing=4,
                margins=(14, 10, 14, 10),
            )
        )

    def set_selected(self, selected: bool) -> None:
        """Подсветить выбранную карточку."""
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        """Сообщить о выборе."""
        self.clicked.emit(self.route_id)


class RoutesPage(Page):
    """Список, карта, метрики и остановки выбранного маршрута."""

    title = "Маршруттар"
    subtitle = "Қалааралық маршруттарды жоспарлау және бақылау"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.items: list[RouteItem] = []
        self.current: Route | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        root.setSpacing(16)
        root.addWidget(self._list_card(), 30)
        root.addWidget(self._map_card(), 44)
        root.addWidget(self._stops_card(), 30)

    def _list_card(self) -> Card:
        card = Card(margins=14, spacing=10)
        add = button("Жаңа", "primary", "plus")
        add.clicked.connect(self.add_route)
        card.body.addLayout(hbox(label("Маршруттар", "h2"), None, add))
        self.search = SearchBar("Маршрутты іздеу...")
        self.search.search_changed.connect(lambda _t: self.refresh())
        self.scope = combo([("Белсенді маршруттар", FILTER_ACTIVE), ("Барлық маршруттар", FILTER_ALL)])
        self.scope.currentIndexChanged.connect(lambda _i: self.refresh())
        card.body.addWidget(self.search)
        card.body.addWidget(self.scope)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setStyleSheet("background: white;")
        self.list_layout = QVBoxLayout(holder)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)
        area.setWidget(holder)
        card.body.addWidget(area, 1)
        return card

    def _map_card(self) -> Card:
        card = Card(margins=14, spacing=10)
        self.route_title = label("", "h2")
        self.updated = label("", "muted")
        card.body.addLayout(hbox(self.route_title, None, self.updated))
        self.map = MapWidget(self.ctx.cities.list())
        self.metrics = QFrame()
        self.metrics.setObjectName("mapLegend")
        add_shadow(self.metrics, blur=14, alpha=30, dy=2)
        grid = QGridLayout(self.metrics)
        grid.setContentsMargins(14, 8, 14, 8)
        grid.setHorizontalSpacing(30)
        grid.setVerticalSpacing(8)
        self.metric_values: dict[str, object] = {}
        for i, title in enumerate(("Қашықтық", "Жолда", "Жанармай", "Жол ақысы")):
            value = label("—", "metricValue")
            self.metric_values[title] = value
            grid.addLayout(vbox(label(title, "small"), value, spacing=0), i // 2, i % 2)
        self.map.set_overlay(self.metrics, "top_stretch")
        card.body.addWidget(self.map, 1)
        return card

    def _stops_card(self) -> Card:
        card = Card(margins=16, spacing=10)
        self.passed = label("", "muted")
        card.body.addLayout(hbox(label("Аялдамалар", "h2"), None, self.passed))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.timeline = Timeline(numbered=True)
        self.timeline.setStyleSheet("background: white;")
        area.setWidget(self.timeline)
        card.body.addWidget(area, 1)
        card.body.addWidget(divider())
        self.edit_button = button("Маршрутты өзгерту", "", "pencil")
        self.edit_button.clicked.connect(self.edit_route)
        self.optimize_button = button("Маршрутты оңтайландыру", "primary", "route")
        self.optimize_button.clicked.connect(self.optimize_route)
        card.body.addWidget(self.edit_button)
        card.body.addWidget(self.optimize_button)
        return card

    # --- Данные ---------------------------------------------------------
    def on_enter(self, params: dict) -> None:
        """Выбрать маршрут, переданный при переходе."""
        route_id = params.get("route_id")
        if route_id:
            route = self.ctx.routes.get(route_id)
            if route and route.status == config.ROUTE_DONE:
                self.scope.setCurrentIndex(1)
            self.current = route
        self.refresh()

    def refresh(self) -> None:
        """Перезагрузить список и выбранный маршрут."""
        only_active = self.scope.currentData() == FILTER_ACTIVE
        routes = self.ctx.routes.search(self.search.text(), only_active)
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.items = []
        for route in routes:
            item = RouteItem(route)
            item.clicked.connect(self.select)
            self.items.append(item)
            self.list_layout.addWidget(item)
        if not routes:
            self.list_layout.addWidget(EmptyState("Маршрут табылмады", "route"))
        self.list_layout.addStretch(1)
        ids = {r.id for r in routes}
        target = self.current.id if self.current and self.current.id in ids else (routes[0].id if routes else None)
        if target:
            self.select(target)
        else:
            self._show_none()

    def _show_none(self) -> None:
        self.current = None
        self.route_title.setText("Маршрут таңдалмаған")
        self.updated.clear()
        self.passed.clear()
        self.timeline.set_items([])
        self.map.clear_routes()
        self.map.show_all()
        self.edit_button.setEnabled(False)
        self.optimize_button.setEnabled(False)

    def select(self, route_id: int) -> None:
        """Показать выбранный маршрут."""
        route = self.ctx.routes.get(route_id)
        if route is None:
            self._show_none()
            return
        self.current = route
        self.edit_button.setEnabled(True)
        self.optimize_button.setEnabled(True)
        for item in self.items:
            item.set_selected(item.route_id == route_id)
        self.route_title.setText(f"{route.code} · {route.title}")
        self.updated.setText(f"Жаңартылды: {route.updated_at[11:16]}")
        values = self.metric_values
        values["Қашықтық"].setText(f"{utils.fmt_int(route.distance_km)} км")
        values["Жолда"].setText(utils.fmt_duration(route.duration_min))
        values["Жанармай"].setText(f"{utils.fmt_int(route.fuel_liters)} л · {utils.fmt_money(route.fuel_cost)}")
        values["Жол ақысы"].setText(utils.fmt_money(route.road_fee))
        self._draw_map(route)
        self._fill_stops(route)

    def _draw_map(self, route: Route) -> None:
        self.map.clear_routes()
        points = [(s.lat, s.lon) for s in route.stops]
        passed = sum(s.is_passed for s in route.stops)
        share = max(passed - 0.5, 0) / max(len(points) - 1, 1)
        marker = min(share, 1.0) if route.status in (config.ROUTE_ON_WAY, config.ROUTE_LATE) else None
        color = ROUTE_COLORS[route.status]
        self.map.add_route(MapRoute(points, color, width=3.2, marker_at=marker, tooltip=f"{route.code}: {route.title}"))
        self.map.highlight_cities([s.city_name for s in route.stops], color)
        self.map.focus_on(points, margin=180)

    def _fill_stops(self, route: Route) -> None:
        passed = sum(s.is_passed for s in route.stops)
        self.passed.setText(f"{passed} / {len(route.stops)} өтті")
        items = []
        for i, stop in enumerate(route.stops):
            state = DONE if stop.is_passed else CURRENT if i == passed and route.status != config.ROUTE_NEW else PENDING
            detail = [stop.address, f"{stop.orders_count} тапсырыс"] + ([stop.note] if stop.note else [])
            items.append(
                TimelineItem(stop.title, " · ".join(p for p in detail if p), state, str(i + 1), stop.planned_time)
            )
        self.timeline.set_items(items)

    # --- Действия -------------------------------------------------------
    def add_route(self) -> None:
        """Создать маршрут."""
        if RouteDialog(self, self.ctx).exec():
            self.toast("Сақталды", "Жаңа маршрут қосылды")
            self.data_changed.emit()
            self.refresh()

    def edit_route(self) -> None:
        """Изменить или удалить выбранный маршрут."""
        route = self.current
        result = RouteDialog(self, self.ctx, route).exec()
        if result == RouteDialog.DELETE_RESULT:
            self._delete(route)
        elif result:
            self.toast("Сақталды", f"{route.code} маршруты жаңартылды")
            self.data_changed.emit()
            self.refresh()

    def _delete(self, route: Route) -> None:
        text = f"<b>{route.code}</b> маршруты дерекқордан біржола жойылады. Бұл әрекетті қайтару мүмкін емес."
        if ConfirmDeleteDialog(self, "Маршрутты жою керек пе?", text).exec():
            if self.safely(lambda: self.ctx.routes.delete(route.id), "Жойылды", f"{route.code} маршруты жойылды"):
                self.current = None
                self.refresh()

    def _fuel_rate(self, route: Route) -> float:
        courier = self.ctx.couriers.get(route.courier_id) if route.courier_id else None
        return courier.fuel_l_per_100km if courier and courier.fuel_l_per_100km else route_service.DEFAULT_FUEL_RATE

    def optimize_route(self) -> None:
        """Рассчитать и при согласии применить новый порядок остановок."""
        route = self.current
        dialog = OptimizeDialog(self, self.ctx, route, self._fuel_rate(route))
        if dialog.exec():
            plan = dialog.plan
            route.stops = plan.stops
            a = plan.after
            route.distance_km, route.duration_min, route.fuel_liters = a.distance_km, a.duration_min, a.fuel_liters
            route.fuel_cost, route.road_fee = a.fuel_cost, a.road_fee
            saved = plan.before.distance_km - a.distance_km
            if self.safely(
                lambda: self.ctx.routes.update(route), "Оңтайландырылды", f"{utils.fmt_int(saved)} км үнемделді"
            ):
                self.refresh()
