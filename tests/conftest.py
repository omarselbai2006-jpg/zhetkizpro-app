"""Общие фикстуры: временная БД и обученные на ней модели."""

from __future__ import annotations

import os
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.db.connection import Database, set_db  # noqa: E402
from app.db.seed import ensure_database  # noqa: E402


@pytest.fixture(scope="session")
def seeded_path(tmp_path_factory):
    """Один раз заполнить шаблонную БД (генерация занимает несколько секунд)."""
    path = tmp_path_factory.mktemp("template") / "template.db"
    db = Database(path)
    ensure_database(db)
    db.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    return path


@pytest.fixture
def db(seeded_path, tmp_path):
    """Отдельная копия заполненной БД для каждого теста."""
    target = tmp_path / "test.db"
    shutil.copy(seeded_path, target)
    database = Database(target)
    set_db(database)
    yield database
    database.close()


@pytest.fixture
def empty_db(tmp_path):
    """Пустая БД только со схемой."""
    database = Database(tmp_path / "empty.db")
    database.init_schema()
    yield database
    database.close()
