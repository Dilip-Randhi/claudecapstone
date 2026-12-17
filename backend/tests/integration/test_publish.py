"""T12/T13 integration on real SQLite files with generator output: versions, figures_hash, lineage,
restatements, as-of, invariants I1-I6, finalisation, overdue and till closure.

Scenario coverage (library level; the YAML runner covers the same scenarios end to end): S01, S04, S07, S08, S09,
S10, S13, S20, plus RESEND_COMPLETION, under_review and the append-only guarantees.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from eval.filebuild import empty_day
from generator.catalogue import build_prices
from generator.format import file_name, render_records
from generator.simulate import Totals, compute_totals, simulate_till_day
from posrecon.db.engine import transaction
from posrecon.ops import runs
from posrecon.ops.invariants import check_all
from posrecon.publish.lineage import lineage_of, lines_of_file
from posrecon.publish.publish import figures_as_of, version_history
from posrecon.publish.restatement import list_restatements
from posrecon.recon.evaluate import evaluate_store_day, reconcile_affected
from posrecon.recon.finalise import (
    TillClosureError,
    finalise_due,
    record_till_closure,
    remove_till_closure,
    run_finalise,
)
from tests.integration.conftest import Db
from tests.integration.ingest_helpers import World, join, reseal

DAY = date(2026, 12, 1)
PRICES = build_prices(7)
TILLS = ("T01", "T02", "T03", "T04")
STORE, D = "S012", "2026-12-01"


def day_of(till: str, day: date = DAY) -> tuple[str, list[str], Totals]:
    td = simulate_till_day(7, STORE, till, day, False, PRICES)
    totals = compute_totals(td)
    return file_name(td), render_records(td, totals), totals


def totals_of(tills: tuple[str, ...]) -> Totals:
    parts = [day_of(t)[2] for t in tills]
    return Totals(*(sum(getattr(p, f) for p in parts) for f in Totals.__dataclass_fields__))  # type: ignore[arg-type]


@pytest.fixture
def world(db: Db, tmp_path: Path) -> World:
    return World(db, tmp_path)


def drop(world: World, till: str, lines: list[str] | None = None) -> None:
    name, recs, _ = day_of(till)
    world.drop(name, join(lines if lines is not None else recs))


def rows(world: World, sql: str, **params: object) -> list[tuple]:  # type: ignore[type-arg]
    with world.db.pipeline.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql), params)]


def versions(world: World) -> list[tuple]:  # type: ignore[type-arg]
    return rows(
        world,
        "SELECT version, status, net_sales_paise, tills_reported, tills_expected, superseded_at IS NULL "
        "FROM publish_store_day_sales WHERE store_id = 'S012' AND business_date = '2026-12-01' "
        "ORDER BY version",
    )


def restatements(world: World) -> list[dict[str, object]]:
    with world.db.pipeline.connect() as conn:
        return list_restatements(conn)


def invariants_hold(world: World) -> None:
    with world.db.pipeline.connect() as conn:
        assert [str(v) for v in check_all(conn)] == []


def set_ist(world: World, y: int, m: int, d: int, hh: int = 0, mm: int = 0) -> None:
    world.clock.set(datetime(y, m, d, hh, mm, tzinfo=UTC) - timedelta(hours=5, minutes=30))


def evaluate_now(world: World):  # type: ignore[no-untyped-def]
    run_id = runs.start_run(world.db.pipeline, world.clock, mode="FINALISE", code_version="test")
    return evaluate_store_day(world.db.pipeline, world.clock, STORE, D, run_id=run_id)


def resend(name: str, recs: list[str]) -> tuple[str, str]:
    """A complete second file (sequence 02) for the same till-day."""
    return name.replace("_01.psv", "_02.psv"), join([reseal(recs[0], **{"5": "02"}), *recs[1:]])


# ------------------------------------------------------------------------------------------ S01 / S04
def test_s01_clean_day_publishes_provisional_v1_equal_to_generator_totals(world: World) -> None:
    for t in TILLS:
        drop(world, t)
    world.ingest()
    want = totals_of(TILLS)
    assert versions(world) == [(1, "PROVISIONAL", want.net, 4, 4, 1)]
    got = rows(
        world,
        "SELECT sales_paise, returns_paise, discount_paise, net_sales_paise, cash_paise, card_paise, "
        "upi_paise, txn_count, line_count, is_override FROM publish_store_day_sales",
    )[0]
    assert got == (
        want.sales, want.returns, want.discount, want.net, want.cash, want.card, want.upi,
        want.txn_count, want.line_count, 0,
    )  # fmt: skip
    assert rows(world, "SELECT current_version, under_review FROM recon_store_day_state") == [
        (1, 0)
    ]
    assert world.count("publish_restatement") == 0
    # lineage: one file per till, sums equal the published figures, every line resolves to file + line
    with world.db.pipeline.connect() as conn:
        lin = lineage_of(conn, STORE, D, 1)
        assert sorted(r.till_id for r in lin) == list(TILLS)
        assert sum(r.net_paise for r in lin) == want.net
        assert sum(r.line_rows for r in lin) == want.line_count
        resolved = [ln for r in lin for ln in lines_of_file(conn, STORE, D, r.file_id)]
        assert len(resolved) == want.line_count
        assert all(ln.source_line_no > 1 for ln in resolved)
    invariants_hold(world)


def test_s04_recompute_and_reexport_create_no_new_version_or_restatement(world: World) -> None:
    for t in TILLS:
        drop(world, t)
    world.ingest()
    fp = world.fingerprint()
    for _ in range(2):
        out = evaluate_now(world)
        assert out.publication is not None and out.publication.published is False
        assert world.fingerprint() == fp
    name, recs, _ = day_of("T01")  # re-export: new header timestamp / sequence, same rows
    world.drop(
        name.replace("_01.psv", "_02.psv"),
        join([reseal(recs[0], **{"5": "02", "6": "2026-12-03T01:00:00+05:30"}), *recs[1:]]),
    )
    world.ingest()
    assert world.fingerprint() == fp
    assert len(versions(world)) == 1 and world.count("publish_restatement") == 0


# ------------------------------------------------------------------------------------------ S07
def test_s07_complete_resend_after_truncation_publishes_figures_equal_totals(world: World) -> None:
    name, recs, totals = day_of("T01")
    world.drop(name, join(recs[: len(recs) // 2])[:-7])
    world.ingest()
    assert versions(world) == []  # QUARANTINED, never published
    assert rows(world, "SELECT status, under_review FROM recon_store_day_state") == [
        ("QUARANTINED", 0)
    ]
    world.drop(*resend(name, recs))
    world.ingest()
    assert versions(world) == [(1, "PROVISIONAL", totals.net, 1, 4, 1)]
    assert world.count("publish_restatement") == 0  # no version existed before
    invariants_hold(world)


# ------------------------------------------------------------------------------------------ S08
def test_s08_late_till_file_restates_with_delta_and_as_of_before_is_v1(world: World) -> None:
    for t in ("T01", "T02"):
        drop(world, t)
    world.ingest()
    t_v1 = world.clock.now()
    world.clock.advance(timedelta(hours=14))
    drop(world, "T03")
    world.ingest()
    t_v2 = world.clock.now()
    t03 = day_of("T03")[2]
    base = totals_of(("T01", "T02"))
    assert versions(world) == [
        (1, "PROVISIONAL", base.net, 2, 4, 0),
        (2, "PROVISIONAL", base.net + t03.net, 3, 4, 1),
    ]
    (r,) = restatements(world)
    assert (r["from_version"], r["to_version"], r["reason_code"], r["severity"]) == (
        1, 2, "LATE_FILE", "INFO",
    )  # fmt: skip
    assert r["delta_paise"] == t03.net and r["was_final"] == 0
    file_t03 = rows(world, "SELECT file_id FROM landing_source_file WHERE till_id = 'T03'")[0][0]
    assert r["trigger_file_id"] == file_t03
    with world.db.pipeline.connect() as conn:
        before = figures_as_of(conn, t_v1 + timedelta(minutes=1), store_id=STORE, business_date=D)
        after = figures_as_of(conn, t_v2, store_id=STORE, business_date=D)
        nothing = figures_as_of(conn, t_v1 - timedelta(hours=1))
        assert [x["version"] for x in before] == [1] and [x["version"] for x in after] == [2]
        assert nothing == []
        assert [h["version"] for h in version_history(conn, STORE, D)] == [1, 2]
        assert (
            len(lineage_of(conn, STORE, D, 1)) == 2
        )  # lineage of the superseded version is intact
        assert len(lineage_of(conn, STORE, D, 2)) == 3
    invariants_hold(world)


# ------------------------------------------------------------------------------------------ S13
def test_s13_out_of_order_days_publish_each_once_without_restatement(world: World) -> None:
    n2, r2, t2 = day_of("T01", date(2026, 12, 2))
    world.drop(n2, join(r2))
    world.ingest()
    n1, r1, t1 = day_of("T01")
    world.drop(n1, join(r1))
    world.ingest()
    assert rows(
        world,
        "SELECT business_date, version, net_sales_paise FROM publish_store_day_sales ORDER BY 1",
    ) == [("2026-12-01", 1, t1.net), ("2026-12-02", 1, t2.net)]
    assert world.count("publish_restatement") == 0
    invariants_hold(world)


# ------------------------------------------------------------------------------------------ S20
def test_s20_zero_transaction_till_counts_towards_completeness_with_net_zero(world: World) -> None:
    data, _ = empty_day(STORE, "T01", DAY)
    world.drop("POS_S012_T01_20261201_01.psv", data)
    for t in ("T02", "T03", "T04"):
        drop(world, t)
    world.ingest()
    want = totals_of(("T02", "T03", "T04"))
    assert versions(world) == [(1, "PROVISIONAL", want.net, 4, 4, 1)]
    with world.db.pipeline.connect() as conn:
        lin = lineage_of(conn, STORE, D, 1)
    zero = [r for r in lin if r.till_id == "T01"]
    assert len(zero) == 1 and zero[0].net_paise == 0 and zero[0].line_rows == 0  # trailer-only file
    invariants_hold(world)


# ------------------------------------------------------------------------------------------ under review
def test_quarantine_keeps_last_version_under_review_then_resend_restates_resend_completion(
    world: World,
) -> None:
    for t in ("T01", "T02"):
        drop(world, t)
    world.ingest()
    name, recs, t03 = day_of("T03")
    world.drop(name, join(recs[:-1]))  # Z missing: R01 fails, case opens
    world.ingest()
    sql = "SELECT status, under_review, current_version FROM recon_store_day_state"
    assert rows(world, sql) == [("QUARANTINED", 1, 1)]
    assert len(versions(world)) == 1  # nothing new published, v1 still current
    assert rows(world, "SELECT pipeline_status, under_review FROM publish_v_store_day_current") == [
        ("QUARANTINED", 1)
    ]
    invariants_hold(world)
    world.drop(*resend(name, recs))
    world.ingest()
    assert [v[:2] for v in versions(world)] == [(1, "PROVISIONAL"), (2, "PROVISIONAL")]
    (r,) = restatements(world)
    assert r["reason_code"] == "RESEND_COMPLETION" and r["delta_paise"] == t03.net
    assert rows(world, sql) == [("PROVISIONAL", 0, 2)]
    invariants_hold(world)


def test_backfill_run_mode_gives_reason_backfill(world: World) -> None:
    for t in ("T01", "T02"):
        drop(world, t)
    world.ingest()
    name, recs, _ = day_of("T03")
    world.drop(name, join(recs))
    # ingest only (no reconcile), then republish inside a BACKFILL-mode run: reason BACKFILL
    from posrecon.ingest.registry import ingest_incoming

    world.clock.advance(timedelta(seconds=1))
    batch = ingest_incoming(
        world.db.pipeline,
        world.incoming,
        world.archive,
        world.clock,
        code_version="test",
        mode="BACKFILL",
    )
    assert [r["reason_code"] for r in restatements(world)] == ["BACKFILL"]
    assert batch.run_id > 0
    invariants_hold(world)


# ------------------------------------------------------------------------------------------ append-only
def test_published_rows_are_append_only(world: World) -> None:
    drop(world, "T01")
    world.ingest()
    for sql in (
        "UPDATE publish_store_day_sales SET net_sales_paise = 1, sales_paise = 1, cash_paise = 0, "
        "card_paise = 0, upi_paise = 1, returns_paise = 0",
        "DELETE FROM publish_store_day_sales",
        "UPDATE publish_figure_lineage SET net_paise = 0",
        "DELETE FROM publish_figure_lineage",
    ):
        with pytest.raises(DatabaseError), transaction(world.db.pipeline) as conn:
            conn.execute(text(sql))


# ------------------------------------------------------------------------------------------ S10 / S09
def test_s10_till_never_arrives_overdue_never_final_then_closure_finalises(world: World) -> None:
    for t in ("T01", "T02", "T03"):
        drop(world, t)
    world.ingest()
    want = totals_of(("T01", "T02", "T03"))
    # before the cutoff: nothing is due, nothing overdue
    set_ist(world, 2026, 12, 3, 5, 59)
    run_id = runs.start_run(world.db.pipeline, world.clock, mode="FINALISE", code_version="test")
    assert finalise_due(world.db.pipeline, world.clock, run_id=run_id).evaluated == 0
    # at the cutoff: T04 missing -> stays PROVISIONAL, flagged overdue, reported once as newly flagged
    set_ist(world, 2026, 12, 3, 6, 0)
    s1 = run_finalise(world.db.pipeline, world.clock, code_version="test")
    (ov,) = s1.overdue
    assert (ov.store_id, ov.business_date, ov.missing_tills, ov.newly_flagged) == (
        STORE, D, ("T04",), True,
    )  # fmt: skip
    assert s1.finalised == () and versions(world) == [(1, "PROVISIONAL", want.net, 3, 4, 1)]
    assert rows(world, "SELECT status, overdue FROM recon_store_day_state") == [("PROVISIONAL", 1)]
    fp = world.fingerprint()
    s2 = run_finalise(world.db.pipeline, world.clock, code_version="test")
    assert s2.overdue[0].newly_flagged is False and world.fingerprint() == fp  # idempotent job
    # an admin records the closure; the next finalise run makes it FINAL with 3/3 expected tills
    set_ist(world, 2026, 12, 4, 0, 5)
    assert record_till_closure(world.db.admin, STORE, "T04", D, "till out of service") is True
    assert record_till_closure(world.db.admin, STORE, "T04", D, "till out of service") is False
    s3 = run_finalise(world.db.pipeline, world.clock, code_version="test")
    assert s3.finalised == ((STORE, D),) and s3.overdue == ()
    assert versions(world) == [
        (1, "PROVISIONAL", want.net, 3, 4, 0),
        (2, "FINAL", want.net, 3, 3, 1),
    ]
    assert world.count("publish_restatement") == 0  # same figures: status change only
    assert rows(world, "SELECT status, overdue, tills_expected FROM recon_store_day_state") == [
        ("FINAL", 0, 3)
    ]
    with world.db.pipeline.connect() as conn:  # as-of shows exactly when it became final
        assert figures_as_of(conn, world.clock.now())[0]["status"] == "FINAL"
        earlier = figures_as_of(conn, world.clock.now() - timedelta(hours=12))
        assert earlier[0]["status"] == "PROVISIONAL"
    invariants_hold(world)


def test_till_closure_is_refused_for_a_till_that_traded_or_is_unknown(world: World) -> None:
    drop(world, "T01")
    world.ingest()
    with pytest.raises(TillClosureError):
        record_till_closure(world.db.admin, STORE, "T01", D, "no")
    with pytest.raises(TillClosureError):
        record_till_closure(world.db.admin, STORE, "T99", D, "no")
    with pytest.raises(TillClosureError):
        record_till_closure(world.db.admin, STORE, "T02", D, " ")
    assert world.count("ref_till_closure") == 0


def test_s09_late_data_after_final_publishes_new_final_with_high_restatement(world: World) -> None:
    for t in ("T01", "T02", "T03"):
        drop(world, t)
    world.ingest()
    set_ist(world, 2026, 12, 4, 0, 5)
    record_till_closure(world.db.admin, STORE, "T04", D, "recorded in error")
    run_finalise(world.db.pipeline, world.clock, code_version="test")
    assert versions(world)[-1][:2] == (2, "FINAL")
    # the closure was wrong: master data is corrected, the till's file arrives late
    assert remove_till_closure(world.db.admin, STORE, "T04", D) is True
    set_ist(world, 2026, 12, 20, 10, 0)
    drop(world, "T04")
    world.ingest()
    t04 = day_of("T04")[2]
    base = totals_of(("T01", "T02", "T03"))
    assert versions(world)[-1] == (3, "FINAL", base.net + t04.net, 4, 4, 1)
    (r,) = restatements(world)
    assert (r["from_version"], r["to_version"], r["old_status"], r["new_status"]) == (
        2, 3, "FINAL", "FINAL",
    )  # fmt: skip
    assert (r["severity"], r["was_final"], r["reason_code"], r["delta_paise"]) == (
        "HIGH", 1, "LATE_FILE", t04.net,
    )  # fmt: skip
    # FINAL stays FINAL (no downgrade): only the two transitions of the first run
    assert rows(world, "SELECT count(*) FROM recon_state_transition")[0][0] == 2
    invariants_hold(world)


def test_after_decision_hook_receives_publication_and_overdue(world: World) -> None:
    seen: list[tuple[object, object]] = []
    for t in ("T01", "T02"):
        drop(world, t)
    world.ingest()
    set_ist(world, 2026, 12, 4, 0, 5)
    run_id = runs.start_run(world.db.pipeline, world.clock, mode="FINALISE", code_version="test")
    reconcile_affected(
        world.db.pipeline,
        world.clock,
        {(STORE, D)},
        run_id=run_id,
        after_decision=lambda conn, o: seen.append((o.publication, o.overdue)),
    )
    pub, ov = seen[0]
    assert pub is not None and pub.published is False and pub.version == 1  # type: ignore[attr-defined]
    assert ov is not None and ov.overdue and ov.missing_tills == ("T03", "T04")  # type: ignore[attr-defined]


# ------------------------------------------------------------------------------------------ invariants
def _admin(world: World, sql: str, **params: object) -> None:
    with transaction(world.db.admin) as conn:
        conn.execute(text(sql), params)


def _codes(world: World) -> set[str]:
    with world.db.pipeline.connect() as conn:
        return {v.invariant for v in check_all(conn)}


_V = (
    "INSERT INTO publish_store_day_sales (store_id, business_date, version, status, sales_paise, "
    "returns_paise, discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, txn_count, "
    "line_count, tills_expected, tills_reported, figures_hash, published_run_id, published_at) "
    "VALUES ('S012', '2026-12-01', :v, 'PROVISIONAL', 5, 0, 0, 5, 5, 0, 0, 1, 1, 4, 1, :h, 1, "
    "'2026-12-03T00:00:00.000000Z')"
)
_SUPERSEDE_V1 = (
    "UPDATE publish_store_day_sales SET superseded_at = '2026-12-03T00:00:00.000000Z' "
    "WHERE version = 1"
)


def test_invariants_hold_on_clean_data_and_i6_detects_a_stuck_file(world: World) -> None:
    for t in ("T01", "T02"):
        drop(world, t)
    world.ingest()
    assert _codes(world) == set()
    _admin(
        world,
        "INSERT INTO landing_source_file (sha256, original_name, stored_path, size_bytes, "
        "first_received_at) VALUES (:h, 'x', 'x', 1, '2026-12-02T00:00:00.000000Z')",
        h="c" * 64,
    )
    assert _codes(world) == {"I6"}


def test_invariants_i1_i2_i3_detect_a_gap_and_missing_lineage(world: World) -> None:
    drop(world, "T01")
    world.ingest()
    _admin(world, _SUPERSEDE_V1)
    _admin(world, _V, v=3, h="d" * 64)  # versions 1, 3: not contiguous; v3 has no lineage
    assert {"I2", "I3"} <= _codes(world)


def test_invariants_i5_and_i4_detect_missing_restatement_and_stray_case(world: World) -> None:
    drop(world, "T01")
    world.ingest()
    _admin(world, _SUPERSEDE_V1)
    _admin(world, _V, v=2, h="e" * 64)  # net 5 differs from v1, no restatement row
    assert "I5" in _codes(world)
    _admin(
        world,
        "INSERT INTO recon_quarantine_case (store_id, business_date, reason_codes, evidence, "
        "evidence_hash, opened_run_id, opened_at) VALUES ('S012', '2026-12-01', '[]', '{}', :h, 1, "
        "'2026-12-03T00:00:00.000000Z')",
        h="f" * 64,
    )
    assert "I4" in _codes(world)


def test_invariant_i1_detects_a_current_version_with_a_failed_check(world: World) -> None:
    drop(world, "T01")
    world.ingest()
    _admin(world, "UPDATE recon_check_result SET passed = 0 WHERE rule_code = 'R03'")
    assert _codes(world) == {"I1"}
