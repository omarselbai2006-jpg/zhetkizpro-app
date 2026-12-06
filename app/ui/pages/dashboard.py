"""Панель управления (макет, окно 2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QProgressBar, QSizePolicy, QWidget

from app import config, utils
from app.context import AppContext
from app.ui.pages.base import Page
from app.ui.widgets.base import Card, SearchBar, add_shadow, divider, hbox, label, link_button
from app.ui.widgets.kpi import KpiCard, StatusTile
from app.ui.widgets.map_widget import MapRoute, MapWidget

C = config.COLORS
TOP_ROUTE_COLORS = ("#EF4444", "#F97316", "#F59E0B", "#22C55E", "#6B8FE8")
MIN_MAP_HEIGHT = 470
MAP_LATE_LINES = 4
MAP_LOADING_LINES = 3
MAP_PLANNED_LINES = 2


class DashboardPage(Page):
    """KPI, карта, статусы курьеров и затратные маршруты."""

    title = "Басқару тақтасы"
    subtitle = "Тапсырыстар, курьерлер мен маршруттардың нақты уақыттағы жағдайы"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        layout = self.scrollable()
        layout.addLayout(self._kpi_row())
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self._map_card(), 1)
        column = QWidget()
        column.setFixedWidth(345)
        column_layout = QGridLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setVerticalSpacing(16)
        column_layout.addWidget(self._status_card(), 0, 0)
        column_layout.addWidget(self._top_routes_card(), 1, 0)
        column_layout.setRowStretch(2, 1)
        row.addWidget(column)
        layout.addLayout(row, 1)

    # --- Построение -----------------------------------------------------
    def _kpi_row(self) -> QHBoxLayout:
        self.kpi_today = KpiCard("БҮГІНГІ ТАПСЫРЫСТАР", "package", C["indigo"], C["violet_soft"], "Барлығын қарау")
        self.kpi_expense = KpiCard("АЙЛЫҚ ШЫҒЫН", "wallet", C["violet"], C["violet_soft"], "Шығындарды қарау")
        self.kpi_km = KpiCard("1 КМ ҚҰНЫ", "gauge", C["cyan"], C["cyan_soft"])
        self.kpi_ontime = KpiCard("УАҚЫТЫНДА ЖЕТКІЗУ", "shield-check", C["green"], C["green_soft"])
        self.kpi_late = KpiCard("КЕШІККЕН ТАПСЫРЫСТАР", "clock", C["red"], C["red_soft"], "Кешіккендерді қарау")
        self.kpi_today.link_clicked.connect(lambda: self.go(config.PAGE_ORDERS))
        self.kpi_expense.link_clicked.connect(lambda: self.go(config.PAGE_EXPENSES))
        self.kpi_late.link_clicked.connect(lambda: self.go(config.PAGE_ORDERS, status=config.ORDER_LATE))
        return hbox(self.kpi_today, self.kpi_expense, self.kpi_km, self.kpi_ontime, self.kpi_late, spacing=16)

    def _map_card(self) -> Card:
        card = Card(margins=16)
        self.map_info = label("", "muted")
        card.body.addLayout(hbox(label("Тікелей карта — Қазақстан", "h2"), None, self.map_info))
        self.map = MapWidget(self.ctx.cities.list(), radius=10)
        self.map.setMinimumHeight(MIN_MAP_HEIGHT)
        self.map.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.map_search = SearchBar("Курьер немесе көлік нөмірін іздеу...")
        self.map_search.setFixedWidth(300)
        self.map_search.search_changed.connect(self._on_map_search)
        add_shadow(self.map_search, blur=14, alpha=30, dy=2)
        self.map.set_overlay(self.map_search, "top_left")
        self.legend = QFrame()
        self.legend.setObjectName("mapLegend")
        self.legend_layout = hbox(spacing=14, margins=(12, 7, 12, 7))
        self.legend.setLayout(self.legend_layout)
        self.map.set_overlay(self.legend, "bottom_left")
        card.body.addWidget(self.map, 1)
        return card

    def _status_card(self) -> Card:
        card = Card(margins=18)
        card.body.addWidget(label("Курьерлер мәртебесі", "h2"))
        grid = QGridLayout()
        grid.setSpacing(10)
        specs = [
            ("ЖОЛДА", C["green"]),
            ("БОС", C["primary"]),
            ("ДЕМАЛЫСТА", C["gray"]),
            ("КӨЛІГІ ЖӨНДЕУДЕ", C["amber"]),
            ("КЕШІГУДЕ", C["red"]),
            ("ЖАҢА ТАПСЫРЫС", C["violet"]),
        ]
        self.tiles = {}
        for i, (title, color) in enumerate(specs):
            tile = StatusTile(title, color)
            self.tiles[title] = tile
            grid.addWidget(tile, i // 2, i % 2)
        card.body.addLayout(grid)
        total = QFrame()
        total.setObjectName("syncCard")
        self.total_label = label("0", "tileValue")
        total.setLayout(hbox(label("БАРЛЫҚ КУРЬЕРЛЕР", "tileTitle"), None, self.total_label, margins=(14, 8, 14, 8)))
        card.body.addWidget(total)
        return card

    def _top_routes_card(self) -> Card:
        card = Card(margins=18)
        report = link_button("Есеп")
        report.clicked.connect(lambda: self.go(config.PAGE_REPORTS))
        report.setVisible(config.PAGE_REPORTS in config.ROLE_PAGES[self.ctx.user.role_name])
        card.body.addLayout(hbox(label("Ең шығынды 5 маршрут", "h2"), None, report))
        self.top_grid = QGridLayout()
        self.top_grid.setHorizontalSpacing(10)
        self.top_grid.setVerticalSpacing(14)
        self.top_grid.setColumnStretch(0, 1)
        card.body.addLayout(self.top_grid)
        return card

    # --- Данные ---------------------------------------------------------
    def refresh(self) -> None:
        """Пересчитать показатели из БД."""
        self._refresh_kpis()
        self._refresh_map()
        self._refresh_statuses()
        self._refresh_top_routes()

    @staticmethod
    def _signed(value: float) -> str:
        return utils.fmt_int(abs(value))

    def _refresh_kpis(self) -> None:
        stats = self.ctx.stats
        today = stats.today_orders()
        change = today["change_pct"]
        self.kpi_today.set_data(
            utils.fmt_int(today["total"]),
            f"{abs(change):.0f}% кешегімен",
            change >= 0,
            change >= 0,
            f"{today['delivered']} жеткізілді · {today['on_way']} жолда",
        )
        expense = stats.monthly_expense()
        self.kpi_expense.set_data(
            utils.fmt_money(expense["total"]),
            f"{abs(expense['change_pct']):.0f}% өткен аймен",
            expense["change_pct"] <= 0,
            expense["change_pct"] > 0,
            f"Жанармай — {expense['fuel_share']:.0f}%",
        )
        km_change = expense["cost_per_km_change"]
        self.kpi_km.set_data(
            utils.fmt_money(expense["cost_per_km"]),
            f"{self._signed(km_change)} ₸ өткен аймен",
            km_change <= 0,
            km_change > 0,
            f"Мақсат: {config.KM_COST_TARGET} ₸",
        )
        on_time = stats.on_time()
        self.kpi_ontime.set_data(
            f"{on_time['pct']:.0f}%",
            f"{abs(on_time['change']):.0f}% өткен аймен",
            on_time["change"] >= 0,
            on_time["change"] >= 0,
            f"Мақсат: >{config.ON_TIME_TARGET}%",
        )
        late = stats.late_orders()
        self.kpi_late.set_data(
            str(late["count"]),
            f"{abs(late['change'])} кешегімен",
            late["change"] <= 0,
            late["change"] > 0,
            f"Орташа кешігу: {utils.fmt_duration(late['avg_delay_hours'] * 60)}",
        )

    def _refresh_map(self, highlight: str = "") -> None:
        self.map.clear_routes()
        pairs = self.ctx.stats.active_city_pairs(limit=-1)
        counts = {"on_way": 0, "loading": 0, "late": 0, "planned": 0}
        needle = highlight.strip().casefold()
        shown = 0
        for row in pairs:
            counts[self._route_kind(row)[0]] += 1
        for row in self._map_sample(pairs):
            start, end = self.ctx.cities.get(row["city_from"]), self.ctx.cities.get(row["city_to"])
            _kind, color, dashed = self._route_kind(row)
            if needle and needle not in f"{row['courier_name']} {row['plate_number']}".casefold():
                continue
            shown += 1
            tip = f"{start.name} → {end.name}\nТапсырыс: {row['n']}\nКурьер: {row['courier_name'] or '—'}"
            self.map.add_route(
                MapRoute(
                    [(start.lat, start.lon), (end.lat, end.lon)],
                    color,
                    dashed=dashed,
                    tooltip=tip,
                    marker_at=None if dashed else 0.55,
                    marker_tooltip=tip,
                )
            )
        couriers = self.ctx.db.scalar(
            "SELECT COUNT(DISTINCT courier_id) FROM orders WHERE status IN ('Жолда','Кешіктірілді')"
        )
        self.map_info.setText(f"{couriers} курьер, {shown} бағыт")
        self._fill_legend(counts)

    def _map_sample(self, pairs: list) -> list:
        """Отобрать линии для карты так, чтобы были видны все состояния."""
        quotas = {"late": MAP_LATE_LINES, "loading": MAP_LOADING_LINES, "planned": MAP_PLANNED_LINES}
        sample, used = [], {k: 0 for k in quotas}
        for row in pairs:
            kind = self._route_kind(row)[0]
            if kind in quotas and used[kind] < quotas[kind]:
                used[kind] += 1
                sample.append(row)
        rest = [r for r in pairs if self._route_kind(r)[0] == "on_way"]
        return sample + rest[: max(config.MAP_ROUTES_LIMIT - len(sample), 0)]

    @staticmethod
    def _route_kind(row) -> tuple[str, str, bool]:
        """Статус линии на карте по преобладающему состоянию заказов."""
        if row["late"]:
            return "late", C["amber"], False
        if row["on_way"]:
            return "on_way", C["green"], False
        if row["loading"]:
            return "loading", C["primary"], False
        return "planned", C["gray"], True

    def _fill_legend(self, counts: dict[str, int]) -> None:
        while self.legend_layout.count():
            item = self.legend_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text, color in (
            (f"Жолда ({counts['on_way']})", C["green"]),
            (f"Жүктелуде ({counts['loading']})", C["primary"]),
            (f"Кешігуде ({counts['late']})", C["amber"]),
        ):
            caption = label(f'<span style="color:{color}; font-size:15px">●</span>&nbsp;{text}')
            self.legend_layout.addWidget(caption)
        self.legend_layout.addWidget(label(f'<span style="color:{C["gray"]}">‒ ‒</span>&nbsp;Жоспарлы'))
        self.legend.adjustSize()
        self.map.refresh_overlays()

    def _on_map_search(self, text: str) -> None:
        self._refresh_map(text)

    def _refresh_statuses(self) -> None:
        counts = self.ctx.stats.courier_status_counts()
        mapping = {
            "ЖОЛДА": config.COURIER_ON_WAY,
            "БОС": config.COURIER_FREE,
            "ДЕМАЛЫСТА": config.COURIER_VACATION,
            "КӨЛІГІ ЖӨНДЕУДЕ": config.COURIER_REPAIR,
            "КЕШІГУДЕ": "late",
            "ЖАҢА ТАПСЫРЫС": "new_orders",
        }
        for title, key in mapping.items():
            self.tiles[title].set_value(counts.get(key, 0))
        self.total_label.setText(str(counts["total"]))

    def _refresh_top_routes(self) -> None:
        while self.top_grid.count():
            item = self.top_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.ctx.stats.top_routes()
        highest = rows[0]["cost"] if rows else 1
        for i, row in enumerate(rows):
            name = label(f"{row['city_from']} — {row['city_to']}")
            name.setStyleSheet("font-weight: 600;")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(round(row["cost"] / highest * 100))
            bar.setFixedWidth(52)
            bar.setStyleSheet(f"QProgressBar::chunk {{ background: {TOP_ROUTE_COLORS[i % 5]}; border-radius: 4px; }}")
            km = label(f"{utils.fmt_int(row['km'])} км", "muted")
            km.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.top_grid.addWidget(name, i, 0)
            self.top_grid.addWidget(label(utils.fmt_money(row["cost"]), "muted"), i, 1)
            self.top_grid.addWidget(bar, i, 2)
            self.top_grid.addWidget(km, i, 3)


__all__ = ["DashboardPage", "divider"]
