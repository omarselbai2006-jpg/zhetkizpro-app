"""Добавление и редактирование курьера вместе с транспортом."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QGridLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import Courier, Vehicle
from app.services import validation
from app.ui.widgets.base import button, label, vbox
from app.ui.widgets.form import Field, combo, date_edit, from_qdate, line_edit, select_value, to_qdate
from app.ui.widgets.modal import ModalDialog

DEFAULT_CAPACITY = "1200"
DEFAULT_FUEL = "12"
DEFAULT_RATING = "5,0"


class CourierDialog(ModalDialog):
    """Форма курьера; транспорт сохраняется в той же операции."""

    def __init__(self, parent: QWidget | None, ctx: AppContext, courier: Courier | None = None) -> None:
        super().__init__(parent, 720)
        self.ctx = ctx
        self.courier = courier
        self.vehicle = ctx.couriers.get_vehicle(courier.vehicle_id) if courier and courier.vehicle_id else None
        self.add_header("Курьерді өңдеу" if courier else "Курьер қосу", "Курьер мен көлік деректері", "users")
        self._build()
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        save = button("Сақтау", "primary", "check")
        save.clicked.connect(self.save)
        self.add_footer(cancel, save)
        if courier:
            self._load(courier)

    def _build(self) -> None:
        self.name = line_edit("Аты-жөні", "user")
        self.phone = line_edit("+7 (7XX) XXX-XX-XX", "phone")
        self.city = combo([(c.name, c.id) for c in self.ctx.cities.list()], "pin")
        self.status = combo([(s, s) for s in config.COURIER_STATUSES])
        self.license = combo([(f"{c} санаты", c) for c in config.LICENSE_CATEGORIES])
        select_value(self.license, "C")
        self.hired = date_edit(date.today())
        self.rating = line_edit()
        self.rating.setText(DEFAULT_RATING)
        self.model = line_edit("Ford Transit", "truck")
        self.plate = line_edit("123 ABC 02")
        self.capacity = line_edit()
        self.capacity.setText(DEFAULT_CAPACITY)
        self.fuel = line_edit()
        self.fuel.setText(DEFAULT_FUEL)
        self.fields = {
            "name": Field("Аты-жөні", self.name, True),
            "phone": Field("Телефон", self.phone, True),
            "rating": Field("Рейтинг", self.rating),
            "model": Field("Көлік моделі", self.model, True),
            "plate": Field("Мемлекеттік нөмір", self.plate, True),
            "capacity": Field("Жүк көтеру, кг", self.capacity, True),
            "fuel": Field("Шығын, л/100 км", self.fuel, True),
        }
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        f = self.fields
        grid.addWidget(label("КУРЬЕР", "section"), 0, 0, 1, 2)
        grid.addWidget(f["name"], 1, 0)
        grid.addWidget(f["phone"], 1, 1)
        grid.addWidget(Field("Базасы (қала)", self.city), 2, 0)
        grid.addWidget(Field("Мәртебе", self.status), 2, 1)
        grid.addWidget(Field("Жүргізуші куәлігі", self.license), 3, 0)
        grid.addWidget(Field("Жұмысқа қабылданған күні", self.hired), 3, 1)
        grid.addWidget(f["rating"], 4, 0)
        grid.addWidget(label("КӨЛІК", "section"), 5, 0, 1, 2)
        grid.addWidget(f["model"], 6, 0)
        grid.addWidget(f["plate"], 6, 1)
        grid.addWidget(f["capacity"], 7, 0)
        grid.addWidget(f["fuel"], 7, 1)
        self.content.addLayout(vbox(grid, margins=(24, 16, 24, 18)))

    def _load(self, courier: Courier) -> None:
        self.name.setText(courier.full_name)
        self.phone.setText(utils.fmt_phone(courier.phone))
        select_value(self.city, courier.city_id)
        select_value(self.status, courier.status)
        select_value(self.license, courier.license_category)
        self.hired.setDate(to_qdate(date.fromisoformat(courier.hired_at)))
        self.rating.setText(utils.fmt_float(courier.rating))
        if self.vehicle:
            self.model.setText(self.vehicle.model)
            self.plate.setText(self.vehicle.plate_number)
            self.capacity.setText(utils.fmt_float(self.vehicle.capacity_kg, 0).replace(" ", ""))
            self.fuel.setText(utils.fmt_float(self.vehicle.fuel_l_per_100km))

    def validate(self) -> bool:
        """Проверить поля, включая уникальность госномера."""
        f = self.fields
        plate = self.plate.text().strip().upper()
        plate_error = validation.validate_plate(plate)
        if not plate_error and self.ctx.couriers.plate_exists(plate, self.vehicle.id if self.vehicle else None):
            plate_error = "Мұндай нөмір бұрыннан тіркелген"
        checks = [
            f["name"].set_error(validation.validate_name(self.name.text())),
            f["phone"].set_error(validation.validate_phone(self.phone.text())),
            f["rating"].set_error(validation.validate_rating(self.rating.text())),
            f["model"].set_error(validation.required(self.model.text(), "Көлік моделін енгізіңіз")),
            f["plate"].set_error(plate_error),
            f["capacity"].set_error(validation.validate_amount(self.capacity.text())),
            f["fuel"].set_error(validation.validate_amount(self.fuel.text())),
        ]
        return all(checks)

    def save(self) -> None:
        """Сохранить курьера и транспорт."""
        if not self.validate():
            return
        vehicle = Vehicle(
            self.vehicle.id if self.vehicle else None,
            self.model.text().strip(),
            self.plate.text().strip().upper(),
            validation.parse_number(self.capacity.text()),
            validation.parse_number(self.fuel.text()),
        )
        courier = Courier(
            id=self.courier.id if self.courier else None,
            full_name=self.name.text().strip(),
            phone=utils.fmt_phone(self.phone.text()),
            city_id=self.city.currentData(),
            license_category=self.license.currentData(),
            hired_at=from_qdate(self.hired.date()).isoformat(),
            status=self.status.currentData(),
            rating=validation.parse_number(self.rating.text()),
        )
        repo = self.ctx.couriers
        try:
            if vehicle.id:
                repo.update_vehicle(vehicle)
            else:
                vehicle.id = repo.create_vehicle(vehicle)
            courier.vehicle_id = vehicle.id
            if courier.id:
                repo.update(courier)
            else:
                repo.create(courier)
        except DatabaseError as error:
            self.fields["plate"].set_error(str(error))
            return
        self.accept()
