"""Overdue tills at the finalisation cutoff (plan 10.1, FR09 AC2; warning W02 / alert TILL_OVERDUE data).

A store-day is overdue when ``now >= finalise_after``, it is still AWAITING / PROVISIONAL and at least one expected
till has not sent a file. It stays PROVISIONAL (never FINAL) and ``recon_store_day_state.overdue`` is set; the alert
itself (TILL_OVERDUE, WARN, deduped per store-day) is T17: it reads ``OverdueStatus``. A till closure (the till did
not trade) removes the till from the expected set, so the next evaluation clears the flag and may finalise the day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from posrecon.recon.codes import StoreDayStatus


@dataclass(frozen=True, slots=True)
class OverdueStatus:
    store_id: str
    business_date: str
    overdue: bool
    missing_tills: tuple[str, ...]
    finalise_after: datetime
    newly_flagged: bool  # the flag went 0 -> 1 in this evaluation


def missing_tills(expected: tuple[str, ...], received: tuple[str, ...]) -> tuple[str, ...]:
    """Expected tills that have sent nothing yet (received-but-failing tills are quarantine, not overdue)."""
    return tuple(sorted(set(expected) - set(received)))


def sync_overdue(
    conn: Connection,
    *,
    store_id: str,
    business_date: str,
    status: StoreDayStatus,
    expected: tuple[str, ...],
    received: tuple[str, ...],
    now: datetime,
    finalise_after: datetime,
) -> OverdueStatus:
    """Set / clear the overdue flag of the store-day (written only when it changes)."""
    missing = missing_tills(expected, received)
    overdue = (
        status in (StoreDayStatus.AWAITING, StoreDayStatus.PROVISIONAL)
        and bool(missing)
        and now >= finalise_after
    )
    res = conn.execute(
        text(
            "UPDATE recon_store_day_state SET overdue = :o "
            "WHERE store_id = :s AND business_date = :d AND overdue <> :o"
        ),
        {"o": int(overdue), "s": store_id, "d": business_date},
    )
    return OverdueStatus(
        store_id, business_date, overdue, missing if overdue else (), finalise_after,
        overdue and res.rowcount == 1,
    )  # fmt: skip
