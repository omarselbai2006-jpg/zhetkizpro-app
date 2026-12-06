"""Журнал действий пользователей и коды восстановления пароля."""

from __future__ import annotations

import sqlite3

from app import utils
from app.db.connection import Database, like_pattern

# Категории журнала: по ним работает фильтр на странице истории.
CAT_AUTH = "Кіру/шығу"
CAT_ACCOUNT = "Тіркелгі"
CAT_DATA = "Деректер"
CAT_DECISION = "Шешім"
CAT_EXPORT = "Экспорт"
CAT_EMAIL = "Пошта"
CATEGORIES = (CAT_AUTH, CAT_ACCOUNT, CAT_DATA, CAT_DECISION, CAT_EXPORT, CAT_EMAIL)


class ActionLogRepository:
    """Запись и поиск по таблице action_log."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, user_id: int | None, actor: str, category: str, action: str, details: str = "") -> int:
        """Добавить запись в журнал."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO action_log (user_id, actor, category, action, details, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, actor, category, action, details, utils.now_str()),
            )
            return int(cur.lastrowid)

    def search(
        self,
        text: str = "",
        category: str | None = None,
        user_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 500,
    ) -> list[sqlite3.Row]:
        """Найти записи по тексту, категории, пользователю и периоду (новые первыми)."""
        where, params = ["1=1"], []
        if text.strip():
            where.append("(kz_lower(action) LIKE ? OR kz_lower(details) LIKE ? OR kz_lower(actor) LIKE ?)")
            params += [like_pattern(text)] * 3
        if category:
            where.append("category = ?")
            params.append(category)
        if user_id is not None:
            where.append("user_id = ?")
            params.append(user_id)
        if date_from:
            where.append("date(created_at) >= ?")
            params.append(date_from)
        if date_to:
            where.append("date(created_at) <= ?")
            params.append(date_to)
        params.append(limit)
        sql = f"SELECT * FROM action_log WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?"
        return self.db.query(sql, params)


class PasswordResetRepository:
    """Хранение хешей одноразовых кодов восстановления пароля."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, user_id: int, code_hash: str, salt: str, expires_at: str) -> int:
        """Сохранить новый код, отменив все прежние коды пользователя."""
        with self.db.transaction() as conn:
            conn.execute("UPDATE password_resets SET used=1 WHERE user_id=? AND used=0", (user_id,))
            cur = conn.execute(
                """INSERT INTO password_resets (user_id, code_hash, salt, expires_at, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, code_hash, salt, expires_at, utils.now_str()),
            )
            return int(cur.lastrowid)

    def active(self, user_id: int) -> sqlite3.Row | None:
        """Последний неиспользованный код пользователя."""
        return self.db.query_one(
            "SELECT * FROM password_resets WHERE user_id=? AND used=0 ORDER BY id DESC LIMIT 1", (user_id,)
        )

    def add_attempt(self, reset_id: int) -> None:
        """Учесть неверную попытку ввода кода."""
        with self.db.transaction() as conn:
            conn.execute("UPDATE password_resets SET attempts = attempts + 1 WHERE id=?", (reset_id,))

    def mark_used(self, reset_id: int) -> None:
        """Погасить код после успешной смены пароля."""
        with self.db.transaction() as conn:
            conn.execute("UPDATE password_resets SET used=1 WHERE id=?", (reset_id,))
