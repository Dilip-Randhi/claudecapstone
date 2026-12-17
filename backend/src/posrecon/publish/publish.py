"""Versioned append-only publication guarded by ``figures_hash`` (plan 9.5, ADR-008).

``publish_store_day`` runs INSIDE the evaluation transaction of a store-day (``evaluate_in_transaction`` calls it
once the decision is made), so a store-day is published (version, lineage, restatement, current pointer) or not at
all. Rules:

* Only a clean evaluation publishes: status PROVISIONAL or FINAL. AWAITING and QUARANTINED publish nothing; a
  quarantined day keeps its last version, flagged ``under_review`` by the evaluation.
* Figures come from CORE rows of the reconciled tills only (never from the trailer, never from the files).
* ``figures_hash`` = sha256 of the canonical figures + status + tills expected / reported. If it equals the current
  version's hash NOTHING is written (replays, re-evaluation and backfill over unchanged data create no version).
* Otherwise the current version is superseded (``superseded_at``: the only column ever updated) and version n+1 is
  inserted with its lineage; if the figures differ from version n a restatement row is written.
* Becoming FINAL with the same figures is a new version (the status is in the hash) without a restatement.

No alert is raised here (T17): the returned ``PublicationResult`` carries what the alert step needs.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection

from posrecon.clock import Clock
from posrecon.db.timeutil import to_db_ts
from posrecon.publish import sqlfile
from posrecon.publish.restatement import Restatement, reason_for, severity_for
from posrecon.recon.codes import StoreDayStatus

if TYPE_CHECKING:
    from posrecon.recon.evaluate import EvaluationOutcome

PUBLISHABLE = (StoreDayStatus.PROVISIONAL, StoreDayStatus.FINAL)


@dataclass(frozen=True, slots=True)
class Figures:
    """Aggregated figures of a store-day, all integer paise or counts (``returns_paise`` is positive)."""

    sales_paise: int
    returns_paise: int
    discount_paise: int
    net_sales_paise: int
    cash_paise: int
    card_paise: int
    upi_paise: int
    txn_count: int
    line_count: int

    def as_dict(self) -> dict[str, int]:
        return {f.name: int(getattr(self, f.name)) for f in fields(self)}


@dataclass(frozen=True, slots=True)
class PublicationResult:
    """What publication did for one evaluation (the payload T15/T17 build on)."""

    published: bool  # a new version was written
    version: int | None  # current version after the step (None: nothing published yet)
    status: StoreDayStatus | None = None  # status of the new version when published
    previous_version: int | None = None
    restatement: Restatement | None = None
    restatement_id: int | None = None

    @property
    def restated_final(self) -> bool:
        """A FINAL figure changed: raises RESTATED_FINAL (T17)."""
        return self.restatement is not None and self.restatement.was_final


NOT_PUBLISHED = PublicationResult(False, None)


def figures_hash(
    figures: Figures, status: StoreDayStatus, tills_expected: int, tills_reported: int
) -> str:
    """sha256 over the canonical (sorted-key) JSON of figures, status and till counts: order independent."""
    payload = {
        **figures.as_dict(),
        "status": status.value,
        "tills_expected": tills_expected,
        "tills_reported": tills_reported,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def compute_figures(
    conn: Connection, store_id: str, business_date: str, reconciled_tills: tuple[str, ...]
) -> Figures:
    """Aggregate core rows of the reconciled tills (set-based SQL in ``publish.sql``)."""
    params = {"store": store_id, "d": business_date, "tills": json.dumps(sorted(reconciled_tills))}
    row = sqlfile.run(conn, "figures", params)[0]
    return Figures(**{f.name: int(row[f.name]) for f in fields(Figures)})


def _current(conn: Connection, store_id: str, business_date: str) -> dict[str, Any] | None:
    rows = sqlfile.run(conn, "current_version", {"store": store_id, "d": business_date})
    return dict(rows[0]) if rows else None


def publish_store_day(
    conn: Connection, clock: Clock, outcome: EvaluationOutcome, *, run_id: int
) -> PublicationResult:
    """Publish the store-day if the decision is PROVISIONAL / FINAL and the figures or status changed."""
    store, day = outcome.store_id, outcome.business_date
    current = _current(conn, store, day)
    if outcome.status not in PUBLISHABLE:
        return PublicationResult(False, int(current["version"]) if current else None)

    figures = compute_figures(conn, store, day, outcome.reconciled_tills)
    expected, reported = len(outcome.expected_tills), len(outcome.reconciled_tills)
    digest = figures_hash(figures, outcome.status, expected, reported)
    if current is not None and current["figures_hash"] == digest:
        return PublicationResult(False, int(current["version"]))

    now = to_db_ts(clock.now())
    version = 1 if current is None else int(current["version"]) + 1
    base = {"store": store, "d": day}
    if (
        current is not None
    ):  # supersede BEFORE inserting: one current version per store-day (unique index)
        sqlfile.run(conn, "supersede", {**base, "now": now, "version": current["version"]})
    sqlfile.run(
        conn,
        "insert_version",
        {
            **base,
            **figures.as_dict(),
            "version": version,
            "status": outcome.status.value,
            "tills_expected": expected,
            "tills_reported": reported,
            "figures_hash": digest,
            "run_id": run_id,
            "now": now,
        },
    )
    sqlfile.run(
        conn,
        "insert_lineage",
        {**base, "version": version, "tills": json.dumps(sorted(outcome.reconciled_tills))},
    )
    sqlfile.run(conn, "set_current_pointer", {**base, "version": version})

    restatement, restatement_id = None, None
    if current is not None and any(int(current[k]) != v for k, v in figures.as_dict().items()):
        restatement, restatement_id = _write_restatement(
            conn, outcome, current, figures, version, run_id, now
        )
    return PublicationResult(
        True,
        version,
        outcome.status,
        None if current is None else int(current["version"]),
        restatement,
        restatement_id,
    )


def _write_restatement(
    conn: Connection,
    outcome: EvaluationOutcome,
    old: dict[str, Any],
    figures: Figures,
    version: int,
    run_id: int,
    now: str,
) -> tuple[Restatement, int]:
    base = {"store": outcome.store_id, "d": outcome.business_date}
    mode = sqlfile.scalar(conn, "run_mode", {"run_id": run_id})
    trigger = sqlfile.scalar(
        conn, "trigger_file", {**base, "version": version, "prev": old["version"]}
    )
    item = Restatement(
        from_version=int(old["version"]),
        to_version=version,
        old_net_paise=int(old["net_sales_paise"]),
        new_net_paise=figures.net_sales_paise,
        old_status=str(old["status"]),
        new_status=outcome.status.value,
        was_final=old["status"] == StoreDayStatus.FINAL.value,
        severity=severity_for(str(old["status"])),
        reason=reason_for(None if mode is None else str(mode), outcome.previous_status),
        trigger_file_id=None if trigger is None else int(trigger),
    )
    inserted = sqlfile.run(
        conn,
        "insert_restatement",
        {
            **base,
            "from_version": item.from_version,
            "to_version": item.to_version,
            "old_net": item.old_net_paise,
            "new_net": item.new_net_paise,
            "old_status": item.old_status,
            "new_status": item.new_status,
            "was_final": int(item.was_final),
            "severity": item.severity.value,
            "reason": item.reason.value,
            "trigger_file": item.trigger_file_id,
            "run_id": run_id,
            "now": now,
        },
    )
    return item, int(inserted[0]["restatement_id"])


def figures_as_of(
    conn: Connection,
    as_of: datetime,
    *,
    store_id: str | None = None,
    business_date: str | None = None,
) -> list[dict[str, Any]]:
    """What the published report said at ``as_of`` (FR17): versions published then and not yet superseded."""
    rows = sqlfile.run(
        conn, "as_of", {"as_of": to_db_ts(as_of), "store": store_id, "d": business_date}
    )
    return [dict(r) for r in rows]


def version_history(conn: Connection, store_id: str, business_date: str) -> list[dict[str, Any]]:
    """All versions of a store-day, oldest first (superseded ones included)."""
    return [dict(r) for r in sqlfile.run(conn, "history", {"store": store_id, "d": business_date})]
