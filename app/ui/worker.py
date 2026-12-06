"""Запуск долгих операций в QThread, чтобы интерфейс не зависал."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal

logger = logging.getLogger(__name__)
_running: set[Worker] = set()


class Worker(QThread):
    """Поток, выполняющий функцию и возвращающий результат сигналом."""

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(int, str)

    def __init__(
        self,
        func: Callable[..., Any],
        *args: Any,
        parent: QObject | None = None,
        with_progress: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(parent)
        self._func = func
        self._args = args
        self._kwargs = kwargs
        self._with_progress = with_progress

    def run(self) -> None:
        """Тело потока: любая ошибка передаётся сигналом, а не роняет процесс."""
        try:
            if self._with_progress:
                self._kwargs["progress"] = self.progress.emit
            self.succeeded.emit(self._func(*self._args, **self._kwargs))
        except Exception as exc:  # noqa: BLE001 — граница потока
            logger.error("Ошибка фоновой задачи: %s\n%s", exc, traceback.format_exc())
            self.failed.emit(str(exc))


def run_async(
    func: Callable[..., Any],
    on_done: Callable[[Any], None],
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
    **kwargs: Any,
) -> Worker:
    """Запустить функцию в фоне и подключить обработчики результата."""
    worker = Worker(func, with_progress=on_progress is not None, **kwargs)
    worker.succeeded.connect(on_done)
    if on_error is not None:
        worker.failed.connect(on_error)
    if on_progress is not None:
        worker.progress.connect(on_progress)
    _running.add(worker)
    worker.finished.connect(lambda: _running.discard(worker))
    worker.start()
    return worker


def wait_all(timeout_ms: int = 5000) -> None:
    """Дождаться фоновых потоков (при закрытии приложения и в тестах)."""
    for worker in list(_running):
        worker.wait(timeout_ms)
