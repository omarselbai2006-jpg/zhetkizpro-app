"""Собрать архив для сдачи: python tools/make_zip.py АтыЖөні Топ."""

from __future__ import annotations

import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_DIRS = {".venv", "__pycache__", ".git", ".claude", "logs", "backups", ".ruff_cache", ".pytest_cache",
                 "dist", "build", "downloads", "edgeprof",
                 "outbox", "exports", "reports", "video"}
EXCLUDED_NAMES = {".env", ".coverage", "ОПУБЛИКОВАТЬ_НА_GITHUB.bat"}
EXCLUDED_SUFFIXES = {".db-wal", ".db-shm", ".zip", ".pyc"}
DB_FILE = ROOT / "data" / "zhetkizpro.db"
PROJECT = "ЖеткізПро"
DEFAULT_NAME = "АтыЖөні"
DEFAULT_GROUP = "Топ"


def included(path: Path) -> bool:
    """Проверить, нужен ли файл в архиве."""
    relative = path.relative_to(ROOT)
    if EXCLUDED_DIRS & set(relative.parts) or path.name in EXCLUDED_NAMES:
        return False
    return path.suffix not in EXCLUDED_SUFFIXES and path.is_file()


def checkpoint() -> None:
    """Перенести журнал WAL в основной файл БД."""
    if DB_FILE.exists():
        connection = sqlite3.connect(DB_FILE)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()


def main() -> None:
    """Создать архив АтыЖөні_Топ_ЖеткізПро.zip в корне проекта."""
    name = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_NAME
    group = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_GROUP
    checkpoint()
    target = ROOT / f"{name}_{group}_{PROJECT}.zip"
    files = [p for p in sorted(ROOT.rglob("*")) if included(p)]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"{target.name}: {len(files)} файлов, {target.stat().st_size / 1_000_000:.1f} МБ")


if __name__ == "__main__":
    main()
