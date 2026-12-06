-- ЖеткізПро: схема базы данных (3НФ).
-- Справочники вынесены в отдельные таблицы, связи заданы внешними ключами,
-- допустимые значения контролируются CHECK-ограничениями.

CREATE TABLE IF NOT EXISTS roles (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    login         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    email         TEXT,
    role_id       INTEGER NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Коды восстановления пароля: хранится только хеш кода и срок действия.
CREATE TABLE IF NOT EXISTS password_resets (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash  TEXT NOT NULL,
    salt       TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    used       INTEGER NOT NULL DEFAULT 0 CHECK (used IN (0, 1)),
    created_at TEXT NOT NULL
);

-- Журнал действий пользователей (история операций).
CREATE TABLE IF NOT EXISTS action_log (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor      TEXT NOT NULL,
    category   TEXT NOT NULL,
    action     TEXT NOT NULL,
    details    TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cities (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    lat    REAL NOT NULL CHECK (lat BETWEEN 40 AND 56),
    lon    REAL NOT NULL CHECK (lon BETWEEN 46 AND 88),
    region TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS city_distances (
    city_from   INTEGER NOT NULL REFERENCES cities(id) ON DELETE CASCADE,
    city_to     INTEGER NOT NULL REFERENCES cities(id) ON DELETE CASCADE,
    distance_km REAL NOT NULL CHECK (distance_km > 0),
    PRIMARY KEY (city_from, city_to),
    CHECK (city_from < city_to)  -- каждая пара хранится один раз
);

CREATE TABLE IF NOT EXISTS vehicles (
    id               INTEGER PRIMARY KEY,
    model            TEXT NOT NULL,
    plate_number     TEXT NOT NULL UNIQUE,
    capacity_kg      REAL NOT NULL CHECK (capacity_kg > 0),
    fuel_l_per_100km REAL NOT NULL CHECK (fuel_l_per_100km > 0)
);

CREATE TABLE IF NOT EXISTS couriers (
    id               INTEGER PRIMARY KEY,
    full_name        TEXT NOT NULL,
    phone            TEXT NOT NULL,
    city_id          INTEGER NOT NULL REFERENCES cities(id) ON DELETE RESTRICT,
    vehicle_id       INTEGER REFERENCES vehicles(id) ON DELETE SET NULL,
    license_category TEXT NOT NULL,
    hired_at         TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'Бос'
                     CHECK (status IN ('Бос', 'Жолда', 'Демалыста', 'Жөндеуде')),
    rating           REAL NOT NULL DEFAULT 5.0 CHECK (rating BETWEEN 0 AND 5)
);

CREATE TABLE IF NOT EXISTS tariffs (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    base_price   REAL NOT NULL CHECK (base_price >= 0),
    price_per_km REAL NOT NULL CHECK (price_per_km >= 0),
    price_per_kg REAL NOT NULL CHECK (price_per_kg >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE,
    client_name    TEXT NOT NULL,
    phone          TEXT NOT NULL,
    city_from      INTEGER NOT NULL REFERENCES cities(id) ON DELETE RESTRICT,
    city_to        INTEGER NOT NULL REFERENCES cities(id) ON DELETE RESTRICT,
    address        TEXT NOT NULL,
    weight_kg      REAL NOT NULL CHECK (weight_kg BETWEEN 0.1 AND 1000),
    price          REAL NOT NULL CHECK (price >= 0),
    courier_id     INTEGER REFERENCES couriers(id) ON DELETE SET NULL,
    tariff_id      INTEGER NOT NULL REFERENCES tariffs(id) ON DELETE RESTRICT,
    status         TEXT NOT NULL DEFAULT 'Жаңа'
                   CHECK (status IN ('Жаңа', 'Жолда', 'Жеткізілді', 'Кешіктірілді', 'Бас тартылды')),
    payment_method TEXT NOT NULL,
    note           TEXT NOT NULL DEFAULT '',
    planned_date   TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    delivered_at   TEXT,
    CHECK (city_from <> city_to)
);

CREATE TABLE IF NOT EXISTS order_status_history (
    id         INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    status     TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    comment    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS routes (
    id           INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,
    courier_id   INTEGER REFERENCES couriers(id) ON DELETE SET NULL,
    status       TEXT NOT NULL DEFAULT 'Жаңа'
                 CHECK (status IN ('Жаңа', 'Жолда', 'Кешіктірілді', 'Аяқталды')),
    distance_km  REAL NOT NULL DEFAULT 0 CHECK (distance_km >= 0),
    duration_min REAL NOT NULL DEFAULT 0 CHECK (duration_min >= 0),
    fuel_liters  REAL NOT NULL DEFAULT 0 CHECK (fuel_liters >= 0),
    fuel_cost    REAL NOT NULL DEFAULT 0 CHECK (fuel_cost >= 0),
    road_fee     REAL NOT NULL DEFAULT 0 CHECK (road_fee >= 0),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS route_stops (
    id           INTEGER PRIMARY KEY,
    route_id     INTEGER NOT NULL REFERENCES routes(id) ON DELETE CASCADE,
    stop_order   INTEGER NOT NULL CHECK (stop_order >= 1),
    city_id      INTEGER NOT NULL REFERENCES cities(id) ON DELETE RESTRICT,
    title        TEXT NOT NULL,
    address      TEXT NOT NULL DEFAULT '',
    orders_count INTEGER NOT NULL DEFAULT 0 CHECK (orders_count >= 0),
    note         TEXT NOT NULL DEFAULT '',
    planned_time TEXT NOT NULL DEFAULT '',
    is_passed    INTEGER NOT NULL DEFAULT 0 CHECK (is_passed IN (0, 1)),
    UNIQUE (route_id, stop_order)
);

CREATE TABLE IF NOT EXISTS expense_categories (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,
    expense_date TEXT NOT NULL,
    category_id  INTEGER NOT NULL REFERENCES expense_categories(id) ON DELETE RESTRICT,
    vehicle_id   INTEGER REFERENCES vehicles(id) ON DELETE SET NULL,
    courier_id   INTEGER REFERENCES couriers(id) ON DELETE SET NULL,
    amount       REAL NOT NULL CHECK (amount > 0),
    status       TEXT NOT NULL DEFAULT 'Күтуде' CHECK (status IN ('Төленді', 'Күтуде')),
    note         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS decision_sessions (
    id           INTEGER PRIMARY KEY,
    task_type    TEXT NOT NULL CHECK (task_type IN ('courier', 'route')),
    title        TEXT NOT NULL,
    order_id     INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    criteria     TEXT NOT NULL,
    weights      TEXT NOT NULL,
    cr           REAL NOT NULL,
    winner       TEXT NOT NULL,
    winner_score REAL NOT NULL,
    created_by   TEXT NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_results (
    id           INTEGER PRIMARY KEY,
    session_id   INTEGER NOT NULL REFERENCES decision_sessions(id) ON DELETE CASCADE,
    alternative  TEXT NOT NULL,
    topsis_score REAL NOT NULL,
    saw_score    REAL NOT NULL,
    rank         INTEGER NOT NULL CHECK (rank >= 1)
);

CREATE TABLE IF NOT EXISTS ai_predictions (
    id               INTEGER PRIMARY KEY,
    order_id         INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    input_data       TEXT NOT NULL,
    predicted_hours  REAL NOT NULL,
    late_probability REAL NOT NULL CHECK (late_probability BETWEEN 0 AND 1),
    risk_level       TEXT NOT NULL CHECK (risk_level IN ('Төмен', 'Орташа', 'Жоғары')),
    confidence       REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    created_at       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_role          ON users(role_id);
CREATE INDEX IF NOT EXISTS idx_couriers_city       ON couriers(city_id);
CREATE INDEX IF NOT EXISTS idx_couriers_status     ON couriers(status);
CREATE INDEX IF NOT EXISTS idx_orders_status       ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_courier      ON orders(courier_id);
CREATE INDEX IF NOT EXISTS idx_orders_created      ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_city_from    ON orders(city_from);
CREATE INDEX IF NOT EXISTS idx_orders_city_to      ON orders(city_to);
CREATE INDEX IF NOT EXISTS idx_history_order       ON order_status_history(order_id);
CREATE INDEX IF NOT EXISTS idx_routes_courier      ON routes(courier_id);
CREATE INDEX IF NOT EXISTS idx_stops_route         ON route_stops(route_id);
CREATE INDEX IF NOT EXISTS idx_expenses_date       ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS idx_expenses_category   ON expenses(category_id);
CREATE INDEX IF NOT EXISTS idx_results_session     ON decision_results(session_id);
CREATE INDEX IF NOT EXISTS idx_predictions_order   ON ai_predictions(order_id);
CREATE INDEX IF NOT EXISTS idx_resets_user         ON password_resets(user_id);
CREATE INDEX IF NOT EXISTS idx_action_log_created  ON action_log(created_at);
CREATE INDEX IF NOT EXISTS idx_action_log_user     ON action_log(user_id);
-- Индекс по users(email) создаётся в Database.migrate(): в старых БД столбца ещё нет.
