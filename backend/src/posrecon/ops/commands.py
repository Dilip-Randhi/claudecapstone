"""Dispatch of ``ops_command`` rows written by the API (T14/T15/T16): RELEASE and BACKFILL, one at a time."""

from __future__ import annotations

import json

from sqlalchemy import Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction


def pending_commands(engine: Engine) -> list[tuple[int, str]]:
    """(command_id, command_type) of every PENDING command, oldest first."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT command_id, command_type FROM ops_command WHERE status = 'PENDING' ORDER BY command_id"
            )
        )
        return [(int(r[0]), str(r[1])) for r in rows]


def run_command(engine: Engine, clock: Clock, command_id: int, *, code_version: str) -> bool:
    """Execute one PENDING command; returns True when it finished DONE (FAILED commands keep their error)."""
    from posrecon.backfill import create_backfill, run_backfill
    from posrecon.recon.release import run_release_command

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT command_type, payload, requested_by FROM ops_command WHERE command_id = :c AND status = 'PENDING'"
            ),
            {"c": command_id},
        ).first()
    if row is None:
        return False
    if row[0] == "RELEASE":
        return run_release_command(engine, clock, command_id, code_version=code_version)
    payload = json.loads(row[1])
    error: str | None = None
    with transaction(engine) as conn:
        conn.execute(
            text("UPDATE ops_command SET status = 'RUNNING' WHERE command_id = :c"),
            {"c": command_id},
        )
    try:
        from datetime import date

        bid = create_backfill(
            engine, clock,
            from_date=date.fromisoformat(payload["from_date"]), to_date=date.fromisoformat(payload["to_date"]),
            mode=str(payload.get("mode", "REPUBLISH")), requested_by=str(row[2]),
            store_ids=payload.get("store_ids"),
        )  # fmt: skip
        run_backfill(engine, clock, bid, code_version=code_version)
    except (ValueError, KeyError) as exc:
        error = f"{type(exc).__name__}: {exc}"[:1000]
    with transaction(engine) as conn:
        conn.execute(
            text("UPDATE ops_command SET status = :s, error = :e WHERE command_id = :c"),
            {"s": "FAILED" if error else "DONE", "e": error, "c": command_id},
        )
    return error is None
