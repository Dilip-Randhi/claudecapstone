"""Staging and merge of one parsed file into core (plan 9.1, 9.2, Appendix B).

T03 scope: the SQL translation (``merge.sql``) and this loader/runner for the ``txn_line`` entity, validated by
the database integration tests (replay, conflicts, idempotency). The parser (T06), file registry (T07) and the
payment/trailer variants plus production wiring (T08) build on it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, text

from posrecon.db.timeutil import to_db_ts

MERGE_SQL = Path(__file__).with_name("merge.sql")

STG_LINE_DDL = """
CREATE TEMP TABLE IF NOT EXISTS stg_line (
    store_id TEXT NOT NULL, till_id TEXT NOT NULL, business_date TEXT NOT NULL,
    txn_no INTEGER NOT NULL, line_no INTEGER NOT NULL, txn_ts TEXT NOT NULL, txn_type TEXT NOT NULL,
    sku TEXT NOT NULL, qty INTEGER NOT NULL, unit_price_paise INTEGER NOT NULL,
    discount_paise INTEGER NOT NULL, line_amount_paise INTEGER NOT NULL, content_hash TEXT NOT NULL,
    source_line_no INTEGER NOT NULL
)
"""
STG_LINE_COLUMNS = [
    "store_id",
    "till_id",
    "business_date",
    "txn_no",
    "line_no",
    "txn_ts",
    "txn_type",
    "sku",
    "qty",
    "unit_price_paise",
    "discount_paise",
    "line_amount_paise",
    "content_hash",
    "source_line_no",
]


def load_statements() -> dict[str, str]:
    """Named statements from merge.sql, keyed by their ``-- name:`` label."""
    out: dict[str, str] = {}
    parts = re.split(r"^-- name: (\w+)\s*$", MERGE_SQL.read_text(encoding="utf-8"), flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        out[name] = body.strip().rstrip(";")
    return out


def stage_lines(conn: Connection, rows: Iterable[Mapping[str, Any]]) -> None:
    """Replace the session temp table ``stg_line`` with ``rows`` (already CRC- and row-validated)."""
    conn.exec_driver_sql(STG_LINE_DDL)
    conn.exec_driver_sql("DELETE FROM stg_line")
    cols = ", ".join(STG_LINE_COLUMNS)
    marks = ", ".join(f":{c}" for c in STG_LINE_COLUMNS)
    data = [{c: r[c] for c in STG_LINE_COLUMNS} for r in rows]
    if data:
        conn.execute(text(f"INSERT INTO stg_line ({cols}) VALUES ({marks})"), data)  # nosec B608 - names are constants; values bound


def merge_lines(
    conn: Connection, *, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    """Merge staged lines into ``core_txn_line``; return the affected (store_id, business_date) set.

    Must run inside one transaction (``posrecon.db.transaction``). An empty result means the file changed
    nothing, so no store-day is re-evaluated (idempotent replay, plan 9.2/9.3).
    """
    stmts = load_statements()
    params = {"file_id": file_id, "run_id": run_id, "now": to_db_ts(now)}
    affected: set[tuple[str, str]] = set()
    for name in ("intra_file_conflicts", "existing_conflicts", "new_lines"):
        affected.update((str(r[0]), str(r[1])) for r in conn.execute(text(stmts[name]), params))
    return affected
