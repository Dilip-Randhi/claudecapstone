"""Shared engine and read helpers for the API routes (read side: pooled READONLY engine).

The engines live on ``app.extensions`` and open on first use. The first parameter of the helpers is the Flask
``request`` proxy; it is kept so call sites read the same as before and is not otherwise used.
"""

from __future__ import annotations

import threading
from datetime import date as Date
from typing import Any

from flask import current_app
from sqlalchemy import Engine, text

from backend.api.util import as_dicts
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole

_LOCK = threading.Lock()


def engine_of(_request: object = None) -> Engine:
    ext = current_app.extensions
    if ext.get("engine") is None:
        with _LOCK:
            if ext.get("engine") is None:
                ext["engine"] = create_db_engine(ext["settings"].database_path, DbRole.API)
    return ext["engine"]  # type: ignore[no-any-return]


def reader_of(_request: object = None) -> Engine:
    """Pooled READONLY engine for GET endpoints: deferred BEGIN, so reads never queue behind the write lock."""
    ext = current_app.extensions
    if ext.get("reader") is None:
        with _LOCK:
            if ext.get("reader") is None:
                ext["reader"] = create_db_engine(
                    ext["settings"].database_path, DbRole.READONLY, pooled=True
                )
    return ext["reader"]  # type: ignore[no-any-return]


def rows_of(request: object, sql: str, **params: object) -> list[dict[str, Any]]:
    with reader_of(request).connect() as conn:
        return as_dicts(conn.execute(text(sql), params))


def one_of(request: object, sql: str, **params: object) -> dict[str, Any] | None:
    rows = rows_of(request, sql, **params)
    return rows[0] if rows else None


def latest_date_of(request: object) -> str:
    row = one_of(request, "SELECT max(business_date) AS d FROM recon_store_day_state")
    return str(row["d"]) if row and row["d"] else Date.today().isoformat()  # noqa: DTZ011  (display default only)
