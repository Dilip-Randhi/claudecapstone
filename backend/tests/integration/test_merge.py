"""T08: staging + merge for lines, payments, trailers (scenarios S04, S11, S12 core assertions)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from posrecon.db.engine import transaction
from posrecon.ingest.crc import seal
from posrecon.ingest.model import FileStatus, ParseResult
from posrecon.merge.conflicts import open_conflict_count
from posrecon.merge.stage import merge_file
from posrecon.ops.fingerprint import db_fingerprint
from tests.integration.conftest import Db
from tests.integration.ingest_helpers import (
    FIXTURE,
    NAME,
    NOW,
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


def table_rows(world: World, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    with world.db.pipeline.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


def test_s04_reexport_new_seq_and_generated_at_is_all_same(world: World) -> None:
    world.ingest_one(NAME, FIXTURE.read_bytes())
    before_fp = world.fingerprint()
    before_counts = world.counts()
    reexport = join([header("02", "2026-12-03T01:00:00+05:30", "POSX-9.9"), *fixture_lines()[1:]])
    res = world.ingest_one("POS_S012_T03_20261201_02.psv", reexport)
    assert res.status == "PARSED" and not res.is_replay
    assert res.affected == frozenset()  # all rows SAME: nothing to re-evaluate
    assert world.fingerprint() == before_fp and world.counts() == before_counts
    assert world.count("landing_source_file") == 2


def test_s11_conflicting_resend_leaves_core_untouched_and_records_once(world: World) -> None:
    world.ingest_one(NAME, FIXTURE.read_bytes())
    lines_before = table_rows(world, "SELECT * FROM core_txn_line ORDER BY txn_no, line_no")
    lines = fixture_lines()
    lines[1] = reseal(lines[1], **{"7": "100000", "9": "200000"})  # valid row, different content
    lines[3] = reseal(lines[3], **{"4": "449801"})  # payment differs
    lines[6] = reseal(lines[6], **{"7": "349801"})  # trailer differs
    bad = join(lines)
    res = world.ingest_one("POS_S012_T03_20261201_02.psv", bad.replace(lines[0], header("02")))
    assert res.affected == {DAY}
    assert table_rows(world, "SELECT * FROM core_txn_line ORDER BY txn_no, line_no") == lines_before
    ents = table_rows(
        world, "SELECT entity, natural_key, resolution FROM core_key_conflict ORDER BY entity"
    )
    assert ents == [
        ("LINE", "txn=1|line=1", "OPEN"),
        ("PAYMENT", "txn=1|tender=1", "OPEN"),
        ("TRAILER", "trailer", "OPEN"),
    ]
    row = table_rows(
        world,
        "SELECT existing_hash, existing_file_id, incoming_file_id, incoming_row FROM core_key_conflict WHERE entity = 'LINE'",
    )[0]
    assert row[0] != "" and row[1] == 1 and row[2] == 2 and '"unit_price_paise":100000' in row[3]
    assert (
        table_rows(world, "SELECT amount_paise FROM core_txn_payment WHERE txn_no = 1")[0][0]
        == 449800
    )
    with world.db.pipeline.connect() as conn:
        assert open_conflict_count(conn, store_id="S012", business_date="2026-12-01") == 3
    # exact replay of the conflicting bytes, and the same conflicting content in yet another file:
    fp = world.fingerprint()
    again = world.ingest_one("replay.psv", bad.replace(lines[0], header("02")))
    assert again.is_replay and world.fingerprint() == fp
    third = world.ingest_one("POS_S012_T03_20261201_03.psv", bad.replace(lines[0], header("03")))
    assert third.affected == frozenset() and world.count("core_key_conflict") == 3
    assert world.fingerprint() == fp


def test_s12_duplicate_key_in_one_file_with_different_content_loads_neither(world: World) -> None:
    lines = fixture_lines()
    dup_line = reseal(
        lines[1], **{"7": "100000", "9": "200000"}
    )  # same (txn 1, line 1), other price
    dup_pay = reseal(lines[3], **{"4": "1"})  # same (txn 1, tender 1), other amount
    body = [lines[0], lines[1], dup_line, *lines[2:4], dup_pay, *lines[4:-1]]
    z = reseal(lines[-1], **{"1": str(len(body) + 1)})
    res = world.ingest_one(NAME, join([*body, z]))
    assert res.status == "PARSED" and res.affected == {DAY}
    assert table_rows(world, "SELECT txn_no, line_no FROM core_txn_line ORDER BY 1, 2") == [
        (1, 2),
        (2, 1),
    ]
    assert table_rows(world, "SELECT txn_no, tender_seq FROM core_txn_payment") == [(2, 1)]
    got = table_rows(
        world,
        "SELECT entity, natural_key, count(*) FROM core_key_conflict GROUP BY 1, 2 ORDER BY 1",
    )
    assert got == [("LINE", "txn=1|line=1", 2), ("PAYMENT", "txn=1|tender=1", 2)]
    assert table_rows(world, "SELECT count(DISTINCT incoming_hash) FROM core_key_conflict") == [
        (4,)
    ]
    fp = world.fingerprint()
    world.ingest_one("POS_S012_T03_20261201_02.psv", join([header("02"), *body[1:], z]))
    assert world.count("core_key_conflict") == 4 and world.fingerprint() == fp  # idempotent


def test_duplicate_identical_rows_in_one_file_load_once(world: World) -> None:
    lines = fixture_lines()
    body = [*lines[:2], lines[1], *lines[2:-1]]
    z = reseal(lines[-1], **{"1": str(len(body) + 1)})
    res = world.ingest_one(NAME, join([*body, z]))
    assert res.status == "PARSED" and world.counts()["core_txn_line"] == 3
    assert world.count("core_key_conflict") == 0
    assert table_rows(
        world, "SELECT source_line_no FROM core_txn_line WHERE txn_no = 1 AND line_no = 1"
    ) == [(2,)]


def test_overlapping_partial_then_full_resend(world: World) -> None:
    lines = fixture_lines()
    partial = world.ingest_one(NAME, join(lines[:4]))
    assert partial.status == "PARSED_INCOMPLETE" and partial.affected == {DAY}
    full = world.ingest_one("POS_S012_T03_20261201_02.psv", join([header("02"), *lines[1:]]))
    assert full.status == "PARSED" and full.affected == {DAY}  # trailer + remaining rows are NEW
    assert world.counts() == {
        "core_txn_line": 3, "core_txn_payment": 2, "core_till_trailer": 1, "core_key_conflict": 0,
    }  # fmt: skip
    # overlap rows keep their FIRST source file; new rows point at the full file
    assert table_rows(
        world, "SELECT line_no, source_file_id FROM core_txn_line ORDER BY txn_no, line_no"
    ) == [(1, 1), (2, 1), (1, 2)]
    again = world.ingest_one("POS_S012_T03_20261201_03.psv", join([header("03"), *lines[1:]]))
    assert again.affected == frozenset()


def test_full_then_partial_resend_changes_nothing(world: World) -> None:
    lines = fixture_lines()
    world.ingest_one(NAME, FIXTURE.read_bytes())
    fp = world.fingerprint()
    res = world.ingest_one("POS_S012_T03_20261201_02.psv", join([header("02"), *lines[1:4]]))
    assert res.status == "PARSED_INCOMPLETE" and res.affected == frozenset()
    assert world.fingerprint() == fp


def test_out_of_order_days_each_report_their_own_store_day(world: World, db: Db) -> None:
    def shifted(line: str) -> str:
        f = line.rsplit("|", 1)[0].split("|")
        f = [x.replace("2026-12-01", "2026-12-02") for x in f]
        return seal(f)

    day2 = [shifted(ln) for ln in fixture_lines()]
    world.clock.set(NOW.replace(day=5))
    late = world.ingest_one("POS_S012_T03_20261202_01.psv", join(day2))
    early = world.ingest_one(NAME, FIXTURE.read_bytes())
    assert late.affected == {("S012", "2026-12-02")} and early.affected == {DAY}
    assert world.counts()["core_txn_line"] == 6
    assert table_rows(world, "SELECT business_date, count(*) FROM core_txn_line GROUP BY 1 ORDER BY 1") == [
        ("2026-12-01", 3), ("2026-12-02", 3),
    ]  # fmt: skip


def test_merge_file_refuses_rejected_files(world: World) -> None:
    with transaction(world.db.pipeline) as conn, pytest.raises(ValueError, match="REJECTED"):
        merge_file(conn, ParseResult(FileStatus.REJECTED), 1, 1, NOW)


def test_money_columns_are_integers_in_core(world: World) -> None:
    world.ingest_one(NAME, FIXTURE.read_bytes())
    types = table_rows(
        world,
        "SELECT typeof(unit_price_paise), typeof(discount_paise), typeof(line_amount_paise) FROM core_txn_line",
    )
    assert set(types) == {("integer", "integer", "integer")}
    assert table_rows(
        world, "SELECT typeof(net_sales_paise), typeof(cash_paise) FROM core_till_trailer"
    ) == [("integer", "integer")]
    assert db_fingerprint(world.db.pipeline)
