"""Тіркелу, профиль, құпия сөз, пошта және әрекеттер тарихы."""

from __future__ import annotations

import email
import re
from email import policy

import pytest

from app import config
from app.context import AppContext
from app.db.repositories.action_log import CAT_ACCOUNT, CAT_AUTH, CAT_EMAIL
from app.services import email_service, report_service, validation
from app.services.account_service import AccountService
from app.services.auth_service import AuthError, AuthService


@pytest.fixture
def outbox(tmp_path, monkeypatch):
    """Демо-режим почты: письма падают во временную папку."""
    folder = tmp_path / "outbox"
    monkeypatch.setattr(config, "OUTBOX_DIR", folder)
    monkeypatch.setattr(config, "EXPORT_TMP_DIR", tmp_path / "exports")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    return folder


def read_code(folder) -> str:
    """Достать 6-значный код из последнего письма."""
    path = sorted(folder.glob("*.eml"))[-1]
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    body = msg.get_content()
    return re.search(r"\b(\d{6})\b", body).group(1)


def register(db, login="omar.selbay", mail="omar@mail.kz"):
    return AccountService(db).register("Омар Селбай", mail, login, "Qwerty12", "Qwerty12")


# --- валидация -------------------------------------------------------------
@pytest.mark.parametrize("value", ["omar@mail.kz", "a.b-c@zhetkizpro.kz", "x_y+1@gmail.com"])
def test_valid_emails(value):
    assert validation.validate_email(value) is None


@pytest.mark.parametrize("value", ["", "omar", "omar@", "@mail.kz", "omar@mail", "om ar@mail.kz"])
def test_invalid_emails(value):
    assert validation.validate_email(value)


def test_password_needs_letter_and_digit():
    assert validation.validate_password("abcdefg")
    assert validation.validate_password("1234567")
    assert validation.validate_password("abc123") is None


def test_several_recipients():
    assert validation.validate_emails("a@mail.kz, b@mail.kz") is None
    assert "bad" in validation.validate_emails("a@mail.kz, bad")


# --- регистрация и вход ---------------------------------------------------
def test_register_saves_hashed_user(db):
    user = register(db)
    assert user.id and user.email == "omar@mail.kz"
    assert user.role_name == config.DEFAULT_SIGNUP_ROLE
    assert user.password_hash != "Qwerty12" and len(user.salt) == 32
    assert AuthService(db).login("omar.selbay", "Qwerty12", config.DEFAULT_SIGNUP_ROLE).id == user.id


def test_login_by_email(db):
    register(db)
    assert AuthService(db).login("OMAR@mail.kz", "Qwerty12", config.DEFAULT_SIGNUP_ROLE).login == "omar.selbay"


@pytest.mark.parametrize(
    "args,field",
    [
        (("", "a@mail.kz", "new.user", "Qwerty12", "Qwerty12"), "name"),
        (("Жаңа Қолданушы", "aigerim@zhetkizpro.kz", "new.user", "Qwerty12", "Qwerty12"), "email"),
        (("Жаңа Қолданушы", "new@mail.kz", "aigerim.dispatcher", "Qwerty12", "Qwerty12"), "login"),
        (("Жаңа Қолданушы", "new@mail.kz", "new.user", "123", "123"), "password"),
        (("Жаңа Қолданушы", "new@mail.kz", "new.user", "Qwerty12", "Qwerty13"), "repeat"),
    ],
)
def test_register_errors(db, args, field):
    with pytest.raises(AuthError) as err:
        AccountService(db).register(*args)
    assert err.value.field == field


def test_login_lock_after_many_failures(db):
    auth = AuthService(db)
    for _ in range(config.MAX_LOGIN_ATTEMPTS):
        with pytest.raises(AuthError):
            auth.login("aigerim.dispatcher", "wrong1", config.ROLE_DISPATCHER)
    with pytest.raises(AuthError) as err:
        auth.login("aigerim.dispatcher", "Admin123!", config.ROLE_DISPATCHER)
    assert "тым көп" in err.value.message


# --- профиль и пароль -----------------------------------------------------
def test_update_profile(db):
    user = register(db)
    updated = AccountService(db).update_profile(user, "Омар Селбайұлы", "omar.new@mail.kz")
    assert updated.full_name == "Омар Селбайұлы" and updated.email == "omar.new@mail.kz"


def test_profile_email_must_be_unique(db):
    user = register(db)
    with pytest.raises(AuthError) as err:
        AccountService(db).update_profile(user, "Омар Селбай", "dana@zhetkizpro.kz")
    assert err.value.field == "email"


def test_change_password(db):
    user = register(db)
    service = AccountService(db)
    with pytest.raises(AuthError) as err:
        service.change_password(user, "bad", "NewPass1", "NewPass1")
    assert err.value.field == "old"
    service.change_password(user, "Qwerty12", "NewPass1", "NewPass1")
    assert AuthService(db).login("omar.selbay", "NewPass1", config.DEFAULT_SIGNUP_ROLE)


# --- восстановление пароля через почту -----------------------------------
def test_reset_password_flow(db, outbox):
    register(db)
    service = AccountService(db)
    result = service.request_reset("omar@mail.kz")
    assert not result.delivered and result.saved_path.exists()
    code = read_code(outbox)
    with pytest.raises(AuthError) as err:
        service.confirm_reset("omar@mail.kz", "000000" if code != "000000" else "111111", "NewPass1", "NewPass1")
    assert err.value.field == "code"
    service.confirm_reset("omar@mail.kz", code, "NewPass1", "NewPass1")
    assert AuthService(db).login("omar.selbay", "NewPass1", config.DEFAULT_SIGNUP_ROLE)
    with pytest.raises(AuthError):  # код одноразовый
        service.confirm_reset("omar@mail.kz", code, "Other123", "Other123")


def test_reset_unknown_email(db, outbox):
    with pytest.raises(AuthError) as err:
        AccountService(db).request_reset("nobody@mail.kz")
    assert err.value.field == "email"


def test_reset_code_attempts_limited(db, outbox):
    register(db)
    service = AccountService(db)
    service.request_reset("omar@mail.kz")
    code = read_code(outbox)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(config.RESET_CODE_MAX_ATTEMPTS):
        with pytest.raises(AuthError):
            service.confirm_reset("omar@mail.kz", wrong, "NewPass1", "NewPass1")
    with pytest.raises(AuthError) as err:
        service.confirm_reset("omar@mail.kz", code, "NewPass1", "NewPass1")
    assert "тым көп" in err.value.message


# --- почта ---------------------------------------------------------------
def test_email_with_attachment_saved(outbox, tmp_path):
    file = tmp_path / "esep.xlsx"
    file.write_bytes(b"demo")
    result = email_service.send_email("a@mail.kz", "Тест", "Мәтін", [file])
    msg = email.message_from_bytes(result.saved_path.read_bytes(), policy=policy.default)
    assert msg["To"] == "a@mail.kz"
    assert [p.get_filename() for p in msg.iter_attachments()] == ["esep.xlsx"]


def test_smtp_send_used_when_configured(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context):
            sent.append("tls")

        def login(self, user, password):
            sent.append(("login", user))

        def send_message(self, msg):
            sent.append(msg["To"])

    monkeypatch.setenv("SMTP_HOST", "smtp.test.kz")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "bot@test.kz")
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    result = email_service.send_email("a@mail.kz", "Тест", "Мәтін")
    assert result.delivered
    assert sent == [("smtp.test.kz", 587), "tls", ("login", "bot@test.kz"), "a@mail.kz"]


def test_smtp_error_is_reported(monkeypatch):
    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            raise OSError("no network")

    monkeypatch.setenv("SMTP_HOST", "smtp.test.kz")
    monkeypatch.setattr(email_service.smtplib, "SMTP", BrokenSMTP)
    with pytest.raises(email_service.EmailError):
        email_service.send_email("a@mail.kz", "Тест", "Мәтін")


# --- журнал действий -----------------------------------------------------
def test_action_log_search(db):
    ctx = AppContext(db)
    ctx.user = ctx.users.get_by_login("marat.manager")
    ctx.log(CAT_AUTH, "Жүйеге кірді")
    ctx.log(CAT_EMAIL, "Есеп поштаға жіберілді", "Тапсырыстар → boss@mail.kz")
    assert len(ctx.actions.search(category=CAT_EMAIL)) == 1
    assert ctx.actions.search(text="boss")[0]["action"] == "Есеп поштаға жіберілді"
    assert len(ctx.actions.search(user_id=ctx.user.id)) == 2


def test_register_writes_history(db):
    user = register(db)
    rows = AppContext(db).actions.search(category=CAT_ACCOUNT, user_id=user.id)
    assert rows[0]["action"] == "Жаңа пайдаланушы тіркелді"


# --- окна ------------------------------------------------------------------
def test_register_dialog_inline_errors(qtbot, db):
    from app.ui.dialogs.account_dialogs import RegisterDialog

    dialog = RegisterDialog(None, AppContext(db))
    qtbot.addWidget(dialog)
    dialog.email.setText("aigerim@zhetkizpro.kz")
    dialog.save()
    assert dialog.fields["name"]._text.text() == "Аты-жөніңізді енгізіңіз"
    assert dialog.fields["email"]._text.text() == "Бұл электрондық пошта бұрын тіркелген"
    assert dialog.user is None


def test_register_dialog_creates_user(qtbot, db):
    from app.ui.dialogs.account_dialogs import RegisterDialog

    dialog = RegisterDialog(None, AppContext(db))
    qtbot.addWidget(dialog)
    for widget, value in (
        (dialog.full_name, "Нұржан Талғатов"),
        (dialog.email, "nurzhan@mail.kz"),
        (dialog.login, "nurzhan.t"),
        (dialog.password, "Nurzhan1"),
        (dialog.repeat, "Nurzhan1"),
    ):
        widget.setText(value)
    dialog.save()
    assert dialog.user is not None and dialog.user.login == "nurzhan.t"


def test_forgot_dialog_two_steps(qtbot, db, outbox):
    from app.ui.dialogs.account_dialogs import ForgotPasswordDialog

    dialog = ForgotPasswordDialog(None, AppContext(db))
    qtbot.addWidget(dialog)
    dialog.email.setText("dana@zhetkizpro.kz")
    dialog.next_step()
    assert dialog.steps.currentIndex() == 1
    dialog.code.setText(read_code(outbox))
    dialog.new_password.setText("Dana2026")
    dialog.repeat.setText("Dana2026")
    dialog.next_step()
    assert dialog.result() == 1
    assert AuthService(db).login("dana.admin", "Dana2026", config.ROLE_ADMIN)


def test_profile_dialog_edit_and_save(qtbot, db):
    from app.ui.dialogs.account_dialogs import ProfileDialog

    ctx = AppContext(db)
    ctx.user = ctx.users.get_by_login("marat.manager")
    dialog = ProfileDialog(None, ctx)
    qtbot.addWidget(dialog)
    assert dialog.full_name.isReadOnly()
    dialog.set_editing(True)
    dialog.email.setText("marat.t@mail.kz")
    dialog.save()
    assert dialog.changed and ctx.users.get(ctx.user.id).email == "marat.t@mail.kz"


def test_send_report_dialog(qtbot, db, outbox):
    from app.ui.dialogs.email_dialog import SendReportDialog

    ctx = AppContext(db)
    ctx.user = ctx.users.get_by_login("marat.manager")
    report = report_service.build_report(ctx, report_service.REPORT_TYPES[0], "2000-01-01", "2100-01-01")
    dialog = SendReportDialog(None, ctx, report, "01.11.2026 – 30.11.2026")
    qtbot.addWidget(dialog)
    dialog.to.setText("bad-address")
    dialog.send()
    assert dialog.result is None
    dialog.to.setText("boss@mail.kz")
    dialog.format.setCurrentIndex(2)  # Excel + PDF
    dialog.send()
    msg = email.message_from_bytes(dialog.result.saved_path.read_bytes(), policy=policy.default)
    names = sorted(p.get_filename() for p in msg.iter_attachments())
    assert len(names) == 2 and names[0].endswith(".pdf") and names[1].endswith(".xlsx")
    assert ctx.actions.search(category=CAT_EMAIL)[0]["details"].endswith("boss@mail.kz")


def test_history_page_shows_own_actions(qtbot, db):
    from app.ui.pages.history import HistoryPage

    ctx = AppContext(db)
    ctx.user = ctx.users.get_by_login("aigerim.dispatcher")
    ctx.log(CAT_AUTH, "Жүйеге кірді")
    page = HistoryPage(ctx)
    qtbot.addWidget(page)
    page.refresh()
    assert page.log_table.rowCount() == 1
    assert not page.scope_field.isVisibleTo(page)
    page.tabs.setCurrentIndex(2)
    assert page.ai_table.columnCount() == 6
