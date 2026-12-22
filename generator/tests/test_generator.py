"""posrecon-sim tests (plan section 8): CRC, verify, determinism, structure, CLI. No DB."""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from generator.cli import main
from generator.crc import crc32_hex
from generator.generate import generate
from generator.master import build_master, store_trades, till_active
from generator.profiles import PROFILES, Profile
from generator.verify import verify_file, verify_text

FIXTURE = Path(__file__).parent / "fixtures" / "POS_S012_T03_20261201_01.psv"
SMALL = Profile("test", 6, 3, date(2026, 12, 1))


def _hashes(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------- (1)(2) CRC / verify
def test_crc_reproduces_example_records() -> None:
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        body, _, crc = line.rpartition("|")
        assert crc32_hex(body) == crc, line


def test_fixture_passes_verify() -> None:
    assert verify_file(FIXTURE) == []


def test_tampered_record_fails_verify() -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace("|2|199900|", "|3|199900|")
    errors = verify_text(text, FIXTURE.name)
    assert any("CRC mismatch" in e for e in errors)


def test_crc_valid_but_wrong_trailer_fails() -> None:
    from generator.crc import seal

    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    lines[-1] = seal(
        ["Z", "7", "2", "3", "449800", "100000", "5000", "349801", "-100000", "0", "449801"]
    )
    errors = verify_text("\n".join(lines) + "\n", FIXTURE.name)
    assert any("net" in e for e in errors)


# ---------------------------------------------------------------- (3) determinism
def test_same_seed_byte_identical_and_different_seed_differs(tmp_path: Path) -> None:
    a, b, c = (tmp_path / n for n in ("a", "b", "c"))
    gt_a, gt_b, gt_c = (tmp_path / n for n in ("gt_a", "gt_b", "gt_c"))
    generate(SMALL, 7, a, gt_a)
    generate(SMALL, 7, b, gt_b)
    generate(SMALL, 8, c, gt_c)
    assert _hashes(a) == _hashes(b)
    assert _hashes(gt_a) == _hashes(gt_b)
    assert any(k.startswith("files/") for k in _hashes(a))
    assert _hashes(a) != _hashes(c)
    assert _hashes(gt_a) != _hashes(gt_c)


# ---------------------------------------------------------------- (4) real standard profile
@pytest.fixture(scope="module")
def standard(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    out = tmp_path_factory.mktemp("standard_out")
    gt = tmp_path_factory.mktemp("ground_truth_dir")
    generate(PROFILES["standard"], 20261201, out, gt)
    return out, gt


def test_standard_structure(standard: tuple[Path, Path]) -> None:
    out, _ = standard
    prof = PROFILES["standard"]
    master = build_master(20261201, prof)
    assert len(master.stores) == 12
    files = sorted((out / "files").glob("*.psv"))
    assert len(files) > 0
    tills = {s.store_id: master.tills_of(s.store_id) for s in master.stores}
    assert all(3 <= len(t) <= 6 for t in tills.values())
    expected: set[str] = set()
    for s in master.stores:
        closed = master.closure_dates(s.store_id)
        for t in tills[s.store_id]:
            for k in range(prof.days):
                d = prof.start_date + timedelta(days=k)
                if store_trades(s, closed, d) and till_active(t, d):
                    expected.add(f"POS_{s.store_id}_{t.till_id}_{d:%Y%m%d}_01.psv")
    assert {f.name for f in files} == expected
    # standard window contains all mid-period events
    assert any(s.closed_on for s in master.stores)
    assert any(s.opened_on > prof.start_date for s in master.stores)
    assert any(t.active_from > prof.start_date for t in master.tills)
    assert any(t.active_to for t in master.tills)
    assert len(master.store_closures) == 2


def test_standard_files_all_verify(standard: tuple[Path, Path]) -> None:
    out, _ = standard
    for f in sorted((out / "files").glob("*.psv")):
        assert verify_file(f) == [], f.name


def test_standard_truth_consistency(standard: tuple[Path, Path]) -> None:
    out, gt = standard
    # store-day totals equal sums recomputed from lines.csv / payments.csv
    sums: dict[tuple[str, str], list[int]] = {}
    for r in _rows(gt / "lines.csv"):
        a = sums.setdefault((r["store_id"], r["business_date"]), [0] * 5)
        amt = int(r["line_amount_paise"])
        a[0] += 1
        a[1] += amt if r["txn_type"] == "SALE" else 0
        a[2] += -amt if r["txn_type"] == "RETURN" else 0
        a[3] += int(r["discount_paise"])
    txns: dict[tuple[str, str], set[tuple[str, int]]] = {}
    for r in _rows(gt / "lines.csv"):
        txns.setdefault((r["store_id"], r["business_date"]), set()).add(
            (r["till_id"], int(r["txn_no"]))
        )
    tender: dict[tuple[str, str], int] = {}
    for r in _rows(gt / "payments.csv"):
        k = (r["store_id"], r["business_date"])
        tender[k] = tender.get(k, 0) + int(r["amount_paise"])
    store_days = _rows(gt / "store_day_totals.csv")
    assert store_days
    for r in store_days:
        k = (r["store_id"], r["business_date"])
        line_cnt, sales, returns, disc, _ = sums.get(k, [0] * 5)
        assert int(r["line_count"]) == line_cnt
        assert int(r["sales_paise"]) == sales
        assert int(r["returns_paise"]) == returns
        assert int(r["discount_paise"]) == disc
        assert int(r["net_sales_paise"]) == sales - returns == tender.get(k, 0)
        assert int(r["txn_count"]) == len(txns.get(k, set()))
        assert r["tills_expected"] == r["tills_with_files"]
        assert int(r["cash_paise"]) + int(r["card_paise"]) + int(r["upi_paise"]) == sales - returns
    # till_totals net equals the file's Z trailer net
    till_rows = _rows(gt / "till_totals.csv")
    assert len(till_rows) == len(list((out / "files").glob("*.psv")))
    for r in till_rows:
        name = f"POS_{r['store_id']}_{r['till_id']}_{r['business_date'].replace('-', '')}_01.psv"
        z = (
            (out / "files" / name)
            .read_text(encoding="utf-8")
            .rstrip("\n")
            .split("\n")[-1]
            .split("|")
        )
        assert z[0] == "Z"
        assert int(z[7]) == int(r["net_sales_paise"])
        assert int(z[1]) == int(r["record_count"])
    assert json.loads((gt / "injection_log.json").read_text()) == []
    manifest = json.loads((gt / "manifest.json").read_text())
    assert manifest["files"] == len(till_rows)
    assert manifest["stores"] == 12


# ---------------------------------------------------------------- (5) eval master
def test_eval_master_structure() -> None:
    prof = PROFILES["eval"]
    m = build_master(1, prof)
    assert len(m.stores) == 40
    assert len(m.tills) == 160
    assert sorted(s.store_id for s in m.stores)[0] == "S001"
    assert sum(1 for s in m.stores if s.closed_on) == 1
    assert sum(1 for s in m.stores if s.opened_on > prof.start_date) == 1
    late = {s.store_id for s in m.stores if s.opened_on > prof.start_date}
    added = [t for t in m.tills if t.active_from > prof.start_date and t.store_id not in late]
    assert len(added) == 1
    shut = {s.store_id for s in m.stores if s.closed_on}
    retired = [t for t in m.tills if t.active_to is not None and t.store_id not in shut]
    assert len(retired) == 1
    assert len({c.store_id for c in m.store_closures}) == 2
    end = prof.start_date + timedelta(days=prof.days)
    for c in m.store_closures:
        assert prof.start_date <= c.business_date < end
    per_store = [len(m.tills_of(s.store_id)) for s in m.stores]
    assert sorted(per_store).count(3) == 10 and per_store.count(6) == 2
    other = build_master(2, prof)
    assert [t.till_id for t in m.tills] != [
        t.till_id for t in other.tills
    ] or m.stores != other.stores


def test_start_date_override_moves_window(tmp_path: Path) -> None:
    prof = dataclasses.replace(SMALL, start_date=date(2027, 1, 5))
    generate(prof, 3, tmp_path / "o", tmp_path / "gt_o")
    names = sorted(p.name for p in (tmp_path / "o" / "files").glob("*.psv"))
    assert names and all("_2027010" in n or "_2027011" in n for n in names)


# ---------------------------------------------------------------- (6) money formatting
def test_money_fields_are_integers(standard: tuple[Path, Path]) -> None:
    out, gt = standard
    for f in sorted((out / "files").glob("*.psv"))[:60]:
        for line in f.read_text(encoding="utf-8").splitlines():
            p = line.split("|")
            money = {"L": p[7:10] if p[0] == "L" else [], "P": p[4:5], "Z": p[3:11]}.get(p[0], [])
            if p[0] == "Z":
                money = p[4:11]
            for v in money:
                assert "." not in v and "e" not in v.lower()
                int(v)
    for r in _rows(gt / "lines.csv")[:2000]:
        for col in ("unit_price_paise", "discount_paise", "line_amount_paise"):
            assert "." not in r[col]
            assert int(r[col]) == int(r[col])
        assert int(r["unit_price_paise"]) % 100 == 0
        assert 1000 <= int(r["unit_price_paise"]) <= 500000


def test_file_bytes_use_lf_only(standard: tuple[Path, Path]) -> None:
    out, _ = standard
    f = sorted((out / "files").glob("*.psv"))[0]
    data = f.read_bytes()
    assert b"\r" not in data and data.endswith(b"\n")


# ---------------------------------------------------------------- (7) CLI
def test_cli_generate_verify_inject(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(PROFILES, "standard", SMALL)  # keep the smoke test fast
    out, gt = tmp_path / "out", tmp_path / "gt_out"
    rc = main(
        [
            "generate",
            "--profile",
            "standard",
            "--seed",
            "5",
            "--out",
            str(out),
            "--truth-dir",
            str(gt),
            "--start-date",
            "2026-12-03",
        ]
    )
    assert rc == 0
    files = sorted((out / "files").glob("*.psv"))
    assert files and files[0].name.split("_")[3].startswith("2026120")
    assert main(["verify", *[str(f) for f in files[:5]]]) == 0
    bad = tmp_path / "bad.psv"
    bad.write_text(
        files[0].read_text(encoding="utf-8").replace("POSX-4.2", "POSX-4.3"), encoding="utf-8"
    )
    assert main(["verify", str(bad)]) == 1
    assert main(["inject"]) == 2
    assert "not implemented yet (fault injector: T23)" in capsys.readouterr().out


def test_cli_usage_errors_exit_2() -> None:
    assert main([]) == 2
    assert main(["generate", "--profile", "nope", "--seed", "1", "--out", "x"]) == 2
    assert main(["verify"]) == 2


# ---------------------------------------------------------------- expected-till rule
def _expected_from_csv(master_dir: Path, start: date, days: int) -> set[tuple[str, str, date]]:
    """Expected till-days using ONLY ref_till and ref_store_closure (the app's rule)."""
    closures = {
        (r["store_id"], date.fromisoformat(r["business_date"]))
        for r in _rows(master_dir / "store_closure.csv")
    }
    out: set[tuple[str, str, date]] = set()
    for r in _rows(master_dir / "till.csv"):
        a = date.fromisoformat(r["active_from"])
        b = date.fromisoformat(r["active_to"]) if r["active_to"] else None
        for k in range(days):
            d = start + timedelta(days=k)
            if d >= a and (b is None or d <= b) and (r["store_id"], d) not in closures:
                out.add((r["store_id"], r["till_id"], d))
    return out


def test_expected_rule_standard_files_match_master_csv(standard: tuple[Path, Path]) -> None:
    out, _ = standard
    prof = PROFILES["standard"]
    expected = _expected_from_csv(out / "master", prof.start_date, prof.days)
    actual = set()
    for f in (out / "files").glob("*.psv"):
        _, store, till, ymd, _ = f.stem.split("_")
        actual.add((store, till, date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))))
    assert actual == expected


def test_eval_master_ref_till_self_consistent(tmp_path: Path) -> None:
    from generator.master import write_master_csvs

    prof = PROFILES["eval"]
    m = build_master(1, prof)
    write_master_csvs(m, tmp_path)
    for s in m.stores:
        tills = m.tills_of(s.store_id)
        if s.closed_on:
            assert all(t.active_to == s.closed_on - timedelta(days=1) for t in tills)
        if s.opened_on > prof.start_date:
            assert all(t.active_from >= s.opened_on for t in tills)
    exp = _expected_from_csv(tmp_path, prof.start_date, prof.days)
    for s in m.stores:
        closed = m.closure_dates(s.store_id)
        for t in m.tills_of(s.store_id):
            for k in range(prof.days):
                d = prof.start_date + timedelta(days=k)
                want = store_trades(s, closed, d) and till_active(t, d)
                assert ((s.store_id, t.till_id, d) in exp) == want
