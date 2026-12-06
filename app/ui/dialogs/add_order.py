"""Добавление заказа (макет, окно 4): проверка в реальном времени и авторасчёт."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QScrollArea, QTextEdit, QWidget

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import Order
from app.services import pricing_service, validation
from app.services.ai.predictor import OrderInput, get_predictor
from app.services.decision.service import DecisionService
from app.ui.widgets.base import Banner, button, hbox, icon_label, label, vbox
from app.ui.widgets.form import Field, combo, date_edit, from_qdate, line_edit, select_value, to_qdate
from app.ui.widgets.modal import ModalDialog

C = config.COLORS
AUTO_ASSIGN = -1
SCREEN_MARGIN = 90
DIALOG_WIDTH = 860


class AddOrderDialog(ModalDialog):
    """Форма нового заказа."""

    saved = Signal(str)

    def __init__(self, parent: QWidget | None, ctx: AppContext, courier_id: int | None = None) -> None:
        super().__init__(parent, DIALOG_WIDTH)
        self.ctx = ctx
        self.decision = DecisionService(ctx)
        self.add_header("Жаңа тапсырыс қосу", "Барлық міндетті өрістерді (*) толтырыңыз")
        self._build_form()
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        again = button("Сақтап, тағы қосу", "", "save")
        again.clicked.connect(self.save_and_new)
        save = button("Тапсырысты сақтау", "primary", "check")
        save.clicked.connect(self.save_and_close)
        self.save_button = save
        self.add_footer(cancel, again, save)
        if courier_id:
            select_value(self.courier, courier_id)
        self._touched: set[str] = set()
        self._update_quote()

    def _build_form(self) -> None:
        cities = [(c.name, c.id) for c in self.ctx.cities.list()]
        self.client = line_edit("", "user")
        self.phone = line_edit("+7 (7XX) XXX-XX-XX", "phone")
        self.city_from = combo(cities, "pin")
        self.city_to = combo(cities, "pin")
        self.city_to.setCurrentIndex(1)
        self.address = line_edit("Көше, үй, пәтер")
        self.weight = line_edit("0,1 – 1000")
        self.date = date_edit(date.today() + timedelta(days=2))
        couriers = [("Автоматты тағайындау", AUTO_ASSIGN)] + [
            (f"{c.full_name} · {c.city_name}", c.id) for c in self.ctx.couriers.available()
        ]
        self.courier = combo(couriers, "truck")
        self.payment = combo([(p, p) for p in config.PAYMENT_METHODS], "wallet")
        self.note = QTextEdit()
        self.note.setPlaceholderText("Мысалы: «Сынғыш тауар, абайлап тасымалдау»")
        self.note.setFixedHeight(64)
        self.tariff = combo([(t.name, t.id) for t in self.ctx.tariffs.list()])
        self.tariff.setFixedWidth(130)

        self.client_field = Field("Клиенттің аты-жөні / ұйым", self.client, True)
        self.phone_field = Field("Телефон нөмірі", self.phone, True)
        self.from_field = Field("Жөнелту қаласы", self.city_from, True)
        self.to_field = Field("Жеткізу қаласы", self.city_to, True)
        self.address_field = Field("Жеткізу мекенжайы", self.address, True)
        self.weight_field = Field("Салмағы (кг)", self.weight, True)
        self.date_field = Field("Жеткізу күні", self.date)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(label("КЛИЕНТ ТУРАЛЫ", "section"), 0, 0, 1, 2)
        grid.addWidget(self.client_field, 1, 0)
        grid.addWidget(self.phone_field, 1, 1)
        grid.addWidget(label("ЖЕТКІЗУ МӘЛІМЕТТЕРІ", "section"), 2, 0, 1, 2)
        grid.addWidget(self.from_field, 3, 0)
        grid.addWidget(self.to_field, 3, 1)
        grid.addWidget(self.address_field, 4, 0, 1, 2)
        grid.addWidget(self.weight_field, 5, 0)
        grid.addWidget(self.date_field, 5, 1)
        grid.addWidget(Field("Курьер", self.courier), 6, 0)
        grid.addWidget(Field("Төлем тәсілі", self.payment), 6, 1)
        grid.addWidget(Field("Ескертпе", self.note), 7, 0, 1, 2)
        grid.addWidget(self._quote_box(), 8, 0, 1, 2)
        self.ai_banner = Banner("", "info", "sparkles")
        grid.addWidget(self.ai_banner, 9, 0, 1, 2)

        body = QWidget()
        body.setLayout(vbox(grid, margins=(24, 16, 24, 16)))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        body.setObjectName("dialogBody")
        scroll.setObjectName("dialogScroll")
        scroll.setStyleSheet("QScrollArea#dialogScroll, QWidget#dialogBody { background: white; }")
        screen = QGuiApplication.primaryScreen().availableGeometry().height()
        scroll.setFixedHeight(min(body.sizeHint().height() + 8, screen - SCREEN_MARGIN - 200))
        self.content.addWidget(scroll)
        self._connect_validation()

    def _quote_box(self) -> QFrame:
        box = QFrame()
        box.setObjectName("infoBanner")
        self.quote_title = label("")
        self.quote_title.setStyleSheet(f"color: {C['navy']}; font-weight: 700; font-size: 14px;")
        self.quote_text = label("", "small")
        self.quote_text.setStyleSheet(f"color: {C['primary_dark']};")
        box.setLayout(
            hbox(
                icon_label("dollar", C["primary"], 20),
                vbox(self.quote_title, self.quote_text, spacing=1),
                None,
                label("Тариф:", "small"),
                self.tariff,
                spacing=12,
                margins=(14, 10, 14, 10),
            )
        )
        return box

    def _connect_validation(self) -> None:
        self.client.textChanged.connect(lambda: self._validate_one("client"))
        self.phone.textChanged.connect(lambda: self._validate_one("phone"))
        self.phone.editingFinished.connect(self._format_phone)
        self.address.textChanged.connect(lambda: self._validate_one("address"))
        self.weight.textChanged.connect(lambda: self._validate_one("weight"))
        self.weight.textChanged.connect(self._update_quote)
        self.city_from.currentIndexChanged.connect(self._on_route_changed)
        self.city_to.currentIndexChanged.connect(self._on_route_changed)
        self.tariff.currentIndexChanged.connect(self._update_quote)
        self.date.dateChanged.connect(lambda: self._validate_one("date"))
        self.courier.currentIndexChanged.connect(self._update_ai)

    # --- Проверка -------------------------------------------------------
    def _rules(self) -> dict:
        return {
            "client": (self.client_field, lambda: validation.validate_name(self.client.text())),
            "phone": (self.phone_field, lambda: validation.validate_phone(self.phone.text())),
            "address": (self.address_field, lambda: validation.validate_address(self.address.text())),
            "weight": (self.weight_field, lambda: validation.validate_weight(self.weight.text())),
            "cities": (
                self.to_field,
                lambda: validation.validate_cities(self.city_from.currentData(), self.city_to.currentData()),
            ),
            "date": (self.date_field, lambda: validation.validate_future_date(from_qdate(self.date.date()))),
        }

    def _validate_one(self, name: str) -> bool:
        field, rule = self._rules()[name]
        return field.set_error(rule())

    def validate_all(self) -> bool:
        """Проверить все поля; ошибки показываются рядом с полями."""
        return all([self._validate_one(name) for name in self._rules()])

    def _format_phone(self) -> None:
        text = self.phone.text()
        if text and validation.validate_phone(text) is None:
            self.phone.setText(utils.fmt_phone(text))

    def _on_route_changed(self) -> None:
        self._validate_one("cities")
        self._update_quote()

    # --- Расчёты --------------------------------------------------------
    def _weight_value(self) -> float:
        value = validation.parse_number(self.weight.text()) if self.weight.text().strip() else None
        return value if value and value > 0 else 0.0

    def _update_quote(self) -> None:
        tariff = self.ctx.tariffs.get(self.tariff.currentData())
        distance = self.ctx.cities.distance(self.city_from.currentData(), self.city_to.currentData())
        result = pricing_service.quote(distance, self._weight_value(), tariff)
        self.quote = result
        self.quote_title.setText(f"Есептелген құны: {utils.fmt_money(result.price)}")
        self.quote_text.setText(
            f"Қашықтық {utils.fmt_int(distance)} км · Тариф «{result.tariff_name}» · Жеткізу мерзімі {result.eta_text}"
        )
        self._update_ai()

    def _order_input(self, courier_id: int | None) -> OrderInput | None:
        if self.city_from.currentData() == self.city_to.currentData():
            return None
        weight = self._weight_value() or config.MIN_WEIGHT_KG
        return OrderInput.from_ids(
            self.ctx, self.city_from.currentData(), self.city_to.currentData(), weight, courier_id
        )

    def _update_ai(self) -> None:
        predictor = get_predictor()
        courier_id = self.courier.currentData()
        data = self._order_input(None if courier_id == AUTO_ASSIGN else courier_id)
        if not predictor.available or data is None:
            self.ai_banner.hide()
            return
        result = predictor.predict(data)
        self.ai_banner.show()
        self.ai_banner.set_text(result.headline())

    # --- Сохранение -----------------------------------------------------
    def _build_order(self) -> Order:
        courier_id = self.courier.currentData()
        city_from, city_to = self.city_from.currentData(), self.city_to.currentData()
        weight = self._weight_value()
        if courier_id == AUTO_ASSIGN:
            best = self.decision.best_courier(city_from, city_to, weight)
            courier_id = best.courier_id if best else None
        return Order(
            client_name=self.client.text().strip(),
            phone=utils.fmt_phone(self.phone.text()),
            city_from=city_from,
            city_to=city_to,
            address=self.address.text().strip(),
            weight_kg=weight,
            price=self.quote.price,
            courier_id=courier_id,
            tariff_id=self.tariff.currentData(),
            status=config.ORDER_NEW,
            payment_method=self.payment.currentData(),
            note=self.note.toPlainText().strip(),
            planned_date=from_qdate(self.date.date()).isoformat(),
        )

    def _save(self) -> bool:
        if not self.validate_all():
            return False
        try:
            order = self.ctx.orders.create(self._build_order(), self.ctx.actor)
        except DatabaseError as error:
            self.to_field.set_error(str(error))
            return False
        self.saved.emit(order.code)
        return True

    def save_and_close(self) -> None:
        """Сохранить заказ и закрыть диалог."""
        if self._save():
            self.accept()

    def save_and_new(self) -> None:
        """Сохранить заказ и очистить форму для следующего."""
        if self._save():
            for widget in (self.client, self.phone, self.address, self.weight):
                widget.blockSignals(True)
                widget.clear()
                widget.blockSignals(False)
            self.note.clear()
            self.date.setDate(to_qdate(date.today() + timedelta(days=2)))
            self._update_quote()
            self.client.setFocus()
