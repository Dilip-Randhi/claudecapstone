"""Database initialisation: create the SQLite file and migrate it to Alembic ``head`` (plan T03)."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from posrecon.db.engine import create_db_engine, journal_mode
from posrecon.db.roles import DbRole

REPO_ROOT = Path(__file__).resolve().parents[4]


def alembic_config(database_path: Path, repo_root: Path = REPO_ROOT) -> Config:
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "db" / "migrations"))
    cfg.attributes["database_path"] = str(database_path)
    return cfg


def init_database(
    database_path: Path | str, *, revision: str = "head", busy_timeout_ms: int = 5000
) -> None:
    """Create the database if needed, switch it to WAL and apply migrations up to ``revision``."""
    path = Path(database_path)
    admin = create_db_engine(path, DbRole.ADMIN, busy_timeout_ms=busy_timeout_ms)
    try:
        if journal_mode(admin) != "wal":
            raise RuntimeError("could not enable WAL journal mode")
    finally:
        admin.dispose()
    command.upgrade(alembic_config(path), revision)


def downgrade_database(database_path: Path | str, *, revision: str = "base") -> None:
    command.downgrade(alembic_config(Path(database_path)), revision)
