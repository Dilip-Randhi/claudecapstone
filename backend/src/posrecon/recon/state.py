"""Store-day state machine (plan 10, ADR-007): legal transitions, the decision, audited transition rows.

The decision is a pure function of facts and the clock. Every status change is written to the append-only
``recon_state_transition`` (actor, reason, run, time from the injected ``Clock``). Publication (versions) is T12 and
finalisation scheduling / overdue is T13; they plug in through ``evaluate_store_day(after_decision=...)``.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import Connection, text

from posrecon.clock import IST
from posrecon.db.timeutil import to_db_ts
from posrecon.recon.codes import StoreDayStatus, TransitionReason

S = StoreDayStatus

# Legal direct transitions (design 9, Figure 6). None = the row does not exist yet ([*] -> ...).
LEGAL: frozenset[tuple[StoreDayStatus | None, StoreDayStatus]] = frozenset(
    {
        (None, S.AWAITING),
        (None, S.PROVISIONAL),
        (None, S.QUARANTINED),
        (S.AWAITING, S.PROVISIONAL),
        (S.AWAITING, S.QUARANTINED),
        (S.PROVISIONAL, S.FINAL),
        (S.PROVISIONAL, S.QUARANTINED),
        (S.QUARANTINED, S.PROVISIONAL),
        (S.QUARANTINED, S.FINAL),
        (S.FINAL, S.QUARANTINED),
    }
)


class IllegalTransitionError(RuntimeError):
    """The computed status cannot follow the stored one; nothing is written."""


def finalise_after(business_date: date, lag_days: int, at: time) -> datetime:
    """``business_date + lag_days`` at ``at`` in store time (IST): D+2 06:00 IST by default (OD-4)."""
    return datetime.combine(business_date + timedelta(days=lag_days), at, tzinfo=IST)


def decide_status(
    *,
    received: int,
    any_failed: bool,
    all_expected_reconciled: bool,
    past_finalise_after: bool,
    previous: StoreDayStatus | None,
) -> StoreDayStatus:
    """The status a store-day should have (plan 9.5). A FINAL day that stays clean is never downgraded."""
    if any_failed:
        return S.QUARANTINED
    if received == 0:
        return S.AWAITING
    if all_expected_reconciled and past_finalise_after:
        return S.FINAL
    return S.FINAL if previous is S.FINAL else S.PROVISIONAL


def transition_path(
    previous: StoreDayStatus | None, target: StoreDayStatus
) -> list[StoreDayStatus]:
    """Statuses to step through, each a legal edge. ``previous == target`` is no change (empty path).

    AWAITING (or a new row) straight to FINAL is not an edge of Figure 6, so it goes via PROVISIONAL: two audited
    transitions in one evaluation (ADR-013, proposed). Any other illegal edge raises.
    """
    if previous is target:
        return []
    if (previous, target) in LEGAL:
        return [target]
    if previous in (None, S.AWAITING) and target is S.FINAL:
        return [S.PROVISIONAL, S.FINAL]
    raise IllegalTransitionError(f"illegal store-day transition {previous} -> {target}")


def record_transition(
    conn: Connection,
    *,
    store_id: str,
    business_date: str,
    from_status: StoreDayStatus | None,
    to_status: StoreDayStatus,
    run_id: int | None,
    actor: str,
    reason: TransitionReason,
    detail: str,
    at: datetime,
) -> None:
    """Append one row to ``recon_state_transition`` (the edge must be legal)."""
    if (from_status, to_status) not in LEGAL:
        raise IllegalTransitionError(f"illegal store-day transition {from_status} -> {to_status}")
    conn.execute(
        text(
            "INSERT INTO recon_state_transition (store_id, business_date, from_status, to_status, run_id, "
            "actor, reason, at) VALUES (:s, :d, :f, :t, :run, :actor, :reason, :at)"
        ),
        {
            "s": store_id,
            "d": business_date,
            "f": from_status.value if from_status else None,
            "t": to_status.value,
            "run": run_id,
            "actor": actor,
            "reason": f"{reason.value} {detail}".strip(),
            "at": to_db_ts(at),
        },
    )
