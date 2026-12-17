"""Loader for the named statements of ``publish.sql`` (SQL stays in .sql files, parameterised only)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, text

PUBLISH_SQL = Path(__file__).with_name("publish.sql")


@cache
def statements() -> dict[str, str]:
    parts = re.split(r"^-- name: (\w+)\s*$", PUBLISH_SQL.read_text(encoding="utf-8"), flags=re.M)
    return {n: b.strip().rstrip(";") for n, b in zip(parts[1::2], parts[2::2], strict=True)}


def run(conn: Connection, name: str, params: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Execute the named statement; SELECT rows come back as dicts (empty list for writes)."""
    result = conn.execute(text(statements()[name]), dict(params))
    return [dict(r._mapping) for r in result] if result.returns_rows else []


def scalar(conn: Connection, name: str, params: Mapping[str, Any]) -> Any:
    return conn.execute(text(statements()[name]), dict(params)).scalar()
