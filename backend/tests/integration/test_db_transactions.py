"""T03: transactions, rollback, replay/idempotency, concurrent writers and role isolation on SQLite."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest
from conftest import H64, H64B, NOW, Db, add_file, line, scalar
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from posrecon.db.engine import DatabaseBusyError, create_db_engine, transaction
from posrecon.db.roles import DbRole
from posrecon.merge.stage import merge_lines, stage_lines

pytestmark = pytest.mark.integration


def run_merge(db: Db, sha: str, rows: list[dict], run_id: int = 1) -> set[tuple[str, str]]:
    with transaction(db.pipeline) as conn:
        fid = conn.execute(
            text("SELECT file_id FROM landing_source_file WHERE sha256 = :s"), {"s": sha}
        ).scalar() or add_file(conn, sha)
        stage_lines(conn, rows)
        return merge_lines(conn, file_id=int(fid), run_id=run_id, now=NOW)


def lines_in_core(db: Db) -> list[tuple]:
    with db.readonly.connect() as conn:
        return [
            tuple(r)
            for r in conn.execute(text("SELECT * FROM core_txn_line ORDER BY txn_no, line_no"))
        ]


def test_new_rows_load_and_report_affected_store_days(db: Db) -> None:
    affected = run_merge(db, H64, [line(1), line(1, 2), line(2)])
    assert affected == {("S012", "2026-12-01")}
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 3


def test_byte_identical_replay_changes_nothing(db: Db) -> None:
    run_merge(db, H64, [line(1), line(2)])
    before = lines_in_core(db)
    affected = run_merge(db, H64, [line(1), line(2)], run_id=2)
    assert affected == set()  # nothing changed -> no re-evaluation
    assert lines_in_core(db) == before
    assert scalar(db.readonly, "SELECT count(*) FROM core_key_conflict") == 0


def test_reexport_with_same_content_but_new_file_is_all_same(db: Db) -> None:
    run_merge(db, H64, [line(1), line(2)])
    before = lines_in_core(db)
    assert (
        run_merge(db, H64B, [line(1, src=9), line(2, src=9)]) == set()
    )  # different file, same records
    assert lines_in_core(db) == before


def test_overlapping_partial_and_full_resend_only_adds_missing_rows(db: Db) -> None:
    run_merge(db, H64, [line(1), line(2)])  # truncated file
    affected = run_merge(db, H64B, [line(1), line(2), line(3), line(4)])  # complete resend
    assert affected == {("S012", "2026-12-01")}
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 4


def test_conflicting_resend_is_recorded_and_never_overwrites(db: Db) -> None:
    run_merge(db, H64, [line(1, amount=1000)])
    original = lines_in_core(db)
    changed = line(1, amount=9999, h=H64B)
    assert run_merge(db, H64B, [changed]) == {("S012", "2026-12-01")}
    assert lines_in_core(db) == original  # ADR-003: existing row untouched
    row = scalar(db.readonly, "SELECT existing_hash || '>' || incoming_hash FROM core_key_conflict")
    assert row == f"{H64}>{H64B}"
    # replaying the conflicting file records the conflict once only (idempotent) and reports nothing new
    assert run_merge(db, H64B, [changed], run_id=3) == set()
    assert scalar(db.readonly, "SELECT count(*) FROM core_key_conflict") == 1


def test_same_key_twice_in_one_file_loads_neither_and_records_both(db: Db) -> None:
    rows = [line(1, amount=1000, h=H64, src=2), line(1, amount=2000, h=H64B, src=3), line(2)]
    affected = run_merge(db, H64, rows)
    assert affected == {("S012", "2026-12-01")}
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line WHERE txn_no = 1") == 0
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line WHERE txn_no = 2") == 1
    assert scalar(db.readonly, "SELECT count(*) FROM core_key_conflict") == 2
    run_merge(db, H64, rows, run_id=2)  # replay
    assert scalar(db.readonly, "SELECT count(*) FROM core_key_conflict") == 2


def test_failure_mid_transaction_rolls_back_everything(db: Db) -> None:
    with pytest.raises(RuntimeError, match="boom"), transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        stage_lines(conn, [line(1), line(2)])
        merge_lines(conn, file_id=fid, run_id=1, now=NOW)
        raise RuntimeError("boom")
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 0
    assert scalar(db.readonly, "SELECT count(*) FROM landing_source_file") == 0
    # a constraint violation part-way through also undoes earlier statements of the same unit
    with pytest.raises(DatabaseError), transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        stage_lines(conn, [line(1)])
        merge_lines(conn, file_id=fid, run_id=1, now=NOW)
        add_file(conn, H64)  # duplicate sha256
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 0


def test_concurrent_ingestion_of_the_same_file_is_serialised_and_idempotent(db: Db) -> None:
    rows = [line(n) for n in range(1, 41)]
    results: list[set] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(4)

    def worker(i: int) -> None:
        try:
            barrier.wait()
            with transaction(db.pipeline) as conn:
                fid = conn.execute(
                    text("SELECT file_id FROM landing_source_file WHERE sha256 = :s"), {"s": H64}
                ).scalar()
                if fid is None:
                    fid = add_file(conn, H64)
                stage_lines(conn, rows)
                results.append(merge_lines(conn, file_id=int(fid), run_id=i, now=NOW))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 40  # no duplicates
    assert scalar(db.readonly, "SELECT count(*) FROM landing_source_file") == 1
    assert sorted(len(r) for r in results) == [0, 0, 0, 1]  # exactly one writer changed anything


def test_concurrent_distinct_files_all_commit(db: Db) -> None:
    errors: list[BaseException] = []

    def worker(till: str, sha: str) -> None:
        try:
            with transaction(db.pipeline) as conn:
                fid = add_file(conn, sha, name=f"{till}.psv")
                stage_lines(conn, [line(n, till=till) for n in range(1, 31)])
                merge_lines(conn, file_id=fid, run_id=1, now=NOW)
        except BaseException as exc:
            errors.append(exc)

    tills = ["T01", "T02", "T03", "T04"]
    threads = [
        threading.Thread(target=worker, args=(t, f"{i:x}" * 64)) for i, t in enumerate(tills, 1)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors
    assert scalar(db.readonly, "SELECT count(*) FROM core_txn_line") == 120


def test_readers_are_not_blocked_by_an_open_write_transaction_wal(db: Db) -> None:
    with transaction(db.pipeline) as writer:
        add_file(writer, H64)  # uncommitted
        assert (
            scalar(db.readonly, "SELECT count(*) FROM landing_source_file") == 0
        )  # reader sees committed state
    assert scalar(db.readonly, "SELECT count(*) FROM landing_source_file") == 1


def test_second_writer_times_out_with_busy_error_not_corruption(db: Db) -> None:
    short = create_db_engine(db.path, DbRole.PIPELINE, busy_timeout_ms=200)
    try:
        with transaction(db.pipeline) as holder:
            add_file(holder, H64)
            with pytest.raises(DatabaseBusyError), transaction(short) as other:
                add_file(other, H64B)
        assert scalar(db.readonly, "SELECT count(*) FROM landing_source_file") == 1
    finally:
        short.dispose()


# ---------------------------------------------------------------- role isolation (replaces PostgreSQL GRANTs)
def test_api_role_can_only_insert_commands_cache_and_audit(db: Db) -> None:
    with transaction(db.api) as conn:
        conn.execute(
            text(
                "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) VALUES ('RELEASE','{}','u',:t)"
            ),
            {"t": "2026-12-02T00:00:00.000000Z"},
        )
    assert scalar(db.api, "SELECT count(*) FROM ops_command") == 1
    for sql in (
        "INSERT INTO core_txn_line (store_id) VALUES ('x')",
        "UPDATE recon_store_day_state SET status = 'FINAL'",
        "DELETE FROM publish_store_day_sales",
        "INSERT INTO landing_source_file (sha256) VALUES ('x')",
        "UPDATE ops_command SET status = 'DONE'",  # pipeline owns command status
        "DROP TABLE core_txn_line",
        "CREATE TABLE evil (x)",
        "ATTACH DATABASE ':memory:' AS evil",
    ):
        with pytest.raises(DatabaseError, match="not authorized"), transaction(db.api) as conn:
            conn.execute(text(sql))
    assert scalar(db.api, "SELECT count(*) FROM ops_command") == 1


def test_readonly_role_cannot_write_anything(db: Db) -> None:
    for sql in (
        "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) VALUES ('RELEASE','{}','u','x')",
        "DELETE FROM ref_store",
        "PRAGMA foreign_keys = OFF",
    ):
        with pytest.raises(DatabaseError), transaction(db.readonly) as conn:
            conn.execute(text(sql))


def test_pipeline_role_cannot_change_schema_or_disable_integrity(db: Db) -> None:
    for sql in (
        "DROP TABLE core_txn_line",
        "PRAGMA foreign_keys = OFF",
        "ALTER TABLE ref_store ADD COLUMN x TEXT",
    ):
        with pytest.raises(DatabaseError, match="not authorized"), transaction(db.pipeline) as conn:
            conn.execute(text(sql))
    with transaction(db.pipeline) as conn:  # but it can write business tables
        add_file(conn, H64)


def test_timestamps_are_utc_text_from_the_clock_not_the_database(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        add_file(conn, H64)
    assert (
        scalar(db.readonly, "SELECT first_received_at FROM landing_source_file")
        == "2026-12-02T00:05:00.000000Z"
    )
    with (
        pytest.raises(DatabaseError),
        transaction(db.pipeline) as conn,
    ):  # naive/garbage timestamps rejected
        conn.execute(text("UPDATE landing_source_file SET first_received_at = 'yesterday'"))
    assert datetime.fromisoformat("2026-12-02T00:05:00+00:00") == datetime(
        2026, 12, 2, 0, 5, tzinfo=UTC
    )
