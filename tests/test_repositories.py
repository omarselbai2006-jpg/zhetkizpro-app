"""CRUD репозиториев на временной БД."""

from __future__ import annotations

from datetime import date

import pytest

from app import config
from app.db.connection import DatabaseError
from app.db.repositories.cities import CityRepository, haversine_km
from app.db.repositories.couriers import CourierRepository
from app.db.repositories.expenses import ExpenseRepository
from app.db.repositories.orders import OrderRepository
from app.db.repositories.routes import RouteRepository
from app.db.repositories.stats import StatsRepository
from app.db.repositories.users import UserRepository
from app.models import Courier, Expense, Order, OrderFilters, Route, RouteStop, User, Vehicle


def _order(cities: CityRepository, **kwargs) -> Order:
    almaty, astana = cities.by_name("Алматы"), cities.by_name("Астана")
    base = dict(
        client_name="Тест ЖШС",
        phone="+7 (701) 111-22-33",
        city_from=almaty.id,
        city_to=astana.id,
        address="Абай д-лы, 1",
        weight_kg=10.0,
        price=5000.0,
        tariff_id=1,
        payment_method="Қолма-қол",
        planned_date=date.today().isoformat(),
    )
    return Order(**(base | kwargs))


def test_seed_volumes(db):
    assert db.scalar("SELECT COUNT(*) FROM cities") >= 19
    assert 38 <= db.scalar("SELECT COUNT(*) FROM couriers") <= 44
    assert db.scalar("SELECT COUNT(*) FROM orders") >= 1500
    assert db.scalar("SELECT COUNT(*) FROM routes") >= 6
    assert db.scalar("SELECT COUNT(*) FROM expenses") >= 280


def test_foreign_keys_enabled(db):
    assert db.scalar("PRAGMA foreign_keys") == 1


def test_passwords_are_not_plain(db):
    assert db.scalar("SELECT COUNT(*) FROM users WHERE password_hash LIKE '%Admin%'") == 0


def test_order_create_writes_history(db):
    orders = OrderRepository(db)
    order = orders.create(_order(CityRepository(db)), "тест")
    assert order.code.startswith("ТП-")
    assert [e.comment for e in orders.history(order.id)] == ["Тапсырыс қабылданды"]


def test_order_status_change_writes_history(db):
    orders = OrderRepository(db)
    order = orders.create(_order(CityRepository(db)), "тест")
    order.status = config.ORDER_ON_WAY
    orders.update(order, "тест")
    assert len(orders.history(order.id)) == 2
    assert orders.get(order.id).status == config.ORDER_ON_WAY


def test_order_delivered_sets_timestamp(db):
    orders = OrderRepository(db)
    order = orders.create(_order(CityRepository(db)), "тест")
    order.status = config.ORDER_DELIVERED
    orders.update(order, "тест")
    assert orders.get(order.id).delivered_at


def test_order_update_fields(db):
    orders = OrderRepository(db)
    order = orders.create(_order(CityRepository(db)), "тест")
    order.weight_kg = 48.0
    order.price = 19200.0
    orders.update(order, "тест")
    saved = orders.get(order.id)
    assert (saved.weight_kg, saved.price) == (48.0, 19200.0)
    assert len(orders.history(order.id)) == 1


def test_order_delete_cascades_history(db):
    orders = OrderRepository(db)
    order = orders.create(_order(CityRepository(db)), "тест")
    orders.delete(order.id)
    assert orders.get(order.id) is None
    assert db.scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=?", (order.id,)) == 0


def test_order_search_kazakh_case_insensitive(db):
    orders = OrderRepository(db)
    found = orders.search(OrderFilters(text="мега сауда"))
    assert any(o.code == "ТП-1043" for o in found)


def test_order_search_by_phone_digits(db):
    found = OrderRepository(db).search(OrderFilters(text="725 233"))
    assert [o.code for o in found] == ["ТП-1043"]


def test_order_filters_combination(db):
    orders = OrderRepository(db)
    city = CityRepository(db).by_name("Алматы")
    filters = OrderFilters(city_id=city.id, status=config.ORDER_ON_WAY)
    result = orders.search(filters)
    assert result and all(o.status == config.ORDER_ON_WAY for o in result)
    assert orders.count(filters) == len(result)


def test_order_date_range(db):
    orders = OrderRepository(db)
    today = date.today().isoformat()
    result = orders.search(OrderFilters(date_from=today, date_to=today))
    assert result and all(o.created_at[:10] == today for o in result)


def test_order_pagination(db):
    orders = OrderRepository(db)
    first = orders.search(limit=10, offset=0, descending=True)
    second = orders.search(limit=10, offset=10, descending=True)
    assert len(first) == len(second) == 10
    assert not {o.id for o in first} & {o.id for o in second}
    assert first[0].code == "ТП-1041"


def test_order_status_counts_sum(db):
    orders = OrderRepository(db)
    assert sum(orders.status_counts().values()) == orders.count()


def test_order_check_constraint_rejects_same_city(db):
    cities = CityRepository(db)
    almaty = cities.by_name("Алматы").id
    with pytest.raises(DatabaseError):
        OrderRepository(db).create(_order(cities, city_from=almaty, city_to=almaty), "тест")


def test_order_check_constraint_rejects_weight(db):
    with pytest.raises(DatabaseError):
        OrderRepository(db).create(_order(CityRepository(db), weight_kg=5000), "тест")


def test_transaction_rollback(db):
    before = db.scalar("SELECT COUNT(*) FROM orders")
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute("DELETE FROM orders")
            raise RuntimeError
    assert db.scalar("SELECT COUNT(*) FROM orders") == before


def test_courier_crud(db):
    couriers = CourierRepository(db)
    city = CityRepository(db).by_name("Тараз")
    vehicle_id = couriers.create_vehicle(Vehicle(None, "Test", "999 ZZZ 08", 900, 10))
    courier_id = couriers.create(
        Courier(None, "Тест Тестов", "+7 (701) 000-00-00", city.id, vehicle_id, "C", "2024-01-01", "Бос", 4.2)
    )
    saved = couriers.get(courier_id)
    assert saved.city_name == "Тараз" and saved.vehicle_model == "Test"
    saved.rating = 4.8
    couriers.update(saved)
    assert couriers.get(courier_id).rating == 4.8
    couriers.delete(courier_id)
    assert couriers.get(courier_id) is None


def test_courier_search(db):
    couriers = CourierRepository(db)
    assert couriers.search("сейітов")[0].full_name == "Ерлан Сейітов"
    assert couriers.search("123 abc")[0].plate_number == "123 ABC 02"


def test_plate_uniqueness(db):
    couriers = CourierRepository(db)
    assert couriers.plate_exists("123 ABC 02")
    with pytest.raises(DatabaseError):
        couriers.create_vehicle(Vehicle(None, "X", "123 ABC 02", 100, 10))


def test_delete_courier_keeps_orders(db):
    couriers = CourierRepository(db)
    victim = couriers.search("Сейітов")[0]
    count = db.scalar("SELECT COUNT(*) FROM orders")
    couriers.delete(victim.id)
    assert db.scalar("SELECT COUNT(*) FROM orders") == count


def test_route_crud(db):
    routes = RouteRepository(db)
    cities = CityRepository(db)
    route = Route(
        code="",
        status=config.ROUTE_NEW,
        distance_km=168,
        stops=[
            RouteStop(city_id=cities.by_name("Шымкент").id, title="A"),
            RouteStop(city_id=cities.by_name("Тараз").id, title="B"),
        ],
    )
    route_id = routes.create(route)
    saved = routes.get(route_id)
    assert [s.stop_order for s in saved.stops] == [1, 2]
    assert saved.title == "Шымкент → Тараз"
    saved.stops.reverse()
    routes.update(saved)
    assert routes.get(route_id).stops[0].city_name == "Тараз"
    routes.delete(route_id)
    assert routes.get(route_id) is None


def test_route_search_by_city(db):
    found = RouteRepository(db).search("балқаш")
    assert [r.code for r in found] == ["М-01"]


def test_demo_route_matches_mockup(db):
    route = RouteRepository(db).search("М-01")[0]
    assert route.distance_km == 1215
    assert route.fuel_liters == 146 and route.fuel_cost == 43800
    assert route.road_fee == 3450 and route.duration_min == 800


def test_expense_crud(db):
    expenses = ExpenseRepository(db)
    category = expenses.categories()[0]["id"]
    expense_id = expenses.create(
        Expense(expense_date=date.today().isoformat(), category_id=category, amount=1000, status=config.EXPENSE_PENDING)
    )
    saved = expenses.get(expense_id)
    assert saved.category_name == "Жанармай"
    saved.amount = 2500
    expenses.update(saved)
    assert expenses.get(expense_id).amount == 2500
    expenses.delete(expense_id)
    assert expenses.get(expense_id) is None


def test_expense_amount_must_be_positive(db):
    expenses = ExpenseRepository(db)
    with pytest.raises(DatabaseError):
        expenses.create(Expense(expense_date="2026-01-01", category_id=1, amount=0))


def test_expense_search(db):
    expenses = ExpenseRepository(db)
    found = expenses.search("жанармай")
    assert found and all(e.category_name == "Жанармай" for e in found)


def test_user_crud_and_unique_login(db):
    users = UserRepository(db)
    user_id = users.create(User(login="new.user", password_hash="x", salt="y", full_name="Жаңа", role_id=1))
    assert users.get_by_login("new.user").role_name == config.ROLE_DISPATCHER
    with pytest.raises(DatabaseError):
        users.create(User(login="new.user", password_hash="x", salt="y", full_name="Қос", role_id=1))
    users.delete(user_id)
    assert users.get_by_login("new.user") is None


def test_distance_known_and_fallback(db):
    cities = CityRepository(db)
    almaty = cities.by_name("Алматы").id
    karaganda = cities.by_name("Қарағанды").id
    assert cities.distance(almaty, karaganda) == 1020
    assert cities.distance(almaty, almaty) == 0


def test_haversine_almaty_astana():
    assert 950 < haversine_km(43.238, 76.946, 51.169, 71.449) < 1000


def test_dashboard_kpis_from_db(db):
    stats = StatsRepository(db)
    assert stats.today_orders()["total"] == db.scalar(
        "SELECT COUNT(*) FROM orders WHERE date(created_at)=date('now','localtime')"
    )
    assert stats.monthly_expense()["total"] > 0
    assert 0 < stats.on_time()["pct"] <= 100
    top = stats.top_routes()
    assert len(top) == config.TOP_ROUTES_LIMIT
    assert top[0]["cost"] >= top[-1]["cost"]


def test_courier_status_counts(db):
    counts = StatsRepository(db).courier_status_counts()
    assert counts["total"] == 42
    assert counts["Жолда"] == 24 and counts["Бос"] == 10
