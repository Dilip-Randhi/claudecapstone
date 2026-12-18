"""Backfill engine (see the package docstring)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import Connection, Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts
from posrecon.ingest.model import FileStatus
from posrecon.ingest.parser import parse_file
from posrecon.ingest.registry import db_till_lookup
from posrecon.merge.stage import merge_file
from posrecon.ops import alerts, runs
from posrecon.recon.evaluate import ReconConfig, evaluate_in_transaction

MODES = ("REPUBLISH", "REINGEST")
MAX_DAYS = 366


class BackfillError(ValueError):
    """Bad backfill request or state."""


class BackfillInterrupted(RuntimeError):
    """Raised after ``kill_after`` dates to simulate a killed process; no bookkeeping is done."""


@dataclass(frozen=True, slots=True)
class BackfillResult:
    backfill_id: int
    run_id: int
    dates_done: int
    store_days: int
    published: int


def date_range(start: date, end: date) -> list[str]:
    if end < start:
        raise BackfillError("to_date is before from_date")
    if (end - start).days + 1 > MAX_DAYS:
        raise BackfillError(f"a backfill covers at most {MAX_DAYS} days")
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def create_backfill(
    engine: Engine,
    clock: Clock,
    *,
    from_date: date,
    to_date: date,
    mode: str,
    requested_by: str,
    store_ids: list[str] | None = None,
) -> int:
    """Insert the backfill and its PENDING checkpoints (one transaction); return ``backfill_id``."""
    if mode not in MODES:
        raise BackfillError(f"unknown backfill mode {mode!r}")
    days = date_range(from_date, to_date)
    with transaction(engine) as conn:
        bid = int(
            conn.execute(
                text(
                    "INSERT INTO ops_backfill (from_date, to_date, store_ids, mode, requested_by, created_at) "
                    "VALUES (:f, :t, :st, :m, :by, :now) RETURNING backfill_id"
                ),
                {
                    "f": from_date.isoformat(),
                    "t": to_date.isoformat(),
                    "st": json.dumps(sorted(store_ids)) if store_ids else None,
                    "m": mode,
                    "by": requested_by,
                    "now": to_db_ts(clock.now()),
                },
            ).scalar_one()
        )
        conn.execute(
            text(
                "INSERT INTO ops_backfill_checkpoint (backfill_id, business_date) VALUES (:b, :d)"
            ),
            [{"b": bid, "d": d} for d in days],
        )
    return bid


def _store_days(conn: Connection, business_date: str, stores: list[str] | None) -> list[str]:
    rows = conn.execute(
        text(
            "SELECT store_id FROM recon_store_day_state WHERE business_date = :d ORDER BY store_id"
        ),
        {"d": business_date},
    )
    found = [str(r[0]) for r in rows]
    return [s for s in found if stores is None or s in stores]


def _reingest(
    conn: Connection, clock: Clock, business_date: str, stores: list[str] | None, run_id: int
) -> set[tuple[str, str]]:
    """Re-parse the archived files of the date and merge them again (normally all rows are SAME)."""
    files = conn.execute(
        text(
            "SELECT file_id, original_name, stored_path, size_bytes, store_id FROM landing_source_file "
            "WHERE business_date = :d AND status IN ('PARSED', 'PARSED_INCOMPLETE') ORDER BY file_id"
        ),
        {"d": business_date},
    ).all()
    affected: set[tuple[str, str]] = set()
    now = clock.now()
    for file_id, name, stored, size, store in files:
        if stores is not None and store not in stores:
            continue
        res = parse_file(
            Path(str(stored)).read_bytes(),
            file_name=str(name),
            now=now,
            lookup=db_till_lookup(conn),
            size_bytes=int(size),
        )
        if res.status is FileStatus.REJECTED:  # a parser change now rejects it: leave core as it is
            continue
        affected |= merge_file(conn, res, int(file_id), run_id, now)
    return affected


def run_backfill(
    engine: Engine,
    clock: Clock,
    backfill_id: int,
    *,
    code_version: str,
    config: ReconConfig | None = None,
    kill_after: int | None = None,
) -> BackfillResult:
    """Process every non-DONE date of the backfill (also the resume path). ``kill_after``: simulate a crash."""
    cfg = config or ReconConfig()
    with engine.connect() as conn:
        head = conn.execute(
            text("SELECT mode, store_ids, status FROM ops_backfill WHERE backfill_id = :b"),
            {"b": backfill_id},
        ).first()
        if head is None:
            raise BackfillError(f"backfill {backfill_id} does not exist")
        todo = [
            str(r[0])
            for r in conn.execute(
                text(
                    "SELECT business_date FROM ops_backfill_checkpoint "
                    "WHERE backfill_id = :b AND status <> 'DONE' ORDER BY business_date"
                ),
                {"b": backfill_id},
            )
        ]
    mode, stores = str(head[0]), (json.loads(head[1]) if head[1] else None)
    run_id = runs.start_run(
        engine, clock, mode="BACKFILL", code_version=code_version,
        params={"backfill_id": backfill_id, "mode": mode},
    )  # fmt: skip
    with transaction(engine) as conn:
        conn.execute(
            text("UPDATE ops_backfill SET status = 'RUNNING' WHERE backfill_id = :b"),
            {"b": backfill_id},
        )
    done = store_days = published = 0
    try:
        for day in todo:
            if kill_after is not None and done >= kill_after:
                raise BackfillInterrupted(f"killed after {done} dates")
            with transaction(engine) as conn:
                conn.execute(
                    text(
                        "UPDATE ops_backfill_checkpoint SET started_at = :now, run_id = :r "
                        "WHERE backfill_id = :b AND business_date = :d"
                    ),
                    {"now": to_db_ts(clock.now()), "r": run_id, "b": backfill_id, "d": day},
                )
                if mode == "REINGEST":
                    _reingest(conn, clock, day, stores, run_id)
                for store in _store_days(conn, day, stores):
                    outcome = evaluate_in_transaction(
                        conn, clock, store, day, run_id=run_id, config=cfg
                    )
                    store_days += 1
                    published += int(bool(outcome.publication and outcome.publication.published))
                conn.execute(  # DONE in the SAME transaction as the date's last store-day
                    text(
                        "UPDATE ops_backfill_checkpoint SET status = 'DONE', finished_at = :now "
                        "WHERE backfill_id = :b AND business_date = :d"
                    ),
                    {"now": to_db_ts(clock.now()), "b": backfill_id, "d": day},
                )
            done += 1
    except BackfillInterrupted:
        raise  # a crash leaves RUNNING state behind; the next run_backfill resumes
    except BaseException as exc:
        runs.fail_run(engine, clock, run_id, f"{type(exc).__name__}: {exc}")
        with transaction(engine) as conn:
            conn.execute(
                text("UPDATE ops_backfill SET status = 'FAILED' WHERE backfill_id = :b"),
                {"b": backfill_id},
            )
        raise
    with transaction(engine) as conn:
        conn.execute(
            text("UPDATE ops_backfill SET status = 'DONE' WHERE backfill_id = :b"),
            {"b": backfill_id},
        )
    runs.finish_run(
        engine, clock, run_id,
        {"store_days_evaluated": store_days, "store_days_published": published},
    )  # fmt: skip
    alerts.flush_default()
    return BackfillResult(backfill_id, run_id, done, store_days, published)
