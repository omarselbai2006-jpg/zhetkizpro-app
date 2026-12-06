"""Глобальные константы приложения: пути, цвета темы, бизнес-параметры.

Все «магические числа» проекта собраны здесь, чтобы их можно было найти и
объяснить на защите в одном месте.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "ЖеткізПро"
APP_SUBTITLE = "Жеткізуді басқару жүйесі"
APP_VERSION = "1.0"
USER_DIR_NAME = "ZhetkizPro"

# --- Пути ---------------------------------------------------------------
# В собранной программе (PyInstaller) ресурсы лежат во временной/служебной
# папке sys._MEIPASS и доступны только для чтения, поэтому изменяемые данные
# (БД, модели, журнал) хранятся в профиле пользователя: %LOCALAPPDATA%\ZhetkizPro.
if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    USER_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / USER_DIR_NAME
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    USER_DIR = BASE_DIR

APP_DIR = BASE_DIR / "app"
DATA_DIR = USER_DIR / "data"
DATASETS_DIR = DATA_DIR / "datasets"
DB_PATH = DATA_DIR / "zhetkizpro.db"
BACKUP_DIR = DATA_DIR / "backups"
EXPORT_TMP_DIR = DATA_DIR / "exports"
ML_DIR = USER_DIR / "ml_models"
LOG_DIR = USER_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"
DOCS_DIR = USER_DIR / "docs"
ENV_FILE = USER_DIR / ".env"
SCHEMA_PATH = APP_DIR / "db" / "schema.sql"
UI_DIR = APP_DIR / "ui"
ICONS_DIR = UI_DIR / "icons"
ASSETS_DIR = UI_DIR / "assets"
THEME_PATH = UI_DIR / "theme.qss"

LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3

# --- Палитра (из макетов) ----------------------------------------------
COLORS = {
    "bg": "#F4F6FB",
    "card": "#FFFFFF",
    "primary": "#2563EB",
    "primary_dark": "#1D4ED8",
    "primary_soft": "#EFF5FF",
    "navy": "#0F2C66",
    "navy_2": "#1D4ED8",
    "text": "#111827",
    "text_2": "#4B5563",
    "muted": "#6B7280",
    "faint": "#9CA3AF",
    "border": "#E5E9F2",
    "border_2": "#D5DBE7",
    "row_alt": "#F9FAFC",
    "green": "#16A34A",
    "green_soft": "#E8F8EE",
    "green_text": "#15803D",
    "blue_soft": "#EAF1FF",
    "violet": "#7C3AED",
    "violet_soft": "#F0EBFF",
    "indigo": "#4F46E5",
    "red": "#DC2626",
    "red_soft": "#FEF1F1",
    "orange": "#EA580C",
    "orange_soft": "#FFF1E7",
    "amber": "#F59E0B",
    "amber_soft": "#FFF9E6",
    "amber_border": "#FDE7A9",
    "amber_text": "#92400E",
    "cyan": "#0EA5E9",
    "cyan_soft": "#E6F6FE",
    "gray": "#6B7280",
    "gray_soft": "#F1F3F7",
    "water": "#B8D2EE",
    "map_bg": "#E8ECF5",
    "map_land": "#FFFFFF",
    "map_border": "#9AA8C0",
    "toast": "#0F1B33",
}
AVATAR_COLORS = [
    "#2563EB",
    "#16A34A",
    "#8B5CF6",
    "#F59E0B",
    "#0EA5E9",
    "#EF4444",
    "#64748B",
    "#14B8A6",
]

CARD_RADIUS = 12
WINDOW_MIN_WIDTH = 1280
WINDOW_MIN_HEIGHT = 800

# --- Роли --------------------------------------------------------------
ROLE_DISPATCHER = "Диспетчер"
ROLE_MANAGER = "Менеджер"
ROLE_ADMIN = "Әкімші"
ROLES = (ROLE_DISPATCHER, ROLE_MANAGER, ROLE_ADMIN)

PAGE_DASHBOARD = "dashboard"
PAGE_ORDERS = "orders"
PAGE_ROUTES = "routes"
PAGE_COURIERS = "couriers"
PAGE_EXPENSES = "expenses"
PAGE_DECISION = "decision"
PAGE_AI = "ai"
PAGE_REPORTS = "reports"
PAGE_SETTINGS = "settings"
PAGE_EDIT_ORDER = "edit_order"
PAGE_HISTORY = "history"

_DISPATCHER_PAGES = {PAGE_DASHBOARD, PAGE_ORDERS, PAGE_ROUTES, PAGE_COURIERS, PAGE_EDIT_ORDER, PAGE_HISTORY}
_MANAGER_PAGES = _DISPATCHER_PAGES | {PAGE_EXPENSES, PAGE_REPORTS, PAGE_DECISION, PAGE_AI}
_ADMIN_PAGES = _MANAGER_PAGES | {PAGE_SETTINGS}
ROLE_PAGES = {
    ROLE_DISPATCHER: _DISPATCHER_PAGES,
    ROLE_MANAGER: _MANAGER_PAGES,
    ROLE_ADMIN: _ADMIN_PAGES,
}

# --- Статусы -----------------------------------------------------------
ORDER_NEW = "Жаңа"
ORDER_ON_WAY = "Жолда"
ORDER_DELIVERED = "Жеткізілді"
ORDER_LATE = "Кешіктірілді"
ORDER_CANCELLED = "Бас тартылды"
ORDER_STATUSES = (ORDER_NEW, ORDER_ON_WAY, ORDER_DELIVERED, ORDER_LATE, ORDER_CANCELLED)
ORDER_ACTIVE_STATUSES = (ORDER_NEW, ORDER_ON_WAY, ORDER_LATE)

COURIER_FREE = "Бос"
COURIER_ON_WAY = "Жолда"
COURIER_VACATION = "Демалыста"
COURIER_REPAIR = "Жөндеуде"
COURIER_STATUSES = (COURIER_FREE, COURIER_ON_WAY, COURIER_VACATION, COURIER_REPAIR)
COURIER_AVAILABLE_STATUSES = (COURIER_FREE, COURIER_ON_WAY)

ROUTE_NEW = "Жаңа"
ROUTE_ON_WAY = "Жолда"
ROUTE_LATE = "Кешіктірілді"
ROUTE_DONE = "Аяқталды"
ROUTE_STATUSES = (ROUTE_NEW, ROUTE_ON_WAY, ROUTE_LATE, ROUTE_DONE)
ROUTE_ACTIVE_STATUSES = (ROUTE_NEW, ROUTE_ON_WAY, ROUTE_LATE)

EXPENSE_PAID = "Төленді"
EXPENSE_PENDING = "Күтуде"
EXPENSE_STATUSES = (EXPENSE_PAID, EXPENSE_PENDING)

PAYMENT_METHODS = ("Қолма-қол / Карта", "Қолма-қол", "Карта", "Kaspi QR", "Шот бойынша")
LICENSE_CATEGORIES = ("B", "C", "C1", "CE", "D")

TARIFF_STANDARD = "Стандарт"
TARIFF_EXPRESS = "Жедел"

STATUS_STYLE = {
    "Жолда": ("blue_soft", "primary"),
    "Жеткізілді": ("green_soft", "green_text"),
    "Жаңа": ("violet_soft", "indigo"),
    "Кешіктірілді": ("orange_soft", "orange"),
    "Бас тартылды": ("gray_soft", "gray"),
    "Бос": ("green_soft", "green_text"),
    "Демалыста": ("gray_soft", "gray"),
    "Жөндеуде": ("orange_soft", "orange"),
    "Төленді": ("green_soft", "green_text"),
    "Күтуде": ("orange_soft", "orange"),
    "Аяқталды": ("gray_soft", "gray"),
    "Төмен": ("green_soft", "green_text"),
    "Орташа": ("amber_soft", "amber_text"),
    "Жоғары": ("red_soft", "red"),
}

# --- Валидация ---------------------------------------------------------
MIN_WEIGHT_KG = 0.1
MAX_WEIGHT_KG = 1000.0
MAX_TEXT_LEN = 200
MAX_NOTE_LEN = 500
MIN_PASSWORD_LEN = 6
MAX_LOGIN_ATTEMPTS = 5  # после стольких ошибок подряд вход временно блокируется
LOGIN_LOCK_SECONDS = 60
RESET_CODE_TTL_MIN = 15  # срок действия кода восстановления
RESET_CODE_MAX_ATTEMPTS = 5
DEFAULT_SIGNUP_ROLE = ROLE_DISPATCHER  # роль самостоятельно зарегистрированного пользователя
DEMO_EMAILS = {
    "aigerim.dispatcher": "aigerim@zhetkizpro.kz",
    "marat.manager": "marat@zhetkizpro.kz",
    "dana.admin": "dana@zhetkizpro.kz",
}
OUTBOX_DIR = DATA_DIR / "outbox"  # письма без настроенного SMTP сохраняются сюда как .eml
MIN_RATING = 0.0
MAX_RATING = 5.0

# --- Бизнес-параметры --------------------------------------------------
PBKDF2_ITERATIONS = 120_000
SALT_BYTES = 16
ROAD_FACTOR = 1.25  # поправка «дорога длиннее прямой» к формуле гаверсинуса
EARTH_RADIUS_KM = 6371.0
PRICE_ROUND_TO = 100
DAILY_KM_STANDARD = 700
DAILY_KM_EXPRESS = 1000
FUEL_PRICE_PER_L = 300.0
ROAD_FEE_PER_KM = 2.84
AVG_SPEED_KMH = 91.0
HUB_DETOUR_FACTOR = 1.12
MAX_DAILY_ORDERS = 15
MONTHLY_BUDGET = 5_200_000.0
KM_COST_TARGET = 200
ON_TIME_TARGET = 90
DEFAULT_PAGE_SIZE = 10
COURIER_PAGE_SIZE = 8
EXPENSE_PAGE_SIZE = 5
TOP_ROUTES_LIMIT = 5
MAP_ROUTES_LIMIT = 14
GLOBAL_SEARCH_LIMIT = 12

# --- Методы принятия решений -------------------------------------------
AHP_CR_THRESHOLD = 0.10
# Случайный индекс Саати для матриц порядка n
AHP_RANDOM_INDEX = {
    1: 0.0,
    2: 0.0,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49,
}
SENSITIVITY_POINTS = 21

# --- ИИ ----------------------------------------------------------------
RISK_LOW_MAX = 0.33
RISK_MEDIUM_MAX = 0.60
RISK_LOW = "Төмен"
RISK_MEDIUM = "Орташа"
RISK_HIGH = "Жоғары"
ML_RANDOM_STATE = 42
ML_TEST_SIZE = 0.2
ML_CV_FOLDS = 5
ML_N_ESTIMATORS = 150
ML_MIN_TRAIN_ROWS = 100
MIN_SIMILAR_ORDERS = 5
MIN_CONFIDENCE = 0.55
ANOMALY_CONTAMINATION = 0.04
EXPENSE_FORECAST_MIN_MONTHS = 3
TOP_FACTORS = 5
LLM_TIMEOUT_S = 60.0
LLM_MAX_TOKENS = 16000
LLM_DEFAULT_MODEL = "claude-opus-5-5"
LLM_EFFORT = "low"
LLM_MAX_RETRIES = 1
LLM_FALLBACK_BETA = "server-side-fallback-2026-07-01"
SEED_RANDOM = 20261102
