"""Finalisation job logic, overdue detection and till closure (plan 10.1, FR08, FR09; T13).

``finalise_due`` re-evaluates every AWAITING / PROVISIONAL store-day whose ``finalise_after`` (business_date + lag at
the configured time, D+2 06:00 IST by default, OD-4 still OPEN so it stays configurable through ``ReconConfig``)
has passed. Each store-day is evaluated in its own transaction by the normal ``evaluate_store_day``, so the decision
(``decide_status``), the publication of the FINAL version (same figures, new version, no restatement) and the
overdue flag are the same code path as an ingest-time evaluation; this module only selects the store-days and
reports. A day with a till still missing stays PROVISIONAL and is reported as overdue (data for the TILL_OVERDUE
alert, T17).

Till closure: the till did not trade. ``record_till_closure`` writes ``ref_till_closure`` (master data: needs an
engine allowed to write ``ref_*``, i.e. the admin role; the pipeline role cannot) and refuses if the till already
delivered data for that date. The caller then runs ``finalise_due`` / ``evaluate_store_day``: the till leaves the
expected set, so the day may become FINAL with n-1 tills. ``remove_till_closure`` undoes a closure recorded in error.
A file for a closed till is rejected by the parser (F05) while the closure exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction
from posrecon.ops import alerts, runs
from posrecon.recon.codes import StoreDayStatus
from posrecon.recon.evaluate import (
    AfterDecision,
    EvaluationOutcome,
    ReconConfig,
    evaluate_store_day,
)
from posrecon.recon.overdue import OverdueStatus
from posrecon.recon.state import finalise_after


@dataclass(frozen=True, slots=True)
class FinaliseSummary:
    run_id: int
    outcomes: tuple[EvaluationOutcome, ...]

    @property
    def evaluated(self) -> int:
        return len(self.outcomes)

    @property
    def finalised(self) -> tuple[tuple[str, str], ...]:
        """Store-days that became FINAL in this run."""
        return tuple(
            (o.store_id, o.business_date)
            for o in self.outcomes
            if o.status is StoreDayStatus.FINAL and o.previous_status is not StoreDayStatus.FINAL
        )

    @property
    def overdue(self) -> tuple[OverdueStatus, ...]:
        """Store-days overdue after this run (TILL_OVERDUE data); ``newly_flagged`` marks the first time."""
        return tuple(
            o.overdue for o in self.outcomes if o.overdue is not None and o.overdue.overdue
        )

    @property
    def published(self) -> int:
        return sum(o.publication is not None and o.publication.published for o in self.outcomes)


def due_store_days(conn: Connection, config: ReconConfig, clock: Clock) -> list[tuple[str, str]]:
    """AWAITING / PROVISIONAL store-days whose finalise_after (from ``config``) is not after now."""
    now = clock.now()
    rows = conn.execute(
        text(
            "SELECT store_id, business_date FROM recon_store_day_state "
            "WHERE status IN ('AWAITING', 'PROVISIONAL') ORDER BY business_date, store_id"
        )
    )
    cfg = config
    return [
        (str(s), str(d))
        for s, d in rows
        if finalise_after(date.fromisoformat(str(d)), cfg.finalise_lag_days, cfg.finalise_time)
        <= now
    ]


def finalise_due(
    engine: Engine,
    clock: Clock,
    *,
    run_id: int,
    config: ReconConfig | None = None,
    after_decision: AfterDecision | None = None,
) -> FinaliseSummary:
    """Evaluate every store-day past its finalisation time, one transaction each (idempotent)."""
    cfg = config or ReconConfig()
    with engine.connect() as conn:
        due = due_store_days(conn, cfg, clock)
    outcomes = tuple(
        evaluate_store_day(
            engine, clock, s, d, run_id=run_id, config=cfg, after_decision=after_decision
        )
        for s, d in due
    )
    return FinaliseSummary(run_id, outcomes)


def run_finalise(
    engine: Engine,
    clock: Clock,
    *,
    code_version: str,
    config: ReconConfig | None = None,
    after_decision: AfterDecision | None = None,
) -> FinaliseSummary:
    """One recorded FINALISE run (the hourly job body): start run, ``finalise_due``, write counters."""
    run_id = runs.start_run(engine, clock, mode="FINALISE", code_version=code_version)
    try:
        summary = finalise_due(
            engine, clock, run_id=run_id, config=config, after_decision=after_decision
        )
    except BaseException as exc:
        runs.fail_run(engine, clock, run_id, f"{type(exc).__name__}: {exc}")
        raise
    runs.finish_run(
        engine,
        clock,
        run_id,
        {
            "store_days_evaluated": summary.evaluated,
            "store_days_published": summary.published,
            "store_days_quarantined": sum(
                o.status is StoreDayStatus.QUARANTINED for o in summary.outcomes
            ),
        },
    )
    alerts.flush_default()  # webhook only after the commits
    return summary


class TillClosureError(ValueError):
    """The closure cannot be recorded (unknown till, or the till already delivered data for the date)."""


def record_till_closure(
    master_engine: Engine, store_id: str, till_id: str, business_date: str, reason: str
) -> bool:
    """Record that ``till_id`` did not trade on ``business_date`` (idempotent; True if newly recorded).

    ``master_engine`` must be allowed to write ``ref_*`` (admin). Refuses if the till already has core rows or a
    PARSED / PARSED_INCOMPLETE file for that date: a till that sent data did trade. Re-evaluate the store-day
    afterwards (``finalise_due`` or ``evaluate_store_day``).
    """
    if len(reason.strip()) < 1:
        raise TillClosureError("a till closure needs a reason")
    with transaction(master_engine) as conn:
        known = conn.execute(
            text("SELECT 1 FROM ref_till WHERE store_id = :s AND till_id = :t"),
            {"s": store_id, "t": till_id},
        ).first()
        if known is None:
            raise TillClosureError(f"unknown till {store_id}/{till_id}")
        has_data = conn.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM core_txn_line WHERE store_id = :s AND till_id = :t "
                "AND business_date = :d) OR EXISTS (SELECT 1 FROM core_till_trailer WHERE store_id = :s "
                "AND till_id = :t AND business_date = :d) OR EXISTS (SELECT 1 FROM landing_source_file "
                "WHERE store_id = :s AND till_id = :t AND business_date = :d "
                "AND status IN ('PARSED', 'PARSED_INCOMPLETE'))"
            ),
            {"s": store_id, "t": till_id, "d": business_date},
        ).scalar_one()
        if has_data:
            raise TillClosureError(f"till {store_id}/{till_id} delivered data for {business_date}")
        res = conn.execute(
            text(
                "INSERT INTO ref_till_closure (store_id, till_id, business_date, reason) "
                "VALUES (:s, :t, :d, :r) ON CONFLICT DO NOTHING"
            ),
            {"s": store_id, "t": till_id, "d": business_date, "r": reason},
        )
        return res.rowcount == 1


def remove_till_closure(
    master_engine: Engine, store_id: str, till_id: str, business_date: str
) -> bool:
    """Remove a closure recorded in error (True if one existed); the till is expected again."""
    with transaction(master_engine) as conn:
        res = conn.execute(
            text(
                "DELETE FROM ref_till_closure WHERE store_id = :s AND till_id = :t "
                "AND business_date = :d"
            ),
            {"s": store_id, "t": till_id, "d": business_date},
        )
        return res.rowcount == 1
