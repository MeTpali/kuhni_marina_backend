-- Добавление типов фейковых скидок FAKE_FIXED / FAKE_PERCENTAGE.
-- Запуск: psql -d <db_name> -f alter_discounts_add_fake_types.sql
--
-- Важно: enum лежит в схеме kuhni_marina (как у приложения).

SET search_path TO kuhni_marina, public;

DO $$ BEGIN
    ALTER TYPE kuhni_marina.discount_type ADD VALUE 'FAKE_PERCENTAGE';
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TYPE kuhni_marina.discount_type ADD VALUE 'FAKE_FIXED';
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Проверка:
-- SELECT enumlabel FROM pg_enum e
-- JOIN pg_type t ON e.enumtypid = t.oid
-- JOIN pg_namespace n ON t.typnamespace = n.oid
-- WHERE t.typname = 'discount_type' AND n.nspname = 'kuhni_marina'
-- ORDER BY e.enumsortorder;
