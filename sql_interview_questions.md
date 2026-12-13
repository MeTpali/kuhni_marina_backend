# Задания по SQL с собеседования

Вопросы из переписки и конечные ответы с учётом уточнений. Включено также задание на безопасное построение SQL в FastAPI. Теоретические вопросы без написания запросов не включены.

## 1. Оптимизация поиска оплаченных заказов

### Вопрос

Оптимизировать запрос и объяснить изменения:

```sql
SELECT
    orders.id AS order_id,
    orders.order_number,
    orders.amount,
    orders.created_at,
    (SELECT users.full_name FROM users WHERE users.id = orders.user_id) AS user_name,
    (SELECT users.email FROM users WHERE users.id = orders.user_id) AS user_email
FROM orders
WHERE orders.status = 'paid'
  AND orders.user_id IN (
      SELECT users.id FROM users WHERE users.city = 'Москва'
  );
```

Схема таблиц:

```sql
CREATE TABLE users (
    id BIGINT PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(120) NOT NULL,
    city VARCHAR(80) NOT NULL
);

CREATE TABLE orders (
    id BIGINT PRIMARY KEY,
    user_id BIGINT REFERENCES users(id),
    order_number VARCHAR(32) NOT NULL,
    amount NUMERIC(10, 2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    created_at TIMESTAMP NOT NULL
);
```

### Конечный ответ

```sql
SELECT
    o.id AS order_id,
    o.order_number,
    o.amount,
    o.created_at,
    u.full_name AS user_name,
    u.email AS user_email
FROM orders AS o
JOIN users AS u ON u.id = o.user_id
WHERE o.status = 'paid'
  AND u.city = 'Москва';
```

Имя и email получаются одним соединением вместо двух коррелированных подзапросов. Результат эквивалентен исходному: `users.id` уникален, а заказы с `user_id IS NULL` исключаются в обоих вариантах. Сам по себе `IN` не обязательно медленный — PostgreSQL умеет оптимизировать такие конструкции.

Для этого запроса можно рассмотреть индексы:

```sql
CREATE INDEX idx_users_city ON users (city);

CREATE INDEX idx_orders_paid_user
    ON orders (user_id)
    WHERE status = 'paid';
```

`PRIMARY KEY` автоматически создаёт уникальный индекс, а внешний ключ `REFERENCES` не создаёт индекс на `orders.user_id`. Если нужны запросы по разным статусам, вместо частичного индекса можно рассмотреть `(user_id, status)`.

Полезность индексов и выигрыш от переписывания проверяются через `EXPLAIN (ANALYZE, BUFFERS)` на реальных данных; создание всех возможных индексов не требуется.

## 2. Статистика активных товаров по категориям

### Вопрос

Написать запрос, возвращающий название категории, количество активных товаров, минимальную, максимальную и среднюю цену. Категории без активных товаров не выводить.

Таблица `categories`:

| id | name |
| --- | --- |
| 1 | Электроника |
| 2 | Одежда |
| 3 | Книги |

Таблица `products`:

| id | category_id | title | price | is_active |
| --- | --- | --- | --- | --- |
| 1 | 1 | Смартфон | 50000 | true |
| 2 | 1 | Ноутбук | 90000 | true |
| 3 | 1 | Наушники | 5000 | false |
| 4 | 2 | Футболка | 1500 | true |
| 5 | 2 | Джинсы | 4000 | true |

Ожидаемый результат:

| category_name | active_products_count | min_price | max_price | avg_price |
| --- | --- | --- | --- | --- |
| Электроника | 2 | 50000 | 90000 | 70000.00 |
| Одежда | 2 | 1500 | 4000 | 2750.00 |

### Конечный ответ

```sql
SELECT
    c.name AS category_name,
    COUNT(*) AS active_products_count,
    MIN(p.price) AS min_price,
    MAX(p.price) AS max_price,
    ROUND(AVG(p.price)::numeric, 2) AS avg_price
FROM categories AS c
JOIN products AS p ON p.category_id = c.id
WHERE p.is_active = true
GROUP BY c.id, c.name
ORDER BY c.id;
```

`WHERE` оставляет активные товары, `GROUP BY` группирует их по категориям, агрегатные функции рассчитывают показатели. Благодаря `INNER JOIN` и фильтру категории без активных товаров не попадают в результат.

## 3. Исправление DDL каталога товаров

### Вопрос

Найти дефекты схемы, переписать DDL и объяснить изменения. Основная нагрузка — фильтрация по `category_id` и `is_active = true`, сортировка по `views_count DESC` либо `price ASC`, пагинация.

```sql
CREATE TABLE products (
    id VARCHAR(255) PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    price VARCHAR(50) NOT NULL,
    category_id VARCHAR(255) NOT NULL,
    is_active VARCHAR(10) DEFAULT 'true',
    views_count INT DEFAULT 0,
    created_at VARCHAR(100) NOT NULL
);
```

В ходе обсуждения объём конечного ответа был ограничен пятью изменениями:

1. `is_active` сделать логическим типом.
2. `price` сделать числовым типом с учётом правил округления.
3. `id` сделать UUID.
4. `created_at` сделать `TIMESTAMPTZ` с `CURRENT_TIMESTAMP`.
5. Добавить `NOT NULL` к `views_count`, поскольку `DEFAULT` не запрещает явный `NULL`.

### Конечный ответ

```sql
CREATE TABLE products (
    id UUID PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    price NUMERIC(12, 2) NOT NULL,
    category_id VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    views_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

UUID в этом варианте передаётся приложением. `NUMERIC(12,2)` обеспечивает числовую сортировку и точное хранение значений с двумя десятичными знаками; значения с большей дробной частью округляются при записи, поэтому правила округления между сервисами нужно согласовать. `TIMESTAMPTZ` хранит момент времени, а значение по умолчанию используется, если поле не передано.

Индексы и внешний ключ на категорию не входят в этот окончательный, сокращённый вариант по договорённости в переписке; исходную задачу оптимизации нагрузки он целиком не закрывает.

## 4. Безопасное построение SQL в эндпоинте FastAPI

### Вопрос

Проанализировать код: найти ошибки и уязвимости, предложить улучшения и написать исправленный вариант.

```python
@app.get("/api/catalog/search")
async def search_products(
    query: str,
    category: str = None,
    sort_by: str = "id",
    order: str = "asc",
    limit: int = 20,
):
    sql = f"SELECT id, title, price, category FROM products WHERE is_active = true"

    if query:
        sql += f" AND title ILIKE '%{query}%'"

    if category:
        sql += " AND category = '" + category + "'"

    sql += f" ORDER BY {sort_by} {order} LIMIT {limit}"

    async with db_pool.acquire() as conn:
        results = await conn.fetch(sql)
        return [dict(r) for r in results]
```

Конечное уточнение: исправить только следующие пять проблем, без дополнительного усложнения:

1. SQL-инъекции через `query` и `category`.
2. Неявный формат ответа.
3. Отсутствие проверки `sort_by` и `order`.
4. Несоответствие аннотации `category: str` значению `None`.
5. Отсутствие ограничений `limit`.

### Конечный ответ

```python
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel


class ProductResponse(BaseModel):
    id: UUID
    title: str
    price: Decimal
    category: str


@app.get("/api/catalog/search", response_model=list[ProductResponse])
async def search_products(
    query: str,
    category: str | None = None,
    sort_by: Literal["id", "title", "price", "category"] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
):
    sql = """
        SELECT id, title, price, category
        FROM products
        WHERE is_active = true
    """
    params = []

    if query:
        params.append(f"%{query}%")
        sql += f" AND title ILIKE ${len(params)}"

    if category:
        params.append(category)
        sql += f" AND category = ${len(params)}"

    # Допустимые значения проверяются FastAPI через Literal.
    sql += f" ORDER BY {sort_by} {order}"

    params.append(limit)
    sql += f" LIMIT ${len(params)}"

    async with db_pool.acquire() as conn:
        results = await conn.fetch(sql, *params)

    return [dict(row) for row in results]
```

`params` содержит пользовательские значения отдельно от SQL: `$1`, `$2` и т. д. обозначают параметры, а `*params` передаёт их драйверу. Имена колонок и направление сортировки ограничиваются через `Literal` при HTTP-вызове FastAPI.

Предполагается, что `app` и `db_pool` уже созданы, пул закрывается при остановке приложения, а таблица содержит `id UUID`, `price NUMERIC` и строковое поле `category`. При числовом ID в модели ответа нужен `int`. Это отдельная учебная схема, не таблица с `category_id` из задания № 3.

Использование `db_pool.acquire()` корректно: соединение возвращается в пул при выходе из блока, включая исключения. Глобальный пул допустим; `Depends` здесь не является обязательным исправлением.
