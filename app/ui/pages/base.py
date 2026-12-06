"""Базовый класс страниц."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QFrame, QScrollArea, QVBoxLayout, QWidget

from app import config
from app.context import AppContext
from app.db.connection import DatabaseError
from app.db.repositories.action_log import CAT_DATA, CAT_EXPORT

PAGE_MARGIN = 24


class Page(QWidget):
    """Страница в QStackedWidget."""

    navigate_requested = Signal(str, dict)
    toast_requested = Signal(str, str, bool)
    data_changed = Signal()
    title = ""
    subtitle = ""
    nav_key = ""
    log_category = CAT_DATA  # категория записей журнала для действий на странице

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setObjectName("page")

    def on_enter(self, _params: dict) -> None:
        """Вызывается при каждом открытии страницы."""
        self.refresh()

    def refresh(self) -> None:
        """Перечитать данные из БД."""

    def toast(self, title: str, text: str, error: bool = False) -> None:
        """Запросить показ уведомления; успешное действие записать в журнал истории."""
        self.toast_requested.emit(title, text, error)
        if not error:
            category = CAT_EXPORT if title.startswith("Экспорт") else self.log_category
            self.ctx.log(category, f"{self.title}: {title}", text)

    def go(self, page: str, **params) -> None:
        """Перейти на другую страницу."""
        self.navigate_requested.emit(page, params)

    def safely(self, action, success_title: str, success_text: str) -> bool:
        """Выполнить запись в БД и показать результат уведомлением."""
        try:
            action()
        except DatabaseError as error:
            self.toast("Қате", str(error), True)
            return False
        self.toast(success_title, success_text)
        self.data_changed.emit()
        return True

    def save_path(self, title: str, default_name: str, file_filter: str) -> str:
        """Спросить у пользователя путь сохранения файла."""
        path, _selected = QFileDialog.getSaveFileName(self, title, default_name, file_filter)
        return path

    def scrollable(self, margins: int = PAGE_MARGIN, spacing: int = 16) -> QVBoxLayout:
        """Создать прокручиваемую область страницы и вернуть её layout."""
        area = QScrollArea()
        area.setObjectName("pageScroll")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("pageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(margins, margins, margins, margins)
        layout.setSpacing(spacing)
        area.setWidget(content)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(area)
        return layout


EXCEL_FILTER = "Excel (*.xlsx)"
PDF_FILTER = "PDF (*.pdf)"
__all__ = ["Page", "EXCEL_FILTER", "PDF_FILTER", "config"]
