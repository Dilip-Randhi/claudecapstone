"""Shared engine and read helpers for the API routers (read side: pooled READONLY engine)."""

from __future__ import annotations

from datetime import date as Date
from typing import Any

from fastapi import Request
from sqlalchemy import Engine, text

from backend.api.util import as_dicts
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole


def engine_of(request: Request) -> Engine:
    state = request.app.state
    if state.engine is None:
        state.engine = create_db_engine(state.settings.database_path, DbRole.API)
    return state.engine  # type: ignore[no-any-return]


def reader_of(request: Request) -> Engine:
    """Pooled READONLY engine for GET endpoints: deferred BEGIN, so reads never queue behind the write lock."""
    state = request.app.state
    if state.reader is None:
        state.reader = create_db_engine(state.settings.database_path, DbRole.READONLY, pooled=True)
    return state.reader  # type: ignore[no-any-return]


def rows_of(request: Request, sql: str, **params: object) -> list[dict[str, Any]]:
    with reader_of(request).connect() as conn:
        return as_dicts(conn.execute(text(sql), params))


def one_of(request: Request, sql: str, **params: object) -> dict[str, Any] | None:
    rows = rows_of(request, sql, **params)
    return rows[0] if rows else None


def latest_date_of(request: Request) -> str:
    row = one_of(request, "SELECT max(business_date) AS d FROM recon_store_day_state")
    return str(row["d"]) if row and row["d"] else Date.today().isoformat()  # noqa: DTZ011  (display default only)
