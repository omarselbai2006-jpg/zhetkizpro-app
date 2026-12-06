"""Форматирование чисел и дат, работа с календарными периодами."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
NBSP = " "

MONTHS_GENITIVE = (
    "қаңтар",
    "ақпан",
    "наурыз",
    "сәуір",
    "мамыр",
    "маусым",
    "шілде",
    "тамыз",
    "қыркүйек",
    "қазан",
    "қараша",
    "желтоқсан",
)
MONTHS_SHORT = ("Қаң", "Ақп", "Нау", "Сәу", "Мам", "Мау", "Шіл", "Там", "Қыр", "Қаз", "Қар", "Жел")


def now_str() -> str:
    """Текущие дата и время в формате БД."""
    return datetime.now().strftime(DATETIME_FORMAT)


def today_iso() -> str:
    """Сегодняшняя дата в формате БД."""
    return date.today().isoformat()


def month_start_iso() -> str:
    """Первый день текущего месяца в формате БД."""
    return date.today().replace(day=1).isoformat()


def fmt_int(value: float) -> str:
    """Целое с разделением разрядов: 4 820 000."""
    return f"{round(value):,}".replace(",", " ")


def fmt_money(value: float) -> str:
    """Сумма в тенге: 4 820 000 ₸."""
    return f"{fmt_int(value)} ₸"


def fmt_float(value: float, digits: int = 1) -> str:
    """Дробное с запятой: 12,5."""
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def fmt_score(value: float) -> str:
    """Оценка метода принятия решений: 0,812."""
    return fmt_float(value, 3)


def fmt_date(value: str | date | None) -> str:
    """Дата из формата БД в вид 02.11.2026."""
    if not value:
        return "—"
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    return datetime.strptime(value[:10], DATE_FORMAT).strftime("%d.%m.%Y")


def fmt_datetime(value: str | None) -> str:
    """Дата и время из формата БД в вид 02.11.2026, 08:14."""
    if not value:
        return "—"
    return datetime.strptime(value[:19], DATETIME_FORMAT).strftime("%d.%m.%Y, %H:%M")


def fmt_long_date(value: date) -> str:
    """Дата прописью: 2 қараша 2026."""
    return f"{value.day} {MONTHS_GENITIVE[value.month - 1]} {value.year}"


def fmt_duration(minutes: float) -> str:
    """Длительность: 13 сағ 20 мин."""
    total = int(round(minutes))
    hours, rest = divmod(total, 60)
    if hours and rest:
        return f"{hours} сағ {rest} мин"
    return f"{hours} сағ" if hours else f"{rest} мин"


def phone_digits(phone: str) -> str:
    """Оставить только цифры номера."""
    return re.sub(r"\D", "", phone)


def fmt_phone(phone: str) -> str:
    """Канонический вид номера: +7 (701) 234-56-78."""
    digits = phone_digits(phone)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10:
        return phone
    return f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}"


def fmt_phone_list(phone: str) -> str:
    """Вид номера для таблиц: +7 701 234 56 78."""
    digits = phone_digits(phone)
    if len(digits) != 11:
        return phone
    return f"+7 {digits[1:4]} {digits[4:7]} {digits[7:9]} {digits[9:]}"


def initials(full_name: str) -> str:
    """Инициалы по имени: Ерлан Сейітов → ЕС."""
    parts = full_name.split()
    return "".join(p[0] for p in parts[:2]).upper() if parts else "?"


def short_name(full_name: str) -> str:
    """Короткое имя для сайдбара: Айгерім Нұрболқызы → Айгерім Н."""
    parts = full_name.split()
    return f"{parts[0]} {parts[1][0]}." if len(parts) > 1 else full_name


def month_start(day: date) -> date:
    """Первый день месяца."""
    return day.replace(day=1)


def shift_months(day: date, months: int) -> date:
    """Сдвинуть первый день месяца на указанное число месяцев."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def last_complete_month(today: date | None = None) -> tuple[date, date]:
    """Границы [начало, конец) последнего завершённого месяца."""
    current = month_start(today or date.today())
    return shift_months(current, -1), current


def month_bounds(start: date) -> tuple[str, str]:
    """Границы месяца в формате БД: [начало, конец)."""
    return start.isoformat(), shift_months(start, 1).isoformat()


def days_ago(days: int, today: date | None = None) -> str:
    """Дата N дней назад в формате БД."""
    return ((today or date.today()) - timedelta(days=days)).isoformat()


def pct_change(current: float, previous: float) -> float:
    """Изменение в процентах; при нулевой базе возвращает 0."""
    return (current - previous) / previous * 100 if previous else 0.0


def season_of(month: int) -> str:
    """Сезон по номеру месяца."""
    if month in (12, 1, 2):
        return "қыс"
    if month in (3, 4, 5):
        return "көктем"
    if month in (6, 7, 8):
        return "жаз"
    return "күз"
