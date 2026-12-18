"""evaluate_store_day: rules R01-R08 -> state machine -> quarantine case, ONE transaction per store-day.

Writes ``recon_*`` (check results, store-day state, transitions, quarantine case, overdue flag) and, through
``posrecon.publish.publish_store_day`` in the same transaction, ``publish_*`` (T12). It never finalises on a
schedule (that is ``recon.finalise``, T13), raises no alerts (T17) and executes no release (T15): later steps plug
in through ``after_decision`` (called inside the same transaction with the outcome, which carries the
``PublicationResult`` and ``OverdueStatus``).

Idempotent: if the rule results, the state row and the case evidence equal what is stored, NOTHING is written
(no new rows, ``last_evaluated_run`` untouched), so re-evaluating unchanged data leaves the DB fingerprint
identical (plan 8.3 layer 3). All time comes from the injected ``Clock`` (never the system clock).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, time
from typing import Any

from sqlalchemy import Connection, Engine, text

from posrecon.clock import Clock
from posrecon.config import Settings
from posrecon.db.engine import transaction
from posrecon.db.queries import EXPECTED_TILLS_SQL
from posrecon.db.timeutil import to_db_ts
from posrecon.ops import alerts
from posrecon.publish.publish import PublicationResult, publish_store_day
from posrecon.recon.codes import (
    SYSTEM_ACTOR,
    CaseChange,
    Rule,
    StoreDayStatus,
    TransitionReason,
)
from posrecon.recon.facts import TillFacts, load_till_facts
from posrecon.recon.overdue import OverdueStatus, sync_overdue
from posrecon.recon.quarantine import (
    auto_resolve_case,
    build_evidence,
    canonical_json,
    sync_open_case,
)
from posrecon.recon.rules import RuleResult, evaluate_till, failed_rules
from posrecon.recon.state import (
    decide_status,
    finalise_after,
    record_transition,
    transition_path,
)


@dataclass(frozen=True, slots=True)
class ReconConfig:
    """Finalisation lag (OD-4: default D+2 06:00 IST, configurable ``FINALISE_LAG``)."""

    finalise_lag_days: int = 2
    finalise_time: time = time(6, 0)

    @classmethod
    def from_settings(cls, settings: Settings) -> ReconConfig:
        hh, mm = settings.finalise_time.split(":")
        return cls(settings.finalise_lag_days, time(int(hh), int(mm)))


@dataclass(frozen=True, slots=True)
class EvaluationOutcome:
    """Result of evaluating one store-day (also the extension point payload for T12/T13/T17)."""

    store_id: str
    business_date: str
    status: StoreDayStatus
    previous_status: StoreDayStatus | None
    expected_tills: tuple[str, ...]
    received_tills: tuple[str, ...]
    reconciled_tills: tuple[str, ...]
    failed_rules: tuple[Rule, ...]
    results: tuple[RuleResult, ...] = field(repr=False)
    case_change: CaseChange = CaseChange.NONE
    case_id: int | None = None
    wrote: bool = False  # False: identical to what was stored, nothing was written
    publication: PublicationResult | None = None  # T12: set before ``after_decision`` runs
    overdue: OverdueStatus | None = (
        None  # T13: overdue flag / missing tills (TILL_OVERDUE data for T17)
    )

    @property
    def status_changed(self) -> bool:
        return self.status is not self.previous_status


AfterDecision = Callable[[Connection, EvaluationOutcome], None]


def _result_rows(results: Iterable[RuleResult]) -> list[tuple[Any, ...]]:
    return sorted(
        (
            r.till_id,
            r.rule.value,
            int(r.passed),
            r.expected,
            r.actual,
            canonical_json(r.detail),
        )
        for r in results
    )


def _stored_results(conn: Connection, store_id: str, business_date: str) -> list[tuple[Any, ...]]:
    """Check results of the latest run that evaluated this store-day (canonical, comparable)."""
    rows = conn.execute(
        text(
            "SELECT till_id, rule_code, passed, expected_value, actual_value, detail "
            "FROM recon_check_result WHERE store_id = :s AND business_date = :d AND run_id = "
            "(SELECT max(run_id) FROM recon_check_result WHERE store_id = :s AND business_date = :d) "
            "ORDER BY till_id, rule_code"
        ),
        {"s": store_id, "d": business_date},
    )
    return sorted(
        (r[0], r[1], int(r[2]), r[3], r[4], canonical_json(json.loads(r[5]))) for r in rows
    )


def evaluate_in_transaction(
    conn: Connection,
    clock: Clock,
    store_id: str,
    business_date: str,
    *,
    run_id: int,
    config: ReconConfig,
    after_decision: AfterDecision | None = None,
) -> EvaluationOutcome:
    """Evaluate one store-day inside the caller's transaction (see ``evaluate_store_day``)."""
    now = clock.now()
    day = date.fromisoformat(business_date)
    expected = tuple(
        str(r[0]) for r in conn.execute(EXPECTED_TILLS_SQL, {"store": store_id, "d": business_date})
    )
    facts: list[TillFacts] = load_till_facts(conn, store_id, business_date)
    results = [r for f in facts for r in evaluate_till(f)]
    failed = failed_rules(results)
    reconciled = tuple(
        f.till_id for f in facts if all(r.passed for r in results if r.till_id == f.till_id)
    )
    after = finalise_after(day, config.finalise_lag_days, config.finalise_time)

    prev_row = conn.execute(
        text(
            "SELECT status, tills_expected, tills_received, tills_reconciled, current_version, "
            "finalise_after, under_review FROM recon_store_day_state "
            "WHERE store_id = :s AND business_date = :d"
        ),
        {"s": store_id, "d": business_date},
    ).first()
    previous = StoreDayStatus(prev_row[0]) if prev_row else None
    current_version = prev_row[4] if prev_row else None

    status = decide_status(
        received=len(facts),
        any_failed=bool(failed),
        all_expected_reconciled=set(expected) <= set(reconciled),
        past_finalise_after=now >= after,
        previous=previous,
    )
    path = transition_path(previous, status)
    under_review = int(status is StoreDayStatus.QUARANTINED and current_version is not None)
    new_state = (
        status.value,
        len(expected),
        len(facts),
        len(reconciled),
        current_version,
        to_db_ts(after),
        under_review,
    )
    state_changed = prev_row is None or tuple(prev_row) != new_state
    results_changed = _result_rows(results) != _stored_results(conn, store_id, business_date)

    wrote = False
    if results_changed and results:
        conn.execute(
            text(
                "DELETE FROM recon_check_result WHERE run_id = :run AND store_id = :s AND business_date = :d"
            ),
            {"run": run_id, "s": store_id, "d": business_date},
        )
        conn.execute(
            text(
                "INSERT INTO recon_check_result (run_id, store_id, till_id, business_date, rule_code, "
                "passed, expected_value, actual_value, detail) "
                "VALUES (:run, :s, :till, :d, :rule, :passed, :exp, :act, :detail)"
            ),
            [
                {
                    "run": run_id,
                    "s": store_id,
                    "d": business_date,
                    "till": r.till_id,
                    "rule": r.rule.value,
                    "passed": int(r.passed),
                    "exp": r.expected,
                    "act": r.actual,
                    "detail": canonical_json(r.detail),
                }
                for r in results
            ],
        )
        wrote = True

    case_change, case_id = CaseChange.NONE, None
    if status is StoreDayStatus.QUARANTINED:
        evidence = build_evidence(
            conn, store_id, business_date, expected_tills=expected, facts=facts, results=results
        )
        case_change, case_id = sync_open_case(
            conn, store_id, business_date, reasons=failed, evidence=evidence, run_id=run_id, now=now
        )
    else:
        resolved = auto_resolve_case(conn, store_id, business_date, now=now)
        if resolved is not None:
            case_change, case_id = CaseChange.RESOLVED, resolved
    wrote = wrote or case_change in (CaseChange.OPENED, CaseChange.UPDATED, CaseChange.RESOLVED)

    if state_changed:
        conn.execute(
            text(
                "INSERT INTO recon_store_day_state (store_id, business_date, status, tills_expected, "
                "tills_received, tills_reconciled, current_version, finalise_after, under_review, "
                "last_evaluated_run, last_changed_at) "
                "VALUES (:s, :d, :st, :ex, :rc, :rec, :ver, :fa, :ur, :run, :now) "
                "ON CONFLICT (store_id, business_date) DO UPDATE SET status = excluded.status, "
                "tills_expected = excluded.tills_expected, tills_received = excluded.tills_received, "
                "tills_reconciled = excluded.tills_reconciled, finalise_after = excluded.finalise_after, "
                "under_review = excluded.under_review, last_evaluated_run = excluded.last_evaluated_run, "
                "last_changed_at = excluded.last_changed_at"
            ),
            {
                "s": store_id, "d": business_date, "st": status.value, "ex": len(expected),
                "rc": len(facts), "rec": len(reconciled), "ver": current_version,
                "fa": to_db_ts(after), "ur": under_review, "run": run_id, "now": to_db_ts(now),
            },
        )  # fmt: skip
        wrote = True
        step_from = previous
        for step in path:
            record_transition(
                conn,
                store_id=store_id,
                business_date=business_date,
                from_status=step_from,
                to_status=step,
                run_id=run_id,
                actor=SYSTEM_ACTOR,
                reason=_reason(step, step_from, case_change),
                detail=",".join(r.value for r in failed)
                if step is StoreDayStatus.QUARANTINED
                else "",
                at=now,
            )
            step_from = step

    outcome = EvaluationOutcome(
        store_id=store_id,
        business_date=business_date,
        status=status,
        previous_status=previous,
        expected_tills=expected,
        received_tills=tuple(f.till_id for f in facts),
        reconciled_tills=reconciled,
        failed_rules=tuple(failed),
        results=tuple(results),
        case_change=case_change,
        case_id=case_id,
        wrote=wrote,
    )
    # T12: publish in the SAME transaction (version, lineage, restatement, current pointer).
    publication = publish_store_day(conn, clock, outcome, run_id=run_id)
    # T13: overdue flag at the finalisation cutoff.
    overdue = sync_overdue(
        conn,
        store_id=store_id,
        business_date=business_date,
        status=status,
        expected=expected,
        received=outcome.received_tills,
        now=now,
        finalise_after=after,
    )
    outcome = replace(
        outcome,
        publication=publication,
        overdue=overdue,
        wrote=outcome.wrote or publication.published,
    )
    alerts.on_decision(conn, clock, outcome, alerts.default_sink())  # T17, same transaction
    if after_decision is not None:  # later steps (release T15); same transaction
        after_decision(conn, outcome)
    return outcome


def _reason(
    step: StoreDayStatus, from_status: StoreDayStatus | None, case_change: CaseChange
) -> TransitionReason:
    if step is StoreDayStatus.QUARANTINED:
        return TransitionReason.RULES_FAILED
    if step is StoreDayStatus.FINAL:
        return TransitionReason.FINALISED
    if from_status is StoreDayStatus.QUARANTINED and case_change is CaseChange.RESOLVED:
        return TransitionReason.DATA_COMPLETED
    if step is StoreDayStatus.AWAITING:
        return TransitionReason.FIRST_EVALUATION
    return TransitionReason.RULES_PASSED


def evaluate_store_day(
    engine: Engine,
    clock: Clock,
    store_id: str,
    business_date: str,
    *,
    run_id: int,
    config: ReconConfig | None = None,
    after_decision: AfterDecision | None = None,
) -> EvaluationOutcome:
    """Evaluate one store-day in its OWN transaction (``BEGIN IMMEDIATE``; commit or roll back as a unit)."""
    with transaction(engine) as conn:
        return evaluate_in_transaction(
            conn,
            clock,
            store_id,
            business_date,
            run_id=run_id,
            config=config or ReconConfig(),
            after_decision=after_decision,
        )


@dataclass(frozen=True, slots=True)
class ReconcileSummary:
    outcomes: tuple[EvaluationOutcome, ...]

    @property
    def evaluated(self) -> int:
        return len(self.outcomes)

    @property
    def quarantined(self) -> int:
        return sum(o.status is StoreDayStatus.QUARANTINED for o in self.outcomes)

    @property
    def published(self) -> int:
        return sum(o.publication is not None and o.publication.published for o in self.outcomes)


def reconcile_affected(
    engine: Engine,
    clock: Clock,
    affected: Iterable[tuple[str, str]],
    *,
    run_id: int,
    config: ReconConfig | None = None,
    after_decision: AfterDecision | None = None,
) -> ReconcileSummary:
    """Evaluate each affected (store_id, business_date) once, in order, one transaction per store-day."""
    outcomes = [
        evaluate_store_day(
            engine, clock, s, d, run_id=run_id, config=config, after_decision=after_decision
        )
        for s, d in sorted(set(affected))
    ]
    return ReconcileSummary(tuple(outcomes))
