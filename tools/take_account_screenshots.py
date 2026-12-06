"""Снимки окон учётной записи, почты и истории для письменного отчёта (screenshots/)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from PySide6.QtCore import QLocale  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config  # noqa: E402
from app.bootstrap import load_theme, prepare_data  # noqa: E402
from app.context import AppContext  # noqa: E402
from app.db.connection import get_db  # noqa: E402
from app.db.repositories.action_log import CAT_AUTH  # noqa: E402
from app.ui.dialogs.account_dialogs import (  # noqa: E402
    ChangePasswordDialog,
    ForgotPasswordDialog,
    ProfileDialog,
    RegisterDialog,
)
from app.ui.dialogs.email_dialog import SendReportDialog  # noqa: E402
from app.ui.dialogs.message_dialog import ConfirmDialog  # noqa: E402
from app.ui.login_window import LoginWindow  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from tools.take_screenshots import OUT, SIZE, pump, shot, snap_dialog  # noqa: E402


def main() -> None:
    """Снять новые окна."""
    OUT.mkdir(exist_ok=True)
    app = QApplication(sys.argv)
    QLocale.setDefault(QLocale(QLocale.Language.Kazakh, QLocale.Country.Kazakhstan))
    load_theme(app)
    prepare_data()
    ctx = AppContext(get_db())

    login = LoginWindow(ctx)
    login.resize(*SIZE)
    login.show()
    login.remember.setChecked(False)
    login.login_input.setText("aigerim.dispatcher")
    login.password_input.setText("qwerty1")
    login.role_input.setCurrentText(config.ROLE_DISPATCHER)
    login.try_login()
    shot(app, login, "20_login_error")
    login.login_input.setText("someone.new")
    login.try_login()
    shot(app, login, "21_login_not_registered")

    register = RegisterDialog(login, ctx)
    register.full_name.setText("Омар Селбай")
    register.email.setText("aigerim@zhetkizpro.kz")
    register.login.setText("om")
    register.password.setText("12345")
    register.repeat.setText("12345")
    register.save()
    snap_dialog(app, login, register, "22_register_errors")
    register = RegisterDialog(login, ctx)
    register.full_name.setText("Омар Селбай")
    register.email.setText("omar.selbay@mail.kz")
    register.login.setText("omar.selbay")
    register.password.setText("Omar2026")
    register.repeat.setText("Omar2026")
    snap_dialog(app, login, register, "23_register_filled")

    forgot = ForgotPasswordDialog(login, ctx)
    forgot.email.setText("dana@zhetkizpro.kz")
    snap_dialog(app, login, forgot, "24_forgot_email")
    forgot = ForgotPasswordDialog(login, ctx)
    forgot.email.setText("dana@zhetkizpro.kz")
    forgot.next_step()
    forgot.code.setText("123")
    forgot.new_password.setText("Dana2026")
    forgot.repeat.setText("Dana2026")
    forgot.confirm()
    snap_dialog(app, login, forgot, "25_forgot_code")
    login.close()

    ctx.user = ctx.users.get_by_login("marat.manager")
    ctx.log(CAT_AUTH, "Жүйеге кірді", ctx.user.role_name)
    window = MainWindow(ctx)
    window.resize(*SIZE)
    window.show()
    window.navigate(config.PAGE_REPORTS)
    pump(app)
    shot(app, window, "26_reports_mail_button")
    reports = window.page(config.PAGE_REPORTS)
    send = SendReportDialog(window, ctx, reports.report, reports.period_text())
    send.to.setText("sariyeva.a@university.kz")
    snap_dialog(app, window, send, "27_send_report")

    snap_dialog(app, window, ProfileDialog(window, ctx), "28_profile")
    profile = ProfileDialog(window, ctx)
    profile.set_editing(True)
    profile.email.setText("marat@mail")
    profile.save()
    snap_dialog(app, window, profile, "29_profile_edit_error")
    change = ChangePasswordDialog(window, ctx)
    change.old.setText("wrong")
    change.new.setText("Marat2026")
    change.repeat.setText("Marat2026")
    change.save()
    snap_dialog(app, window, change, "30_change_password")

    # Реальные действия, чтобы журнал истории был заполнен.
    send = SendReportDialog(window, ctx, reports.report, reports.period_text())
    send.to.setText("sariyeva.a@university.kz")
    send.send()
    window.navigate(config.PAGE_DECISION)
    pump(app, 300)
    window.page(config.PAGE_DECISION).save()
    reports.toast("Экспорт дайын", f"«{reports.report.title}»: {len(reports.report.rows)} жол сақталды")
    window.close()
    ctx.log(CAT_AUTH, "Жүйеден шықты")
    ctx.user = ctx.users.get_by_login("dana.admin")
    ctx.log(CAT_AUTH, "Жүйеге кірді", ctx.user.role_name)
    window = MainWindow(ctx)
    window.resize(*SIZE)
    window.show()
    window.navigate(config.PAGE_DECISION)
    pump(app, 300)
    decision = window.page(config.PAGE_DECISION)
    decision.task.setCurrentIndex(1)
    pump(app, 300)
    decision.save()
    window.navigate(config.PAGE_HISTORY)
    history = window.page(config.PAGE_HISTORY)
    history.scope.setCurrentIndex(1)
    pump(app, 4500)  # дождаться, пока исчезнет уведомление о сохранении
    shot(app, window, "31_history_log")
    history.tabs.setCurrentIndex(1)
    shot(app, window, "32_history_decisions")
    history.tabs.setCurrentIndex(2)
    shot(app, window, "33_history_ai")
    snap_dialog(
        app,
        window,
        ConfirmDialog(window, "Жүйеден шығу керек пе?", "Ағымдағы сеанс аяқталады.", "Иә, шығу", "logout"),
        "34_logout_confirm",
    )
    window.close()


if __name__ == "__main__":
    main()
