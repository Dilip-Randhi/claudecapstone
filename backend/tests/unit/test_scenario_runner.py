"""T09: the scenario runner and fixtures (honest gate: missing/failing/pending never pass)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from eval.filebuild import apply_transforms
from eval.runner import (
    FAIL,
    PASS,
    PENDING,
    SCENARIO_DIR,
    ScenarioResult,
    exit_code,
    main,
    run_all,
)
from eval.scenario import (
    EXTRA_SCENARIO_IDS,
    SCENARIO_IDS,
    ScenarioError,
    load_scenarios,
    parse_scenario,
)


@pytest.fixture
def scen_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "scenarios"
    shutil.copytree(SCENARIO_DIR, dest)
    return dest


def only(directory: Path, *ids: str) -> list[ScenarioResult]:
    return run_all(directory, set(ids))[0]


def test_all_25_scenario_files_are_valid() -> None:
    scenarios, problems = load_scenarios(SCENARIO_DIR)
    assert problems == []
    assert tuple(s.id for s in scenarios) == SCENARIO_IDS + EXTRA_SCENARIO_IDS
    for s in scenarios:
        assert s.expect or any(st["expect"] for st in s.steps) or s.pending


def test_missing_scenario_fails_the_gate(
    scen_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    next(scen_dir.glob("S25_*.yaml")).unlink()
    assert main(["--dir", str(scen_dir), "--only", "S02"]) == 1
    assert "fewer than 25 valid scenario files" in capsys.readouterr().out


def test_invalid_scenario_file_fails_the_gate(scen_dir: Path) -> None:
    (scen_dir / "S03_duplicate_other_name.yaml").write_text("id: S03\n", encoding="utf-8")
    results, problems, valid = run_all(scen_dir, {"S02"})
    assert valid == 24 and len(problems) == 1
    assert exit_code(results, problems, valid, strict=False) == 1


def test_deliberately_failing_fixture_exits_nonzero(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S02_*.yaml"))
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "landing_file_receipt: 2", "landing_file_receipt: 3"
        ),
        encoding="utf-8",
    )
    assert main(["--dir", str(scen_dir), "--only", "S02"]) == 1
    (result,) = only(scen_dir, "S02")
    assert result.status == FAIL and any(not c.ok for c in result.checks)


def test_wrong_reject_code_is_a_failure(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S19_*.yaml"))
    path.write_text(
        path.read_text(encoding="utf-8").replace("reject_code: F06", "reject_code: F04"),
        encoding="utf-8",
    )
    (result,) = only(scen_dir, "S19")
    assert result.status == FAIL


def test_pending_is_never_a_pass() -> None:
    (s25,) = only(SCENARIO_DIR, "S25")  # everything provable passes; the ADR-014 part stays pending
    assert s25.status == PENDING and s25.passed_checks == len(s25.checks) > 0
    assert s25.requires == ["T15"]
    results = [ScenarioResult("S01", "x", PENDING), ScenarioResult("S02", "y", PASS)]
    assert exit_code(results, [], 25, strict=False) == 0
    assert exit_code(results, [], 25, strict=True) == 1  # --strict: PENDING fails the gate
    assert exit_code([ScenarioResult("S01", "x", FAIL)], [], 25, strict=False) == 1
    assert exit_code(results, [], 24, strict=False) == 1


def test_provable_scenarios_pass_for_real() -> None:
    ids = (
        "S01",
        "S02",
        "S03",
        "S04",
        "S07",
        "S08",
        "S09",
        "S10",
        "S13",
        "S17",
        "S18",
        "S19",
        "S20",
        "S21",
        "S22",
    )
    results = {r.id: r for r in only(SCENARIO_DIR, *ids)}
    assert {r.status for r in results.values()} == {
        PASS
    }  # T12/T13 flipped S01, S04, S07, S08, S13, S20
    assert all(len(r.checks) >= 3 for r in results.values())


def test_pending_scenario_that_cannot_ingest_is_a_failure(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S01_*.yaml"))
    path.write_text(
        path.read_text(encoding="utf-8").replace("S012, opened_on", "S013, opened_on"),
        encoding="utf-8",
    )
    (result,) = only(scen_dir, "S01")
    assert result.status == FAIL  # files for S012 are now rejected: the real assertions fail


def test_same_seed_gives_identical_results() -> None:
    ids = ("S11", "S13", "S05")
    first = [r.summary() for r in only(SCENARIO_DIR, *ids)]
    second = [r.summary() for r in only(SCENARIO_DIR, *ids)]
    assert first == second
    assert all(s["fingerprint"] for s in first)


def test_s13_order_independence_is_actually_compared(scen_dir: Path) -> None:
    (result,) = only(scen_dir, "S13")
    assert any("reverse order" in c.description and c.ok for c in result.checks)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("id: S01\n", "missing key"),
        ("[1, 2]\n", "top level"),
    ],
)
def test_parse_rejects_malformed_files(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "S01_x.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ScenarioError, match=message):
        parse_scenario(path)


def test_action_steps_must_declare_pending(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S23_*.yaml"))
    text = path.read_text(encoding="utf-8").replace("kind: backfill,", "kind: not_an_action,")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ScenarioError, match="declare pending"):
        parse_scenario(path)


def test_pending_items_must_name_blocking_tasks(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S25_*.yaml"))
    path.write_text(
        path.read_text(encoding="utf-8").replace("requires: [T15]", "requires: []"),
        encoding="utf-8",
    )
    with pytest.raises(ScenarioError, match="requires"):
        parse_scenario(path)


def test_transforms_reseal_and_truncate() -> None:
    raw = (
        b"H|1.0|S012|T01|2026-12-01|01|2026-12-02T00:12:09+05:30|POSX-4.2|e2c81c58\n"
        b"L|1|1|2026-12-01T10:03:11+05:30|SALE|SKU00456|1|1000|0|1000|00000000\n"
        b"Z|3|1|1|1000|0|0|1000|1000|0|0|00000000\n"
    )
    out = apply_transforms(raw, [{"op": "header", "set": {"5": "02"}}]).decode()
    assert out.splitlines()[0].split("|")[5] == "02" and out.endswith("\n")
    dup = apply_transforms(raw, [{"op": "duplicate_record", "record": "L", "add": {"7": 5}}])
    lines = dup.decode().splitlines()
    assert len(lines) == 4 and lines[3].split("|")[1] == "4"  # Z record_count recounted
    cut = apply_transforms(raw, [{"op": "truncate_midrow", "line": 2}]).decode()
    assert not cut.endswith("\n") and len(cut.splitlines()) == 2
    with pytest.raises(ValueError, match="not found"):
        apply_transforms(raw, [{"op": "amend", "record": "P", "set": {"4": "1"}}])


def test_publication_checks_are_real_and_can_fail(scen_dir: Path) -> None:
    """The new invariants / as_of / publish SQL assertions fail when the outcome is wrong (no fake passes)."""
    path = next(scen_dir.glob("S08_*.yaml"))
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace(
            '{at: "2026-12-02T12:00:00+05:30", versions: [[S012, "2026-12-01", 1, PROVISIONAL]]}',
            '{at: "2026-12-02T12:00:00+05:30", versions: [[S012, "2026-12-01", 2, PROVISIONAL]]}',
        ),
        encoding="utf-8",
    )
    (result,) = only(scen_dir, "S08")
    assert result.status == FAIL
    assert any("as-of" in c.description and not c.ok for c in result.checks)


def test_executable_actions_need_no_pending_but_unknown_actions_do(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S10_*.yaml"))
    assert parse_scenario(path).pending == []  # finalise / till closure run for real
    path23 = next(scen_dir.glob("S23_*.yaml"))
    text23 = path23.read_text(encoding="utf-8").replace("kind: backfill,", "kind: not_an_action,")
    path23.write_text(text23, encoding="utf-8")
    with pytest.raises(ScenarioError, match="declare pending"):
        parse_scenario(path23)


def test_keep_existing_release_publishes_original_figures_and_keeps_history_empty(
    scen_dir: Path,
) -> None:
    path = next(scen_dir.glob("S25_*.yaml"))
    text = path.read_text(encoding="utf-8")
    text = text.replace("decision: ACCEPT_INCOMING", "decision: KEEP_EXISTING")
    text = text.replace("counts: {core_txn_line_history: 1}", "counts: {core_txn_line_history: 0}")
    text = text[: text.index("\nexpect:\n  counts:")] + (
        "\nexpect:\n"
        "  core_matches_truth: [d1_t01]\n"
        "  invariants: holds\n"
        "  sql:\n"
        "    - why: conflict kept as existing, case RELEASED by the approver, day back to PROVISIONAL\n"
        '      query: "SELECT c.resolution, q.status, q.resolution_action, (SELECT status FROM recon_store_day_state), (SELECT count(*) FROM audit_user_action) FROM core_key_conflict c JOIN recon_quarantine_case q ON q.case_id = c.resolved_case_id"\n'
        "      rows: [[KEPT_EXISTING, RELEASED, KEEP_EXISTING, PROVISIONAL, 1]]\n"
    )
    path.write_text(text, encoding="utf-8")
    (res,) = only(scen_dir, "S25")
    assert res.status == PASS, res.checks


def test_release_validation_rejects_short_note_and_unimplemented_override() -> None:
    from posrecon.recon.release import ReleaseError, _validate

    with pytest.raises(ReleaseError, match="20 characters"):
        _validate("KEEP_EXISTING", "too short")
    with pytest.raises(ReleaseError, match="not implemented"):
        _validate("OVERRIDE_PUBLISH", "x" * 30)
    with pytest.raises(ReleaseError, match="unknown"):
        _validate("DELETE_EVERYTHING", "x" * 30)
    assert _validate("KEEP_EXISTING", "  " + "x" * 25 + "  ") == "x" * 25


def test_reingest_backfill_of_unchanged_archive_creates_no_versions(scen_dir: Path) -> None:
    path = next(scen_dir.glob("S23_*.yaml"))
    path.write_text(
        path.read_text(encoding="utf-8").replace("mode: REPUBLISH", "mode: REINGEST"),
        encoding="utf-8",
    )
    (res,) = only(scen_dir, "S23")
    assert res.status == PASS, res.checks


def test_backfill_request_validation() -> None:
    from datetime import date

    from posrecon.backfill import BackfillError, date_range

    assert date_range(date(2026, 12, 1), date(2026, 12, 3)) == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
    ]
    with pytest.raises(BackfillError):
        date_range(date(2026, 12, 3), date(2026, 12, 1))
    with pytest.raises(BackfillError):
        date_range(date(2025, 1, 1), date(2026, 12, 1))
