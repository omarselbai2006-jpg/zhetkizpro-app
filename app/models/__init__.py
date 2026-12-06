"""Сущности предметной области (dataclass).

Поля с окончанием `_name` и другие со значением по умолчанию заполняются
JOIN-запросами репозиториев и в таблицы БД не записываются.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields


def from_row[T](cls: type[T], row) -> T:
    """Создать dataclass из строки БД, игнорируя столбцы без поля."""
    names = {f.name for f in fields(cls)}
    return cls(**{key: row[key] for key in row.keys() if key in names})


@dataclass
class User:
    """Пользователь системы."""

    id: int | None = None
    login: str = ""
    password_hash: str = ""
    salt: str = ""
    full_name: str = ""
    email: str | None = None
    role_id: int = 0
    is_active: int = 1
    created_at: str = ""
    role_name: str = ""


@dataclass
class City:
    """Город с координатами."""

    id: int
    name: str
    lat: float
    lon: float
    region: str = ""


@dataclass
class Vehicle:
    """Транспортное средство."""

    id: int | None = None
    model: str = ""
    plate_number: str = ""
    capacity_kg: float = 1000.0
    fuel_l_per_100km: float = 12.0


@dataclass
class Tariff:
    """Тариф доставки."""

    id: int | None = None
    name: str = ""
    base_price: float = 0.0
    price_per_km: float = 0.0
    price_per_kg: float = 0.0


@dataclass
class Courier:
    """Курьер и связанные с ним показатели."""

    id: int | None = None
    full_name: str = ""
    phone: str = ""
    city_id: int = 0
    vehicle_id: int | None = None
    license_category: str = "C"
    hired_at: str = ""
    status: str = "Бос"
    rating: float = 5.0
    city_name: str = ""
    vehicle_model: str = ""
    plate_number: str = ""
    capacity_kg: float = 0.0
    fuel_l_per_100km: float = 0.0
    today_orders: int = 0
    active_weight: float = 0.0
    month_orders: int = 0
    on_time_pct: float = 0.0


@dataclass
class Order:
    """Заказ на доставку."""

    id: int | None = None
    code: str = ""
    client_name: str = ""
    phone: str = ""
    city_from: int = 0
    city_to: int = 0
    address: str = ""
    weight_kg: float = 0.0
    price: float = 0.0
    courier_id: int | None = None
    tariff_id: int = 1
    status: str = "Жаңа"
    payment_method: str = ""
    note: str = ""
    planned_date: str = ""
    created_at: str = ""
    delivered_at: str | None = None
    city_from_name: str = ""
    city_to_name: str = ""
    courier_name: str = ""
    tariff_name: str = ""


@dataclass
class OrderFilters:
    """Параметры поиска заказов."""

    text: str = ""
    city_id: int | None = None
    status: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    courier_id: int | None = None


@dataclass
class StatusEvent:
    """Запись истории статусов заказа."""

    id: int
    order_id: int
    status: str
    changed_at: str
    changed_by: str
    comment: str = ""


@dataclass
class RouteStop:
    """Остановка маршрута."""

    id: int | None = None
    route_id: int | None = None
    stop_order: int = 1
    city_id: int = 0
    title: str = ""
    address: str = ""
    orders_count: int = 0
    note: str = ""
    planned_time: str = ""
    is_passed: int = 0
    city_name: str = ""
    lat: float = 0.0
    lon: float = 0.0


@dataclass
class Route:
    """Маршрут с остановками."""

    id: int | None = None
    code: str = ""
    courier_id: int | None = None
    status: str = "Жаңа"
    distance_km: float = 0.0
    duration_min: float = 0.0
    fuel_liters: float = 0.0
    fuel_cost: float = 0.0
    road_fee: float = 0.0
    created_at: str = ""
    updated_at: str = ""
    courier_name: str = ""
    stops: list[RouteStop] = field(default_factory=list)

    @property
    def title(self) -> str:
        """Заголовок вида «Алматы → Қарағанды → Астана» (без дублей городов)."""
        names: list[str] = []
        for stop in self.stops:
            if not names or names[-1] != stop.city_name:
                names.append(stop.city_name)
        if len(names) > 3:
            names = [names[0], names[len(names) // 2], names[-1]]
        return " → ".join(names)


@dataclass
class Expense:
    """Запись о расходе."""

    id: int | None = None
    code: str = ""
    expense_date: str = ""
    category_id: int = 0
    vehicle_id: int | None = None
    courier_id: int | None = None
    amount: float = 0.0
    status: str = "Күтуде"
    note: str = ""
    category_name: str = ""
    vehicle_label: str = ""
    courier_name: str = ""
