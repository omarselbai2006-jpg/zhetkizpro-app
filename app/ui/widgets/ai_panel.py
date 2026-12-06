"""Блок «Неге осындай нәтиже?»: объяснение прогноза ИИ."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QProgressBar, QVBoxLayout, QWidget

from app import config, utils
from app.services.ai.predictor import Prediction
from app.ui.widgets.base import Banner, StatusBadge, hbox, label, vbox

C = config.COLORS
PERCENT = 100
BAR_SCALE = 3  # 33 п.п. вклада заполняют шкалу целиком


class ExplanationPanel(QWidget):
    """Итог прогноза, топ-факторы, основание и предупреждения."""

    def __init__(self) -> None:
        super().__init__()
        self.hours = label("—", "metricBig")
        self.risk = label("—", "metricBig")
        self.confidence = label("—", "metricBig")
        self.badge = StatusBadge()
        self.warning = Banner("", "warn")
        self.factors = QGridLayout()
        self.factors.setHorizontalSpacing(10)
        self.factors.setVerticalSpacing(8)
        self.factors.setColumnStretch(0, 1)
        self.basis = label("", "small", wrap=True)
        metrics = hbox(
            self._metric("Жеткізу", self.hours),
            self._metric("Кешігу қаупі", self.risk),
            self._metric("Сенімділік", self.confidence),
            None,
            self.badge,
            spacing=26,
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(metrics)
        layout.addWidget(self.warning)
        layout.addWidget(label("Неге осындай нәтиже?", "h3"))
        layout.addLayout(self.factors)
        layout.addWidget(self.basis)

    @staticmethod
    def _metric(title: str, value) -> object:
        return vbox(label(title, "small"), value, spacing=0)

    def show_prediction(self, result: Prediction) -> None:
        """Показать результат прогноза."""
        self.hours.setText(f"~{result.hours:.0f} сағ")
        self.risk.setText(f"{result.late_probability * PERCENT:.0f}%")
        self.confidence.setText(f"{result.confidence * PERCENT:.0f}%")
        self.badge.set_status(result.risk_level)
        self.warning.setVisible(bool(result.warnings))
        self.warning.set_text("<br>".join(result.warnings))
        self._fill_factors(result)
        start, end = result.train_period
        self.basis.setText(
            f"Деректер негізі: {utils.fmt_int(result.train_rows)} тарихи тапсырыс "
            f"({utils.fmt_date(start)} – {utils.fmt_date(end)}), осыған ұқсас тапсырыс: {result.similar_count}. "
            f"Дереккөз: {result.source}. Әсер — белгіні типтік мәнге ауыстырғандағы қауіптің өзгерісі."
        )

    def _fill_factors(self, result: Prediction) -> None:
        while self.factors.count():
            item = self.factors.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for row, factor in enumerate(result.factors):
            bar = QProgressBar()
            bar.setRange(0, PERCENT)
            bar.setValue(min(PERCENT, int(abs(factor.effect) * BAR_SCALE)))
            bar.setFixedWidth(110)
            color = C["red"] if factor.effect > 0 else C["green"]
            bar.setStyleSheet(f"QProgressBar::chunk {{ background: {color}; border-radius: 4px; }}")
            effect = label(f"{factor.effect:+.1f} п.п.")
            effect.setStyleSheet(f"color: {color}; font-weight: 600;")
            effect.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.factors.addWidget(label(factor.text), row, 0)
            self.factors.addWidget(bar, row, 1)
            self.factors.addWidget(effect, row, 2)
