"""Окно входа в систему (макет, окно 1)."""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from app import config
from app.context import AppContext
from app.models import User
from app.services.auth_service import AuthError, AuthService
from app.ui import icons
from app.ui.dialogs.account_dialogs import ForgotPasswordDialog, RegisterDialog
from app.ui.dialogs.message_dialog import MessageDialog
from app.ui.widgets.base import button, hbox, icon_label, label, link_button, vbox
from app.ui.widgets.form import Field, combo, line_edit
from app.ui.widgets.map_widget import MapRoute, MapWidget
from app.ui.widgets.sidebar import logo_box

C = config.COLORS
LOGIN_LABELS = ("Орал", "Ақтөбе", "Атырау", "Ақтау", "Астана", "Павлодар", "Семей", "Шымкент", "Алматы")
LOGIN_ROUTES = (
    ("Алматы", "Астана", C["green"]),
    ("Павлодар", "Семей", C["green"]),
    ("Атырау", "Ақтау", C["primary"]),
    ("Орал", "Ақтөбе", "#8FB4F0"),
    ("Шымкент", "Алматы", "#8FB4F0"),
)
SETTINGS_ORG = "ZhetkizPro"
SETTINGS_APP = "Desktop"
FORM_WIDTH = 440


class LoginWindow(QWidget):
    """Слева презентационная панель, справа форма входа."""

    logged_in = Signal(User)

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.auth = AuthService(ctx.db)
        self.settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
        self.setWindowTitle(f"{config.APP_NAME} — Жүйеге кіру")
        self.setWindowIcon(icons.icon("truck", C["primary"], 32))
        self.setMinimumSize(config.WINDOW_MIN_WIDTH, config.WINDOW_MIN_HEIGHT)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._left_panel(), 64)
        root.addWidget(self._right_panel(), 36)
        self._restore()

    def _left_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("loginLeft")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        cities = self.ctx.cities.list()
        map_widget = MapWidget(cities, controls=False, label_names=LOGIN_LABELS, background="#E4E9F3", radius=14)
        map_widget.setMinimumHeight(360)
        map_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        by_name = {c.name: (c.lat, c.lon) for c in cities}
        for start, end, color in LOGIN_ROUTES:
            marker = 0.5 if color != "#8FB4F0" else None
            map_widget.add_route(MapRoute([by_name[start], by_name[end]], color, marker_at=marker))
        bullets = hbox(
            *[
                hbox(icon_label("check", "#FFFFFF", 16), label(text, "loginBullet"), spacing=6)
                for text in ("Тапсырыстарды есепке алу", "Маршрутты жоспарлау", "Шығындарды талдау")
            ],
            None,
            spacing=22,
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(60, 44, 60, 40)
        layout.setSpacing(0)
        layout.addLayout(
            hbox(
                logo_box("logoBoxDark"),
                vbox(label(config.APP_NAME, "loginBrand"), label(config.APP_SUBTITLE, "loginBrandSub"), spacing=0),
                None,
                spacing=12,
            )
        )
        layout.addSpacing(44)
        layout.addWidget(label("Маршрут, курьер, тапсырыс және\nшығын — бір жүйеде", "loginHeadline"))
        layout.addSpacing(10)
        layout.addWidget(label("Қазақстан бойынша қалааралық және қала ішіндегі жеткізуді бақылаңыз.", "loginLead"))
        layout.addSpacing(26)
        layout.addWidget(map_widget, 1)
        layout.addSpacing(36)
        layout.addLayout(bullets)
        return panel

    def _right_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("loginRight")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.login_input = line_edit("Логин немесе электрондық пошта", "user")
        self.password_input = line_edit("Құпия сөз", "shield")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.toggle_action = self.password_input.addAction(
            icons.icon("eye", "#6B7280", 17), QLineEdit.ActionPosition.TrailingPosition
        )
        self.toggle_action.setToolTip("Құпия сөзді көрсету / жасыру")
        self.toggle_action.triggered.connect(self._toggle_password)
        self.role_input = combo([(r, r) for r in config.ROLES], "grid")
        self.login_field = Field("Логин / пошта", self.login_input, required=True)
        self.password_field = Field("Құпия сөз", self.password_input, required=True)
        self.role_field = Field("Рөлі", self.role_input)
        self.remember = QCheckBox("Мені есте сақтау")
        forgot = link_button("Құпия сөзді ұмыттыңыз ба?")
        forgot.clicked.connect(self._forgot)
        submit = button("Кіру", "primary")
        submit.setMinimumHeight(46)
        submit.clicked.connect(self.try_login)
        self.submit = submit
        self.login_input.returnPressed.connect(self.try_login)
        self.password_input.returnPressed.connect(self.try_login)
        register = link_button("Тіркелу")
        register.clicked.connect(self.open_register)
        self.register_button = register
        signup_row = hbox(None, label("Тіркелгіңіз жоқ па?", "muted"), register, None, spacing=6)
        version = label(f"Нұсқа {config.APP_VERSION} · Python 3.12 · PySide6", "faint")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        form = QWidget()
        form.setMaximumWidth(FORM_WIDTH)
        form.setLayout(
            vbox(
                label("Жүйеге кіру", "loginTitle"),
                label("Логин мен құпия сөзді енгізіңіз", "muted"),
                self.login_field,
                self.password_field,
                self.role_field,
                hbox(self.remember, None, forgot),
                submit,
                signup_row,
                version,
                spacing=12,
            )
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.addStretch(1)
        layout.addWidget(form, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return panel

    def _toggle_password(self) -> None:
        hidden = self.password_input.echoMode() == QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.toggle_action.setIcon(icons.icon("eye-off" if hidden else "eye", "#6B7280", 17))

    def _forgot(self) -> None:
        """Восстановление пароля через код на электронной почте."""
        dialog = ForgotPasswordDialog(self, self.ctx)
        if dialog.exec():
            self.login_input.setText(dialog.email.text().strip())
            self.password_input.clear()
            self.password_input.setFocus()
            MessageDialog(self, "Құпия сөз жаңартылды", "Енді жаңа құпия сөзбен жүйеге кіре аласыз.", "check").exec()

    def open_register(self) -> None:
        """Регистрация нового пользователя."""
        dialog = RegisterDialog(self, self.ctx)
        if dialog.exec() and dialog.user is not None:
            self.login_input.setText(dialog.user.login)
            self.role_input.setCurrentText(dialog.user.role_name)
            self.password_input.clear()
            self.password_input.setFocus()
            MessageDialog(
                self,
                "Тіркелу сәтті аяқталды",
                f"{dialog.user.full_name}, тіркелгіңіз жасалды. Құпия сөзді енгізіп, жүйеге кіріңіз.",
                "check",
            ).exec()

    def _restore(self) -> None:
        """Подставить логин и роль, сохранённые при прошлом входе."""
        saved = self.settings.value("login", "")
        if saved:
            self.login_input.setText(saved)
            self.role_input.setCurrentText(self.settings.value("role", config.ROLE_DISPATCHER))
            self.remember.setChecked(True)

    def _remember(self) -> None:
        if self.remember.isChecked():
            self.settings.setValue("login", self.login_input.text().strip())
            self.settings.setValue("role", self.role_input.currentText())
        else:
            self.settings.remove("login")
            self.settings.remove("role")

    def try_login(self) -> None:
        """Проверить данные и сообщить об успешном входе."""
        fields = {"login": self.login_field, "password": self.password_field, "role": self.role_field}
        for field in fields.values():
            field.set_error(None)
        try:
            user = self.auth.login(self.login_input.text(), self.password_input.text(), self.role_input.currentText())
        except AuthError as error:
            fields[error.field].set_error(error.message)
            return
        self._remember()
        self.password_input.clear()
        self.logged_in.emit(user)
