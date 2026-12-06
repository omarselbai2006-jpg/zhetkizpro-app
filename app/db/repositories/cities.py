"""Репозиторий городов и расстояний между ними."""

from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

from app import config
from app.db.connection import Database
from app.models import City, from_row


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Расстояние по большому кругу между двумя точками, км."""
    phi1, phi2 = radians(lat1), radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = radians(lon2 - lon1)
    a = sin(d_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(d_lambda / 2) ** 2
    return 2 * config.EARTH_RADIUS_KM * asin(sqrt(a))


class CityRepository:
    """Чтение справочника городов и расчёт расстояний."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._cities: dict[int, City] = {}
        self._known: dict[tuple[int, int], float] = {}

    def _load(self) -> None:
        """Загрузить справочники в память: они меняются крайне редко."""
        if self._cities:
            return
        rows = self.db.query("SELECT * FROM cities ORDER BY name")
        self._cities = {r["id"]: from_row(City, r) for r in rows}
        pairs = self.db.query("SELECT * FROM city_distances")
        self._known = {(r["city_from"], r["city_to"]): r["distance_km"] for r in pairs}

    def list(self) -> list[City]:
        """Все города по алфавиту."""
        self._load()
        return list(self._cities.values())

    def get(self, city_id: int) -> City:
        """Город по идентификатору."""
        self._load()
        return self._cities[city_id]

    def by_name(self, name: str) -> City | None:
        """Город по названию."""
        self._load()
        return next((c for c in self._cities.values() if c.name == name), None)

    def distance(self, city_a: int, city_b: int) -> float:
        """Дорожное расстояние: из таблицы либо гаверсинус × поправка."""
        if city_a == city_b:
            return 0.0
        self._load()
        key = (min(city_a, city_b), max(city_a, city_b))
        if key in self._known:
            return float(self._known[key])
        a, b = self._cities[city_a], self._cities[city_b]
        return round(haversine_km(a.lat, a.lon, b.lat, b.lon) * config.ROAD_FACTOR)
