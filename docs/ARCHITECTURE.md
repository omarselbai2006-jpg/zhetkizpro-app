# Архитектура ЖеткізПро

Приложение разделено на слои. Каждый слой обращается только к следующему, поэтому интерфейс не содержит SQL.

```mermaid
flowchart TD
    UI["UI: окна, страницы, виджеты (PySide6)"]
    CTX["AppContext: репозитории и текущий пользователь"]
    SRV["Services: цены, валидация, экспорт, маршруты"]
    DSS["Decision: AHP, TOPSIS, SAW, 2-opt"]
    AI["AI: признаки, обучение, прогноз, рекомендации"]
    REPO["Repositories: параметризованный SQL"]
    DB[("SQLite: data/zhetkizpro.db")]
    ML[("ml_models/*.joblib, metrics.json")]
    LLM["Claude API (необязательно)"]

    UI --> CTX
    UI --> SRV
    UI --> DSS
    UI --> AI
    CTX --> REPO
    SRV --> REPO
    DSS --> REPO
    DSS --> AI
    AI --> REPO
    AI --> ML
    AI -. "только при наличии ключа" .-> LLM
    REPO --> DB
```

Стрелка `DSS --> AI` показывает главную связь проекта: прогноз риска опоздания становится критерием TOPSIS.

## Навигация

```mermaid
flowchart LR
    L[LoginWindow] -->|logged_in| M[MainWindow]
    M --> S[QStackedWidget]
    S --> D[Dashboard]
    S --> O[Orders]
    O -->|«Жаңа»| A[AddOrderDialog]
    O -->|«Өңдеу» или двойной клик| E[EditOrderPage]
    E -->|«Жою»| C[ConfirmDeleteDialog]
    S --> R[Routes]
    S --> K[Couriers]
    S --> X[Expenses]
    S --> T[Decision]
    S --> I[AI]
    S --> P[Reports]
    S --> G[Settings]
```

Страница создаётся при первом открытии (`MainWindow.page`), поэтому вход выполняется быстро. Смена страницы — это
`QStackedWidget.setCurrentWidget`, а данные перечитываются в `Page.on_enter`.

## Модули

| Путь | Назначение |
|---|---|
| `main.py` | Точка входа |
| `app/bootstrap.py` | Логирование, `sys.excepthook`, тема, подготовка БД и моделей в потоке |
| `app/config.py` | Пути, цвета, статусы, все числовые константы |
| `app/context.py` | Контейнер зависимостей |
| `app/utils.py` | Форматирование чисел, дат, телефонов; календарные периоды |
| `app/models/` | Dataclass-сущности |
| `app/db/schema.sql` | DDL: таблицы, FK, CHECK, индексы |
| `app/db/connection.py` | Соединение на поток, транзакции, понятные ошибки целостности |
| `app/db/seed.py`, `simulation.py` | Демо-данные и формула исхода доставки |
| `app/db/repositories/` | Весь SQL приложения |
| `app/services/validation.py` | Валидаторы, возвращающие текст ошибки |
| `app/services/pricing_service.py` | Тариф, цена, срок |
| `app/services/route_service.py` | Показатели маршрута, применение оптимизации |
| `app/services/report_service.py`, `export_service.py` | Отчёты, Excel и PDF |
| `app/services/decision/` | Методы принятия решений |
| `app/services/ai/` | Модели ИИ и их проверка |
| `app/ui/widgets/` | Sidebar, KpiCard, DataTable, MapWidget, Toast, Timeline, Paginator, диаграммы |
| `app/ui/pages/`, `dialogs/` | Экраны и модальные окна |
| `app/ui/worker.py` | Запуск долгих операций в `QThread` |

## Решения, важные на защите

- **Таблица.** `DataTable` построена на `QTableView + QAbstractTableModel + QSortFilterProxyModel`. Отрисовка ячеек
  задаётся полем `Column.kind` в делегате, поэтому заказы, курьеры и расходы используют один код.
- **Потоки.** SQLite-соединение нельзя делить между потоками, поэтому `Database.connection` хранит его в `threading.local`.
- **Устойчивость.** Нет БД — создаётся и заполняется. Нет моделей — обучаются. Нет ключа API или сети — используется шаблон ML.
  Необработанная ошибка попадает в `sys.excepthook`, журнал и понятное окно.
- **Сигналы и слоты.** Страницы не знают о главном окне: они испускают `navigate_requested`, `toast_requested`, `data_changed`.
