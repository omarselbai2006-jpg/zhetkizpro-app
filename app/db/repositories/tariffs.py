"""Репозиторий тарифов."""

from __future__ import annotations

from app.db.connection import Database
from app.models import Tariff, from_row


class TariffRepository:
    """Чтение и изменение тарифов."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list(self) -> list[Tariff]:
        """Все тарифы."""
        return [from_row(Tariff, r) for r in self.db.query("SELECT * FROM tariffs ORDER BY id")]

    def get(self, tariff_id: int) -> Tariff | None:
        """Тариф по идентификатору."""
        row = self.db.query_one("SELECT * FROM tariffs WHERE id=?", (tariff_id,))
        return from_row(Tariff, row) if row else None

    def by_name(self, name: str) -> Tariff | None:
        """Тариф по названию."""
        row = self.db.query_one("SELECT * FROM tariffs WHERE name=?", (name,))
        return from_row(Tariff, row) if row else None

    def update(self, tariff: Tariff) -> None:
        """Сохранить ставки тарифа."""
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE tariffs SET base_price=?, price_per_km=?, price_per_kg=? WHERE id=?",
                (tariff.base_price, tariff.price_per_km, tariff.price_per_kg, tariff.id),
            )
