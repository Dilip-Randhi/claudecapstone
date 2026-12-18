"""T14: the Dagster wrapper loads and its sensors, jobs and blocking invariant checks run against a real SQLite file."""

from __future__ import annotations

from pathlib import Path

import pytest

dg = pytest.importorskip("dagster")

from sqlalchemy import text  # noqa: E402

from posrecon.db.engine import transaction  # noqa: E402
from tests.integration.conftest import Db  # noqa: E402


@pytest.fixture
def wired(db: Db, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_PATH", str(db.path))
    monkeypatch.setenv("INCOMING_DIR", str(tmp_path / "incoming"))
    monkeypatch.setenv("ARCHIVE_DIR", str(tmp_path / "archive"))
    (tmp_path / "incoming").mkdir()
    import backend.orchestration.definitions as defs

    return defs, tmp_path / "incoming"


def test_definitions_expose_jobs_sensors_schedules_and_six_blocking_checks(wired) -> None:  # type: ignore[no-untyped-def]
    defs, _ = wired
    assert {j.name for j in defs.defs.jobs} == {
        "ingest_job",
        "finalise_job",
        "command_job",
        "freshness_job",
    }
    assert {s.name for s in defs.defs.sensors} == {"incoming_file_sensor", "command_sensor"}
    assert {s.name for s in defs.defs.schedules} == {"hourly_finalise", "freshness_0615_ist"}
    assert len(list(defs.defs.asset_checks)) == 6


def test_file_sensor_skips_when_empty_and_requests_one_run_per_file_set(wired) -> None:  # type: ignore[no-untyped-def]
    defs, incoming = wired
    ctx = dg.build_sensor_context()
    assert isinstance(defs.incoming_file_sensor(ctx), dg.SkipReason)
    (incoming / "POS_S012_T01_20261201_01.psv").write_bytes(b"x")
    first, second = defs.incoming_file_sensor(ctx), defs.incoming_file_sensor(ctx)
    assert isinstance(first, dg.RunRequest) and first.run_key == second.run_key


def test_command_sensor_requests_a_run_only_for_pending_commands(wired, db: Db) -> None:  # type: ignore[no-untyped-def]
    defs, _ = wired
    ctx = dg.build_sensor_context()
    assert isinstance(defs.command_sensor(ctx), dg.SkipReason)
    with transaction(db.api) as conn:
        conn.execute(
            text(
                "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) "
                "VALUES ('BACKFILL', '{}', 'admin', '2026-12-02T00:00:00Z')"
            )
        )
    assert isinstance(defs.command_sensor(ctx), dg.RunRequest)


def test_jobs_run_to_success_and_a_bad_backfill_command_ends_failed_not_crashed(
    wired, db: Db
) -> None:  # type: ignore[no-untyped-def]
    defs, _ = wired
    for job in (defs.ingest_job, defs.finalise_job, defs.freshness_job):
        assert job.execute_in_process().success
    with transaction(db.api) as conn:
        conn.execute(
            text(
                "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) "
                "VALUES ('BACKFILL', '{}', 'admin', '2026-12-02T00:00:00Z')"
            )
        )
    assert defs.command_job.execute_in_process().success
    with db.readonly.connect() as conn:
        assert conn.execute(text("SELECT status FROM ops_command")).all() == [("FAILED",)]


def test_invariant_checks_pass_on_a_clean_database_and_the_export_materialises(wired) -> None:  # type: ignore[no-untyped-def]
    defs, _ = wired
    result = dg.materialize([defs.daily_report_export, *defs.invariant_checks])
    assert result.success
    evals = result.get_asset_check_evaluations()
    assert len(evals) == 6 and all(e.passed for e in evals)


def test_a_broken_invariant_fails_its_blocking_check_and_raises_an_alert(  # type: ignore[no-untyped-def]
    wired, db: Db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from posrecon.ops.invariants import InvariantViolation

    defs, _ = wired
    monkeypatch.setattr(
        defs, "check_all", lambda conn: [InvariantViolation("I2", "S012", "2026-12-01", "forced")]
    )
    result = dg.materialize(
        [defs.daily_report_export, *defs.invariant_checks], raise_on_error=False
    )
    assert not result.success  # blocking: a failed check stops the export
    with db.readonly.connect() as conn:
        assert conn.execute(text("SELECT code, severity FROM ops_alert")).all() == [
            ("INVARIANT_BROKEN", "HIGH")
        ]
