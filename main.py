"""Точка входа приложения ЖеткізПро."""

from __future__ import annotations

import multiprocessing
import sys

from app.bootstrap import run

if __name__ == "__main__":
    # Нужно для собранной .exe: дочерние процессы scikit-learn не должны
    # заново запускать всё приложение.
    multiprocessing.freeze_support()
    sys.exit(run())
