"""Figure -> files -> lines lineage of a published version (plan 12.1, FR11, invariant I3).

``publish_figure_lineage`` rows are written with the version (``publish.insert_lineage``): one per contributing
source file with its till, line and payment counts and net contribution. The last hop, file -> line, is the
``source_file_id`` / ``source_line_no`` every core row carries. Lineage rows are append-only, so the lineage of a
superseded version stays exact (FR11 AC3).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection

from posrecon.publish.sqlfile import run


@dataclass(frozen=True, slots=True)
class LineageRow:
    file_id: int
    till_id: str
    line_rows: int
    payment_rows: int
    net_paise: int


@dataclass(frozen=True, slots=True)
class SourceLine:
    till_id: str
    txn_no: int
    line_no: int
    source_line_no: int
    line_amount_paise: int


def lineage_of(
    conn: Connection, store_id: str, business_date: str, version: int
) -> list[LineageRow]:
    """Contributing files of one version (any version, current or superseded)."""
    rows = run(conn, "lineage_of", {"store": store_id, "d": business_date, "version": version})
    return [
        LineageRow(
            int(r["file_id"]),
            str(r["till_id"]),
            int(r["line_rows"]),
            int(r["payment_rows"]),
            int(r["net_paise"]),
        )
        for r in rows
    ]


def lines_of_file(
    conn: Connection, store_id: str, business_date: str, file_id: int
) -> list[SourceLine]:
    """Core lines a file contributed, each resolved to (file, source line number)."""
    rows = run(conn, "lines_of_file", {"store": store_id, "d": business_date, "file_id": file_id})
    return [
        SourceLine(
            str(r["till_id"]),
            int(r["txn_no"]),
            int(r["line_no"]),
            int(r["source_line_no"]),
            int(r["line_amount_paise"]),
        )
        for r in rows
    ]
