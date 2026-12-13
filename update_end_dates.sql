-- Обновление дат окончания акций и скидок для тестовых данных.
-- Все end_date → 2026-10-22 23:59:59.999
--
-- Формат в API:  2026-06-20T14:17:24.731Z  (ISO 8601, UTC в JSON)
-- Формат в БД:   TIMESTAMP WITHOUT TIME ZONE  (наивное время, без часового пояса)
--
-- Важно:
-- - НЕ используйте литералы с суффиксом Z и ::timestamptz — PostgreSQL
--   пересчитает время в timezone сессии psql, и значение может сдвинуться.
-- - TIMESTAMP '2026-10-22 23:59:59.999' пишется «как есть», как datetime.now()
--   в приложении. Это безопасно и совместимо с текущей схемой.
--
-- Запуск: psql -d <db_name> -f update_end_dates.sql

-- === 0. Предпросмотр (только чтение, можно выполнить отдельно) ===
-- SELECT 'campaigns' AS tbl, COUNT(*) AS rows,
--        MIN(end_date) AS min_end, MAX(end_date) AS max_end,
--        COUNT(*) FILTER (WHERE start_date >= end_date) AS bad_range
-- FROM campaigns
-- UNION ALL
-- SELECT 'discounts', COUNT(*), MIN(end_date), MAX(end_date),
--        COUNT(*) FILTER (WHERE start_date >= end_date)
-- FROM discounts;

BEGIN;

-- 1. Акции
UPDATE campaigns
SET end_date = TIMESTAMP '2026-10-22 23:59:59.999',
    updated_at = CURRENT_TIMESTAMP;

-- 2. Скидки (в т.ч. привязанные к акциям)
UPDATE discounts
SET end_date = TIMESTAMP '2026-10-22 23:59:59.999',
    updated_at = CURRENT_TIMESTAMP;

-- 3. Только строки с некорректным диапазоном: start_date >= end_date
UPDATE campaigns
SET start_date = end_date - INTERVAL '30 days',
    updated_at = CURRENT_TIMESTAMP
WHERE start_date >= end_date;

UPDATE discounts
SET start_date = end_date - INTERVAL '30 days',
    updated_at = CURRENT_TIMESTAMP
WHERE start_date >= end_date;

COMMIT;
-- Если что-то не так — до COMMIT можно выполнить: ROLLBACK;

-- === Проверка после COMMIT ===
-- SELECT id, name, start_date, end_date, is_active FROM campaigns ORDER BY id;
-- SELECT id, name, campaign_id, start_date, end_date, is_active FROM discounts ORDER BY id;
