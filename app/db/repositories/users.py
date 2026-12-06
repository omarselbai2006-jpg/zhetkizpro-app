"""Репозиторий пользователей и ролей."""

from __future__ import annotations

import sqlite3

from app.db.connection import Database
from app.models import User, from_row

_SELECT = """
    SELECT u.*, r.name AS role_name
    FROM users u JOIN roles r ON r.id = u.role_id
"""


class UserRepository:
    """CRUD пользователей."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def roles(self) -> list[sqlite3.Row]:
        """Все роли."""
        return self.db.query("SELECT id, name FROM roles ORDER BY id")

    def list(self) -> list[User]:
        """Все пользователи."""
        return [from_row(User, r) for r in self.db.query(f"{_SELECT} ORDER BY u.full_name")]

    def get_by_login(self, login: str) -> User | None:
        """Пользователь по логину."""
        row = self.db.query_one(f"{_SELECT} WHERE u.login = ?", (login,))
        return from_row(User, row) if row else None

    def get(self, user_id: int) -> User | None:
        """Пользователь по id."""
        row = self.db.query_one(f"{_SELECT} WHERE u.id = ?", (user_id,))
        return from_row(User, row) if row else None

    def get_by_email(self, email: str) -> User | None:
        """Пользователь по e-mail (без учёта регистра)."""
        row = self.db.query_one(f"{_SELECT} WHERE lower(u.email) = lower(?)", (email.strip(),))
        return from_row(User, row) if row else None

    def email_taken(self, email: str, except_id: int | None = None) -> bool:
        """Проверить, занят ли e-mail другим пользователем."""
        user = self.get_by_email(email)
        return user is not None and user.id != except_id

    def role_id(self, name: str) -> int:
        """id роли по названию."""
        return int(self.db.scalar("SELECT id FROM roles WHERE name=?", (name,)))

    def create(self, user: User) -> int:
        """Добавить пользователя и вернуть его id."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO users (login, password_hash, salt, full_name, email, role_id, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    user.login,
                    user.password_hash,
                    user.salt,
                    user.full_name,
                    clean_email(user.email),
                    user.role_id,
                    user.is_active,
                ),
            )
            return int(cur.lastrowid)

    def update(self, user: User) -> None:
        """Обновить данные пользователя (без пароля)."""
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET login=?, full_name=?, email=?, role_id=?, is_active=? WHERE id=?",
                (user.login, user.full_name, clean_email(user.email), user.role_id, user.is_active, user.id),
            )

    def update_profile(self, user_id: int, full_name: str, email: str | None) -> None:
        """Изменить данные, которые пользователь правит сам в профиле."""
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET full_name=?, email=? WHERE id=?", (full_name.strip(), clean_email(email), user_id)
            )

    def set_password(self, user_id: int, password_hash: str, salt: str) -> None:
        """Сохранить новый хеш пароля."""
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET password_hash=?, salt=? WHERE id=?",
                (password_hash, salt, user_id),
            )

    def delete(self, user_id: int) -> None:
        """Удалить пользователя."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM users WHERE id=?", (user_id,))


def clean_email(email: str | None) -> str | None:
    """Пустой e-mail храним как NULL, иначе — в нижнем регистре."""
    email = (email or "").strip().lower()
    return email or None
