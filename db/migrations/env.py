"""Alembic environment for SQLite (ADR-005 amended).

The database file comes from ``config.attributes["database_path"]`` (programmatic use) or the ``DATABASE_PATH``
setting (environment variable or local env file) for CLI use. Migrations run as the ADMIN role in ONE transaction
(``BEGIN IMMEDIATE``; SQLite supports transactional DDL), so a failed migration leaves no partial schema.
"""

from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path

from alembic import context

from posrecon.config import get_settings
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None  # schema is hand-written SQL (db/migrations/sql), not ORM metadata


def _database_path() -> Path:
    explicit = config.attributes.get("database_path")
    return Path(explicit) if explicit else get_settings().database_path


def run_migrations_online() -> None:
    engine = create_db_engine(_database_path(), DbRole.ADMIN)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError(
        "offline (--sql) mode is not supported: migrations execute reviewed SQL files"
    )
run_migrations_online()
