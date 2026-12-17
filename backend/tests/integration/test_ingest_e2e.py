"""T08 end to end: generator files -> ingest every file -> core equals the generator's own ground-truth totals.

The test reads the ground-truth CSVs from its own temporary ``gt_out`` directory (never the repository's
evaluator-only directory); the application code under ``backend/src`` never sees them.
"""

from __future__ import annotations

import csv
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from generator.generate import generate
from generator.profiles import Profile
from posrecon.clock import ManualClock
from posrecon.ingest.registry import ingest_incoming
from posrecon.ops.fingerprint import db_fingerprint
from tests.integration.conftest import Db

PROFILE = Profile("e2e", 6, 3, date(2026, 12, 1))
NOW = datetime(2026, 12, 6, 0, 0, tzinfo=UTC)
TRAILER_COLUMNS = (
    "net_sales_paise",
    "sales_paise",
    "returns_paise",
    "cash_paise",
    "card_paise",
    "upi_paise",
)


def seed_ref(db: Db, master) -> None:  # type: ignore[no-untyped-def]
    with db.admin.begin() as conn:
        conn.execute(text("DELETE FROM ref_till"))
        conn.execute(text("DELETE FROM ref_store"))
        for s in master.stores:
            conn.execute(
                text(
                    "INSERT INTO ref_store (store_id, store_name, city, region, latitude, longitude, "
                    "timezone, opened_on, closed_on) VALUES (:id, :n, :c, :r, :la, :lo, :tz, :o, :cl)"
                ),
                {
                    "id": s.store_id, "n": s.store_name, "c": s.city, "r": s.region, "la": s.latitude,
                    "lo": s.longitude, "tz": s.timezone, "o": s.opened_on.isoformat(),
                    "cl": s.closed_on.isoformat() if s.closed_on else None,
                },
            )  # fmt: skip
        for t in master.tills:
            conn.execute(
                text("INSERT INTO ref_till VALUES (:s, :t, :f, :to)"),
                {
                    "s": t.store_id, "t": t.till_id, "f": t.active_from.isoformat(),
                    "to": t.active_to.isoformat() if t.active_to else None,
                },
            )  # fmt: skip
        for c in master.store_closures:
            conn.execute(
                text("INSERT INTO ref_store_closure VALUES (:s, :d, :r)"),
                {"s": c.store_id, "d": c.business_date.isoformat(), "r": c.reason},
            )


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def scalar(db: Db, sql: str) -> int:
    with db.pipeline.connect() as conn:
        return int(conn.execute(text(sql)).scalar_one())


def test_generated_files_reconcile_to_ground_truth_totals(db: Db, tmp_path: Path) -> None:
    out, gt_out = tmp_path / "out", tmp_path / "gt_out"
    master, manifest = generate(PROFILE, 7, out, gt_out)
    seed_ref(db, master)
    incoming, archive = tmp_path / "incoming", tmp_path / "archive"
    shutil.copytree(out / "files", incoming)
    files = sorted(p.name for p in incoming.iterdir())
    assert len(files) == manifest["file_count"] and files

    clock = ManualClock(NOW)
    batch = ingest_incoming(db.pipeline, incoming, archive, clock, code_version="e2e")
    assert [r.status for r in batch.results] == ["PARSED"] * len(files)
    assert not any(r.is_replay for r in batch.results)
    assert list(incoming.iterdir()) == []

    gt_lines = read_csv(gt_out / "lines.csv")
    assert scalar(db, "SELECT count(*) FROM core_txn_line") == len(gt_lines)
    assert scalar(db, "SELECT sum(line_amount_paise) FROM core_txn_line") == sum(
        int(r["line_amount_paise"]) for r in gt_lines
    )
    gt_pay = read_csv(gt_out / "payments.csv")
    assert scalar(db, "SELECT count(*) FROM core_txn_payment") == len(gt_pay)
    assert scalar(db, "SELECT sum(amount_paise) FROM core_txn_payment") == sum(
        int(r["amount_paise"]) for r in gt_pay
    )
    gt_tills = read_csv(gt_out / "till_totals.csv")
    assert scalar(db, "SELECT count(*) FROM core_till_trailer") == len(gt_tills)
    for col in TRAILER_COLUMNS:
        assert scalar(db, f"SELECT sum({col}) FROM core_till_trailer") == sum(
            int(r[col]) for r in gt_tills
        )
    with db.pipeline.connect() as conn:
        core_net = {
            (r[0], r[1]): r[2]
            for r in conn.execute(
                text(
                    "SELECT store_id, business_date, sum(line_amount_paise) "
                    "FROM core_txn_line GROUP BY 1, 2"
                )
            )
        }
    gt_net = {
        (r["store_id"], r["business_date"]): int(r["net_sales_paise"])
        for r in read_csv(gt_out / "store_day_totals.csv")
    }
    assert core_net == gt_net
    assert batch.affected == set(gt_net)
    assert scalar(db, "SELECT count(*) FROM core_key_conflict") == 0
    assert scalar(db, "SELECT count(*) FROM landing_rejected_row") == 0

    # replay the whole batch under the same names: only receipts are added (S02 at scale)
    fp = db_fingerprint(db.pipeline)
    shutil.copytree(out / "files", incoming, dirs_exist_ok=True)
    again = ingest_incoming(db.pipeline, incoming, archive, clock, code_version="e2e")
    assert all(r.is_replay for r in again.results) and again.affected == set()
    assert db_fingerprint(db.pipeline) == fp
    assert scalar(db, "SELECT count(*) FROM landing_source_file") == len(files)
    assert scalar(db, "SELECT count(*) FROM landing_file_receipt") == 2 * len(files)
    last = "SELECT files_replayed FROM ops_pipeline_run ORDER BY run_id DESC LIMIT 1"
    assert scalar(db, last) == len(files)


@pytest.mark.parametrize("order", ["reversed", "by_day_desc"])
def test_arrival_order_does_not_change_final_core(db: Db, tmp_path: Path, order: str) -> None:
    out, gt_out = tmp_path / "out", tmp_path / "gt_out"
    master, _ = generate(PROFILE, 7, out, gt_out)
    seed_ref(db, master)
    names = sorted(p.name for p in (out / "files").iterdir())
    if order == "reversed":
        names.reverse()
    else:
        names.sort(key=lambda n: n.split("_")[3], reverse=True)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    clock = ManualClock(NOW)
    for n in names:  # one file per run, in the chosen (non-chronological) order
        shutil.copy(out / "files" / n, incoming / n)
        ingest_incoming(db.pipeline, incoming, tmp_path / "archive", clock, code_version="e2e")
    gt_lines = read_csv(gt_out / "lines.csv")
    assert scalar(db, "SELECT count(*) FROM core_txn_line") == len(gt_lines)
    assert scalar(db, "SELECT sum(line_amount_paise) FROM core_txn_line") == sum(
        int(r["line_amount_paise"]) for r in gt_lines
    )
