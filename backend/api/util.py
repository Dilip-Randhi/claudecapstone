"""Shared helpers: paise formatting siblings, cursor paging, row mapping."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterable, Mapping
from typing import Any

from backend.api.problems import Problem
from posrecon.money import format_rupees


def money(row: Mapping[str, Any]) -> dict[str, Any]:
    """Copy ``row`` adding, for every ``x_paise`` int, the formatted sibling ``x`` (Indian grouping)."""
    out = dict(row)
    for key, value in row.items():
        if key.endswith("_paise") and isinstance(value, int) and not isinstance(value, bool):
            out[key[: -len("_paise")]] = format_rupees(value)
    return out


def encode_cursor(value: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode()


def decode_cursor(cursor: str | None) -> Any:
    if not cursor:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except (ValueError, TypeError):
        raise Problem(
            422, "validation", "invalid cursor", [{"field": "cursor", "message": "invalid"}]
        ) from None


def page(rows: list[dict[str, Any]], limit: int, key: str) -> dict[str, Any]:
    """``rows`` was fetched with limit + 1; build ``{items, next_cursor}`` using the last item's ``key``."""
    more = len(rows) > limit
    items = rows[:limit]
    return {
        "items": items,
        "next_cursor": encode_cursor(items[-1][key]) if more and items else None,
    }


def as_dicts(result: Iterable[Any]) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in result]
