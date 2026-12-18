"""posrecon command line: ``posrecon ingest | backfill | finalise | invariants``.

``finalise`` (T13) and ``invariants`` (T12) are implemented; ``ingest`` (T14) and ``backfill`` (T16) are still stubs
wired as their owning tasks land. The CLI is the composition root, so it may construct ``SystemClock`` and engines.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from posrecon.clock import SystemClock
from posrecon.config import get_settings
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole
from posrecon.ops import alerts

COMMANDS = ("ingest", "backfill", "finalise", "invariants")
IMPLEMENTED = ("finalise", "invariants", "backfill")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="posrecon", description="POS Feed Reconciliation Pipeline"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest", help="ingest (not implemented yet)")
    bf = sub.add_parser("backfill", help="targeted backfill over a date range, resumable")
    bf.add_argument(
        "--from", dest="from_date", required=True, help="first business date (YYYY-MM-DD)"
    )
    bf.add_argument("--to", dest="to_date", required=True, help="last business date (YYYY-MM-DD)")
    bf.add_argument("--stores", default="", help="comma separated store ids (default: all)")
    bf.add_argument("--mode", choices=("REPUBLISH", "REINGEST"), default="REPUBLISH")
    bf.add_argument("--resume", type=int, default=None, help="resume this backfill id")
    sub.add_parser(
        "finalise",
        help="finalise store-days past finalise_after, flag overdue tills (hourly job body)",
    )
    sub.add_parser("invariants", help="check global invariants I1-I6; exit 1 if any is broken")
    return parser


def _finalise() -> int:
    from posrecon.recon.evaluate import ReconConfig
    from posrecon.recon.finalise import run_finalise

    settings = get_settings()
    alerts.configure_webhook(settings.alert_webhook_url.get_secret_value())
    engine = create_db_engine(
        settings.database_path, DbRole.PIPELINE, busy_timeout_ms=settings.sqlite_busy_timeout_ms
    )
    summary = run_finalise(
        engine,
        SystemClock(),
        code_version=os.environ.get("GIT_SHA", "dev"),
        config=ReconConfig.from_settings(settings),
    )
    report = {
        "run_id": summary.run_id,
        "evaluated": summary.evaluated,
        "published": summary.published,
        "finalised": [list(sd) for sd in summary.finalised],
        "overdue": [
            {"store_id": o.store_id, "business_date": o.business_date, "missing": o.missing_tills}
            for o in summary.overdue
        ],
    }
    print(json.dumps(report, sort_keys=True))
    return 0


def _backfill(args: argparse.Namespace) -> int:
    from datetime import date

    from posrecon.backfill import create_backfill, run_backfill
    from posrecon.recon.evaluate import ReconConfig

    settings = get_settings()
    alerts.configure_webhook(settings.alert_webhook_url.get_secret_value())
    engine = create_db_engine(
        settings.database_path, DbRole.PIPELINE, busy_timeout_ms=settings.sqlite_busy_timeout_ms
    )
    clock = SystemClock()
    stores = [x for x in args.stores.split(",") if x] or None
    bid = args.resume or create_backfill(
        engine, clock, from_date=date.fromisoformat(args.from_date),
        to_date=date.fromisoformat(args.to_date), mode=args.mode, requested_by="cli", store_ids=stores,
    )  # fmt: skip
    res = run_backfill(
        engine, clock, bid, code_version=os.environ.get("GIT_SHA", "dev"),
        config=ReconConfig.from_settings(settings),
    )  # fmt: skip
    print(
        json.dumps({"backfill_id": bid, "dates_done": res.dates_done, "published": res.published})
    )
    return 0


def _invariants() -> int:
    from posrecon.ops.invariants import check_all

    settings = get_settings()
    engine = create_db_engine(settings.database_path, DbRole.READONLY)
    with engine.connect() as conn:
        violations = check_all(conn)
    for v in violations:
        print(str(v), file=sys.stderr)
    if violations:  # T17: INVARIANT_BROKEN (HIGH), deduped per invariant and store-day
        alerts.configure_webhook(settings.alert_webhook_url.get_secret_value())
        pipeline = create_db_engine(
            settings.database_path,
            DbRole.PIPELINE,
            busy_timeout_ms=settings.sqlite_busy_timeout_ms,
        )
        alerts.record_alerts(
            pipeline,
            SystemClock(),
            [
                alerts.invariant_broken(v.invariant, v.store_id, v.business_date, v.detail)
                for v in violations
            ],
        )
    print(json.dumps({"violations": len(violations)}))
    return 1 if violations else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "finalise":
        return _finalise()
    if args.command == "backfill":
        return _backfill(args)
    if args.command == "invariants":
        return _invariants()
    print(f"posrecon {args.command}: not implemented yet (see docs/task-plan.md)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
