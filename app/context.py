"""Контейнер зависимостей: репозитории и текущий пользователь."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.db.connection import Database
from app.db.repositories.action_log import ActionLogRepository
from app.db.repositories.ai_log import AiLogRepository, DecisionRepository
from app.db.repositories.cities import CityRepository
from app.db.repositories.couriers import CourierRepository
from app.db.repositories.expenses import ExpenseRepository
from app.db.repositories.orders import OrderRepository
from app.db.repositories.routes import RouteRepository
from app.db.repositories.stats import StatsRepository
from app.db.repositories.tariffs import TariffRepository
from app.db.repositories.users import UserRepository
from app.models import User

logger = logging.getLogger(__name__)


@dataclass
class AppContext:
    """Всё, что нужно страницам: UI не обращается к SQL напрямую."""

    db: Database
    user: User | None = None
    cities: CityRepository = field(init=False)
    couriers: CourierRepository = field(init=False)
    orders: OrderRepository = field(init=False)
    routes: RouteRepository = field(init=False)
    expenses: ExpenseRepository = field(init=False)
    tariffs: TariffRepository = field(init=False)
    users: UserRepository = field(init=False)
    stats: StatsRepository = field(init=False)
    ai_log: AiLogRepository = field(init=False)
    decisions: DecisionRepository = field(init=False)
    actions: ActionLogRepository = field(init=False)

    def __post_init__(self) -> None:
        self.cities = CityRepository(self.db)
        self.couriers = CourierRepository(self.db)
        self.orders = OrderRepository(self.db)
        self.routes = RouteRepository(self.db)
        self.expenses = ExpenseRepository(self.db)
        self.tariffs = TariffRepository(self.db)
        self.users = UserRepository(self.db)
        self.stats = StatsRepository(self.db)
        self.ai_log = AiLogRepository(self.db)
        self.decisions = DecisionRepository(self.db)
        self.actions = ActionLogRepository(self.db)

    @property
    def actor(self) -> str:
        """Имя текущего пользователя для журнала изменений."""
        if self.user is None:
            return "Жүйе"
        return f"{self.user.role_name} {self.user.full_name}"

    def log(self, category: str, action: str, details: str = "") -> None:
        """Записать действие текущего пользователя в журнал (ошибка журнала не ломает работу)."""
        try:
            user_id = self.user.id if self.user else None
            login = self.user.login if self.user else "Жүйе"
            self.actions.add(user_id, login, category, action, details)
        except Exception:  # noqa: BLE001 - журнал вторичен по отношению к действию
            logger.exception("Не удалось записать действие в журнал")
