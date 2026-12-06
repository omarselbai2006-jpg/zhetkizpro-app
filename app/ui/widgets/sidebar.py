"""Боковая панель навигации и верхняя панель страницы."""

from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import config, utils
from app.models import User
from app.ui import icons
from app.ui.widgets.base import Avatar, divider, hbox, icon_label, label, vbox

C = config.COLORS
NAV_MAIN = (
    (config.PAGE_DASHBOARD, "Басқару тақтасы", "grid"),
    (config.PAGE_ORDERS, "Тапсырыстар", "package"),
    (config.PAGE_ROUTES, "Маршруттар", "route"),
    (config.PAGE_COURIERS, "Курьерлер", "users"),
    (config.PAGE_EXPENSES, "Шығындар", "wallet"),
)
NAV_ANALYSIS = (
    (config.PAGE_DECISION, "Шешім қабылдау", "scale"),
    (config.PAGE_AI, "ЖИ талдау", "sparkles"),
    (config.PAGE_REPORTS, "Есептер", "chart"),
    (config.PAGE_HISTORY, "Әрекеттер тарихы", "clock"),
    (config.PAGE_SETTINGS, "Баптаулар", "settings"),
)
LOCKED_HINT = "Бұл бөлім сіздің рөліңізге қолжетімсіз"


def logo_box(name: str = "logoBox", size: int = 44) -> QFrame:
    """Квадратный логотип с грузовиком."""
    box = QFrame()
    box.setObjectName(name)
    box.setFixedSize(size, size)
    mark = QLabel(box)
    inner = int(size * 0.55)
    mark.setPixmap(icons.pixmap("truck", "#FFFFFF", inner))
    offset = (size - inner) // 2
    mark.setGeometry(offset, offset, inner, inner)
    return box


class NavButton(QPushButton):
    """Пункт меню: иконка меняет цвет вместе с состоянием, справа счётчик."""

    def __init__(self, page: str, text: str, icon_name: str) -> None:
        super().__init__(text)
        self.page = page
        self.icon_name = icon_name
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(19, 19))
        self.badge = label("", "navBadge")
        self.badge.setFixedHeight(18)
        self.badge.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.addStretch(1)
        layout.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.toggled.connect(self._paint_icon)
        self._paint_icon(False)

    def _paint_icon(self, checked: bool) -> None:
        color = "#B8C1D1" if not self.isEnabled() else C["primary"] if checked else "#374151"
        self.setIcon(icons.icon(self.icon_name, color, 19))

    def set_count(self, count: int) -> None:
        """Показать счётчик."""
        self.badge.setText(str(count))
        self.badge.setVisible(count > 0)

    def lock(self) -> None:
        """Заблокировать пункт для текущей роли."""
        self.setEnabled(False)
        self.setToolTip(LOCKED_HINT)
        self.setCursor(Qt.CursorShape.ForbiddenCursor)
        self._paint_icon(False)


class Sidebar(QFrame):
    """Левая панель: логотип, разделы, синхронизация, пользователь."""

    page_requested = Signal(str)
    logout_requested = Signal()
    profile_requested = Signal()
    WIDTH = 236

    def __init__(self, user: User) -> None:
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(self.WIDTH)
        self.buttons: dict[str, NavButton] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 16, 14, 12)
        root.setSpacing(4)
        root.addLayout(
            hbox(
                logo_box(),
                vbox(label(config.APP_NAME, "brandName"), label(config.APP_SUBTITLE, "brandSub"), spacing=0),
                None,
                spacing=10,
            )
        )
        root.addSpacing(8)
        root.addWidget(divider())
        root.addSpacing(10)
        allowed = config.ROLE_PAGES[user.role_name]
        self._add_section(root, "НЕГІЗГІ", NAV_MAIN, allowed)
        root.addSpacing(8)
        self._add_section(root, "ТАЛДАУ", NAV_ANALYSIS, allowed)
        root.addStretch(1)
        root.addWidget(self._sync_card())
        root.addSpacing(8)
        root.addLayout(self._user_row(user))

    def _add_section(self, root, title: str, items, allowed: set[str]) -> None:
        caption = label(title, "navSection")
        caption.setContentsMargins(10, 0, 0, 4)
        root.addWidget(caption)
        for page, text, icon_name in items:
            item = NavButton(page, text, icon_name)
            if page in allowed:
                item.clicked.connect(lambda _=False, p=page: self.page_requested.emit(p))
            else:
                item.lock()
            self.buttons[page] = item
            root.addWidget(item)

    def _sync_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("syncCard")
        self.sync_time = QLabel()
        self.touch_sync()
        card.setLayout(
            hbox(
                icon_label("refresh", C["green"], 16),
                vbox(label("Деректер жаңартылды", "small"), self.sync_time, spacing=0),
                None,
                spacing=10,
                margins=(12, 8, 12, 8),
            )
        )
        return card

    def touch_sync(self) -> None:
        """Обновить отметку последней синхронизации."""
        self.sync_time.setText(f'<b>{datetime.now():%H:%M}</b> <span style="color:#6B7280">· SQLite</span>')

    def _user_row(self, user: User) -> QHBoxLayout:
        logout = QPushButton()
        logout.setObjectName("plainIcon")
        logout.setIcon(icons.icon("logout", "#6B7280", 18))
        logout.setFixedSize(32, 32)
        logout.setToolTip("Жүйеден шығу")
        logout.setCursor(Qt.CursorShape.PointingHandCursor)
        logout.clicked.connect(self.logout_requested)
        self.avatar = Avatar(user.full_name, 40, "#DBEAFE", C["primary"])
        self.user_name = label(utils.short_name(user.full_name), "userName")
        profile = QPushButton()
        profile.setObjectName("plainIcon")
        profile.setToolTip("Жеке профиль")
        profile.setCursor(Qt.CursorShape.PointingHandCursor)
        profile.setLayout(
            hbox(self.avatar, vbox(self.user_name, label(user.role_name, "small"), spacing=0), None, spacing=10)
        )
        profile.setMinimumHeight(44)
        profile.clicked.connect(self.profile_requested)
        self.profile_button = profile
        return hbox(profile, logout, spacing=6)

    def set_user(self, user: User) -> None:
        """Обновить имя и аватар после изменения профиля."""
        self.user_name.setText(utils.short_name(user.full_name))
        self.avatar.set_name(user.full_name, "#DBEAFE")

    def set_active(self, page: str) -> None:
        """Подсветить активный раздел."""
        for name, item in self.buttons.items():
            item.setChecked(name == page)

    def set_orders_badge(self, count: int) -> None:
        """Обновить счётчик новых заказов."""
        self.buttons[config.PAGE_ORDERS].set_count(count)


class TopBar(QFrame):
    """Верхняя панель: заголовок, глобальный поиск, уведомления, дата."""

    search_submitted = Signal(str)
    bell_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("topBar")
        self.title = label("", "h1")
        self.subtitle = label("", "muted")
        self.search = QLineEdit()
        self.search.setObjectName("globalSearch")
        self.search.setPlaceholderText("Жүйе бойынша іздеу...")
        self.search.addAction(icons.icon("search", "#6B7280", 17), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(300)
        self.search.returnPressed.connect(lambda: self.search_submitted.emit(self.search.text()))
        hint = label("Ctrl+F", "shortcut")
        hint.setFixedHeight(20)
        hint_layout = QHBoxLayout(self.search)
        hint_layout.setContentsMargins(0, 0, 9, 0)
        hint_layout.addStretch(1)
        hint_layout.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        self.bell = QPushButton()
        self.bell.setObjectName("iconButton")
        self.bell.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bell.setToolTip("Хабарламалар")
        self.bell.setIconSize(QSize(19, 19))
        self.bell.clicked.connect(self.bell_clicked)
        self.dot = QLabel(self.bell)
        self.dot.setFixedSize(7, 7)
        self.dot.setStyleSheet(f"background: {C['red']}; border-radius: 3px;")
        self.dot.move(24, 10)
        self.bell.setIcon(icons.icon("bell", "#374151", 19))
        chip = QFrame()
        chip.setObjectName("dateChip")
        chip.setFixedHeight(42)
        chip.setLayout(
            hbox(
                icon_label("calendar", "#374151", 17),
                QLabel(utils.fmt_long_date(date.today())),
                spacing=8,
                margins=(12, 0, 12, 0),
            )
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 14)
        layout.setSpacing(12)
        layout.addLayout(vbox(self.title, self.subtitle, spacing=0), 1)
        layout.addWidget(self.search)
        layout.addWidget(self.bell)
        layout.addWidget(chip)

    def set_page(self, title: str, subtitle: str) -> None:
        """Показать заголовок страницы."""
        self.title.setText(title)
        self.subtitle.setText(subtitle)

    def set_alert(self, active: bool) -> None:
        """Показать красную точку на колокольчике."""
        self.dot.setVisible(active)

    def show_menu(self, menu: QMenu) -> None:
        """Открыть меню под колокольчиком."""
        menu.exec(self.bell.mapToGlobal(self.bell.rect().bottomLeft()))


__all__ = ["Sidebar", "TopBar", "logo_box", "QWidget"]
