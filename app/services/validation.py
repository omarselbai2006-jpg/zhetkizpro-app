"""Валидаторы ввода. Каждый возвращает текст ошибки на казахском либо None."""

from __future__ import annotations

import re
from datetime import date, datetime

from app import config, utils

_LOGIN_RE = re.compile(r"^[A-Za-z0-9._-]{3,40}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
MAX_EMAIL_LEN = 120
_PLATE_RE = re.compile(r"^[0-9A-ZА-ЯӘІҢҒҮҰҚӨҺ]{1,4}( ?[0-9A-ZА-ЯӘІҢҒҮҰҚӨҺ]{1,4}){1,3}$")


def parse_number(text: str) -> float | None:
    """Разобрать число с запятой или точкой и пробелами; None при ошибке."""
    cleaned = text.replace(" ", "").replace(" ", "").replace(",", ".").replace("₸", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def required(text: str, message: str = "Міндетті өріс") -> str | None:
    """Обязательное текстовое поле."""
    return None if text and text.strip() else message


def validate_name(text: str) -> str | None:
    """Имя клиента или организации."""
    if not text or not text.strip():
        return "Клиенттің атын енгізіңіз"
    if len(text.strip()) < 2:
        return "Атауы тым қысқа"
    if len(text) > config.MAX_TEXT_LEN:
        return "Атауы тым ұзын"
    return None


def validate_phone(text: str) -> str | None:
    """Телефон по маске +7 (7XX) XXX-XX-XX."""
    if not text or not text.strip():
        return "Телефон нөмірін енгізіңіз"
    digits = utils.phone_digits(text)
    if len(digits) != 11 or digits[0] not in "78" or digits[1] != "7":
        return "Формат: +7 (7XX) XXX-XX-XX"
    return None


def validate_address(text: str) -> str | None:
    """Адрес доставки."""
    if not text or not text.strip():
        return "Мекенжайды енгізіңіз"
    if len(text.strip()) < 5:
        return "Мекенжай тым қысқа"
    if len(text) > config.MAX_TEXT_LEN:
        return "Мекенжай тым ұзын"
    return None


def validate_weight(text: str) -> str | None:
    """Вес в допустимом диапазоне."""
    message = "Салмақты енгізіңіз (0,1 – 1000 кг)"
    if not text or not text.strip():
        return message
    value = parse_number(text)
    if value is None or not config.MIN_WEIGHT_KG <= value <= config.MAX_WEIGHT_KG:
        return message
    return None


def validate_amount(text: str) -> str | None:
    """Сумма больше нуля."""
    value = parse_number(text) if text else None
    if value is None or value <= 0:
        return "Соманы енгізіңіз (0-ден жоғары)"
    return None


def validate_non_negative(text: str) -> str | None:
    """Неотрицательное число."""
    value = parse_number(text) if text else None
    if value is None or value < 0:
        return "Теріс емес сан енгізіңіз"
    return None


def validate_cities(city_from: int | None, city_to: int | None) -> str | None:
    """Город отправления должен отличаться от города назначения."""
    if not city_from or not city_to:
        return "Қаланы таңдаңыз"
    if city_from == city_to:
        return "Жөнелту және жеткізу қалалары әртүрлі болуы тиіс"
    return None


def validate_future_date(value: date, today: date | None = None) -> str | None:
    """Дата новой доставки не может быть в прошлом."""
    if value < (today or date.today()):
        return "Күн өткен уақытта болмауы тиіс"
    return None


def validate_date_range(start: date, end: date) -> str | None:
    """Начало периода не позже конца."""
    return "Кезең басы соңынан кеш болмауы тиіс" if start > end else None


def validate_iso_date(text: str) -> str | None:
    """Строка даты в формате БД."""
    try:
        datetime.strptime(text, utils.DATE_FORMAT)
    except (TypeError, ValueError):
        return "Күн форматы қате"
    return None


def validate_login(text: str) -> str | None:
    """Логин: латиница, цифры, точка, дефис, подчёркивание."""
    if not text or not _LOGIN_RE.match(text):
        return "Логин: латын әріптері, сандар, 3–40 таңба"
    return None


def validate_password(text: str) -> str | None:
    """Пароль: минимальная длина, хотя бы одна буква и одна цифра."""
    if not text or len(text) < config.MIN_PASSWORD_LEN:
        return f"Құпия сөз кемінде {config.MIN_PASSWORD_LEN} таңба болуы тиіс"
    if not any(ch.isalpha() for ch in text) or not any(ch.isdigit() for ch in text):
        return "Құпия сөзде кемінде бір әріп және бір сан болуы тиіс"
    return None


def validate_email(text: str) -> str | None:
    """Адрес электронной почты вида name@domain.kz."""
    if not text or not text.strip():
        return "Электрондық поштаны енгізіңіз"
    value = text.strip()
    if len(value) > MAX_EMAIL_LEN or not _EMAIL_RE.match(value):
        return "Пошта форматы қате (мысалы: name@mail.kz)"
    return None


def validate_emails(text: str) -> str | None:
    """Один или несколько адресов через запятую."""
    parts = [p.strip() for p in (text or "").replace(";", ",").split(",") if p.strip()]
    if not parts:
        return "Алушының поштасын енгізіңіз"
    for part in parts:
        if validate_email(part):
            return f"Пошта форматы қате: {part}"
    return None


def validate_person_name(text: str) -> str | None:
    """Аты-жөні пользователя."""
    if not text or not text.strip():
        return "Аты-жөніңізді енгізіңіз"
    if len(text.strip()) < 3:
        return "Аты-жөні тым қысқа"
    if len(text) > config.MAX_TEXT_LEN:
        return "Аты-жөні тым ұзын"
    if any(ch.isdigit() for ch in text):
        return "Аты-жөнінде сандар болмауы тиіс"
    return None


def validate_plate(text: str) -> str | None:
    """Формат государственного номера."""
    if not text or not _PLATE_RE.match(text.strip().upper()):
        return "Мемлекеттік нөмір форматы қате (мысалы: 123 ABC 02)"
    return None


def validate_rating(text: str) -> str | None:
    """Рейтинг от 0 до 5."""
    value = parse_number(text) if text else None
    if value is None or not config.MIN_RATING <= value <= config.MAX_RATING:
        return "Рейтинг 0 – 5 аралығында болуы тиіс"
    return None


def validate_time(text: str) -> str | None:
    """Время ЧЧ:ММ (пустое значение допустимо)."""
    if not text:
        return None
    try:
        datetime.strptime(text, "%H:%M")
    except ValueError:
        return "Уақыт форматы: ЧЧ:ММ"
    return None
