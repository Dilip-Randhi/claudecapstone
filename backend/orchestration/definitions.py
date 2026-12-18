"""Dagster definitions (T14, ADR-006): a THIN wrapper. No business logic and no business SQL lives here.

Sensors / schedules only decide WHEN to call the ``posrecon`` core library:
  file sensor     -> ``ingest_job`` (``ingest_incoming``)         hourly finalise schedule -> ``finalise_job``
  command sensor  -> ``command_job`` (release / backfill)         freshness schedule       -> ``freshness_job``
Blocking asset checks I1-I6 sit on the ``daily_report_export`` asset: if one fails the export does not run and an
INVARIANT_BROKEN alert is raised (alerts.record_alerts).
Run:  dagster dev -m backend.orchestration.definitions   (needs the ``orchestration`` extra)
"""

# NOTE: no `from __future__ import annotations` here: Dagster resolves context type hints at import time.
import os

import dagster as dg

from posrecon.clock import SystemClock
from posrecon.config import get_settings
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole
from posrecon.ingest.registry import discover_files, ingest_incoming
from posrecon.ops import alerts
from posrecon.ops.commands import pending_commands, run_command
from posrecon.ops.freshness import raise_freshness_alerts
from posrecon.ops.invariants import check_all
from posrecon.recon.evaluate import ReconConfig
from posrecon.recon.finalise import run_finalise

CODE_VERSION = os.environ.get("GIT_SHA", "dev")


def _engine(role: DbRole = DbRole.PIPELINE):  # type: ignore[no-untyped-def]
    s = get_settings()
    return create_db_engine(s.database_path, role, busy_timeout_ms=s.sqlite_busy_timeout_ms)


def _webhook() -> None:
    alerts.configure_webhook(get_settings().alert_webhook_url.get_secret_value())


# ---- jobs (each op = one core call) ----------------------------------------------------------------------------


@dg.op
def ingest_op(context: dg.OpExecutionContext) -> None:
    s = get_settings()
    _webhook()
    batch = ingest_incoming(
        _engine(), s.incoming_dir, s.archive_dir, SystemClock(),
        code_version=CODE_VERSION, recon_config=ReconConfig.from_settings(s),
    )  # fmt: skip
    context.log.info(f"run {batch.run_id}: {len(batch.results)} files")


@dg.op
def finalise_op(context: dg.OpExecutionContext) -> None:
    _webhook()
    summary = run_finalise(
        _engine(),
        SystemClock(),
        code_version=CODE_VERSION,
        config=ReconConfig.from_settings(get_settings()),
    )
    context.log.info(f"finalised {summary.published} published, {summary.evaluated} evaluated")


@dg.op
def command_op(context: dg.OpExecutionContext) -> None:
    _webhook()
    engine, clock = _engine(), SystemClock()
    for command_id, kind in pending_commands(engine):
        ok = run_command(engine, clock, command_id, code_version=CODE_VERSION)
        context.log.info(f"command {command_id} ({kind}): {'DONE' if ok else 'FAILED'}")


@dg.op
def freshness_op(context: dg.OpExecutionContext) -> None:
    _webhook()
    context.log.info(
        f"{raise_freshness_alerts(_engine(), SystemClock())} new FRESHNESS_BREACH alerts"
    )


@dg.job
def ingest_job() -> None:
    ingest_op()


@dg.job
def finalise_job() -> None:
    finalise_op()


@dg.job
def command_job() -> None:
    command_op()


@dg.job
def freshness_job() -> None:
    freshness_op()


# ---- sensors and schedules --------------------------------------------------------------------------------------


@dg.sensor(job=ingest_job, minimum_interval_seconds=30)
def incoming_file_sensor(context: dg.SensorEvaluationContext):  # type: ignore[no-untyped-def]
    """One run per distinct set of waiting files (run_key = names + mtimes), so a file is never queued twice."""
    files = discover_files(get_settings().incoming_dir)
    if not files:
        return dg.SkipReason("no files waiting")
    key = "|".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in files)
    return dg.RunRequest(run_key=key)


@dg.sensor(job=command_job, minimum_interval_seconds=15)
def command_sensor(context: dg.SensorEvaluationContext):  # type: ignore[no-untyped-def]
    pending = pending_commands(_engine(DbRole.READONLY))
    if not pending:
        return dg.SkipReason("no pending commands")
    return dg.RunRequest(run_key="commands:" + ",".join(str(c) for c, _ in pending))


finalise_schedule = dg.ScheduleDefinition(
    job=finalise_job, cron_schedule="0 * * * *", name="hourly_finalise"
)
freshness_schedule = dg.ScheduleDefinition(
    job=freshness_job,
    cron_schedule="15 6 * * *",
    execution_timezone="Asia/Kolkata",
    name="freshness_0615_ist",
)


# ---- asset + blocking checks ------------------------------------------------------------------------------------


@dg.asset
def daily_report_export() -> None:
    """Placeholder for the daily export (T23+); it only materialises when every invariant check passes."""


def _invariant(name: str) -> dg.AssetCheckResult:
    with _engine(DbRole.READONLY).connect() as conn:
        broken = [v for v in check_all(conn) if v.invariant == name]
    if broken:
        _webhook()
        alerts.record_alerts(
            _engine(), SystemClock(),
            [alerts.invariant_broken(v.invariant, v.store_id, v.business_date, v.detail) for v in broken],
        )  # fmt: skip
    return dg.AssetCheckResult(passed=not broken, metadata={"violations": len(broken)})


def _make_check(name: str) -> dg.AssetChecksDefinition:
    @dg.asset_check(asset=daily_report_export, name=f"invariant_{name}", blocking=True)
    def _check() -> dg.AssetCheckResult:
        return _invariant(name)

    return _check


invariant_checks = [_make_check(f"I{i}") for i in range(1, 7)]

defs = dg.Definitions(
    assets=[daily_report_export],
    asset_checks=invariant_checks,
    jobs=[ingest_job, finalise_job, command_job, freshness_job],
    schedules=[finalise_schedule, freshness_schedule],
    sensors=[incoming_file_sensor, command_sensor],
)
