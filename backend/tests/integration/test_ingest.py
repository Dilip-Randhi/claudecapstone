"""T07: file registry, archive, replay detection, rejects, crash safety (scenarios S02, S03 style)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import text

from posrecon.ingest import registry
from posrecon.ingest.crc import seal
from posrecon.merge import stage
from tests.integration.conftest import Db
from tests.integration.ingest_helpers import (
    FIXTURE,
    NAME,
    World,
    fixture_lines,
    header,
    join,
    reseal,
)

DAY = ("S012", "2026-12-01")


@pytest.fixture
def world(db: Db, tmp_path: Path) -> World:
    return World(db, tmp_path)


def row(world: World, sql: str, **params: object) -> tuple:  # type: ignore[type-arg]
    with world.db.pipeline.connect() as conn:
        return tuple(conn.execute(text(sql), params).one())


def test_new_file_is_archived_parsed_and_merged(world: World) -> None:
    raw = FIXTURE.read_bytes()
    res = world.ingest_one(NAME, raw)
    sha = hashlib.sha256(raw).hexdigest()
    assert (res.status, res.is_replay, res.sha256) == ("PARSED", False, sha)
    assert res.affected == {DAY}
    assert world.counts() == {
        "core_txn_line": 3, "core_txn_payment": 2, "core_till_trailer": 1, "core_key_conflict": 0,
    }  # fmt: skip
    assert list(world.incoming.iterdir()) == []
    assert [p.name for p in world.archive.iterdir()] == [f"{sha}.psv"]
    assert (world.archive / f"{sha}.psv").read_bytes() == raw
    meta = row(
        world,
        "SELECT store_id, till_id, business_date, file_seq, format_version, status, has_valid_trailer, "
        "record_rows, malformed_rows, reject_code, size_bytes, parsed_run_id FROM landing_source_file",
    )
    assert meta == ("S012", "T03", "2026-12-01", 1, "1.0", "PARSED", 1, 7, 0, None, len(raw), 1)
    assert row(world, "SELECT is_replay, received_name FROM landing_file_receipt") == (0, NAME)
    run = row(
        world,
        "SELECT status, mode, code_version, files_seen, files_new, files_replayed, files_rejected FROM ops_pipeline_run",
    )
    assert run == ("SUCCEEDED", "INCREMENTAL", "test", 1, 1, 0, 0)
    assert row(world, "SELECT count(*) FROM ops_pipeline_run WHERE finished_at IS NOT NULL") == (1,)


def test_s02_replay_same_name_changes_nothing_but_receipt(world: World) -> None:
    raw = FIXTURE.read_bytes()
    world.ingest_one(NAME, raw)
    before = world.fingerprint()
    res = world.ingest_one(NAME, raw)
    assert res.is_replay and res.affected == frozenset() and res.status == "PARSED"
    assert world.fingerprint() == before
    assert world.count("landing_source_file") == 1 and world.count("landing_file_receipt") == 2
    assert row(
        world, "SELECT is_replay FROM landing_file_receipt ORDER BY receipt_id DESC LIMIT 1"
    ) == (1,)
    assert len(list(world.archive.iterdir())) == 1
    assert row(
        world, "SELECT files_replayed, files_new FROM ops_pipeline_run ORDER BY run_id DESC LIMIT 1"
    ) == (1, 0)


def test_s03_same_bytes_under_another_name_is_a_replay(world: World) -> None:
    raw = FIXTURE.read_bytes()
    world.ingest_one(NAME, raw)
    before = world.fingerprint()
    res = world.ingest_one("POS_S012_T03_20261201_99_copy.psv", raw)
    assert res.is_replay and res.affected == frozenset()
    assert world.fingerprint() == before
    assert world.count("landing_source_file") == 1
    assert row(
        world, "SELECT received_name FROM landing_file_receipt ORDER BY receipt_id DESC LIMIT 1"
    ) == ("POS_S012_T03_20261201_99_copy.psv",)
    assert world.count("landing_rejected_row") == 0


@pytest.mark.parametrize(
    ("code", "name", "content"),
    [
        ("F01", NAME, b""),
        ("F01", NAME, b"\xff\xfe\x00\x00"),
        ("F02", NAME, "L|1|1|x\n"),
        ("F03", NAME, "H|1.0|S012\n"),
        ("F04", "POS_S099_T03_20261201_01.psv", join([seal(["H", "1.0", "S099", "T03", "2026-12-01", "01", "2026-12-02T00:12:09+05:30", "POSX-4.2"]), *fixture_lines()[1:]])),
        ("F04", "POS_S012_T09_20261201_01.psv", join([seal(["H", "1.0", "S012", "T09", "2026-12-01", "01", "2026-12-02T00:12:09+05:30", "POSX-4.2"]), *fixture_lines()[1:]])),
        ("F06", "POS_S012_T03_20261201_07.psv", FIXTURE.read_bytes()),
        ("F07", NAME, join([seal(["H", "2.0", "S012", "T03", "2026-12-01", "01", "2026-12-02T00:12:09+05:30", "POSX-4.2"]), *fixture_lines()[1:]])),
        ("F09", "POS_S012_T03_20261230_01.psv", join([seal(["H", "1.0", "S012", "T03", "2026-12-30", "01", "2026-12-30T00:12:09+05:30", "POSX-4.2"]), *fixture_lines()[1:]])),
    ],
)  # fmt: skip
def test_rejected_files_register_but_load_no_rows(
    world: World, code: str, name: str, content: bytes | str
) -> None:
    before = world.fingerprint()
    res = world.ingest_one(name, content)
    assert res.status == "REJECTED" and res.reject_code == code and res.affected == frozenset()
    assert world.fingerprint() == before
    assert all(n == 0 for n in world.counts().values())
    meta = row(
        world,
        "SELECT status, reject_code, reject_detail, has_valid_trailer FROM landing_source_file",
    )
    assert meta[:2] == ("REJECTED", code) and meta[2] and meta[3] is None
    assert world.count("landing_file_receipt") == 1
    assert row(world, "SELECT files_rejected FROM ops_pipeline_run") == (1,)


def test_f05_inactive_till_and_closed_store(world: World, db: Db) -> None:
    with db.admin.begin() as conn:
        conn.execute(
            text("INSERT INTO ref_till_closure VALUES ('S012','T03','2026-12-01','repair')")
        )
    assert world.ingest_one(NAME, FIXTURE.read_bytes()).reject_code == "F05"
    with db.admin.begin() as conn:
        conn.execute(text("DELETE FROM ref_till_closure"))
        conn.execute(text("INSERT INTO ref_store_closure VALUES ('S012','2026-12-01','holiday')"))
    assert (
        world.ingest_one("POS_S012_T03_20261201_01.psv", FIXTURE.read_bytes() + b"\n").reject_code
        == "F05"
    )
    with db.admin.begin() as conn:
        conn.execute(text("DELETE FROM ref_store_closure"))
        conn.execute(text("UPDATE ref_till SET active_to = '2026-11-30' WHERE till_id = 'T03'"))
    assert (
        world.ingest_one("POS_S012_T03_20261201_01.psv", FIXTURE.read_bytes() + b"\n\n").reject_code
        == "F05"
    )
    with db.admin.begin() as conn:
        conn.execute(text("UPDATE ref_till SET active_to = NULL"))
        conn.execute(text("UPDATE ref_store SET closed_on = '2026-12-01'"))
    assert (
        world.ingest_one(
            "POS_S012_T03_20261201_01.psv", FIXTURE.read_bytes() + b"\n\n\n"
        ).reject_code
        == "F05"
    )


def test_f08_oversize_file_rejected_without_loading(world: World) -> None:
    path = world.incoming / NAME
    with path.open("wb") as fh:
        fh.truncate(50 * 1024 * 1024 + 1)
    batch = world.ingest()
    assert batch.results[0].reject_code == "F08" and all(n == 0 for n in world.counts().values())
    assert row(world, "SELECT size_bytes FROM landing_source_file") == (50 * 1024 * 1024 + 1,)


def test_malformed_rows_are_recorded_and_valid_rows_still_load(world: World) -> None:
    lines = fixture_lines()
    lines[1] = lines[1].replace("399800", "399801")  # E01
    res = world.ingest_one(NAME, join(lines))
    assert res.status == "PARSED" and res.affected == {DAY}
    assert world.counts()["core_txn_line"] == 2
    assert row(
        world, "SELECT source_line_no, error_code, raw_excerpt FROM landing_rejected_row"
    ) == (2, "E01", lines[1])
    assert row(world, "SELECT malformed_rows FROM landing_source_file") == (1,)


def test_truncated_file_is_incomplete_but_valid_rows_load(world: World) -> None:
    res = world.ingest_one(NAME, join(fixture_lines()[:4]))
    assert res.status == "PARSED_INCOMPLETE"
    assert world.counts() == {
        "core_txn_line": 2, "core_txn_payment": 1, "core_till_trailer": 0, "core_key_conflict": 0,
    }  # fmt: skip
    assert row(world, "SELECT has_valid_trailer FROM landing_source_file") == (0,)


def test_archive_is_immutable_and_named_by_digest_only(world: World) -> None:
    raw = FIXTURE.read_bytes()
    world.ingest_one(NAME, raw)
    archived = next(world.archive.iterdir())
    assert archived.name == hashlib.sha256(raw).hexdigest() + ".psv"
    with pytest.raises(PermissionError):
        archived.open("ab")
    world.ingest_one("other-name.psv", raw)  # replay: never rewrites the archive
    assert archived.read_bytes() == raw and len(list(world.archive.iterdir())) == 1
    assert not [p for p in world.archive.iterdir() if p.name.startswith(".")]
    assert row(world, "SELECT stored_path FROM landing_source_file") == (str(archived),)


def test_archive_file_never_overwrites_existing(tmp_path: Path) -> None:
    src = tmp_path / "a.psv"
    src.write_bytes(b"hello")
    sha, final, size = registry.archive_file(src, tmp_path / "arch")
    assert (sha, size) == (hashlib.sha256(b"hello").hexdigest(), 5)
    mtime = final.stat().st_mtime_ns
    registry.archive_file(src, tmp_path / "arch")
    assert final.stat().st_mtime_ns == mtime and len(list((tmp_path / "arch").iterdir())) == 1


def test_crash_mid_file_leaves_nothing_and_file_stays_incoming(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = world.fingerprint()
    real = stage.merge_payments

    def boom(conn, **kw):  # type: ignore[no-untyped-def]
        real(conn, **kw)  # payments already inserted in this transaction ...
        raise RuntimeError("simulated crash")  # ... then the process "dies"

    monkeypatch.setattr(stage, "merge_payments", boom)
    world.drop(NAME, FIXTURE.read_bytes())
    with pytest.raises(RuntimeError, match="simulated crash"):
        world.ingest()
    assert world.fingerprint() == before
    assert all(
        world.count(t) == 0
        for t in ("landing_source_file", "landing_file_receipt", "landing_rejected_row")
    )
    assert all(n == 0 for n in world.counts().values())
    assert (world.incoming / NAME).exists()
    assert row(world, "SELECT status, error FROM ops_pipeline_run") == (
        "FAILED",
        "RuntimeError: simulated crash",
    )
    monkeypatch.undo()
    batch = world.ingest()  # next run simply continues
    assert batch.results[0].status == "PARSED" and world.counts()["core_txn_line"] == 3


def test_discover_files_orders_by_arrival_and_skips_temp_and_hidden(world: World) -> None:
    import os

    a = world.drop("b.psv", "x")
    b = world.drop("a.psv", "x")
    world.drop(".hidden", "x")
    world.drop("c.psv.tmp", "x")
    (world.incoming / "sub").mkdir()
    os.utime(a, ns=(1_000_000_000, 1_000_000_000))
    os.utime(b, ns=(2_000_000_000, 2_000_000_000))
    assert [p.name for p in registry.discover_files(world.incoming)] == ["b.psv", "a.psv"]
    assert registry.discover_files(world.incoming / "missing") == []


def test_fingerprint_is_deterministic_and_ignores_logs(world: World) -> None:
    empty = world.fingerprint()
    assert world.fingerprint() == empty
    world.ingest_one(NAME, FIXTURE.read_bytes())
    loaded = world.fingerprint()
    assert loaded != empty
    world.ingest_one("copy.psv", FIXTURE.read_bytes())  # grows landing/ops only
    assert world.fingerprint() == loaded


def test_run_recorder_rejects_unknown_mode_and_counter(world: World) -> None:
    from posrecon.ops import runs

    with pytest.raises(ValueError, match="mode"):
        runs.start_run(world.db.pipeline, world.clock, mode="NOPE", code_version="x")
    rid = runs.start_run(
        world.db.pipeline, world.clock, mode="BACKFILL", code_version="x", params={"a": 1}
    )
    with pytest.raises(ValueError, match="counters"):
        runs.finish_run(world.db.pipeline, world.clock, rid, {"bogus": 1})
    runs.finish_run(world.db.pipeline, world.clock, rid, {"files_seen": 3})
    assert row(world, "SELECT status, params, files_seen FROM ops_pipeline_run WHERE run_id = :r", r=rid) == (
        "SUCCEEDED", '{"a": 1}', 3,
    )  # fmt: skip


def test_reexport_header_variants_do_not_collide_on_name(world: World) -> None:
    res = world.ingest_one(
        "POS_S012_T03_20261201_02.psv", join([header("02"), *fixture_lines()[1:]])
    )
    assert res.status == "PARSED"
    assert reseal(fixture_lines()[1], **{"7": "199900"}) == fixture_lines()[1]
