"""Баптаулар: тарифы, пользователи, ИИ и резервная копия (только Әкімші)."""

from __future__ import annotations

import os
from datetime import datetime

from dotenv import set_key
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import config, utils
from app.context import AppContext
from app.db.connection import DatabaseError
from app.models import User
from app.services import validation
from app.services.ai import recommender, trainer
from app.services.ai.predictor import reset_predictor
from app.services.auth_service import hash_password
from app.ui import worker
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog
from app.ui.pages.base import PAGE_MARGIN, Page
from app.ui.widgets.base import Banner, Card, button, hbox, label, vbox
from app.ui.widgets.form import Field, combo, line_edit, select_value
from app.ui.widgets.modal import ModalDialog
from app.ui.widgets.table import Column, DataTable

USER_COLUMNS = [
    Column("user", "ПАЙДАЛАНУШЫ", "avatar", 0),
    Column("email", "ПОШТА", "text", 220),
    Column("role", "РӨЛІ", "text", 140),
    Column("state", "КҮЙІ", "text", 120),
    Column("actions", "", "actions", 80),
]
ACTIVE_TEXT = "Белсенді"
BLOCKED_TEXT = "Бұғатталған"


class UserDialog(ModalDialog):
    """Создание и редактирование пользователя."""

    def __init__(self, parent: QWidget | None, ctx: AppContext, user: User | None = None) -> None:
        super().__init__(parent, 520)
        self.ctx, self.user = ctx, user
        self.add_header("Пайдаланушыны өңдеу" if user else "Пайдаланушы қосу", "Логин, рөл және құпия сөз", "user")
        self.login = line_edit("name.surname", "user")
        self.full_name = line_edit("Аты-жөні")
        self.email = line_edit("name@mail.kz")
        self.role = combo([(r["name"], r["id"]) for r in ctx.users.roles()], "grid")
        self.password = line_edit("Өзгертпесеңіз бос қалдырыңыз" if user else "Құпия сөз", "key")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.active = QCheckBox("Тіркелгі белсенді")
        self.active.setChecked(True)
        self.login_field = Field("Логин", self.login, True)
        self.name_field = Field("Аты-жөні", self.full_name, True)
        self.email_field = Field("Электрондық пошта", self.email)
        self.password_field = Field("Құпия сөз", self.password, user is None)
        self.content.addLayout(
            vbox(
                self.login_field,
                self.name_field,
                self.email_field,
                Field("Рөлі", self.role),
                self.password_field,
                self.active,
                spacing=10,
                margins=(24, 16, 24, 18),
            )
        )
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        save = button("Сақтау", "primary", "check")
        save.clicked.connect(self.save)
        self.add_footer(cancel, save)
        if user:
            self.login.setText(user.login)
            self.full_name.setText(user.full_name)
            self.email.setText(user.email or "")
            select_value(self.role, user.role_id)
            self.active.setChecked(bool(user.is_active))

    def save(self) -> None:
        """Проверить и сохранить пользователя."""
        login = self.login.text().strip()
        login_error = validation.validate_login(login)
        existing = self.ctx.users.get_by_login(login) if not login_error else None
        if existing and (self.user is None or existing.id != self.user.id):
            login_error = "Мұндай логин бұрыннан бар"
        email = self.email.text().strip()
        email_error = validation.validate_email(email) if email else None
        if not email_error and email and self.ctx.users.email_taken(email, self.user.id if self.user else None):
            email_error = "Бұл электрондық пошта бұрын тіркелген"
        password = self.password.text()
        password_error = validation.validate_password(password) if password or self.user is None else None
        checks = [
            self.login_field.set_error(login_error),
            self.name_field.set_error(validation.validate_name(self.full_name.text())),
            self.password_field.set_error(password_error),
            self.email_field.set_error(email_error),
        ]
        if not all(checks):
            return
        item = self.user or User()
        item.login, item.full_name, item.email = login, self.full_name.text().strip(), email or None
        item.role_id, item.is_active = self.role.currentData(), int(self.active.isChecked())
        repo = self.ctx.users
        try:
            if item.id:
                repo.update(item)
                if password:
                    repo.set_password(item.id, *hash_password(password))
            else:
                item.password_hash, item.salt = hash_password(password)
                repo.create(item)
        except DatabaseError as error:
            self.login_field.set_error(str(error))
            return
        self.accept()


class SettingsPage(Page):
    """Административные настройки."""

    title = "Баптаулар"
    subtitle = "Тарифтер, пайдаланушылар, ЖИ модельдері және резервтік көшірме"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, 12, PAGE_MARGIN, PAGE_MARGIN)
        tabs = QTabWidget()
        tabs.addTab(self._tariffs_tab(), "Тарифтер")
        tabs.addTab(self._users_tab(), "Пайдаланушылар")
        tabs.addTab(self._ai_tab(), "ЖИ баптаулары")
        tabs.addTab(self._backup_tab(), "Резервтік көшірме")
        root.addWidget(tabs)

    # --- Тарифы ---------------------------------------------------------
    def _tariffs_tab(self) -> QWidget:
        tab = QWidget()
        self.tariff_fields: list[tuple] = []
        row = QHBoxLayout()
        row.setSpacing(16)
        for tariff in self.ctx.tariffs.list():
            card = Card(margins=18, spacing=10)
            card.body.addWidget(label(f"Тариф «{tariff.name}»", "h2"))
            fields = [
                Field("Базалық баға, ₸", line_edit()),
                Field("1 км бағасы, ₸", line_edit()),
                Field("1 кг бағасы, ₸", line_edit()),
            ]
            for field in fields:
                card.body.addWidget(field)
            save = button("Сақтау", "primary", "save")
            save.clicked.connect(lambda _=False, t=tariff.id, f=fields: self._save_tariff(t, f))
            card.body.addWidget(save)
            card.body.addStretch(1)
            self.tariff_fields.append((tariff.id, fields))
            row.addWidget(card)
        tab.setLayout(vbox(row, None, margins=(0, 12, 0, 0)))
        return tab

    def _load_tariffs(self) -> None:
        for tariff_id, fields in self.tariff_fields:
            t = self.ctx.tariffs.get(tariff_id)
            for field, value in zip(fields, (t.base_price, t.price_per_km, t.price_per_kg), strict=True):
                field.widget.setText(utils.fmt_float(value, 2))
                field.set_error(None)

    def _save_tariff(self, tariff_id: int, fields: list[Field]) -> None:
        if not all([f.set_error(validation.validate_non_negative(f.widget.text())) for f in fields]):
            return
        t = self.ctx.tariffs.get(tariff_id)
        t.base_price, t.price_per_km, t.price_per_kg = (validation.parse_number(f.widget.text()) for f in fields)
        self.safely(lambda: self.ctx.tariffs.update(t), "Сақталды", f"«{t.name}» тарифі жаңартылды")

    # --- Пользователи ---------------------------------------------------
    def _users_tab(self) -> QWidget:
        tab = QWidget()
        card = Card(margins=0, spacing=0)
        add = button("Пайдаланушы қосу", "primary", "plus")
        add.clicked.connect(lambda: self._edit_user(None))
        card.body.addLayout(hbox(label("Пайдаланушылар", "h2"), None, add, margins=(18, 14, 18, 12)))
        self.users_table = DataTable(USER_COLUMNS, row_height=58)
        self.users_table.action_triggered.connect(self._on_user_action)
        card.body.addWidget(self.users_table, 1)
        tab.setLayout(vbox(card, margins=(0, 12, 0, 0)))
        return tab

    def _load_users(self) -> None:
        self._users = {u.id: u for u in self.ctx.users.list()}
        self.users_table.set_rows(
            [
                {
                    "id": u.id,
                    "user": (u.full_name, u.login),
                    "email": u.email or "—",
                    "role": u.role_name,
                    "state": ACTIVE_TEXT if u.is_active else BLOCKED_TEXT,
                }
                for u in self._users.values()
            ]
        )

    def _on_user_action(self, action: str, row: dict) -> None:
        user = self._users[row["id"]]
        if action == "edit":
            self._edit_user(user)
        else:
            self._delete_user(user)

    def _edit_user(self, user: User | None) -> None:
        if UserDialog(self, self.ctx, user).exec():
            self.toast("Сақталды", "Пайдаланушы деректері сақталды")
            self._load_users()

    def _delete_user(self, user: User) -> None:
        if user.id == self.ctx.user.id:
            self.toast("Мүмкін емес", "Өз тіркелгіңізді жоюға болмайды", True)
            return
        text = f"<b>{user.full_name}</b> ({user.login}) біржола жойылады. Бұл әрекетті қайтару мүмкін емес."
        if ConfirmDeleteDialog(self, "Пайдаланушыны жою керек пе?", text).exec():
            if self.safely(lambda: self.ctx.users.delete(user.id), "Жойылды", f"{user.login} жойылды"):
                self._load_users()

    # --- ИИ -------------------------------------------------------------
    def _ai_tab(self) -> QWidget:
        tab = QWidget()
        key_card = Card(margins=18, spacing=10)
        key_card.body.addWidget(label("LLM ассистент (міндетті емес)", "h2"))
        self.key_status = Banner("", "info", "key")
        key_card.body.addWidget(self.key_status)
        self.api_key = line_edit("sk-ant-...", "key")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        save_key = button("Кілтті сақтау", "primary", "save")
        save_key.clicked.connect(self._save_key)
        key_card.body.addLayout(hbox(self.api_key, save_key, spacing=10))
        train_card = Card(margins=18, spacing=10)
        train_card.body.addWidget(label("Модельдерді оқыту", "h2"))
        self.train_status = label("", "muted", wrap=True)
        train_card.body.addWidget(self.train_status)
        self.train_progress = QProgressBar()
        self.train_progress.setRange(0, 100)
        self.train_progress.hide()
        self.train_step = label("", "small")
        self.train_button = button("Модельді қайта оқыту", "primary", "refresh")
        self.train_button.clicked.connect(self.retrain)
        train_card.body.addLayout(hbox(self.train_button, self.train_progress, self.train_step, None, spacing=12))
        tab.setLayout(vbox(key_card, train_card, None, spacing=16, margins=(0, 12, 0, 0)))
        return tab

    def _load_ai(self) -> None:
        if recommender.has_api_key():
            self.key_status.set_text("API кілті орнатылған: ұсыныстар LLM арқылы жасалады.")
        else:
            self.key_status.set_text("API кілті жоқ: ұсыныстар ML моделі негізінде шаблонмен жасалады.")
        metrics = trainer.load_metrics()
        if metrics:
            self.train_status.setText(
                f"Соңғы оқыту: {utils.fmt_datetime(metrics['trained_at'])} · "
                f"{utils.fmt_int(metrics['rows'])} тапсырыс · MAE {utils.fmt_float(metrics['time_model']['mae'], 2)} сағ · "
                f"F1 {utils.fmt_float(metrics['risk_model']['f1'], 3)}"
            )
        else:
            self.train_status.setText("Модельдер әлі оқытылмаған.")

    def _save_key(self) -> None:
        key = self.api_key.text().strip()
        if not key:
            self.toast("Қате", "API кілтін енгізіңіз", True)
            return
        config.ENV_FILE.touch(exist_ok=True)
        set_key(str(config.ENV_FILE), "ANTHROPIC_API_KEY", key)
        os.environ["ANTHROPIC_API_KEY"] = key
        self.api_key.clear()
        self._load_ai()
        self.toast("Сақталды", "API кілті .env файлына жазылды")

    def retrain(self) -> None:
        """Переобучить модели в отдельном потоке с индикатором."""
        self.train_button.setEnabled(False)
        self.train_progress.setValue(0)
        self.train_progress.show()

        def job(progress):
            return trainer.train_all(self.ctx.db, progress=progress)

        worker.run_async(job, self._on_trained, self._on_train_error, self._on_train_progress)

    def _on_train_progress(self, value: int, text: str) -> None:
        self.train_progress.setValue(value)
        self.train_step.setText(text)

    def _on_trained(self, _metrics) -> None:
        reset_predictor()
        self.train_button.setEnabled(True)
        self.train_progress.hide()
        self.train_step.clear()
        self._load_ai()
        self.toast("Дайын", "Модельдер қайта оқытылды")

    def _on_train_error(self, message: str) -> None:
        self.train_button.setEnabled(True)
        self.train_progress.hide()
        self.train_step.clear()
        self.toast("Қате", message, True)

    # --- Резервная копия ------------------------------------------------
    def _backup_tab(self) -> QWidget:
        tab = QWidget()
        card = Card(margins=18, spacing=12)
        card.body.addWidget(label("Дерекқордың резервтік көшірмесі", "h2"))
        card.body.addWidget(
            label("Көшірме SQLite backup механизмімен жасалады, жұмысты тоқтату қажет емес.", "muted", wrap=True)
        )
        run = button("Көшірме жасау", "primary", "database")
        run.clicked.connect(self.backup)
        self.backup_info = label("", "muted")
        form = QFormLayout()
        form.addRow(run, self.backup_info)
        card.body.addLayout(form)
        tab.setLayout(vbox(card, None, margins=(0, 12, 0, 0)))
        return tab

    def backup(self) -> None:
        """Создать резервную копию в выбранном файле."""
        config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        default = str(config.BACKUP_DIR / f"zhetkizpro_{datetime.now():%Y%m%d_%H%M}.db")
        path = self.save_path("Резервтік көшірме", default, "SQLite (*.db)")
        if not path:
            return
        self.ctx.db.backup_to(path)
        self.backup_info.setText(path)
        self.toast("Дайын", "Резервтік көшірме сақталды")

    def refresh(self) -> None:
        """Заполнить все вкладки."""
        self._load_tariffs()
        self._load_users()
        self._load_ai()


__all__ = ["SettingsPage", "UserDialog"]
