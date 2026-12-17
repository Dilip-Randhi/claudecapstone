"""Restatement rows: a published figure changed because new data arrived (plan 10.2, FR07 AC3, ADR-011).

A restatement is written when the figures of a store-day differ between two consecutive versions (money, counts;
a status-only change such as PROVISIONAL -> FINAL with the same figures is NOT a restatement). Severity is HIGH when
the replaced version was FINAL (finance may have closed on it); the caller (T17) raises RESTATED_FINAL from that.
Reason: BACKFILL / RELEASE when the run is a backfill / release run, RESEND_COMPLETION when the day was quarantined
before (a complete resend resolved the case), otherwise LATE_FILE. ``trigger_file_id`` is the latest-arriving file
that contributes to the new version but not to the old one (NULL if none, e.g. a release).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection

from posrecon.publish.sqlfile import run
from posrecon.recon.codes import RestatementReason, Severity, StoreDayStatus


@dataclass(frozen=True, slots=True)
class Restatement:
    from_version: int
    to_version: int
    old_net_paise: int
    new_net_paise: int
    old_status: str
    new_status: str
    was_final: bool
    severity: Severity
    reason: RestatementReason
    trigger_file_id: int | None

    @property
    def delta_paise(self) -> int:
        return self.new_net_paise - self.old_net_paise


def severity_for(old_status: str) -> Severity:
    return Severity.HIGH if old_status == StoreDayStatus.FINAL.value else Severity.INFO


def reason_for(
    run_mode: str | None, previous_day_status: StoreDayStatus | None
) -> RestatementReason:
    """Pick the reason code of a restatement (see module docstring)."""
    if run_mode == "BACKFILL":
        return RestatementReason.BACKFILL
    if run_mode == "RELEASE":
        return RestatementReason.RELEASE
    if previous_day_status is StoreDayStatus.QUARANTINED:
        return RestatementReason.RESEND_COMPLETION
    return RestatementReason.LATE_FILE


def list_restatements(
    conn: Connection, store_id: str | None = None, business_date: str | None = None
) -> list[dict[str, object]]:
    """Restatement feed (oldest first), optionally for one store and/or business date."""
    return [dict(r) for r in run(conn, "restatements", {"store": store_id, "d": business_date})]
