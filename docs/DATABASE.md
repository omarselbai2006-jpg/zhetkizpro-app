# База данных ЖеткізПро

SQLite, файл `data/zhetkizpro.db`, схема в `app/db/schema.sql`. Схема приведена к 3НФ: названия городов, ролей, категорий,
тарифов и параметры транспорта хранятся в справочниках, а в рабочих таблицах остаются только внешние ключи.

```mermaid
erDiagram
    roles ||--o{ users : role_id
    cities ||--o{ city_distances : "city_from, city_to"
    cities ||--o{ couriers : city_id
    vehicles ||--o{ couriers : vehicle_id
    cities ||--o{ orders : "city_from, city_to"
    couriers ||--o{ orders : courier_id
    tariffs ||--o{ orders : tariff_id
    orders ||--o{ order_status_history : order_id
    couriers ||--o{ routes : courier_id
    routes ||--o{ route_stops : route_id
    cities ||--o{ route_stops : city_id
    expense_categories ||--o{ expenses : category_id
    vehicles ||--o{ expenses : vehicle_id
    couriers ||--o{ expenses : courier_id
    orders ||--o{ decision_sessions : order_id
    decision_sessions ||--o{ decision_results : session_id
    orders ||--o{ ai_predictions : order_id
```

## Таблицы

| Таблица | Назначение | Важные ограничения |
|---|---|---|
| `roles` | Роли | `name UNIQUE` |
| `users` | Учётные записи; пароль хранится как PBKDF2-хеш и соль | `login UNIQUE`, `is_active IN (0,1)` |
| `cities` | Города и координаты | `lat`, `lon` в границах РК |
| `city_distances` | Расстояния между парами городов | `city_from < city_to`, поэтому пара хранится один раз |
| `vehicles` | Транспорт | `plate_number UNIQUE`, `capacity_kg > 0` |
| `couriers` | Курьеры | `status IN (...)`, `rating BETWEEN 0 AND 5` |
| `tariffs` | Ставки доставки | неотрицательные цены |
| `orders` | Заказы | `weight_kg BETWEEN 0.1 AND 1000`, `city_from <> city_to`, `status IN (...)` |
| `order_status_history` | История статусов | каскадное удаление вместе с заказом |
| `routes`, `route_stops` | Маршруты и остановки | `UNIQUE(route_id, stop_order)` |
| `expense_categories`, `expenses` | Расходы | `amount > 0`, `status IN (...)` |
| `decision_sessions`, `decision_results` | Сохранённые расчёты AHP/TOPSIS | каскадное удаление результатов |
| `ai_predictions` | Журнал прогнозов ИИ | вероятность и уверенность в [0; 1] |

При удалении курьера его заказы сохраняются (`ON DELETE SET NULL`). Город или тариф, на который есть ссылки, удалить нельзя
(`ON DELETE RESTRICT`). `PRAGMA foreign_keys = ON` включается для каждого соединения.

## Индексы

Индексы созданы для внешних ключей и частых фильтров: `orders(status)`, `orders(created_at)`, `orders(courier_id)`,
`expenses(expense_date)` и других.

## Примеры запросов

Поиск заказов (значения передаются параметрами, поэтому SQL-инъекция невозможна):

```sql
SELECT o.*, cf.name AS city_from_name, ct.name AS city_to_name
FROM orders o
JOIN cities cf ON cf.id = o.city_from
JOIN cities ct ON ct.id = o.city_to
WHERE (kz_lower(o.client_name) LIKE :text OR kz_lower(o.code) LIKE :text)
  AND o.status = :status
  AND date(o.created_at) BETWEEN :dfrom AND :dto
ORDER BY o.id DESC LIMIT :limit OFFSET :offset;
```

`kz_lower` — пользовательская функция Python. Встроенный `LIKE` не учитывает регистр только для латиницы, а нам нужен поиск
по казахским буквам.

KPI «Уақытында жеткізу»:

```sql
SELECT COUNT(*) AS n, SUM(date(delivered_at) <= planned_date) AS ok
FROM orders
WHERE status = 'Жеткізілді' AND date(delivered_at) >= ? AND date(delivered_at) < ?;
```

Самые затратные направления:

```sql
SELECT a.name, b.name, SUM(r.fuel_cost + r.road_fee) AS cost
FROM routes r
JOIN route_stops s1 ON s1.route_id = r.id AND s1.stop_order = 1
JOIN route_stops s2 ON s2.route_id = r.id
     AND s2.stop_order = (SELECT MAX(stop_order) FROM route_stops WHERE route_id = r.id)
JOIN cities a ON a.id = s1.city_id
JOIN cities b ON b.id = s2.city_id
GROUP BY s1.city_id, s2.city_id
ORDER BY cost DESC LIMIT 5;
```

## Транзакции

`Database.transaction()` — контекстный менеджер: `commit` при успехе, `rollback` при ошибке. Создание заказа и запись первой
строки истории выполняются в одной транзакции. Смена статуса пишет запись в `order_status_history` в той же транзакции.
