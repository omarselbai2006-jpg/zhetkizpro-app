"""Аутентификация: хеширование паролей и проверка входа."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time

from app import config
from app.db.connection import Database
from app.db.repositories.users import UserRepository
from app.models import User

logger = logging.getLogger(__name__)


class AuthError(Exception):
    """Ошибка входа; `field` указывает поле формы для показа сообщения."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Вернуть (hash, salt) по алгоритму PBKDF2-HMAC-SHA256."""
    salt = salt or secrets.token_hex(config.SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), config.PBKDF2_ITERATIONS)
    return digest.hex(), salt


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    """Сравнить пароль с хешем за постоянное время."""
    candidate, _ = hash_password(password, salt)
    return hmac.compare_digest(candidate, password_hash)


class AuthService:
    """Проверка логина, пароля и роли."""

    def __init__(self, db: Database) -> None:
        self.users = UserRepository(db)
        self.failures: dict[str, int] = {}  # логин -> число ошибок подряд
        self.locked_until: dict[str, float] = {}

    def find_user(self, login: str) -> User | None:
        """Найти пользователя по логину или e-mail."""
        login = login.strip()
        return self.users.get_by_email(login) if "@" in login else self.users.get_by_login(login)

    def login(self, login: str, password: str, role: str) -> User:
        """Вернуть пользователя или выбросить AuthError с нужным полем."""
        if not login.strip():
            raise AuthError("login", "Логинді немесе поштаны енгізіңіз")
        if not password:
            raise AuthError("password", "Құпия сөзді енгізіңіз")
        key = login.strip().lower()
        wait = int(self.locked_until.get(key, 0) - time.monotonic())
        if wait > 0:
            raise AuthError("password", f"Қате әрекеттер тым көп. {wait} секундтан кейін қайталаңыз")
        user = self.find_user(login)
        if user is None:
            logger.info("Вход: пользователь не найден: %s", login)
            raise AuthError("login", "Мұндай пайдаланушы тіркелмеген")
        if not verify_password(password, user.password_hash, user.salt):
            logger.info("Неудачная попытка входа: %s", login)
            self._register_failure(key)
            left = config.MAX_LOGIN_ATTEMPTS - self.failures.get(key, 0)
            hint = f" (қалған әрекет: {left})" if 0 < left < config.MAX_LOGIN_ATTEMPTS else ""
            raise AuthError("password", f"Құпия сөз қате{hint}")
        self.failures.pop(key, None)
        if not user.is_active:
            raise AuthError("login", "Бұл тіркелгі бұғатталған")
        if user.role_name != role:
            raise AuthError("role", f"Бұл пайдаланушының рөлі: {user.role_name}")
        logger.info("Вход выполнен: %s (%s)", user.login, user.role_name)
        return user

    def _register_failure(self, key: str) -> None:
        """Учесть ошибку пароля; после MAX_LOGIN_ATTEMPTS ошибок заблокировать вход."""
        self.failures[key] = self.failures.get(key, 0) + 1
        if self.failures[key] >= config.MAX_LOGIN_ATTEMPTS:
            self.locked_until[key] = time.monotonic() + config.LOGIN_LOCK_SECONDS
            self.failures[key] = 0
            logger.warning("Вход временно заблокирован: %s", key)
