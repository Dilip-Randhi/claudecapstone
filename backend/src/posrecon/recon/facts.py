"""Loading the till-day facts the rules compare (SQL in ``facts.sql``; read-only, set-based)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, text

FACTS_SQL = Path(__file__).with_name("facts.sql")


@cache
def _statements() -> dict[str, str]:
    out: dict[str, str] = {}
    parts = re.split(r"^-- name: (\w+)\s*$", FACTS_SQL.read_text(encoding="utf-8"), flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        out[name] = body.strip().rstrip(";")
    return out


def query(
    conn: Connection, name: str, store_id: str, business_date: str
) -> list[Mapping[str, Any]]:
    """Run the named statement of ``facts.sql`` for one store-day; rows as mappings."""
    rows = conn.execute(text(_statements()[name]), {"store": store_id, "d": business_date})
    return [dict(r._mapping) for r in rows]


@dataclass(frozen=True, slots=True)
class TrailerFigures:
    """The till's own declared totals (Z record), all integer paise or counts."""

    record_count: int
    txn_count: int
    line_count: int
    sales_paise: int
    returns_paise: int
    net_paise: int
    cash_paise: int
    card_paise: int
    upi_paise: int


@dataclass(frozen=True, slots=True)
class Unbalanced:
    txn_no: int
    line_sum_paise: int
    payment_sum_paise: int


@dataclass(frozen=True, slots=True)
class TillFacts:
    """Everything the rules need for one received till-day. ``returns_paise`` is positive (-sum of returns)."""

    till_id: str
    line_count: int
    txn_count: int
    net_paise: int
    sales_paise: int
    returns_paise: int
    cash_paise: int
    card_paise: int
    upi_paise: int
    open_conflicts: int
    complete_files: int
    incomplete_files: int
    trailer: TrailerFigures | None
    unbalanced: tuple[Unbalanced, ...] = ()


def load_till_facts(conn: Connection, store_id: str, business_date: str) -> list[TillFacts]:
    """Facts of every received till of the store-day, ordered by till_id."""
    unbalanced: dict[str, list[Unbalanced]] = {}
    for r in query(conn, "unbalanced_txns", store_id, business_date):
        unbalanced.setdefault(str(r["till_id"]), []).append(
            Unbalanced(int(r["txn_no"]), int(r["line_sum_paise"]), int(r["payment_sum_paise"]))
        )
    out: list[TillFacts] = []
    for r in query(conn, "till_facts", store_id, business_date):
        trailer = (
            TrailerFigures(
                int(r["tr_record_count"]),
                int(r["tr_txn_count"]),
                int(r["tr_line_count"]),
                int(r["tr_sales_paise"]),
                int(r["tr_returns_paise"]),
                int(r["tr_net_paise"]),
                int(r["tr_cash_paise"]),
                int(r["tr_card_paise"]),
                int(r["tr_upi_paise"]),
            )
            if r["has_trailer"]
            else None
        )
        till = str(r["till_id"])
        out.append(
            TillFacts(
                till_id=till,
                line_count=int(r["line_count"]),
                txn_count=int(r["txn_count"]),
                net_paise=int(r["net_paise"]),
                sales_paise=int(r["sales_paise"]),
                returns_paise=int(r["returns_paise"]),
                cash_paise=int(r["cash_paise"]),
                card_paise=int(r["card_paise"]),
                upi_paise=int(r["upi_paise"]),
                open_conflicts=int(r["open_conflicts"]),
                complete_files=int(r["complete_files"]),
                incomplete_files=int(r["incomplete_files"]),
                trailer=trailer,
                unbalanced=tuple(unbalanced.get(till, ())),
            )
        )
    return out
