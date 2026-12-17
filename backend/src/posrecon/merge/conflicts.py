"""Conflict detection and recording; never overwrite core rows (plan 9.2, ADR-003).

A conflict is the same identity with different content: either against a row already in core, or two
different versions of the same key inside one file. Both are written to ``core_key_conflict`` (entity
LINE / PAYMENT / TRAILER) by SQL in ``merge.sql``; the table's UNIQUE key makes recording idempotent, so a
replayed or re-sent conflicting file records nothing new and reports no affected store-day.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from sqlalchemy import Connection, text

ENTITIES: Final = ("LINE", "PAYMENT", "TRAILER")


def record_conflicts(
    conn: Connection,
    statements: Mapping[str, str],
    names: tuple[str, str],
    params: Mapping[str, object],
) -> set[tuple[str, str]]:
    """Run the intra-file and the against-core conflict statements; return NEWLY affected store-days."""
    affected: set[tuple[str, str]] = set()
    for name in names:
        affected.update(
            (str(r[0]), str(r[1])) for r in conn.execute(text(statements[name]), params)
        )
    return affected


def open_conflict_count(conn: Connection, *, store_id: str, business_date: str) -> int:
    """Number of OPEN conflicts for a store-day (used by tests; rule R08 reads the same table)."""
    row = conn.execute(
        text(
            "SELECT count(*) FROM core_key_conflict "
            "WHERE store_id = :s AND business_date = :d AND resolution = 'OPEN'"
        ),
        {"s": store_id, "d": business_date},
    )
    return int(row.scalar_one())
