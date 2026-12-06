"""Открыть каждое окно с демо-данными и сохранить PNG в screenshots/."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from PySide6.QtCore import QLocale, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config  # noqa: E402
from app.bootstrap import load_theme, prepare_data  # noqa: E402
from app.context import AppContext  # noqa: E402
from app.db.connection import get_db  # noqa: E402
from app.ui.dialogs.add_order import AddOrderDialog  # noqa: E402
from app.ui.dialogs.message_dialog import ConfirmDeleteDialog, order_delete_text  # noqa: E402
from app.ui.login_window import LoginWindow  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

OUT = ROOT / "screenshots"
SIZE = (1560, 940)
ADMIN_LOGIN = "dana.admin"
PAGES = (
    ("02_dashboard", config.PAGE_DASHBOARD, {}),
    ("03_orders", config.PAGE_ORDERS, {}),
    ("07_routes", config.PAGE_ROUTES, {}),
    ("08_couriers", config.PAGE_COURIERS, {}),
    ("09_expenses", config.PAGE_EXPENSES, {}),
    ("10_decision", config.PAGE_DECISION, {}),
    ("11_ai", config.PAGE_AI, {}),
    ("13_reports", config.PAGE_REPORTS, {}),
    ("14_settings", config.PAGE_SETTINGS, {}),
)


def pump(app: QApplication, ms: int = 700) -> None:
    """Дать Qt отрисовать окно."""
    QTimer.singleShot(ms, app.quit)
    app.exec()


def shot(app: QApplication, widget, name: str) -> None:
    """Сохранить снимок виджета."""
    pump(app)
    widget.grab().save(str(OUT / f"{name}.png"))
    print("saved", name)


def snap_dialog(app: QApplication, window: MainWindow, dialog, name: str) -> None:
    """Снять диалог поверх размытого окна."""

    def capture() -> None:
        from PySide6.QtGui import QPainter

        base = window.grab()
        painter = QPainter(base)
        image = dialog.grab()
        painter.drawPixmap((base.width() - image.width()) // 2, (base.height() - image.height()) // 2, image)
        painter.end()
        base.save(str(OUT / f"{name}.png"))
        print("saved", name)
        dialog.reject()

    QTimer.singleShot(900, capture)
    dialog.exec()


def main() -> None:
    """Снять все окна."""
    OUT.mkdir(exist_ok=True)
    app = QApplication(sys.argv)
    QLocale.setDefault(QLocale(QLocale.Language.Kazakh, QLocale.Country.Kazakhstan))
    load_theme(app)
    prepare_data()
    ctx = AppContext(get_db())
    login = LoginWindow(ctx)
    login.login_input.setText("aigerim.dispatcher")
    login.password_input.setText("Admin123!")
    login.resize(*SIZE)
    login.show()
    shot(app, login, "01_login")
    login.close()
    ctx.user = ctx.users.get_by_login(ADMIN_LOGIN)
    window = MainWindow(ctx)
    window.resize(*SIZE)
    window.show()
    for name, page, params in PAGES:
        window.navigate(page, params)
        shot(app, window, name)
    window.navigate(config.PAGE_ORDERS)
    pump(app)
    snap_dialog(app, window, AddOrderDialog(window, ctx), "04_add_order")
    order = ctx.orders.get_by_code("ТП-1043")
    window.navigate(config.PAGE_EDIT_ORDER, {"order_id": order.id})
    shot(app, window, "05_edit_order")
    text = order_delete_text(order.code, order.client_name)
    snap_dialog(
        app,
        window,
        ConfirmDeleteDialog(window, "Тапсырысты жою керек пе?", text, "Курьерге хабарлама жіберу"),
        "06_confirm_delete",
    )
    ai_page = window.page(config.PAGE_AI)
    window.navigate(config.PAGE_AI)
    for index, name in ((1, "12a_ai_expenses"), (2, "12b_ai_validation"), (3, "12c_ai_limits")):
        ai_page.tabs.setCurrentIndex(index)
        shot(app, window, name)
    window.close()


if __name__ == "__main__":
    main()
