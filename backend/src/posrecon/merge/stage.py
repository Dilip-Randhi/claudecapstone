"""Staging and merge of one parsed file into core (plan 9.1, 9.2, Appendix B).

Per file, inside ONE transaction: stage the valid rows of each entity in a session TEMP table, record conflicts
(intra-file, then against core), then insert only genuinely NEW keys. SAME rows are a no-op. Core rows are never
updated (ADR-003). ``merge_file`` returns the affected store-days: those with a NEW row or a new conflict.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, text

from posrecon.db.timeutil import to_db_ts
from posrecon.ingest.model import FileStatus, ParseResult
from posrecon.merge.conflicts import record_conflicts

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


STG_PAYMENT_DDL = """
CREATE TEMP TABLE IF NOT EXISTS stg_payment (
    store_id TEXT NOT NULL, till_id TEXT NOT NULL, business_date TEXT NOT NULL,
    txn_no INTEGER NOT NULL, tender_seq INTEGER NOT NULL, tender_type TEXT NOT NULL,
    amount_paise INTEGER NOT NULL, content_hash TEXT NOT NULL, source_line_no INTEGER NOT NULL
)
"""
STG_PAYMENT_COLUMNS = [
    "store_id",
    "till_id",
    "business_date",
    "txn_no",
    "tender_seq",
    "tender_type",
    "amount_paise",
    "content_hash",
    "source_line_no",
]

STG_TRAILER_DDL = """
CREATE TEMP TABLE IF NOT EXISTS stg_trailer (
    store_id TEXT NOT NULL, till_id TEXT NOT NULL, business_date TEXT NOT NULL,
    record_count INTEGER NOT NULL, txn_count INTEGER NOT NULL, line_count INTEGER NOT NULL,
    sales_paise INTEGER NOT NULL, returns_paise INTEGER NOT NULL, discount_paise INTEGER NOT NULL,
    net_sales_paise INTEGER NOT NULL, cash_paise INTEGER NOT NULL, card_paise INTEGER NOT NULL,
    upi_paise INTEGER NOT NULL, content_hash TEXT NOT NULL, source_line_no INTEGER NOT NULL
)
"""
STG_TRAILER_COLUMNS = [
    "store_id",
    "till_id",
    "business_date",
    "record_count",
    "txn_count",
    "line_count",
    "sales_paise",
    "returns_paise",
    "discount_paise",
    "net_sales_paise",
    "cash_paise",
    "card_paise",
    "upi_paise",
    "content_hash",
    "source_line_no",
]


@dataclasses.dataclass(frozen=True)
class EntityMerge:
    """How one entity is staged and merged: temp table, its columns and the named merge statements."""

    table: str
    ddl: str
    columns: list[str]
    conflict_statements: tuple[str, str]
    insert_statement: str


LINE = EntityMerge(
    "stg_line",
    STG_LINE_DDL,
    STG_LINE_COLUMNS,
    ("intra_file_conflicts", "existing_conflicts"),
    "new_lines",
)
PAYMENT = EntityMerge(
    "stg_payment",
    STG_PAYMENT_DDL,
    STG_PAYMENT_COLUMNS,
    ("intra_file_conflicts_payment", "existing_conflicts_payment"),
    "new_payments",
)
TRAILER = EntityMerge(
    "stg_trailer",
    STG_TRAILER_DDL,
    STG_TRAILER_COLUMNS,
    ("intra_file_conflicts_trailer", "existing_conflicts_trailer"),
    "new_trailers",
)


def load_statements() -> dict[str, str]:
    """Named statements from merge.sql, keyed by their ``-- name:`` label."""
    out: dict[str, str] = {}
    parts = re.split(r"^-- name: (\w+)\s*$", MERGE_SQL.read_text(encoding="utf-8"), flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        out[name] = body.strip().rstrip(";")
    return out


def _stage(conn: Connection, spec: EntityMerge, rows: Iterable[Mapping[str, Any]]) -> None:
    """Replace the session temp table of ``spec`` with ``rows`` (already CRC- and row-validated)."""
    conn.exec_driver_sql(spec.ddl)
    conn.exec_driver_sql(f"DELETE FROM {spec.table}")  # nosec B608 - constant name
    cols = ", ".join(spec.columns)
    marks = ", ".join(f":{c}" for c in spec.columns)
    data = [{c: r[c] for c in spec.columns} for r in rows]
    if data:
        conn.execute(text(f"INSERT INTO {spec.table} ({cols}) VALUES ({marks})"), data)  # nosec B608 - names are constants; values bound


def _merge(
    conn: Connection, spec: EntityMerge, *, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    stmts = load_statements()
    params = {"file_id": file_id, "run_id": run_id, "now": to_db_ts(now)}
    affected = record_conflicts(conn, stmts, spec.conflict_statements, params)
    affected.update(
        (str(r[0]), str(r[1])) for r in conn.execute(text(stmts[spec.insert_statement]), params)
    )
    return affected


def stage_lines(conn: Connection, rows: Iterable[Mapping[str, Any]]) -> None:
    _stage(conn, LINE, rows)


def stage_payments(conn: Connection, rows: Iterable[Mapping[str, Any]]) -> None:
    _stage(conn, PAYMENT, rows)


def stage_trailers(conn: Connection, rows: Iterable[Mapping[str, Any]]) -> None:
    _stage(conn, TRAILER, rows)


def merge_lines(
    conn: Connection, *, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    """Merge staged lines into ``core_txn_line``; return the affected (store_id, business_date) set.

    Must run inside one transaction (``posrecon.db.transaction``). An empty result means the file changed
    nothing, so no store-day is re-evaluated (idempotent replay, plan 9.2/9.3).
    """
    return _merge(conn, LINE, file_id=file_id, run_id=run_id, now=now)


def merge_payments(
    conn: Connection, *, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    return _merge(conn, PAYMENT, file_id=file_id, run_id=run_id, now=now)


def merge_trailers(
    conn: Connection, *, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    return _merge(conn, TRAILER, file_id=file_id, run_id=run_id, now=now)


def merge_file(
    conn: Connection, parsed: ParseResult, file_id: int, run_id: int, now: datetime
) -> set[tuple[str, str]]:
    """Stage and merge every valid row of a parsed, non-rejected file; return affected store-days.

    Valid rows of a PARSED_INCOMPLETE file load too (ADR-009). A REJECTED file loads nothing: calling this with
    one is a programming error. Runs in the caller's transaction (one transaction per file).
    """
    if parsed.status is FileStatus.REJECTED:
        raise ValueError("a REJECTED file must never be merged")
    stage_lines(conn, [dataclasses.asdict(r) for r in parsed.lines])
    stage_payments(conn, [dataclasses.asdict(r) for r in parsed.payments])
    stage_trailers(conn, [dataclasses.asdict(parsed.trailer)] if parsed.trailer else [])
    affected = merge_lines(conn, file_id=file_id, run_id=run_id, now=now)
    affected |= merge_payments(conn, file_id=file_id, run_id=run_id, now=now)
    affected |= merge_trailers(conn, file_id=file_id, run_id=run_id, now=now)
    return affected
