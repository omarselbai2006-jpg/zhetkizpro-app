"""Окна учётной записи: регистрация, восстановление пароля, профиль, смена пароля."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QStackedWidget, QVBoxLayout, QWidget

from app import config, utils
from app.context import AppContext
from app.models import User
from app.services.account_service import AccountService
from app.services.auth_service import AuthError
from app.services.email_service import EmailError
from app.ui import icons
from app.ui.widgets.base import Avatar, Banner, button, divider, hbox, label, link_button, vbox
from app.ui.widgets.form import Field, line_edit
from app.ui.widgets.modal import ModalDialog

C = config.COLORS
FORM_MARGINS = (24, 16, 24, 18)


def password_edit(placeholder: str) -> QLineEdit:
    """Поле пароля с кнопкой «показать/скрыть»."""
    widget = line_edit(placeholder, "key")
    widget.setEchoMode(QLineEdit.EchoMode.Password)
    action = widget.addAction(icons.icon("eye", "#6B7280", 17), QLineEdit.ActionPosition.TrailingPosition)
    action.setToolTip("Құпия сөзді көрсету / жасыру")

    def toggle() -> None:
        hidden = widget.echoMode() == QLineEdit.EchoMode.Password
        widget.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        action.setIcon(icons.icon("eye-off" if hidden else "eye", "#6B7280", 17))

    action.triggered.connect(toggle)
    return widget


def show_errors(fields: dict[str, Field], errors: dict[str, str]) -> bool:
    """Показать ошибки у полей; True — если ошибок нет."""
    for key, field in fields.items():
        field.set_error(errors.get(key))
    return not errors


class RegisterDialog(ModalDialog):
    """Регистрация нового пользователя (роль «Диспетчер» по умолчанию)."""

    def __init__(self, parent: QWidget | None, ctx: AppContext) -> None:
        super().__init__(parent, 520)
        self.ctx = ctx
        self.service = AccountService(ctx.db)
        self.user: User | None = None
        self.add_header("Тіркелу", "Жаңа тіркелгі жасау үшін деректерді толтырыңыз", "user")
        self.full_name = line_edit("Мысалы: Омар Селбай", "user")
        self.email = line_edit("name@mail.kz", "file")
        self.login = line_edit("name.surname", "user")
        self.password = password_edit("Кемінде 6 таңба, әріп және сан")
        self.repeat = password_edit("Құпия сөзді қайталаңыз")
        self.fields = {
            "name": Field("Аты-жөні", self.full_name, True),
            "email": Field("Электрондық пошта", self.email, True),
            "login": Field("Логин", self.login, True),
            "password": Field("Құпия сөз", self.password, True),
            "repeat": Field("Құпия сөзді қайталау", self.repeat, True),
        }
        note = Banner(
            f"Жаңа пайдаланушыға «{config.DEFAULT_SIGNUP_ROLE}» рөлі беріледі. Рөлді Әкімші өзгерте алады.", "info"
        )
        self.content.addLayout(vbox(*self.fields.values(), note, spacing=10, margins=FORM_MARGINS))
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        self.submit = button("Тіркелу", "primary", "check")
        self.submit.clicked.connect(self.save)
        self.repeat.returnPressed.connect(self.save)
        self.add_footer(cancel, self.submit)

    def save(self) -> None:
        """Проверить поля и создать пользователя."""
        values = (self.full_name.text(), self.email.text(), self.login.text(), self.password.text(), self.repeat.text())
        if not show_errors(self.fields, self.service.check_registration(*values)):
            return
        try:
            self.user = self.service.register(*values)
        except AuthError as error:
            self.fields[error.field].set_error(error.message)
            return
        self.accept()


class ForgotPasswordDialog(ModalDialog):
    """Восстановление пароля в два шага: e-mail → код из письма и новый пароль."""

    def __init__(self, parent: QWidget | None, ctx: AppContext) -> None:
        super().__init__(parent, 520)
        self.service = AccountService(ctx.db)
        self.last_result = None
        self.add_header("Құпия сөзді қалпына келтіру", "Растау коды электрондық поштаға жіберіледі", "key")
        self.steps = QStackedWidget()
        self.steps.addWidget(self._email_step())
        self.steps.addWidget(self._code_step())
        self.content.addWidget(self.steps)
        self.cancel = button("Болдырмау")
        self.cancel.clicked.connect(self.reject)
        self.next_button = button("Код жіберу", "primary", "arrow-right")
        self.next_button.clicked.connect(self.next_step)
        self.add_footer(self.cancel, self.next_button)

    def _email_step(self) -> QWidget:
        page = QWidget()
        self.email = line_edit("Тіркелген поштаңыз", "file")
        self.email_field = Field("Электрондық пошта", self.email, True)
        self.email.returnPressed.connect(self.next_step)
        page.setLayout(
            vbox(
                label("Тіркелу кезінде көрсеткен поштаңызды енгізіңіз. Біз оған 6 таңбалы код жібереміз.", "muted", True),
                self.email_field,
                None,
                spacing=10,
                margins=FORM_MARGINS,
            )
        )
        return page

    def _code_step(self) -> QWidget:
        page = QWidget()
        self.sent_info = Banner("", "success", "check")
        self.code = line_edit("000000", "shield")
        self.code.setMaxLength(6)
        self.new_password = password_edit("Жаңа құпия сөз")
        self.repeat = password_edit("Жаңа құпия сөзді қайталаңыз")
        self.code_fields = {
            "code": Field("Растау коды", self.code, True),
            "new": Field("Жаңа құпия сөз", self.new_password, True),
            "repeat": Field("Құпия сөзді қайталау", self.repeat, True),
        }
        resend = link_button("Кодты қайта жіберу")
        resend.clicked.connect(self.send_code)
        page.setLayout(vbox(self.sent_info, *self.code_fields.values(), hbox(None, resend), spacing=10, margins=FORM_MARGINS))
        return page

    def next_step(self) -> None:
        """Первый шаг — отправить код, второй — сменить пароль."""
        if self.steps.currentIndex() == 0:
            if self.send_code():
                self.steps.setCurrentIndex(1)
                self.next_button.setText("Құпия сөзді сақтау")
                self.code.setFocus()
                self.adjustSize()
        else:
            self.confirm()

    def send_code(self) -> bool:
        """Сгенерировать и отправить код на почту."""
        self.email_field.set_error(None)
        try:
            self.last_result = self.service.request_reset(self.email.text())
        except AuthError as error:
            self.email_field.set_error(error.message)
            self.steps.setCurrentIndex(0)
            return False
        except EmailError as error:
            self.email_field.set_error(str(error))
            return False
        self.sent_info.set_text(f"Код жіберілді: <b>{self.email.text().strip()}</b><br>{self.last_result.message}")
        return True

    def confirm(self) -> None:
        """Проверить код и установить новый пароль."""
        show_errors(self.code_fields, {})
        try:
            self.service.confirm_reset(self.email.text(), self.code.text(), self.new_password.text(), self.repeat.text())
        except AuthError as error:
            self.code_fields[error.field].set_error(error.message)
            return
        self.accept()


class ChangePasswordDialog(ModalDialog):
    """Смена пароля с проверкой текущего."""

    def __init__(self, parent: QWidget | None, ctx: AppContext) -> None:
        super().__init__(parent, 480)
        self.ctx = ctx
        self.service = AccountService(ctx.db)
        self.add_header("Құпия сөзді өзгерту", "Алдымен ағымдағы құпия сөзді енгізіңіз", "lock")
        self.old = password_edit("Ағымдағы құпия сөз")
        self.new = password_edit("Кемінде 6 таңба, әріп және сан")
        self.repeat = password_edit("Жаңа құпия сөзді қайталаңыз")
        self.fields = {
            "old": Field("Ағымдағы құпия сөз", self.old, True),
            "new": Field("Жаңа құпия сөз", self.new, True),
            "repeat": Field("Құпия сөзді қайталау", self.repeat, True),
        }
        self.content.addLayout(vbox(*self.fields.values(), spacing=10, margins=FORM_MARGINS))
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        save = button("Сақтау", "primary", "check")
        save.clicked.connect(self.save)
        self.add_footer(cancel, save)

    def save(self) -> None:
        """Проверить и сохранить новый пароль."""
        show_errors(self.fields, {})
        try:
            self.service.change_password(self.ctx.user, self.old.text(), self.new.text(), self.repeat.text())
        except AuthError as error:
            self.fields[error.field].set_error(error.message)
            return
        self.accept()


class ProfileDialog(ModalDialog):
    """Личный профиль: просмотр и редактирование имени и почты."""

    def __init__(self, parent: QWidget | None, ctx: AppContext) -> None:
        super().__init__(parent, 560)
        self.ctx = ctx
        self.service = AccountService(ctx.db)
        self.changed = False
        user = ctx.users.get(ctx.user.id)
        self.add_header("Жеке профиль", "Тіркелгі деректері", "user")
        self.avatar = Avatar(user.full_name, 64, "#DBEAFE", C["primary"])
        self.name_label = label(user.full_name, "h2")
        head = hbox(self.avatar, vbox(self.name_label, label(f"{user.role_name} · {user.login}", "muted"), spacing=2), None, spacing=16)
        self.full_name = line_edit("Аты-жөні", "user")
        self.email = line_edit("name@mail.kz", "file")
        self.fields = {"name": Field("Аты-жөні", self.full_name, True), "email": Field("Электрондық пошта", self.email, True)}
        info = QVBoxLayout()
        info.setSpacing(6)
        for caption, value in (
            ("Логин", user.login),
            ("Рөлі", user.role_name),
            ("Тіркелген күні", utils.fmt_datetime(user.created_at) if user.created_at else "—"),
            ("Күйі", "Белсенді" if user.is_active else "Бұғатталған"),
        ):
            row = hbox(label(caption, "muted"), None, label(value), spacing=8)
            info.addLayout(row)
        self.content.addLayout(
            vbox(head, divider(), *self.fields.values(), info, spacing=12, margins=FORM_MARGINS)
        )
        self.password_button = button("Құпия сөзді өзгерту", "", "lock")
        self.password_button.clicked.connect(self.change_password)
        self.edit_button = button("Профильді өзгерту", "", "pencil")
        self.edit_button.clicked.connect(lambda: self.set_editing(True))
        self.save_button = button("Сақтау", "primary", "check")
        self.save_button.clicked.connect(self.save)
        close = button("Жабу")
        close.clicked.connect(self.reject)
        self.add_footer(self.password_button, self.edit_button, close, self.save_button)
        self._fill(user)
        self.set_editing(False)

    def _fill(self, user: User) -> None:
        self.full_name.setText(user.full_name)
        self.email.setText(user.email or "")
        self.name_label.setText(user.full_name)
        self.avatar.set_name(user.full_name, "#DBEAFE")

    def set_editing(self, editing: bool) -> None:
        """Переключить поля между просмотром и редактированием."""
        for widget in (self.full_name, self.email):
            widget.setReadOnly(not editing)
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus if editing else Qt.FocusPolicy.NoFocus)
        self.save_button.setVisible(editing)
        self.edit_button.setVisible(not editing)
        if editing:
            self.full_name.setFocus()

    def save(self) -> None:
        """Проверить и сохранить изменения профиля."""
        show_errors(self.fields, {})
        try:
            user = self.service.update_profile(self.ctx.user, self.full_name.text(), self.email.text())
        except AuthError as error:
            self.fields[error.field].set_error(error.message)
            return
        self.ctx.user.full_name, self.ctx.user.email = user.full_name, user.email
        self._fill(user)
        self.set_editing(False)
        self.changed = True

    def change_password(self) -> None:
        """Открыть окно смены пароля."""
        if ChangePasswordDialog(self.parentWidget(), self.ctx).exec():
            self.password_button.setText("Құпия сөз өзгертілді ✓")


__all__ = ["ChangePasswordDialog", "ForgotPasswordDialog", "ProfileDialog", "RegisterDialog", "password_edit"]
