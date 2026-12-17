"""T10/T11 integration on real SQLite files with generator output: rules, state machine, quarantine cases.

Scenario coverage (asserted here until the YAML runner T09 owns them): S05, S06, S07, S10 (pre-cutoff), S11,
S12, S14, S15, S16, S20-like clean days, invariant I4.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from generator.catalogue import build_prices
from generator.format import file_name, render_records
from generator.simulate import compute_totals, simulate_till_day
from posrecon.ingest.crc import seal
from posrecon.ops import runs
from posrecon.recon.codes import CaseStatus, StoreDayStatus
from posrecon.recon.evaluate import reconcile_affected
from posrecon.recon.quarantine import case_invariant_violations
from tests.integration.conftest import Db
from tests.integration.ingest_helpers import World, join

DAY = date(2026, 12, 1)
KEY = {"s": "S012", "d": "2026-12-01"}
PRICES = build_prices(7)
TILLS = ("T01", "T02", "T03", "T04")


def till_file(till: str) -> tuple[str, list[str]]:
    td = simulate_till_day(7, "S012", till, DAY, False, PRICES)
    return file_name(td), render_records(td, compute_totals(td))


def reseal_at(line: str, **changes: str) -> str:
    f = line.rsplit("|", 1)[0].split("|")
    for idx, value in changes.items():
        f[int(idx)] = value
    return seal(f)


@pytest.fixture
def world(db: Db, tmp_path: Path) -> World:
    return World(db, tmp_path)


def drop(
    world: World, till: str, lines: list[str] | None = None, *, name: str | None = None
) -> None:
    fname, recs = till_file(till)
    world.drop(name or fname, join(lines if lines is not None else recs))


def rows(world: World, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    with world.db.pipeline.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


def state(world: World) -> tuple:  # type: ignore[type-arg]
    return rows(
        world,
        "SELECT status, tills_expected, tills_received, tills_reconciled, under_review "
        "FROM recon_store_day_state WHERE store_id = 'S012' AND business_date = '2026-12-01'",
    )[0]


def transitions(world: World) -> list[tuple[str | None, str]]:
    return [
        (r[0], r[1])
        for r in rows(
            world,
            "SELECT from_status, to_status FROM recon_state_transition ORDER BY transition_id",
        )
    ]


def failed_codes(world: World) -> set[str]:
    return {
        r[0]
        for r in rows(
            world,
            "SELECT DISTINCT rule_code FROM recon_check_result WHERE passed = 0",
        )
    }


def open_case(world: World) -> tuple | None:  # type: ignore[type-arg]
    got = rows(
        world,
        "SELECT status, reason_codes FROM recon_quarantine_case WHERE status = 'OPEN'",
    )
    return got[0] if got else None


def invariant_ok(world: World) -> None:
    with world.db.pipeline.connect() as conn:
        assert case_invariant_violations(conn) == []


def reevaluate(world: World) -> object:
    run_id = runs.start_run(world.db.pipeline, world.clock, mode="FINALISE", code_version="test")
    return reconcile_affected(
        world.db.pipeline, world.clock, {("S012", "2026-12-01")}, run_id=run_id
    )


def test_clean_day_all_tills_is_provisional_no_failed_rule(world: World) -> None:
    for t in TILLS:
        drop(world, t)
    world.ingest()
    assert state(world) == ("PROVISIONAL", 4, 4, 4, 0)
    assert failed_codes(world) == set() and open_case(world) is None
    assert rows(world, "SELECT count(*) FROM recon_check_result")[0][0] == 4 * 8
    assert transitions(world) == [(None, "PROVISIONAL")]
    invariant_ok(world)


def test_s10_pre_cutoff_missing_till_is_provisional_three_of_four(world: World) -> None:
    for t in TILLS[:3]:
        drop(world, t)
    world.ingest()
    assert state(world) == ("PROVISIONAL", 4, 3, 3, 0)
    world.clock.set(datetime(2026, 12, 3, 5, 0, tzinfo=UTC))  # 10:30 IST, after finalise_after
    reevaluate(world)
    assert (
        state(world)[0] == "PROVISIONAL"
    )  # a till is missing: never FINAL (overdue handling is T13)


def test_finalise_after_reached_makes_complete_day_final(world: World) -> None:
    for t in TILLS:
        drop(world, t)
    world.ingest()
    before = state(world)
    assert before[0] == "PROVISIONAL"
    world.clock.set(datetime(2026, 12, 3, 0, 29, tzinfo=UTC))  # 05:59 IST: one minute early
    reevaluate(world)
    assert state(world)[0] == "PROVISIONAL"
    world.clock.set(datetime(2026, 12, 3, 0, 30, tzinfo=UTC))  # exactly 06:00 IST
    reevaluate(world)
    assert state(world) == ("FINAL", 4, 4, 4, 0)
    assert transitions(world) == [(None, "PROVISIONAL"), ("PROVISIONAL", "FINAL")]


def test_complete_day_first_seen_after_cutoff_goes_via_provisional(world: World) -> None:
    world.clock.set(datetime(2026, 12, 4, 0, 0, tzinfo=UTC))
    for t in TILLS:
        drop(world, t)
    world.ingest()
    assert state(world)[0] == "FINAL"
    assert transitions(world) == [(None, "PROVISIONAL"), ("PROVISIONAL", "FINAL")]


def test_s06_truncated_at_record_boundary_quarantines_r01(world: World) -> None:
    for t in TILLS[:3]:
        drop(world, t)
    _, recs = till_file("T04")
    drop(world, "T04", recs[:-1])  # Z record missing, every other record intact
    world.ingest()
    assert state(world) == ("QUARANTINED", 4, 4, 3, 0)
    assert failed_codes(world) == {"R01"}
    assert open_case(world) == ("OPEN", '["R01"]')
    assert transitions(world) == [(None, "QUARANTINED")]
    invariant_ok(world)


def test_s05_truncated_mid_row_then_s07_complete_resend_auto_resolves(world: World) -> None:
    for t in TILLS[:3]:
        drop(world, t)
    _, recs = till_file("T04")
    cut = join(recs[: len(recs) // 2])[:-7]  # ends in the middle of a row
    world.drop(till_file("T04")[0], cut)
    world.ingest()
    assert state(world)[0] == "QUARANTINED" and "R01" in failed_codes(world)
    assert (
        rows(world, "SELECT count(*) FROM landing_rejected_row WHERE error_code = 'E01'")[0][0] >= 1
    )
    case = rows(world, "SELECT evidence FROM recon_quarantine_case")[0][0]
    assert '"rejected_rows":{"E01":1}' in case
    # S07: the complete file arrives (different bytes, same rows plus the rest, plus the trailer)
    world.drop("POS_S012_T04_20261201_02.psv", join([reseal_at(recs[0], **{"5": "02"}), *recs[1:]]))
    world.ingest()
    assert state(world) == ("PROVISIONAL", 4, 4, 4, 0)
    assert rows(
        world, "SELECT status, resolution_action, resolved_by FROM recon_quarantine_case"
    ) == [("AUTO_RESOLVED", "DATA_COMPLETED", "system")]
    assert transitions(world) == [(None, "QUARANTINED"), ("QUARANTINED", "PROVISIONAL")]
    reason = rows(world, "SELECT reason FROM recon_state_transition ORDER BY transition_id DESC")[
        0
    ][0]
    assert reason.startswith("DATA_COMPLETED")
    invariant_ok(world)


def tampered(till: str, **changes: str) -> list[str]:
    _, recs = till_file(till)
    return [*recs[:-1], reseal_at(recs[-1], **changes)]


def test_s14_trailer_net_differs_from_lines_quarantines_r05(world: World) -> None:
    z = till_file("T01")[1][-1].split("|")
    sales, net, cash = int(z[4]), int(z[7]), int(z[8])
    drop(
        world,
        "T01",
        tampered("T01", **{"4": str(sales + 100), "7": str(net + 100), "8": str(cash + 100)}),
    )
    world.ingest()
    codes = failed_codes(world)
    assert "R05" in codes and "R02" not in codes
    assert state(world)[0] == "QUARANTINED"
    invariant_ok(world)


def test_s15_tenders_differ_from_trailer_net_quarantines_r02(world: World) -> None:
    z = till_file("T01")[1][-1].split("|")
    drop(world, "T01", tampered("T01", **{"8": str(int(z[8]) + 1)}))
    world.ingest()
    assert "R02" in failed_codes(world) and state(world)[0] == "QUARANTINED"
    evidence = rows(world, "SELECT evidence FROM recon_quarantine_case")[0][0]
    assert '"rule":"R02"' in evidence


def test_s16_unbalanced_transaction_quarantines_r07(world: World) -> None:
    _, recs = till_file("T01")
    first_p = next(i for i, r in enumerate(recs) if r.startswith("P|"))
    fields = recs[first_p].split("|")
    bad = list(recs)
    bad[first_p] = reseal_at(recs[first_p], **{"4": str(int(fields[4]) + 100)})
    drop(world, "T01", bad)
    world.ingest()
    assert "R07" in failed_codes(world) and state(world)[0] == "QUARANTINED"
    detail = rows(world, "SELECT detail FROM recon_check_result WHERE rule_code = 'R07'")[0][0]
    assert '"unbalanced_txn_count":1' in detail


def test_s11_conflicting_resend_quarantines_r08_and_stays_quarantined(world: World) -> None:
    for t in TILLS:
        drop(world, t)
    world.ingest()
    assert state(world)[0] == "PROVISIONAL"
    _, recs = till_file("T02")
    first_l = next(i for i, r in enumerate(recs) if r.startswith("L|"))
    f = recs[first_l].split("|")
    bad = list(recs)
    bad[first_l] = reseal_at(
        recs[first_l], **{"6": str(int(f[6]) + 1), "9": str(int(f[9]) + int(f[7]))}
    )
    bad[0] = reseal_at(recs[0], **{"5": "02"})
    world.drop("POS_S012_T02_20261201_02.psv", join(bad))
    world.ingest()
    # v1 (PROVISIONAL, published before the conflict) stays visible and is flagged under review (T12)
    assert state(world) == ("QUARANTINED", 4, 4, 3, 1)
    assert failed_codes(world) == {"R08"}
    assert transitions(world) == [(None, "PROVISIONAL"), ("PROVISIONAL", "QUARANTINED")]
    # replaying the same conflicting file changes nothing (idempotent; conflict recorded once)
    fp = world.fingerprint()
    world.drop("POS_S012_T02_20261201_03.psv", join(bad))
    world.ingest()
    assert world.fingerprint() == fp
    assert reevaluate(world).outcomes[0].wrote is False  # type: ignore[attr-defined]
    assert world.fingerprint() == fp
    invariant_ok(world)


def test_s12_same_key_twice_in_one_file_quarantines_r08(world: World) -> None:
    _, recs = till_file("T03")
    first_l = next(i for i, r in enumerate(recs) if r.startswith("L|"))
    f = recs[first_l].split("|")
    dup = reseal_at(recs[first_l], **{"6": str(int(f[6]) + 1), "9": str(int(f[9]) + int(f[7]))})
    bad = [*recs[: first_l + 1], dup, *recs[first_l + 1 :]]
    bad[-1] = reseal_at(
        bad[-1], **{"1": str(int(bad[-1].split("|")[1]) + 1)}
    )  # record_count incl. dup
    drop(world, "T03", bad)
    world.ingest()
    assert "R08" in failed_codes(world) and state(world)[0] == "QUARANTINED"


def test_reevaluation_is_idempotent_fingerprint_identical(world: World) -> None:
    for t in TILLS[:3]:
        drop(world, t)
    drop(world, "T04", till_file("T04")[1][:-1])
    world.ingest()
    fp = world.fingerprint()
    for _ in range(2):
        out = reevaluate(world).outcomes[0]  # type: ignore[attr-defined]
        assert out.wrote is False and out.status is StoreDayStatus.QUARANTINED
        assert world.fingerprint() == fp
    assert world.count("recon_state_transition") == 1
    assert world.count("recon_quarantine_case") == 1


def test_evidence_is_structured_and_free_of_row_content(world: World) -> None:
    drop(world, "T04", till_file("T04")[1][:-1])
    world.ingest()
    ev = rows(world, "SELECT evidence FROM recon_quarantine_case")[0][0]
    assert "SKU" not in ev and '"failing_rules"' in ev and '"missing_tills"' in ev


def test_state_row_counts_and_run_counters(world: World) -> None:
    for t in TILLS[:2]:
        drop(world, t)
    world.ingest()
    run = rows(world, "SELECT store_days_evaluated, store_days_quarantined FROM ops_pipeline_run")[
        -1
    ]
    assert run == (1, 0)
    assert CaseStatus.OPEN.value == "OPEN"


def test_store_day_without_any_file_is_awaiting(world: World) -> None:
    out = reevaluate(world).outcomes[0]  # type: ignore[attr-defined]
    assert out.status is StoreDayStatus.AWAITING
    assert transitions(world) == [(None, "AWAITING")]
