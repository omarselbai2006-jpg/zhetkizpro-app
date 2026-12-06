"""Запуск приложения: логирование, обработчик ошибок, тема, подготовка данных."""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from types import TracebackType

from dotenv import load_dotenv
from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QMessageBox, QProgressBar, QVBoxLayout

from app import config
from app.context import AppContext
from app.db.connection import get_db
from app.db.repositories.action_log import CAT_AUTH
from app.db.seed import ensure_database
from app.models import User
from app.services.ai import trainer
from app.ui import worker
from app.ui.login_window import LoginWindow
from app.ui.main_window import MainWindow

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    """Настроить запись журнала в файл с ротацией."""
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        config.LOG_FILE, maxBytes=config.LOG_MAX_BYTES, backupCount=config.LOG_BACKUPS, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def handle_exception(kind: type[BaseException], value: BaseException, tb: TracebackType | None) -> None:
    """Глобальный обработчик: записать ошибку и показать понятное окно."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, value, tb)
        return
    logger.critical("Необработанная ошибка:\n%s", "".join(traceback.format_exception(kind, value, tb)))
    if QApplication.instance() is not None:
        QMessageBox.critical(
            None,
            config.APP_NAME,
            f"Күтпеген қате орын алды. Әрекетті қайталап көріңіз.\nТолығырақ ақпарат журналда: {config.LOG_FILE.name}",
        )


def load_theme(app: QApplication) -> None:
    """Загрузить QSS, подставив абсолютный путь к иконкам."""
    style = config.THEME_PATH.read_text(encoding="utf-8")
    app.setStyleSheet(style.replace("{ICONS}", config.ICONS_DIR.as_posix()))


def prepare_data(progress=None) -> None:
    """Создать БД и обучить модели, если их ещё нет (выполняется в потоке)."""
    db = get_db()
    if progress:
        progress(10, "Дерекқор дайындалуда...")
    ensure_database(db)
    if not trainer.models_exist():
        if progress:
            progress(40, "ЖИ модельдері оқытылуда...")
        trainer.train_all(db, progress=(lambda v, text: progress(40 + v // 2, text)) if progress else None)
    if progress:
        progress(100, "Дайын")
    db.close()


class Controller:
    """Переключение между окном входа и главным окном."""

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self.login: LoginWindow | None = None
        self.main: MainWindow | None = None

    def show_login(self) -> None:
        """Показать окно входа."""
        if self.main is not None:
            self.ctx.log(CAT_AUTH, "Жүйеден шықты")
            self.main.close()
            self.main.deleteLater()
            self.main = None
        # Сеанс завершён: страницы и данные текущего пользователя больше недоступны.
        self.ctx.user = None
        self.login = LoginWindow(self.ctx)
        self.login.logged_in.connect(self.on_login)
        self.login.resize(1500, 920)
        self.login.show()

    def on_login(self, user: User) -> None:
        """Открыть главное окно после успешного входа."""
        self.ctx.user = user
        self.ctx.log(CAT_AUTH, "Жүйеге кірді", user.role_name)
        self.main = MainWindow(self.ctx)
        self.main.logout_requested.connect(self.show_login)
        self.main.resize(1560, 940)
        self.main.show()
        if self.login is not None:
            self.login.close()
            self.login.deleteLater()
            self.login = None


def create_splash() -> tuple[QFrame, QLabel, QProgressBar]:
    """Окно подготовки данных при первом запуске."""
    splash = QFrame()
    splash.setWindowFlags(Qt.WindowType.FramelessWindowHint)
    splash.setObjectName("card")
    splash.setFixedSize(420, 130)
    layout = QVBoxLayout(splash)
    title = QLabel(config.APP_NAME)
    title.setObjectName("h2")
    status = QLabel("Жүктелуде...")
    status.setObjectName("muted")
    bar = QProgressBar()
    bar.setRange(0, 100)
    layout.addWidget(title)
    layout.addWidget(status)
    layout.addWidget(bar)
    return splash, status, bar


def run() -> int:
    """Запустить приложение и вернуть код завершения."""
    load_dotenv(config.ENV_FILE)
    setup_logging()
    sys.excepthook = handle_exception
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    QLocale.setDefault(QLocale(QLocale.Language.Kazakh, QLocale.Country.Kazakhstan))
    load_theme(app)
    splash, status, bar = create_splash()
    splash.show()
    ctx = AppContext(get_db())
    controller = Controller(ctx)

    def on_ready(_result) -> None:
        splash.close()
        controller.show_login()

    def on_failed(message: str) -> None:
        splash.close()
        QMessageBox.critical(None, config.APP_NAME, f"Деректерді дайындау мүмкін болмады:\n{message}")
        app.quit()

    def on_progress(value: int, text: str) -> None:
        bar.setValue(value)
        status.setText(text)

    worker.run_async(prepare_data, on_ready, on_failed, on_progress)
    code = app.exec()
    worker.wait_all()
    return code
