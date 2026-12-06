"""Дымовые тесты интерфейса (pytest-qt, платформа offscreen)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from PySide6.QtCore import QTimer

from app import config
from app.bootstrap import load_theme
from app.context import AppContext
from app.models import OrderFilters
from app.services import export_service, report_service
from app.ui.dialogs.add_order import AUTO_ASSIGN, AddOrderDialog
from app.ui.dialogs.courier_dialog import CourierDialog
from app.ui.dialogs.expense_dialog import ExpenseDialog
from app.ui.dialogs.route_dialog import OptimizeDialog
from app.ui.login_window import LoginWindow
from app.ui.main_window import MainWindow
from app.ui.widgets.table import ROW_ROLE


@pytest.fixture
def ctx(db):
    return AppContext(db)


@pytest.fixture
def admin(ctx):
    ctx.user = ctx.users.get_by_login("dana.admin")
    return ctx


@pytest.fixture
def window(qtbot, qapp, admin):
    load_theme(qapp)
    main = MainWindow(admin)
    qtbot.addWidget(main)
    main.show()
    return main


def test_login_success(qtbot, qapp, ctx):
    login = LoginWindow(ctx)
    qtbot.addWidget(login)
    login.remember.setChecked(False)
    login.role_input.setCurrentText(config.ROLE_DISPATCHER)  # не зависеть от сохранённой роли
    login.login_input.setText("aigerim.dispatcher")
    login.password_input.setText("Admin123!")
    with qtbot.waitSignal(login.logged_in, timeout=3000) as signal:
        login.try_login()
    assert signal.args[0].role_name == config.ROLE_DISPATCHER


def test_login_error_shown_at_field(qtbot, qapp, ctx):
    login = LoginWindow(ctx)
    qtbot.addWidget(login)
    login.login_input.setText("aigerim.dispatcher")
    login.password_input.setText("wrong")
    login.try_login()
    assert login.password_field._text.text().startswith("Құпия сөз қате")


@pytest.mark.parametrize(
    "page",
    [
        config.PAGE_DASHBOARD,
        config.PAGE_ORDERS,
        config.PAGE_ROUTES,
        config.PAGE_COURIERS,
        config.PAGE_EXPENSES,
        config.PAGE_DECISION,
        config.PAGE_AI,
        config.PAGE_REPORTS,
        config.PAGE_SETTINGS,
    ],
)
def test_open_all_pages(window, page):
    window.navigate(page)
    assert window.stack.currentWidget() is window.pages[page]
    assert window.topbar.title.text()


def test_dispatcher_cannot_open_settings(qtbot, qapp, ctx):
    ctx.user = ctx.users.get_by_login("aigerim.dispatcher")
    main = MainWindow(ctx)
    qtbot.addWidget(main)
    main.navigate(config.PAGE_SETTINGS)
    assert config.PAGE_SETTINGS not in main.pages
    assert not main.sidebar.buttons[config.PAGE_SETTINGS].isEnabled()
    assert not main.sidebar.buttons[config.PAGE_EXPENSES].isEnabled()


def test_manager_access(qtbot, qapp, ctx):
    ctx.user = ctx.users.get_by_login("marat.manager")
    main = MainWindow(ctx)
    qtbot.addWidget(main)
    assert main.sidebar.buttons[config.PAGE_EXPENSES].isEnabled()
    assert not main.sidebar.buttons[config.PAGE_SETTINGS].isEnabled()


def test_dashboard_kpis_filled(window):
    page = window.pages[config.PAGE_DASHBOARD]
    assert page.kpi_expense.value.text().endswith("₸")
    assert page.top_grid.count() == config.TOP_ROUTES_LIMIT * 4


def test_orders_first_row_matches_mockup(window):
    window.navigate(config.PAGE_ORDERS)
    table = window.pages[config.PAGE_ORDERS].table
    assert table.proxy.index(0, 0).data(ROW_ROLE)["code"] == "ТП-1041"
    assert table.proxy.rowCount() == config.DEFAULT_PAGE_SIZE


def test_orders_tab_filters_status(window):
    window.navigate(config.PAGE_ORDERS)
    page = window.pages[config.PAGE_ORDERS]
    page.tabs.setCurrentIndex(1)
    assert {r["status"] for r in page.table.model_.rows} == {config.ORDER_NEW}


def test_orders_proxy_sorting(window):
    window.navigate(config.PAGE_ORDERS)
    table = window.pages[config.PAGE_ORDERS].table
    table.sortByColumn(5, table.horizontalHeader().sortIndicatorOrder().AscendingOrder)
    prices = [table.proxy.index(r, 0).data(ROW_ROLE)["price_num"] for r in range(table.proxy.rowCount())]
    assert prices == sorted(prices)


def _fill_order(dialog):
    dialog.client.setText("Тест Клиент")
    dialog.phone.setText("87084125590")
    dialog.address.setText("Бұқар жырау д-лы, 47")
    dialog.weight.setText("12,5")


def test_add_order_validation_inline(qtbot, ctx):
    dialog = AddOrderDialog(None, ctx)
    qtbot.addWidget(dialog)
    assert not dialog.validate_all()
    assert dialog.weight_field._text.text() == "Салмақты енгізіңіз (0,1 – 1000 кг)"


def test_add_order_rejects_same_city(qtbot, ctx):
    dialog = AddOrderDialog(None, ctx)
    qtbot.addWidget(dialog)
    _fill_order(dialog)
    dialog.city_to.setCurrentIndex(dialog.city_from.currentIndex())
    assert not dialog.validate_all()


def test_add_order_quote_matches_mockup(qtbot, ctx):
    dialog = AddOrderDialog(None, ctx)
    qtbot.addWidget(dialog)
    dialog.city_from.setCurrentText("Алматы")
    dialog.city_to.setCurrentText("Қарағанды")
    assert "9 800 ₸" in dialog.quote_title.text()
    assert "1 020 км" in dialog.quote_text.text() and "1–2 күн" in dialog.quote_text.text()


def test_add_order_auto_assign_saves(qtbot, ctx):
    ctx.user = ctx.users.get_by_login("aigerim.dispatcher")
    dialog = AddOrderDialog(None, ctx)
    qtbot.addWidget(dialog)
    _fill_order(dialog)
    assert dialog.courier.currentData() == AUTO_ASSIGN
    with qtbot.waitSignal(dialog.saved, timeout=3000) as signal:
        dialog.save_and_close()
    order = ctx.orders.get_by_code(signal.args[0])
    assert order.courier_id is not None
    assert order.phone == "+7 (708) 412-55-90"


def test_edit_order_tracks_changes_and_reprices(window, ctx):
    order = ctx.orders.get_by_code("ТП-1043")
    window.navigate(config.PAGE_EDIT_ORDER, {"order_id": order.id})
    page = window.pages[config.PAGE_EDIT_ORDER]
    assert not page.changes.isVisible()
    page.weight.setText("48,0")
    assert page.price.text() == "19 200"
    text = page.changes.text.text()
    assert "45,0 → 48,0 кг" in text and "18 000 → 19 200 ₸" in text
    page.save()
    saved = ctx.orders.get(order.id)
    assert (saved.weight_kg, saved.price) == (48.0, 19200.0)


def test_edit_order_status_writes_timeline(window, ctx):
    order = ctx.orders.get_by_code("ТП-1044")
    window.navigate(config.PAGE_EDIT_ORDER, {"order_id": order.id})
    page = window.pages[config.PAGE_EDIT_ORDER]
    before = len(ctx.orders.history(order.id))
    page.status.setCurrentText(config.ORDER_ON_WAY)
    page.save()
    assert len(ctx.orders.history(order.id)) == before + 1


def test_decision_page_calculates_and_assigns(window, ctx):
    window.navigate(config.PAGE_DECISION)
    page = window.pages[config.PAGE_DECISION]
    assert page.solution is not None and "C* =" in page.headline.text()
    order_id, courier = page.problem.order_id, page.problem.ids[page.solution.winner]
    page.assign()
    assert ctx.orders.get(order_id).courier_id == courier


def test_decision_save_session(window, ctx):
    window.navigate(config.PAGE_DECISION)
    window.pages[config.PAGE_DECISION].save()
    assert len(ctx.decisions.sessions()) == 1


def test_decision_inconsistent_matrix_warns(window):
    window.navigate(config.PAGE_DECISION)
    page = window.pages[config.PAGE_DECISION]
    assert not page.cr_banner.isVisible()
    page.matrix.cellWidget(0, 1).setCurrentText("9")
    page.matrix.cellWidget(1, 2).setCurrentText("9")
    page.matrix.cellWidget(0, 2).setCurrentText("1/9")
    assert page.ahp_result.cr > config.AHP_CR_THRESHOLD
    assert page.cr_banner.isVisible()


def test_decision_route_task(window):
    window.navigate(config.PAGE_DECISION)
    page = window.pages[config.PAGE_DECISION]
    page.task.setCurrentIndex(1)
    assert len(page.problem.alternatives) == 4
    assert not page.assign_button.isVisible()


def test_routes_page_selects_first(window):
    window.navigate(config.PAGE_ROUTES)
    page = window.pages[config.PAGE_ROUTES]
    assert page.current.code == "М-01"
    assert page.metric_values["Қашықтық"].text() == "1 215 км"


def test_optimize_dialog_shows_saving(qtbot, ctx):
    route = ctx.routes.search("М-07")[0]
    dialog = OptimizeDialog(None, ctx, route, 11.0)
    qtbot.addWidget(dialog)
    assert dialog.apply_button.isEnabled()


def test_courier_dialog_duplicate_plate(qtbot, ctx):
    dialog = CourierDialog(None, ctx)
    qtbot.addWidget(dialog)
    dialog.name.setText("Жаңа Курьер")
    dialog.phone.setText("87011112233")
    dialog.model.setText("Ford Transit")
    dialog.plate.setText("123 ABC 02")
    assert not dialog.validate()
    dialog.plate.setText("555 NEW 02")
    assert dialog.validate()


def test_expense_dialog_validates_amount(qtbot, ctx):
    before = ctx.db.scalar("SELECT COUNT(*) FROM expenses")
    dialog = ExpenseDialog(None, ctx)
    qtbot.addWidget(dialog)
    dialog.save()
    assert ctx.db.scalar("SELECT COUNT(*) FROM expenses") == before
    dialog.amount.setText("15 000")
    dialog.save()
    assert ctx.db.scalar("SELECT COUNT(*) FROM expenses") == before + 1


def test_global_search_menu(window):
    actions = [action.text() for action in window.search_menu("Сейітов").actions()]
    assert any("Ерлан Сейітов" in text for text in actions)


def test_excel_and_pdf_export(qapp, ctx, tmp_path):
    today = date.today()
    report = report_service.build_report(
        ctx, report_service.REPORT_ORDERS, (today - timedelta(days=7)).isoformat(), today.isoformat()
    )
    assert report.rows and report.conclusion
    for name in ("r.xlsx", "r.pdf"):
        path = tmp_path / name
        export_service.export_table(path, report.title, report.headers, report.rows, report.conclusion)
        assert path.stat().st_size > 1000


@pytest.mark.parametrize("kind", report_service.REPORT_TYPES)
def test_all_report_types(ctx, kind):
    today = date.today().isoformat()
    assert report_service.build_report(ctx, kind, "2020-01-01", today).headers


def test_modal_overlay_removed_after_close(window, ctx):
    dialog = AddOrderDialog(window, ctx)
    QTimer.singleShot(50, dialog.reject)
    dialog.exec()
    assert dialog._overlay is None


def test_orders_delete_many_via_repository(ctx):
    rows = ctx.orders.search(OrderFilters(status=config.ORDER_CANCELLED), limit=2)
    ctx.orders.delete_many([o.id for o in rows])
    assert ctx.orders.get(rows[0].id) is None
