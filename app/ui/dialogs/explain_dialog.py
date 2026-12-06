"""Окно с объяснением прогноза ИИ для формы заказа."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from app.services.ai.predictor import Prediction
from app.ui.widgets.ai_panel import ExplanationPanel
from app.ui.widgets.base import button, vbox
from app.ui.widgets.modal import ModalDialog


class ExplainDialog(ModalDialog):
    """Показывает факторы, данные и ограничения прогноза."""

    def __init__(self, parent: QWidget | None, code: str, result: Prediction) -> None:
        super().__init__(parent, 620)
        self.add_header(f"ЖИ болжамы — {code}", "Модель қандай деректерге сүйенді", "sparkles")
        panel = ExplanationPanel()
        panel.show_prediction(result)
        self.content.addLayout(vbox(panel, margins=(24, 16, 24, 18)))
        close = button("Жабу", "primary")
        close.clicked.connect(self.accept)
        self.add_footer(close)
