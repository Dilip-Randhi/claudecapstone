"""Run recorder for ``ops_pipeline_run`` (plan 12.2): create a run, add counters, finish or fail it."""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts
from posrecon.ops import alerts

COUNTERS = (
    "files_seen",
    "files_new",
    "files_replayed",
    "files_rejected",
    "store_days_evaluated",
    "store_days_published",
    "store_days_quarantined",
)
MODES = ("INCREMENTAL", "BACKFILL", "REPLAY", "FINALISE", "RELEASE")


def start_run(
    engine: Engine,
    clock: Clock,
    *,
    mode: str,
    code_version: str,
    params: Mapping[str, object] | None = None,
) -> int:
    """Insert a RUNNING run (its own transaction) and return ``run_id``."""
    if mode not in MODES:
        raise ValueError(f"unknown run mode {mode!r}")
    with transaction(engine) as conn:
        res = conn.execute(
            text(
                "INSERT INTO ops_pipeline_run (mode, params, code_version, started_at) "
                "VALUES (:mode, :params, :ver, :now) RETURNING run_id"
            ),
            {
                "mode": mode,
                "params": json.dumps(params or {}, sort_keys=True),
                "ver": code_version,
                "now": to_db_ts(clock.now()),
            },
        )
        return int(res.scalar_one())


def _counter_sets(counters: Mapping[str, int]) -> str:
    unknown = set(counters) - set(COUNTERS)
    if unknown:
        raise ValueError(f"unknown run counters: {sorted(unknown)}")
    return "".join(f", {name} = :{name}" for name in counters)  # names validated against COUNTERS


def finish_run(
    engine: Engine, clock: Clock, run_id: int, counters: Mapping[str, int] | None = None
) -> None:
    """Mark the run SUCCEEDED and store its counters."""
    sets = _counter_sets(counters or {})
    with transaction(engine) as conn:
        conn.execute(
            text(
                "UPDATE ops_pipeline_run SET status = 'SUCCEEDED', finished_at = :now"
                + sets
                + " WHERE run_id = :id"  # nosec B608
            ),
            {"now": to_db_ts(clock.now()), "id": run_id, **(counters or {})},
        )


def fail_run(engine: Engine, clock: Clock, run_id: int, error: str) -> None:
    """Mark the run FAILED with a (truncated) error text."""
    with transaction(engine) as conn:
        conn.execute(
            text(
                "UPDATE ops_pipeline_run SET status = 'FAILED', finished_at = :now, error = :err "
                "WHERE run_id = :id"
            ),
            {"now": to_db_ts(clock.now()), "err": error[:1000], "id": run_id},
        )
    alerts.record_alerts(engine, clock, [alerts.run_failed(run_id, error)])  # T17: RUN_FAILED, HIGH
