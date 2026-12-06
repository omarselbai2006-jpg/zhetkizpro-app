"""Валидаторы, тарифы, аутентификация."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import utils
from app.models import Tariff
from app.services import pricing_service, route_service, validation
from app.services.auth_service import AuthError, AuthService, hash_password, verify_password

STANDARD = Tariff(1, "Стандарт", 1600, 8, 200)
EXPRESS = Tariff(2, "Жедел", 2500, 12, 400)


@pytest.mark.parametrize("phone", ["+7 (708) 412-55-90", "87084125590", "+7 701 234 56 78"])
def test_phone_valid(phone):
    assert validation.validate_phone(phone) is None


@pytest.mark.parametrize("phone", ["", "12345", "+7 (608) 412-55-90", "+7 (708) 412-55"])
def test_phone_invalid(phone):
    assert validation.validate_phone(phone)


@pytest.mark.parametrize("weight", ["0,1", "1000", "45.5", "12,5"])
def test_weight_valid(weight):
    assert validation.validate_weight(weight) is None


@pytest.mark.parametrize("weight", ["", "0", "1000,5", "abc", "-3"])
def test_weight_invalid(weight):
    assert validation.validate_weight(weight) == "Салмақты енгізіңіз (0,1 – 1000 кг)"


def test_amount_positive():
    assert validation.validate_amount("100") is None
    assert validation.validate_amount("0")
    assert validation.validate_amount("x")


def test_cities_must_differ():
    assert validation.validate_cities(1, 1)
    assert validation.validate_cities(None, 2)
    assert validation.validate_cities(1, 2) is None


def test_future_date():
    today = date(2026, 11, 9)
    assert validation.validate_future_date(today, today) is None
    assert validation.validate_future_date(today - timedelta(days=1), today)


def test_date_range():
    assert validation.validate_date_range(date(2026, 1, 2), date(2026, 1, 1))
    assert validation.validate_date_range(date(2026, 1, 1), date(2026, 1, 1)) is None


def test_login_password_plate_rating_time():
    assert validation.validate_login("aigerim.dispatcher") is None
    assert validation.validate_login("ай")
    assert validation.validate_password("12345")
    assert validation.validate_plate("123 ABC 02") is None
    assert validation.validate_plate("###")
    assert validation.validate_rating("5,1")
    assert validation.validate_time("25:00")
    assert validation.validate_time("08:30") is None


def test_price_matches_mockup():
    """Значение из макета: 1020 км, вес не задан → 9 800 ₸, срок 1–2 дня."""
    q = pricing_service.quote(1020, 0, STANDARD)
    assert q.price == 9800
    assert q.eta_text == "1–2 күн"


def test_price_formula_and_rounding():
    assert pricing_service.calculate_price(100, 10, STANDARD) == 1600 + 800 + 2000
    assert pricing_service.calculate_price(101, 0, STANDARD) % 100 == 0


def test_express_is_more_expensive_and_faster():
    assert pricing_service.calculate_price(500, 5, EXPRESS) > pricing_service.calculate_price(500, 5, STANDARD)
    assert pricing_service.delivery_days(1500, "Жедел") < pricing_service.delivery_days(1500, "Стандарт")


def test_reprice_matches_mockup():
    """Значение из макета: 45 → 48 кг, цена 18 000 → 19 200 ₸ (тариф Жедел)."""
    assert pricing_service.reprice_for_weight(18000, 45, 48, EXPRESS) == 19200


def test_route_metrics():
    m = route_service.metrics_for_distance(1215, 12)
    assert (m.fuel_liters, m.fuel_cost, m.road_fee, m.duration_min) == (146, 43800, 3450, 800)


def test_hash_password():
    digest, salt = hash_password("Admin123!")
    assert verify_password("Admin123!", digest, salt)
    assert not verify_password("wrong", digest, salt)
    assert hash_password("Admin123!")[0] != digest


def test_login_success(db):
    user = AuthService(db).login("aigerim.dispatcher", "Admin123!", "Диспетчер")
    assert user.full_name == "Айгерім Нұрболқызы"


@pytest.mark.parametrize(
    "login,password,role,field",
    [
        ("", "x", "Диспетчер", "login"),
        ("aigerim.dispatcher", "", "Диспетчер", "password"),
        ("aigerim.dispatcher", "bad", "Диспетчер", "password"),
        ("nobody", "Admin123!", "Диспетчер", "login"),
        ("aigerim.dispatcher", "Admin123!", "Әкімші", "role"),
    ],
)
def test_login_errors(db, login, password, role, field):
    with pytest.raises(AuthError) as err:
        AuthService(db).login(login, password, role)
    assert err.value.field == field


def test_formatters():
    assert utils.fmt_money(4820000) == "4 820 000 ₸"
    assert utils.fmt_float(12.5) == "12,5"
    assert utils.fmt_date("2026-11-02") == "02.11.2026"
    assert utils.fmt_long_date(date(2026, 11, 2)) == "2 қараша 2026"
    assert utils.fmt_duration(800) == "13 сағ 20 мин"
    assert utils.fmt_phone("87084125590") == "+7 (708) 412-55-90"
    assert utils.fmt_phone_list("+7 (701) 234-56-78") == "+7 701 234 56 78"
    assert utils.initials("Ерлан Сейітов") == "ЕС"


def test_last_complete_month():
    assert utils.last_complete_month(date(2026, 1, 15)) == (date(2025, 12, 1), date(2026, 1, 1))
