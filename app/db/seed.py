"""Заполнение БД реалистичными демонстрационными данными."""

from __future__ import annotations

import logging
import random
from datetime import date, datetime, timedelta
from math import ceil

from app import config, utils
from app.db.connection import Database
from app.db.repositories.cities import CityRepository, haversine_km
from app.db.simulation import simulate
from app.models import Tariff
from app.services import pricing_service, route_service
from app.services.auth_service import hash_password

logger = logging.getLogger(__name__)

# (название, широта, долгота, регион)
CITIES = [
    ("Алматы", 43.238, 76.946, "Алматы"),
    ("Астана", 51.169, 71.449, "Ақмола"),
    ("Шымкент", 42.317, 69.590, "Түркістан"),
    ("Қарағанды", 49.806, 73.085, "Қарағанды"),
    ("Ақтөбе", 50.283, 57.167, "Ақтөбе"),
    ("Тараз", 42.900, 71.378, "Жамбыл"),
    ("Павлодар", 52.287, 76.967, "Павлодар"),
    ("Өскемен", 49.948, 82.628, "Шығыс Қазақстан"),
    ("Семей", 50.411, 80.227, "Абай"),
    ("Атырау", 47.094, 51.924, "Атырау"),
    ("Ақтау", 43.650, 51.170, "Маңғыстау"),
    ("Орал", 51.204, 51.370, "Батыс Қазақстан"),
    ("Қостанай", 53.214, 63.625, "Қостанай"),
    ("Петропавл", 54.867, 69.150, "Солтүстік Қазақстан"),
    ("Көкшетау", 53.283, 69.392, "Ақмола"),
    ("Талдықорған", 45.017, 78.373, "Жетісу"),
    ("Түркістан", 43.297, 68.252, "Түркістан"),
    ("Қызылорда", 44.848, 65.482, "Қызылорда"),
    ("Жезқазған", 47.783, 67.767, "Ұлытау"),
    ("Балқаш", 46.848, 74.995, "Қарағанды"),
    ("Теміртау", 50.054, 72.964, "Қарағанды"),
]
# Новые для модели направления: в истории обучения их нет
RARE_CITIES = ("Балқаш", "Теміртау")

# Основные расстояния по дорогам (значения из макетов)
ROAD_KM = [
    ("Алматы", "Астана", 1215),
    ("Алматы", "Қарағанды", 1020),
    ("Алматы", "Балқаш", 640),
    ("Балқаш", "Қарағанды", 380),
    ("Қарағанды", "Теміртау", 35),
    ("Теміртау", "Астана", 160),
    ("Қарағанды", "Астана", 195),
    ("Шымкент", "Тараз", 168),
    ("Павлодар", "Семей", 340),
    ("Атырау", "Ақтау", 395),
    ("Астана", "Көкшетау", 298),
    ("Ақтөбе", "Орал", 465),
    ("Алматы", "Шымкент", 690),
    ("Алматы", "Талдықорған", 270),
    ("Алматы", "Тараз", 510),
    ("Шымкент", "Түркістан", 165),
    ("Шымкент", "Қызылорда", 470),
    ("Өскемен", "Семей", 200),
    ("Астана", "Павлодар", 445),
    ("Астана", "Қостанай", 700),
    ("Көкшетау", "Петропавл", 190),
    ("Қарағанды", "Жезқазған", 545),
    ("Астана", "Ақтөбе", 1400),
    ("Астана", "Семей", 700),
]

# (ФИО, телефон, модель, номер, город, статус, рейтинг, год найма, категория, заказов сегодня)
DEMO_COURIERS = [
    ("Ерлан Сейітов", "7011002030", "Ford Transit", "123 ABC 02", "Алматы", "Жолда", 4.9, 2021, "C", 14),
    ("Дәурен Қасымов", "7072104455", "Hyundai Porter", "456 KZA 02", "Алматы", "Жолда", 4.7, 2022, "C", 11),
    ("Нұрлан Әбдіров", "7023301212", "ГАЗель Next", "789 SHM 17", "Шымкент", "Жолда", 4.8, 2020, "C", 9),
    ("Асхат Темірбеков", "7474506789", "Isuzu NMR", "234 KRG 09", "Қарағанды", "Бос", 4.6, 2019, "C", 6),
    ("Ғалым Жақсылықов", "7055607890", "Ford Transit", "567 AST 01", "Астана", "Бос", 4.9, 2021, "C", 8),
    ("Ерболат Мұқанов", "7766701122", "Mercedes Sprinter", "890 PVL 14", "Павлодар", "Жолда", 4.5, 2023, "C", 7),
    ("Самат Ибраев", "7717803344", "Hyundai Porter", "321 AKT 04", "Ақтөбе", "Демалыста", 4.8, 2022, "C", 0),
    ("Арман Бекболатов", "7758905566", "КамАЗ Компас", "654 ATR 06", "Атырау", "Жөндеуде", 4.4, 2018, "CE", 2),
]
# Параметры транспорта: модель -> (грузоподъёмность кг, расход л/100 км)
VEHICLE_SPECS = {
    "Ford Transit": (1200, 12.0),
    "Hyundai Porter": (1000, 9.5),
    "ГАЗель Next": (1500, 11.5),
    "Isuzu NMR": (3500, 15.0),
    "Mercedes Sprinter": (1400, 11.0),
    "КамАЗ Компас": (5000, 22.0),
}
REGION_CODES = {
    "Алматы": "02",
    "Астана": "01",
    "Шымкент": "17",
    "Қарағанды": "09",
    "Ақтөбе": "04",
    "Тараз": "08",
    "Павлодар": "14",
    "Өскемен": "16",
    "Семей": "18",
    "Атырау": "06",
    "Ақтау": "12",
    "Орал": "07",
    "Қостанай": "10",
    "Петропавл": "15",
    "Көкшетау": "03",
    "Талдықорған": "05",
    "Түркістан": "13",
    "Қызылорда": "11",
    "Жезқазған": "19",
}
FIRST_NAMES = (
    "Айдос",
    "Бекзат",
    "Нұржан",
    "Руслан",
    "Мақсат",
    "Талғат",
    "Қайрат",
    "Ержан",
    "Дархан",
    "Бауыржан",
    "Серік",
    "Әділет",
    "Жандос",
    "Ілияс",
    "Тимур",
    "Азамат",
    "Марат",
    "Ринат",
    "Әлібек",
    "Сұлтан",
)
LAST_NAMES = (
    "Ахметов",
    "Сапаров",
    "Төлеуов",
    "Жұмабаев",
    "Қалиев",
    "Оспанов",
    "Рахимов",
    "Нұрланов",
    "Есімов",
    "Мұратов",
    "Байжанов",
    "Әбілов",
    "Сәрсенов",
    "Құрманов",
    "Тоқтаров",
    "Дүйсенов",
)
CLIENT_PEOPLE = (
    "Әсем Жұмабаева",
    "Мадина Сәрсенова",
    "Бауыржан Омаров",
    "Ержан Тоқтаров",
    "Жансая Нұрланқызы",
    "Ақерке Бейсенова",
    "Гүлнұр Қасенова",
    "Динара Ахметова",
    "Нұрсұлтан Әлиев",
    "Айжан Серікова",
    "Шынар Болатова",
    "Қанат Мырзахметов",
    "Сәуле Дәулетова",
    "Ислам Жанғазиев",
)
CLIENT_COMPANIES = (
    "«Технодом Плюс» ЖШС",
    "«Мега Сауда» ЖШС",
    "«Дала Фарм» ЖШС",
    "«Алтын Нан» ЖШС",
    "«Каспий Құрылыс» ЖШС",
    "«Астық Трейд» ЖШС",
    "«Сұлпак» ЖШС",
    "«Болашақ Логистика» ЖШС",
    "«Алатау Мебель» ЖШС",
    "«Шапағат Медикал» ЖШС",
    "«Нұр Агро» ЖШС",
    "«Жібек Жолы» ЖШС",
)
STREETS = (
    "Абай д-лы",
    "Төле би к-сі",
    "Бұқар жырау д-лы",
    "Құрманғазы к-сі",
    "Республика д-лы",
    "Назарбаев д-лы",
    "Сейфуллин к-сі",
    "Жібек жолы к-сі",
    "Тұран д-лы",
    "Ағыбай батыр к-сі",
)
PREFIXES = ("701", "702", "705", "707", "708", "747", "771", "775", "776", "778")

# Демо-заказы из макета в порядке показа: код, клиент, телефон, откуда, куда, вес,
# цена, индекс курьера, статус, дней назад, тариф
DEMO_ORDERS = [
    ("ТП-1041", "«Технодом Плюс» ЖШС", "7012345678", "Алматы", "Астана", 12.5, 8500, 0, "Жолда", 0, "Стандарт"),
    ("ТП-1042", "Әсем Жұмабаева", "7075551122", "Алматы", "Талдықорған", 2.1, 1500, 1, "Жеткізілді", 0, "Стандарт"),
    ("ТП-1043", "«Мега Сауда» ЖШС", "7252334410", "Шымкент", "Тараз", 45.0, 18000, 2, "Жолда", 0, "Жедел"),
    ("ТП-1044", "Бауыржан Омаров", "7471203345", "Қарағанды", "Астана", 5.0, 4200, 3, "Жаңа", 0, "Стандарт"),
    (
        "ТП-1045",
        "«Дала Фарм» ЖШС",
        "7273901200",
        "Алматы",
        "Талдықорған",
        30.0,
        12000,
        1,
        "Кешіктірілді",
        1,
        "Стандарт",
    ),
    ("ТП-1046", "Мадина Сәрсенова", "7056410819", "Астана", "Көкшетау", 3.4, 3600, 4, "Жеткізілді", 1, "Стандарт"),
    ("ТП-1047", "«Алтын Нан» ЖШС", "7182557070", "Павлодар", "Семей", 120.0, 35000, 5, "Жолда", 1, "Стандарт"),
    ("ТП-1048", "Ержан Тоқтаров", "7763004567", "Ақтөбе", "Орал", 7.8, 6900, 6, "Жаңа", 1, "Стандарт"),
    ("ТП-1049", "«Каспий Құрылыс» ЖШС", "7122319898", "Атырау", "Ақтау", 250.0, 64000, 7, "Жолда", 2, "Стандарт"),
    ("ТП-1050", "Жансая Нұрланқызы", "7027770123", "Өскемен", "Семей", 1.2, 2800, 5, "Бас тартылды", 2, "Стандарт"),
]
# Месячные расходы по образцу макета (последние 6 завершённых месяцев), млн ₸
MONTH_TARGETS = [4.35, 4.60, 5.05, 5.20, 5.13, 4.82]
CATEGORY_SHARES = (
    ("Жанармай", 0.44, 14),
    ("Техникалық қызмет", 0.20, 6),
    ("Жол ақысы", 0.12, 14),
    ("Сақтандыру", 0.10, 3),
    ("Айыппұлдар", 0.04, 6),
    ("Басқа", 0.10, 6),
)
ANOMALY_MULTIPLIER = 6.0
ANOMALY_COUNT = 5
ANOMALY_CATEGORIES = ("Жол ақысы", "Айыппұлдар")
HISTORY_DAYS = 365
HISTORY_ORDERS = 1750
TODAY_EXTRA = 34
YESTERDAY_ORDERS = 110
LATE_ACTIVE_SHARE = 0.5
ORDER_RATE_NEW_H = 5
OPERATOR = "Диспетчер А. Нұрболқызы"

# Демо-маршруты: код, индекс курьера, статус, [(город, заголовок, адрес, заказов, примечание, время, пройден)]
DEMO_ROUTES = [
    (
        "М-01",
        0,
        "Жолда",
        [
            ("Алматы", "Алматы — қойма", "Райымбек д-лы, 221", 18, "Жүк тиелді", "08:00", 1),
            ("Балқаш", "Балқаш", "Ағыбай батыр к-сі, 10", 4, "жеткізілді", "15:40", 1),
            ("Қарағанды", "Қарағанды", "Бұқар жырау д-лы, 47", 6, "210 км қалды", "21:10", 0),
            ("Теміртау", "Теміртау", "Республика д-лы, 5", 2, "", "22:20", 0),
            ("Астана", "Астана — қойма", "Тұран д-лы, 37", 6, "", "02:30", 0),
        ],
    ),
    (
        "М-02",
        2,
        "Жолда",
        [
            ("Шымкент", "Шымкент — қойма", "Тәуке хан д-лы, 12", 9, "Жүк тиелді", "09:05", 1),
            ("Шымкент", "Шымкент — сауда орталығы", "Сайрам к-сі, 4", 3, "", "09:40", 0),
            ("Тараз", "Тараз", "Төле би к-сі, 8", 6, "", "12:10", 0),
        ],
    ),
    (
        "М-03",
        5,
        "Кешіктірілді",
        [
            ("Павлодар", "Павлодар — қойма", "Торайғыров к-сі, 64", 7, "Жүк тиелді", "07:30", 1),
            ("Павлодар", "Павлодар — порт", "Ломов к-сі, 1", 2, "", "08:15", 1),
            ("Семей", "Семей — орталық", "Абай к-сі, 92", 3, "", "13:20", 0),
            ("Семей", "Семей — қойма", "Шәкәрім д-лы, 20", 2, "", "14:00", 0),
        ],
    ),
    (
        "М-04",
        7,
        "Жолда",
        [
            ("Атырау", "Атырау — қойма", "Сатпаев д-лы, 15", 4, "Жүк тиелді", "06:30", 1),
            ("Ақтау", "Ақтау", "14-шағын аудан, 8", 4, "", "11:30", 0),
        ],
    ),
    (
        "М-05",
        4,
        "Жаңа",
        [
            ("Астана", "Астана — қойма", "Тұран д-лы, 37", 5, "", "09:00", 0),
            ("Астана", "Астана — EXPO", "Мәңгілік Ел д-лы, 53", 2, "", "09:50", 0),
            ("Көкшетау", "Көкшетау", "Абылай хан д-лы, 30", 3, "", "13:30", 0),
        ],
    ),
    (
        "М-06",
        6,
        "Жаңа",
        [
            ("Ақтөбе", "Ақтөбе — қойма", "Әбілқайыр хан д-лы, 44", 3, "", "10:00", 0),
            ("Орал", "Орал", "Достық д-лы, 182", 3, "", "16:00", 0),
        ],
    ),
    (
        "М-07",
        1,
        "Жаңа",
        [
            ("Алматы", "Алматы — қойма", "Райымбек д-лы, 221", 12, "", "07:00", 0),
            ("Түркістан", "Түркістан", "Тәуке хан к-сі, 6", 2, "", "13:00", 0),
            ("Талдықорған", "Талдықорған", "Тәуелсіздік к-сі, 73", 4, "", "18:00", 0),
            ("Шымкент", "Шымкент", "Қазыбек би к-сі, 15", 3, "", "23:00", 0),
            ("Тараз", "Тараз", "Төле би к-сі, 40", 3, "", "04:00", 0),
        ],
    ),
]
# Завершённые рейсы для рейтинга затратных направлений: откуда, куда, рейсов
FINISHED_TRIPS = [
    ("Алматы", "Астана", 8),
    ("Атырау", "Ақтау", 20),
    ("Павлодар", "Семей", 18),
    ("Алматы", "Шымкент", 8),
    ("Ақтөбе", "Орал", 9),
    ("Астана", "Көкшетау", 5),
]


def _phone(digits: str) -> str:
    """Перевести 10 цифр в канонический формат."""
    return utils.fmt_phone(digits)


def _random_phone(rng: random.Random) -> str:
    """Случайный казахстанский мобильный номер."""
    return _phone(rng.choice(PREFIXES) + "".join(rng.choices("0123456789", k=7)))


def seed_reference(db: Database) -> dict[str, int]:
    """Заполнить справочники; вернуть словарь «город → id»."""
    with db.transaction() as conn:
        conn.executemany("INSERT INTO roles (name) VALUES (?)", [(r,) for r in config.ROLES])
        conn.executemany("INSERT INTO cities (name, lat, lon, region) VALUES (?, ?, ?, ?)", CITIES)
        ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM cities")}
        known = {tuple(sorted((ids[a], ids[b]))): km for a, b, km in ROAD_KM}
        rows = []
        for i, a in enumerate(CITIES):
            for b in CITIES[i + 1 :]:
                pair = tuple(sorted((ids[a[0]], ids[b[0]])))
                km = known.get(pair) or round(haversine_km(a[1], a[2], b[1], b[2]) * config.ROAD_FACTOR)
                rows.append((*pair, km))
        conn.executemany("INSERT INTO city_distances VALUES (?, ?, ?)", rows)
        conn.executemany(
            "INSERT INTO tariffs (name, base_price, price_per_km, price_per_kg) VALUES (?, ?, ?, ?)",
            [(config.TARIFF_STANDARD, 1600, 8, 200), (config.TARIFF_EXPRESS, 2500, 12, 400)],
        )
        conn.executemany("INSERT INTO expense_categories (name) VALUES (?)", [(c[0],) for c in CATEGORY_SHARES])
    return ids


def seed_users(db: Database) -> None:
    """Создать по одному демо-пользователю на роль."""
    users = [
        ("aigerim.dispatcher", "Айгерім Нұрболқызы", config.ROLE_DISPATCHER),
        ("marat.manager", "Марат Тілеубаев", config.ROLE_MANAGER),
        ("dana.admin", "Дана Сағынтаева", config.ROLE_ADMIN),
    ]
    roles = {r["name"]: r["id"] for r in db.query("SELECT * FROM roles")}
    with db.transaction() as conn:
        for login, name, role in users:
            digest, salt = hash_password("Admin123!")
            conn.execute(
                "INSERT INTO users (login, password_hash, salt, full_name, email, role_id) VALUES (?, ?, ?, ?, ?, ?)",
                (login, digest, salt, name, config.DEMO_EMAILS.get(login), roles[role]),
            )


def seed_couriers(db: Database, rng: random.Random, cities: dict[str, int]) -> list[dict]:
    """Создать транспорт и курьеров; вернуть их параметры для генерации заказов."""
    specs = list(DEMO_COURIERS)
    statuses = ["Жолда"] * 20 + ["Бос"] * 8 + ["Демалыста"] * 4 + ["Жөндеуде"] * 2
    rng.shuffle(statuses)
    plain_cities = [c[0] for c in CITIES if c[0] not in RARE_CITIES]
    used_names = {s[0] for s in specs}
    used_plates = {s[3] for s in specs}
    for status in statuses:
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        while name in used_names:
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        used_names.add(name)
        city = rng.choice(plain_cities)
        plate = f"{rng.randint(100, 999)} {''.join(rng.choices('ABCDEHKMOPTX', k=3))} {REGION_CODES[city]}"
        while plate in used_plates:
            plate = f"{rng.randint(100, 999)} {''.join(rng.choices('ABCDEHKMOPTX', k=3))} {REGION_CODES[city]}"
        used_plates.add(plate)
        model = rng.choice(list(VEHICLE_SPECS))
        license_cat = "CE" if model == "КамАЗ Компас" else "C"
        specs.append(
            (
                name,
                rng.choice(PREFIXES) + "".join(rng.choices("0123456789", k=7)),
                model,
                plate,
                city,
                status,
                round(rng.uniform(3.9, 5.0), 1),
                rng.randint(2017, 2025),
                license_cat,
                rng.randint(0, 3),
            )
        )
    result: list[dict] = []
    with db.transaction() as conn:
        for spec in specs:
            name, phone, model, plate, city, status, rating, year, category, today_n = spec
            capacity, fuel = VEHICLE_SPECS[model]
            vehicle_id = conn.execute(
                "INSERT INTO vehicles (model, plate_number, capacity_kg, fuel_l_per_100km) VALUES (?, ?, ?, ?)",
                (model, plate, capacity, fuel),
            ).lastrowid
            hired = f"{year}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
            courier_id = conn.execute(
                """INSERT INTO couriers (full_name, phone, city_id, vehicle_id, license_category,
                       hired_at, status, rating) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (name, _phone(phone), cities[city], vehicle_id, category, hired, status, rating),
            ).lastrowid
            result.append(
                {
                    "id": courier_id,
                    "name": name,
                    "city": cities[city],
                    "model": model,
                    "rating": rating,
                    "hired": date.fromisoformat(hired),
                    "today": today_n,
                    "vehicle_id": vehicle_id,
                }
            )
    return result


def _tariffs(db: Database) -> dict[str, Tariff]:
    """Тарифы по названию."""
    rows = db.query("SELECT * FROM tariffs")
    return {r["name"]: Tariff(r["id"], r["name"], r["base_price"], r["price_per_km"], r["price_per_kg"]) for r in rows}


def _client(rng: random.Random) -> str:
    """Случайный клиент: компания или физическое лицо."""
    return rng.choice(CLIENT_COMPANIES) if rng.random() < 0.45 else rng.choice(CLIENT_PEOPLE)


def _address(rng: random.Random) -> str:
    """Случайный адрес."""
    return f"{rng.choice(STREETS)}, {rng.randint(1, 180)}"


def _weight(rng: random.Random) -> float:
    """Логнормальный вес: много лёгких посылок и немного тяжёлых."""
    return round(min(rng.lognormvariate(2.6, 1.05), config.MAX_WEIGHT_KG), 1)


def _pair_pool(repo: CityRepository, cities: dict[str, int]) -> tuple[list[tuple[int, int]], list[float]]:
    """Направления и их вероятности: короткие рейсы встречаются чаще."""
    plain = [i for name, i in cities.items() if name not in RARE_CITIES]
    pairs = [(a, b) for a in plain for b in plain if a != b]
    weights = [1 / (repo.distance(a, b) ** 2.2) for a, b in pairs]
    return pairs, weights


def seed_orders(db: Database, rng: random.Random, cities: dict[str, int], couriers: list[dict], now: datetime) -> None:
    """Сгенерировать историю заказов за 12 месяцев и демо-строки из макета."""
    repo = CityRepository(db)
    tariffs = _tariffs(db)
    pairs, pair_weights = _pair_pool(repo, cities)
    by_city: dict[int, list[dict]] = {}
    for courier in couriers:
        by_city.setdefault(courier["city"], []).append(courier)

    plan: list[tuple[datetime, dict | None]] = []
    # Больше заказов осенью и зимой, равномерно внутри дня
    for _ in range(HISTORY_ORDERS):
        day = now - timedelta(days=rng.randint(1, HISTORY_DAYS))
        moment = day.replace(hour=rng.randint(8, 19), minute=rng.randint(0, 59), second=0, microsecond=0)
        plan.append((moment, None))
    for courier in couriers:
        for _ in range(courier["today"]):
            plan.append((now - timedelta(minutes=rng.randint(10, 600)), courier))
    for _ in range(TODAY_EXTRA):
        plan.append((now - timedelta(minutes=rng.randint(10, 500)), None))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(YESTERDAY_ORDERS):
        plan.append((midnight - timedelta(minutes=rng.randint(240, 960)), None))
    plan.sort(key=lambda item: item[0])

    daily: dict[tuple[int, date], int] = {}
    order_rows: list[tuple] = []
    code = 1051
    for created, fixed_courier in plan:
        city_from, city_to = rng.choices(pairs, weights=pair_weights, k=1)[0]
        courier = fixed_courier or rng.choice(by_city.get(city_from) or couriers)
        if fixed_courier:
            city_from = courier["city"]
            if city_to == city_from:
                city_to = next(p[1] for p in pairs if p[0] == city_from)
        distance = repo.distance(city_from, city_to)
        weight = _weight(rng)
        key = (courier["id"], created.date())
        load = daily.get(key, 0)
        daily[key] = load + 1
        experience = max(0.1, (created.date() - courier["hired"]).days / 365)
        out = simulate(rng, created, distance, weight, courier["model"], courier["rating"], experience, load)
        tariff = tariffs[config.TARIFF_EXPRESS if rng.random() < 0.18 else config.TARIFF_STANDARD]
        price = pricing_service.calculate_price(distance, weight, tariff)
        status, delivered, events = _order_state(rng, created, out, now)
        planned = out.planned_date.date()
        if status == config.ORDER_LATE:
            planned = min(planned, now.date() - timedelta(days=1))
        order_rows.append(
            (
                f"ТП-{code}",
                _client(rng),
                _random_phone(rng),
                city_from,
                city_to,
                _address(rng),
                weight,
                price,
                courier["id"],
                tariff.id,
                status,
                config.PAYMENT_METHODS[rng.randint(0, 4)],
                "",
                planned.isoformat(),
                created.strftime(utils.DATETIME_FORMAT),
                delivered,
                courier["name"],
                events,
            )
        )
        code += 1

    with db.transaction() as conn:
        _insert_orders(conn, order_rows)
        _insert_demo_orders(conn, cities, couriers, tariffs, now)


def _order_state(rng: random.Random, created: datetime, out, now: datetime) -> tuple[str, str | None, list]:
    """Определить статус заказа на текущий момент и события его истории."""
    fmt = utils.DATETIME_FORMAT
    events = [(config.ORDER_NEW, created, "Тапсырыс қабылданды")]
    assigned = created + timedelta(minutes=rng.randint(5, 40))
    if rng.random() < 0.04 and created < now - timedelta(days=1):
        events.append((config.ORDER_CANCELLED, assigned, config.ORDER_CANCELLED))
        return config.ORDER_CANCELLED, None, events
    if (now - created).total_seconds() < ORDER_RATE_NEW_H * 3600 and rng.random() < 0.28:
        return config.ORDER_NEW, None, events
    events.append((config.ORDER_NEW, assigned, "Курьерге тағайындалды"))
    left = assigned + timedelta(minutes=rng.randint(20, 90))
    events.append((config.ORDER_ON_WAY, left, "Жолда"))
    if out.delivered_at <= now:
        events.append((config.ORDER_DELIVERED, out.delivered_at, config.ORDER_DELIVERED))
        return config.ORDER_DELIVERED, out.delivered_at.strftime(fmt), events
    overdue = out.planned_date.date() < now.date()
    if overdue or (created.date() < now.date() and rng.random() < LATE_ACTIVE_SHARE):
        late_at = datetime.combine(now.date(), datetime.min.time()) + timedelta(minutes=rng.randint(1, 30))
        events.append((config.ORDER_LATE, late_at, config.ORDER_LATE))
        return config.ORDER_LATE, None, events
    return config.ORDER_ON_WAY, None, events


def _insert_orders(conn, rows: list[tuple]) -> None:
    """Вставить заказы и их историю."""
    fmt = utils.DATETIME_FORMAT
    history: list[tuple] = []
    for row in rows:
        order_id = conn.execute(
            """INSERT INTO orders (code, client_name, phone, city_from, city_to, address, weight_kg,
                   price, courier_id, tariff_id, status, payment_method, note, planned_date, created_at,
                   delivered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            row[:16],
        ).lastrowid
        courier_name, events = row[16], row[17]
        for status, moment, comment in events:
            actor = courier_name if comment in ("Курьерге тағайындалды", "Жолда", config.ORDER_DELIVERED) else OPERATOR
            history.append((order_id, status, moment.strftime(fmt), actor, comment))
    conn.executemany(
        "INSERT INTO order_status_history (order_id, status, changed_at, changed_by, comment) VALUES (?, ?, ?, ?, ?)",
        history,
    )


def _insert_demo_orders(
    conn, cities: dict[str, int], couriers: list[dict], tariffs: dict[str, Tariff], now: datetime
) -> None:
    """Вставить строки из макета последними, чтобы они были в начале списка."""
    fmt = utils.DATETIME_FORMAT
    addresses = {"ТП-1043": "Төле би к-сі, 8, Тараз қ."}
    for spec in reversed(DEMO_ORDERS):
        code, client, phone, c_from, c_to, weight, price, courier_i, status, ago, tariff = spec
        courier = couriers[courier_i]
        day = (now - timedelta(days=ago)).date()
        created = datetime.combine(day, datetime.min.time()).replace(hour=8, minute=14)
        delivered = None
        if status == config.ORDER_DELIVERED:
            delivered = created.replace(hour=16, minute=40).strftime(fmt)
        planned = day + timedelta(days=0 if status == config.ORDER_LATE else 1)
        if status == config.ORDER_LATE:
            planned = day
        order_id = conn.execute(
            """INSERT INTO orders (code, client_name, phone, city_from, city_to, address, weight_kg,
                   price, courier_id, tariff_id, status, payment_method, note, planned_date, created_at,
                   delivered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?)""",
            (
                code,
                client,
                _phone(phone),
                cities[c_from],
                cities[c_to],
                addresses.get(code, "Абай д-лы, 25"),
                weight,
                price,
                None if status == config.ORDER_NEW and code == "ТП-1048" else courier["id"],
                tariffs[tariff].id,
                status,
                config.PAYMENT_METHODS[0],
                planned.isoformat(),
                created.strftime(fmt),
                delivered,
            ),
        ).lastrowid
        _insert_demo_history(conn, order_id, status, c_from, c_to, courier["name"], created, delivered)


def _insert_demo_history(
    conn, order_id: int, status: str, c_from: str, c_to: str, courier: str, created: datetime, delivered: str | None
) -> None:
    """Таймлайн демо-заказа в формате макета."""
    fmt = utils.DATETIME_FORMAT
    events = [(config.ORDER_NEW, created, OPERATOR, "Тапсырыс қабылданды")]
    if status != config.ORDER_NEW:
        events.append((config.ORDER_NEW, created + timedelta(minutes=16), courier, "Курьерге тағайындалды"))
    if status in (config.ORDER_ON_WAY, config.ORDER_LATE, config.ORDER_DELIVERED):
        events.append((config.ORDER_ON_WAY, created + timedelta(minutes=51), courier, f"Жүк алынды ({c_from} қоймасы)"))
        events.append((config.ORDER_ON_WAY, created + timedelta(minutes=66), courier, f"Жолда — {c_to} бағыты"))
    if status == config.ORDER_LATE:
        events.append((config.ORDER_LATE, created + timedelta(hours=9), courier, config.ORDER_LATE))
    if status == config.ORDER_CANCELLED:
        events.append((config.ORDER_CANCELLED, created + timedelta(minutes=40), OPERATOR, config.ORDER_CANCELLED))
    if delivered:
        events.append((config.ORDER_DELIVERED, datetime.strptime(delivered, fmt), courier, config.ORDER_DELIVERED))
    conn.executemany(
        "INSERT INTO order_status_history (order_id, status, changed_at, changed_by, comment) VALUES (?, ?, ?, ?, ?)",
        [(order_id, s, t.strftime(fmt), who, text) for s, t, who, text in events],
    )


def seed_routes(db: Database, rng: random.Random, cities: dict[str, int], couriers: list[dict], now: datetime) -> None:
    """Создать активные маршруты из макета и завершённые рейсы."""
    repo = CityRepository(db)
    fmt = utils.DATETIME_FORMAT
    fuel_rate = {r["id"]: r["fuel_l_per_100km"] for r in db.query("SELECT * FROM vehicles")}
    stamp = now.strftime(fmt)
    with db.transaction() as conn:
        for code, courier_i, status, stops in DEMO_ROUTES:
            courier = couriers[courier_i]
            ids = [cities[s[0]] for s in stops]
            metrics = route_service.metrics_for_stops(repo, ids, fuel_rate[courier["vehicle_id"]])
            route_id = _insert_route(conn, code, courier["id"], status, metrics, stamp)
            conn.executemany(
                """INSERT INTO route_stops (route_id, stop_order, city_id, title, address, orders_count,
                       note, planned_time, is_passed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(route_id, i, cities[s[0]], s[1], s[2], s[3], s[4], s[5], s[6]) for i, s in enumerate(stops, start=1)],
            )
        number = len(DEMO_ROUTES) + 1
        for c_from, c_to, trips in FINISHED_TRIPS:
            for _ in range(trips):
                courier = rng.choice(couriers)
                metrics = route_service.metrics_for_stops(repo, [cities[c_from], cities[c_to]], 12.0)
                moment = (now - timedelta(days=rng.randint(3, 170))).strftime(fmt)
                route_id = _insert_route(conn, f"М-{number:02d}", courier["id"], config.ROUTE_DONE, metrics, moment)
                conn.executemany(
                    """INSERT INTO route_stops (route_id, stop_order, city_id, title, address, orders_count,
                           planned_time, is_passed) VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
                    [
                        (route_id, 1, cities[c_from], f"{c_from} — қойма", _address(rng), 3, "08:00"),
                        (route_id, 2, cities[c_to], c_to, _address(rng), 3, "18:00"),
                    ],
                )
                number += 1


def _insert_route(conn, code: str, courier_id: int, status: str, m, stamp: str) -> int:
    """Вставить строку маршрута."""
    return conn.execute(
        """INSERT INTO routes (code, courier_id, status, distance_km, duration_min, fuel_liters,
               fuel_cost, road_fee, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (code, courier_id, status, m.distance_km, m.duration_min, m.fuel_liters, m.fuel_cost, m.road_fee, stamp, stamp),
    ).lastrowid


def seed_expenses(db: Database, rng: random.Random, couriers: list[dict], now: datetime) -> None:
    """Создать журнал расходов за 6 месяцев с несколькими аномалиями."""
    categories = {r["name"]: r["id"] for r in db.query("SELECT * FROM expense_categories")}
    rows: list[tuple] = []
    start_current = now.date().replace(day=1)
    for offset, target in enumerate(MONTH_TARGETS):
        month = utils.shift_months(start_current, offset - len(MONTH_TARGETS))
        next_month = utils.shift_months(month, 1)
        days = (next_month - month).days
        for name, share, count in CATEGORY_SHARES:
            amount_total = target * 1_000_000 * share
            parts = [rng.uniform(0.6, 1.4) for _ in range(count)]
            scale = amount_total / sum(parts)
            for part in parts:
                courier = rng.choice(couriers)
                day = month + timedelta(days=rng.randrange(days))
                rows.append((day, categories[name], courier, round(part * scale, -2), name))
    small = [i for i, row in enumerate(rows) if row[4] in ANOMALY_CATEGORIES]
    for index in rng.sample(small, ANOMALY_COUNT):
        day, category, courier, amount, name = rows[index]
        rows[index] = (day, category, courier, round(amount * ANOMALY_MULTIPLIER, -2), name)
    # Текущий неполный месяц
    for name, _share, _count in CATEGORY_SHARES[:3]:
        for _ in range(ceil(now.day / 3) + 1):
            day = start_current + timedelta(days=rng.randrange(max(1, now.day)))
            rows.append((day, categories[name], rng.choice(couriers), round(rng.uniform(15000, 90000), -2), name))
    rows.sort(key=lambda r: r[0])

    demo = [
        (0, "Жанармай", 0, 38400, config.EXPENSE_PAID),
        (1, "Техникалық қызмет", 7, 186000, config.EXPENSE_PENDING),
        (1, "Жол ақысы", 4, 2300, config.EXPENSE_PAID),
        (2, "Жанармай", 5, 41200, config.EXPENSE_PAID),
        (2, "Айыппұлдар", 1, 14750, config.EXPENSE_PENDING),
    ]
    first_code = 576 - len(rows) + 1
    with db.transaction() as conn:
        for number, (day, category, courier, amount, _name) in enumerate(rows, start=first_code):
            old = day < now.date() - timedelta(days=20)
            status = config.EXPENSE_PAID if old or rng.random() < 0.7 else config.EXPENSE_PENDING
            conn.execute(
                """INSERT INTO expenses (code, expense_date, category_id, vehicle_id, courier_id, amount, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"ШЫ-{number:04d}", day.isoformat(), category, courier["vehicle_id"], courier["id"], amount, status),
            )
        for number, spec in zip(range(577, 577 + len(demo)), reversed(demo), strict=True):
            ago, name, courier_i, amount, status = spec
            courier = couriers[courier_i]
            conn.execute(
                """INSERT INTO expenses (code, expense_date, category_id, vehicle_id, courier_id, amount, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"ШЫ-{number:04d}",
                    (now.date() - timedelta(days=ago)).isoformat(),
                    categories[name],
                    courier["vehicle_id"],
                    courier["id"],
                    amount,
                    status,
                ),
            )


def seed_all(db: Database, now: datetime | None = None) -> None:
    """Полностью заполнить пустую БД."""
    now = now or datetime.now()
    rng = random.Random(config.SEED_RANDOM)
    logger.info("Генерация демо-данных...")
    cities = seed_reference(db)
    seed_users(db)
    couriers = seed_couriers(db, rng, cities)
    seed_orders(db, rng, cities, couriers, now)
    seed_routes(db, rng, cities, couriers, now)
    seed_expenses(db, rng, couriers, now)
    logger.info("Демо-данные созданы")


def ensure_database(db: Database) -> bool:
    """Создать и заполнить БД при необходимости; True — если БД была пустой."""
    db.init_schema()
    if db.is_empty():
        seed_all(db)
        return True
    return False
