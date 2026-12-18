"""SQLite engine factory and explicit transaction handling (ADR-005 amended; plan 9.3, 9.6).

Design
------
* One SQLite file, WAL journal mode: many concurrent readers (API, UI) while the pipeline writes.
* ``foreign_keys=ON`` and ``busy_timeout`` on EVERY connection; ``synchronous=NORMAL`` (durable in WAL).
* Transactions are explicit. The driver runs in autocommit (``isolation_level=None``) and SQLAlchemy emits
  ``BEGIN IMMEDIATE`` for writer roles, so a writer takes the database write lock up front: concurrent writers
  queue (up to the busy timeout) instead of failing mid-transaction with a lock upgrade error. This replaces
  PostgreSQL advisory locks: writes are serialised database-wide, which is stricter than per store-day.
* Read-only role: opened ``mode=ro`` with ``query_only`` and a deferred ``BEGIN``.
* Per-role least privilege through the SQLite authorizer (``posrecon.db.roles``).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool, QueuePool

from posrecon.db.roles import DbRole, make_authorizer

MIN_SQLITE_VERSION = (3, 35, 0)  # RETURNING, generated columns, ON CONFLICT ... DO NOTHING


class DatabaseBusyError(RuntimeError):
    """The database stayed locked longer than the configured busy timeout."""


def _require_sqlite() -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
        needed = ".".join(map(str, MIN_SQLITE_VERSION))
        raise RuntimeError(f"SQLite >= {needed} required (found {sqlite3.sqlite_version})")


def _uri(path: Path, role: DbRole) -> str:
    mode = {DbRole.ADMIN: "rwc", DbRole.READONLY: "ro"}.get(role, "rw")
    return f"{path.resolve().as_uri()}?mode={mode}"


def _configure(conn: sqlite3.Connection, role: DbRole, busy_timeout_ms: int) -> None:
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    if role is DbRole.READONLY:
        conn.execute("PRAGMA query_only=ON")
    else:
        if role is DbRole.ADMIN:
            conn.execute("PRAGMA journal_mode=WAL")  # persistent: stored in the database file
        conn.execute("PRAGMA synchronous=NORMAL")
    conn.set_authorizer(make_authorizer(role))  # last, so the setup pragmas above are not filtered


def create_db_engine(
    database_path: Path | str,
    role: DbRole,
    *,
    busy_timeout_ms: int = 5000,
    echo: bool = False,
    pooled: bool = False,
) -> Engine:
    """Create an engine for ``role``. ADMIN creates the file if missing; other roles need it to exist."""
    _require_sqlite()
    path = Path(database_path)
    if role is DbRole.ADMIN:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.exists():
        raise FileNotFoundError(f"database not found: {path} (run `make db-init`)")

    def creator() -> sqlite3.Connection:
        conn = sqlite3.connect(
            _uri(path, role),
            uri=True,
            timeout=busy_timeout_ms / 1000,
            isolation_level=None,  # autocommit at driver level; we issue BEGIN ourselves
            check_same_thread=False,
        )
        _configure(conn, role, busy_timeout_ms)
        return conn

    # pooled (read-heavy API only): a connect plus its PRAGMAs and authorizer cost ~5 ms, so reuse connections
    pool: dict[str, Any] = (
        {"poolclass": QueuePool, "pool_size": 8, "max_overflow": 24}
        if pooled
        else {"poolclass": NullPool}
    )
    engine = create_engine("sqlite://", creator=creator, echo=echo, **pool)
    begin_sql = "BEGIN" if role is DbRole.READONLY else "BEGIN IMMEDIATE"

    @event.listens_for(engine, "begin")
    def _begin(conn: Connection) -> None:
        conn.exec_driver_sql(begin_sql)

    return engine


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """Run a unit of work in ONE transaction: commit on success, roll back on any exception.

    For writer roles this is ``BEGIN IMMEDIATE`` (serialised writes). Lock timeouts raise ``DatabaseBusyError``.
    """
    try:
        with engine.begin() as conn:
            yield conn
    except OperationalError as exc:
        text = str(exc.orig).lower()
        if "locked" in text or "busy" in text:
            raise DatabaseBusyError(str(exc.orig)) from exc
        raise


def journal_mode(engine: Engine) -> str:
    with engine.connect() as conn:
        return str(conn.exec_driver_sql("PRAGMA journal_mode").scalar_one()).lower()
