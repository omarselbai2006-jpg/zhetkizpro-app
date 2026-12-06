"""Подключение к SQLite: отдельное соединение на поток и транзакции."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app import config

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Ошибка работы с БД с понятным пользователю сообщением."""


class Database:
    """Обёртка над файлом БД.

    Соединения SQLite нельзя разделять между потоками, поэтому каждый поток
    (главный и рабочие QThread) получает своё соединение через threading.local.
    """

    def __init__(self, path: Path | str = config.DB_PATH) -> None:
        self.path = Path(path)
        self._local = threading.local()

    @property
    def connection(self) -> sqlite3.Connection:
        """Вернуть соединение текущего потока, создав его при необходимости."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=15)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            # Встроенный LIKE в SQLite не учитывает регистр только для ASCII,
            # поэтому для казахских букв регистрируем свою функцию.
            conn.create_function("kz_lower", 1, _casefold, deterministic=True)
            self._local.conn = conn
        return conn

    def close(self) -> None:
        """Закрыть соединение текущего потока."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Выполнить блок в транзакции: commit при успехе, rollback при ошибке."""
        conn = self.connection
        try:
            yield conn
            conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            logger.warning("Нарушение целостности: %s", exc)
            raise DatabaseError(_integrity_message(exc)) from exc
        except Exception:
            conn.rollback()
            raise

    def query(self, sql: str, params: tuple | list | dict = ()) -> list[sqlite3.Row]:
        """Выполнить SELECT и вернуть все строки."""
        return self.connection.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple | list | dict = ()) -> sqlite3.Row | None:
        """Выполнить SELECT и вернуть первую строку или None."""
        return self.connection.execute(sql, params).fetchone()

    def scalar(self, sql: str, params: tuple | list | dict = (), default=0):
        """Вернуть значение первого столбца первой строки."""
        row = self.query_one(sql, params)
        if row is None or row[0] is None:
            return default
        return row[0]

    def init_schema(self) -> None:
        """Создать таблицы и индексы из schema.sql (идемпотентно)."""
        script = config.SCHEMA_PATH.read_text(encoding="utf-8")
        self.connection.executescript(script)
        self.connection.commit()
        self.migrate()

    def migrate(self) -> None:
        """Довести старую БД до текущей схемы без потери данных."""
        conn = self.connection
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if "email" not in columns:
            logger.info("Миграция: добавлен столбец users.email")
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        # Уникальность e-mail без учёта регистра; NULL допускается многократно.
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(lower(email))")
        for login, email in config.DEMO_EMAILS.items():
            conn.execute("UPDATE users SET email=? WHERE login=? AND email IS NULL", (email, login))
        conn.commit()

    def is_empty(self) -> bool:
        """Проверить, что таблицы созданы, но демо-данных ещё нет."""
        return int(self.scalar("SELECT COUNT(*) FROM users")) == 0

    def backup_to(self, target: Path | str) -> None:
        """Скопировать БД штатным механизмом SQLite backup."""
        destination = sqlite3.connect(target)
        try:
            self.connection.backup(destination)
        finally:
            destination.close()


def _casefold(value: str | None) -> str | None:
    """Привести строку к нижнему регистру (для поиска по кириллице)."""
    return value.casefold() if isinstance(value, str) else value


def like_pattern(text: str) -> str:
    """Подготовить шаблон для `kz_lower(col) LIKE ?`."""
    return f"%{text.strip().casefold()}%"


def _integrity_message(exc: sqlite3.IntegrityError) -> str:
    """Перевести техническую ошибку целостности в сообщение на казахском."""
    text = str(exc)
    if "UNIQUE" in text:
        return "Мұндай мән дерекқорда бұрыннан бар"
    if "FOREIGN KEY" in text:
        return "Жазбаны өзгерту мүмкін емес: ол басқа деректермен байланысқан"
    if "CHECK" in text:
        return "Енгізілген мән рұқсат етілген шектен тыс"
    return "Деректерді сақтау кезінде қате кетті"


_default_db: Database | None = None


def get_db() -> Database:
    """Вернуть экземпляр БД приложения по умолчанию."""
    global _default_db
    if _default_db is None:
        _default_db = Database()
    return _default_db


def set_db(db: Database) -> None:
    """Подменить БД приложения (используется в тестах)."""
    global _default_db
    _default_db = db
