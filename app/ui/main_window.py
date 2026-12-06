"""Главное окно: боковое меню и стек страниц (QStackedWidget)."""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QMenu, QStackedWidget, QVBoxLayout, QWidget

from app import config
from app.context import AppContext
from app.models import OrderFilters
from app.ui import icons
from app.ui.dialogs.account_dialogs import ProfileDialog
from app.ui.dialogs.message_dialog import ConfirmDialog
from app.ui.pages.ai_insights import AiInsightsPage
from app.ui.pages.base import Page
from app.ui.pages.couriers import CouriersPage
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.decision import DecisionPage
from app.ui.pages.edit_order import EditOrderPage
from app.ui.pages.expenses import ExpensesPage
from app.ui.pages.history import HistoryPage
from app.ui.pages.orders import OrdersPage
from app.ui.pages.reports import ReportsPage
from app.ui.pages.routes import RoutesPage
from app.ui.pages.settings import SettingsPage
from app.ui.widgets.base import Toast
from app.ui.widgets.sidebar import Sidebar, TopBar

logger = logging.getLogger(__name__)

PAGE_CLASSES: dict[str, type[Page]] = {
    config.PAGE_DASHBOARD: DashboardPage,
    config.PAGE_ORDERS: OrdersPage,
    config.PAGE_EDIT_ORDER: EditOrderPage,
    config.PAGE_ROUTES: RoutesPage,
    config.PAGE_COURIERS: CouriersPage,
    config.PAGE_EXPENSES: ExpensesPage,
    config.PAGE_DECISION: DecisionPage,
    config.PAGE_AI: AiInsightsPage,
    config.PAGE_REPORTS: ReportsPage,
    config.PAGE_HISTORY: HistoryPage,
    config.PAGE_SETTINGS: SettingsPage,
}


class MainWindow(QMainWindow):
    """Каркас приложения; страницы создаются при первом открытии."""

    logout_requested = Signal()

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.pages: dict[str, Page] = {}
        self.current: Page | None = None
        self.setWindowIcon(icons.icon("truck", config.COLORS["primary"], 32))
        self.setMinimumSize(config.WINDOW_MIN_WIDTH, config.WINDOW_MIN_HEIGHT)
        self.sidebar = Sidebar(ctx.user)
        self.topbar = TopBar()
        self.stack = QStackedWidget()
        self.sidebar.page_requested.connect(self.navigate)
        self.sidebar.logout_requested.connect(self.confirm_logout)
        self.sidebar.profile_requested.connect(self.open_profile)
        self.topbar.search_submitted.connect(self.global_search)
        self.topbar.bell_clicked.connect(self.show_notifications)
        self._build_layout()
        self.toast_widget = Toast(self)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        self.refresh_shell()
        self.navigate(config.PAGE_DASHBOARD)

    def _build_layout(self) -> None:
        root = QWidget()
        root.setObjectName("appRoot")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.topbar)
        column.addWidget(self.stack, 1)
        layout.addLayout(column, 1)
        self.setCentralWidget(root)

    def _focus_search(self) -> None:
        self.topbar.search.setFocus()
        self.topbar.search.selectAll()

    def page(self, name: str) -> Page:
        """Вернуть страницу, создав её при первом обращении."""
        if name not in self.pages:
            page = PAGE_CLASSES[name](self.ctx)
            page.navigate_requested.connect(self.navigate)
            page.toast_requested.connect(self.toast)
            page.data_changed.connect(self.refresh_shell)
            self.stack.addWidget(page)
            self.pages[name] = page
        return self.pages[name]

    def navigate(self, name: str, params: dict | None = None) -> None:
        """Открыть страницу, если она разрешена роли пользователя."""
        if name not in config.ROLE_PAGES[self.ctx.user.role_name]:
            self.toast("Қолжетімсіз", "Бұл бөлім сіздің рөліңізге ашық емес", True)
            return
        page = self.page(name)
        self.current = page
        page.on_enter(params or {})
        self.stack.setCurrentWidget(page)
        self.topbar.set_page(page.title, page.subtitle)
        self.setWindowTitle(f"{config.APP_NAME} — {page.title}")
        self.sidebar.set_active(page.nav_key or name)

    def open_profile(self) -> None:
        """Открыть личный профиль текущего пользователя."""
        dialog = ProfileDialog(self, self.ctx)
        dialog.exec()
        if dialog.changed:
            self.sidebar.set_user(self.ctx.user)
            self.toast("Сақталды", "Профиль деректері жаңартылды")

    def confirm_logout(self) -> None:
        """Спросить подтверждение и завершить сеанс."""
        dialog = ConfirmDialog(
            self, "Жүйеден шығу керек пе?", "Ағымдағы сеанс аяқталады, жұмысты жалғастыру үшін қайта кіру қажет.",
            "Иә, шығу", "logout",
        )
        if dialog.exec():
            self.logout_requested.emit()

    def toast(self, title: str, text: str, error: bool = False) -> None:
        """Показать всплывающее уведомление."""
        self.toast_widget.show_message(title, text, error)

    def refresh_shell(self) -> None:
        """Обновить счётчики сайдбара и колокольчик после изменения данных."""
        stats = self.ctx.stats
        self.sidebar.set_orders_badge(stats.new_orders_count())
        self.sidebar.touch_sync()
        late = int(stats.late_orders()["count"])
        self.topbar.set_alert(late > 0 or stats.pending_expenses_count() > 0)

    def show_notifications(self) -> None:
        """Показать уведомления, сформированные из текущих данных."""
        stats = self.ctx.stats
        menu = QMenu(self)
        late = stats.late_orders()["count"]
        new = stats.new_orders_count()
        pending = stats.pending_expenses_count()
        allowed = config.ROLE_PAGES[self.ctx.user.role_name]
        items = [
            (f"Кешіккен тапсырыстар: {late}", "clock", config.PAGE_ORDERS, {"status": config.ORDER_LATE}, late),
            (f"Жаңа тапсырыстар: {new}", "package", config.PAGE_ORDERS, {"status": config.ORDER_NEW}, new),
            (f"Төленбеген шығындар: {pending}", "wallet", config.PAGE_EXPENSES, {}, pending),
        ]
        shown = 0
        for text, icon_name, page, params, count in items:
            if not count or page not in allowed:
                continue
            action = QAction(icons.icon(icon_name, "#374151", 16), text, menu)
            action.triggered.connect(lambda _=False, p=page, a=params: self.navigate(p, a))
            menu.addAction(action)
            shown += 1
        if not shown:
            menu.addAction("Жаңа хабарлама жоқ").setEnabled(False)
        self.topbar.show_menu(menu)

    def global_search(self, text: str) -> None:
        """Поиск по заказам, курьерам и маршрутам с переходом к результату."""
        if not text.strip():
            return
        menu = self.search_menu(text)
        search = self.topbar.search
        menu.exec(search.mapToGlobal(search.rect().bottomLeft()))

    def search_menu(self, text: str) -> QMenu:
        """Собрать меню результатов поиска."""
        menu = QMenu(self)
        limit = config.GLOBAL_SEARCH_LIMIT
        for order in self.ctx.orders.search(OrderFilters(text=text), limit=limit, descending=True):
            self._add_result(
                menu, f"{order.code} · {order.client_name}", "package", config.PAGE_EDIT_ORDER, {"order_id": order.id}
            )
        for courier in self.ctx.couriers.search(text, limit=limit):
            self._add_result(
                menu,
                f"{courier.full_name} · {courier.plate_number}",
                "users",
                config.PAGE_COURIERS,
                {"courier_id": courier.id},
            )
        for route in self.ctx.routes.search(text)[:limit]:
            self._add_result(menu, f"{route.code} · {route.title}", "route", config.PAGE_ROUTES, {"route_id": route.id})
        if menu.isEmpty():
            menu.addAction("Ештеңе табылмады").setEnabled(False)
        return menu

    def _add_result(self, menu: QMenu, text: str, icon_name: str, page: str, params: dict) -> None:
        action = QAction(icons.icon(icon_name, "#374151", 16), text, menu)
        action.triggered.connect(lambda _=False: self.navigate(page, params))
        menu.addAction(action)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Держать уведомление в углу окна."""
        super().resizeEvent(event)
        if self.toast_widget.isVisible():
            self.toast_widget.reposition()
