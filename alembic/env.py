from logging.config import fileConfig

from sqlalchemy import engine_from_config, text
from sqlalchemy import pool

from alembic import context

from core.models.base import Base
from core.config import settings

# Import all models to ensure they are registered with the metadata
from core.models.users import User
from core.models.text import Text
from core.models.temp_codes import TempCode
from core.models import guest_sessions  # noqa: F401 — регистрация GuestSession в metadata
from core.models import guest_session_favorites  # noqa: F401 — GuestSessionFavorite

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Используем DATABASE_URL из настроек, если он не указан в alembic.ini
# Конвертируем async URL в sync URL для alembic (alembic работает синхронно)
database_url = config.get_main_option("sqlalchemy.url")
if not database_url or database_url.strip() == "" or "neon.tech" in database_url:
    # Преобразуем postgresql+asyncpg:// в postgresql:// для alembic
    # Alembic использует синхронный драйвер, поэтому нужен postgresql:// вместо postgresql+asyncpg://
    db_url = settings.DATABASE_URL
    if "postgresql+asyncpg://" in db_url:
        db_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    config.set_main_option("sqlalchemy.url", db_url)

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    """Preserve retired portfolio tables until their data is explicitly migrated."""
    if type_ == "table" and name in {"projects", "project_images", "project_products"}:
        return False
    return True

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema="hash_clash",
        include_schemas=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    # Устанавливаем search_path для схемы hash_clash
    connection.execute(text("SET search_path TO hash_clash, public"))
    context.configure(
        connection=connection, 
        target_metadata=target_metadata,
        include_object=include_object,
        version_table_schema="hash_clash",
        include_schemas=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    configuration = config.get_section(config.config_ini_section)
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )

    with connectable.connect() as connection:
        # Устанавливаем search_path для схемы hash_clash
        connection.execute(text("SET search_path TO hash_clash, public"))
        connection.commit()
        do_run_migrations(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
