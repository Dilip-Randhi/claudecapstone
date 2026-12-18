"""Approver release of a quarantine case: ACCEPT_INCOMING / KEEP_EXISTING (T15, design 9.3), run from ``ops_command``.

The API (role ``approver``, note >= 20 chars) only writes an ``ops_command`` row; the pipeline executes it here, in
ONE transaction (the API role writes the command AND its ``audit_user_action`` row at submission, ``submit_release``;
the pipeline role may not write ``audit_*``): conflicts resolved, rows replaced (ACCEPT_INCOMING keeps the old line in ``core_txn_line_history``),
the case becomes RELEASED with approver and note, and the store-day is
re-evaluated and re-published (run mode RELEASE, so a changed figure is a restatement with reason RELEASE).

NOT implemented (needs ADR, see docs/adr/014-override-publish.md DRAFT): ``OVERRIDE_PUBLISH``. Also not supported
yet: ACCEPT_INCOMING of PAYMENT / TRAILER conflicts (no history table exists for them; replacing them would destroy
the old row), and ACCEPT_INCOMING where one key has several different incoming versions (ambiguous choice).
"""

from __future__ import annotations

import json
from typing import Final

from sqlalchemy import Connection, Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts
from posrecon.ops import alerts, runs
from posrecon.recon.evaluate import EvaluationOutcome, ReconConfig, evaluate_in_transaction

MIN_NOTE_CHARS: Final = 20
IMPLEMENTED_ACTIONS: Final = ("ACCEPT_INCOMING", "KEEP_EXISTING")
ALL_ACTIONS: Final = ("ACCEPT_INCOMING", "KEEP_EXISTING", "OVERRIDE_PUBLISH")
APPROVER_ROLE: Final = "approver"

_LINE_COLUMNS: Final = (
    "store_id", "till_id", "business_date", "txn_no", "line_no", "txn_ts", "txn_type", "sku", "qty",
    "unit_price_paise", "discount_paise", "line_amount_paise", "content_hash",
)  # fmt: skip


class ReleaseError(ValueError):
    """The release cannot be executed (bad input, wrong case state, or a case the pipeline cannot apply)."""


def _validate(action: str, note: str) -> str:
    if action not in ALL_ACTIONS:
        raise ReleaseError(f"unknown release action {action!r}")
    if action not in IMPLEMENTED_ACTIONS:
        raise ReleaseError(
            f"{action} is not implemented yet (ADR-014 draft awaits a human decision)"
        )
    note = note.strip()
    if len(note) < MIN_NOTE_CHARS:
        raise ReleaseError(f"release note needs at least {MIN_NOTE_CHARS} characters")
    return note


def _open_case(conn: Connection, case_id: int) -> tuple[str, str]:
    row = conn.execute(
        text(
            "SELECT store_id, business_date, status FROM recon_quarantine_case WHERE case_id = :c"
        ),
        {"c": case_id},
    ).first()
    if row is None:
        raise ReleaseError(f"quarantine case {case_id} does not exist")
    if row[2] != "OPEN":
        raise ReleaseError(
            f"quarantine case {case_id} is {row[2]}, only an OPEN case can be released"
        )
    return str(row[0]), str(row[1])


def _open_conflicts(conn: Connection, store_id: str, business_date: str) -> list[dict[str, object]]:
    rows = conn.execute(
        text(
            "SELECT conflict_id, entity, till_id, natural_key, incoming_file_id, incoming_row "
            "FROM core_key_conflict WHERE store_id = :s AND business_date = :d AND resolution = 'OPEN' "
            "ORDER BY conflict_id"
        ),
        {"s": store_id, "d": business_date},
    )
    return [
        {"id": int(r[0]), "entity": str(r[1]), "till": str(r[2]), "key": str(r[3]),
         "file": int(r[4]), "row": json.loads(r[5])}
        for r in rows
    ]  # fmt: skip


def _accept_line(
    conn: Connection, c: dict[str, object], case_id: int, now: str, run_id: int
) -> None:
    row: dict[str, object] = c["row"]  # type: ignore[assignment]
    key = {k: row[k] for k in ("store_id", "till_id", "business_date", "txn_no", "line_no")}
    conn.execute(
        text(
            "INSERT INTO core_txn_line_history (store_id, till_id, business_date, txn_no, line_no, txn_ts, "
            "txn_type, sku, qty, unit_price_paise, discount_paise, line_amount_paise, content_hash, "
            "source_file_id, source_line_no, loaded_run_id, loaded_at, superseded_at, superseded_by_file, "
            "superseded_case_id) "
            "SELECT store_id, till_id, business_date, txn_no, line_no, txn_ts, txn_type, sku, qty, "
            "unit_price_paise, discount_paise, line_amount_paise, content_hash, source_file_id, "
            "source_line_no, loaded_run_id, loaded_at, :now, :file, :case FROM core_txn_line "
            "WHERE store_id = :store_id AND till_id = :till_id AND business_date = :business_date "
            "AND txn_no = :txn_no AND line_no = :line_no"
        ),
        {**key, "now": now, "file": c["file"], "case": case_id},
    )
    cols = ", ".join(_LINE_COLUMNS)
    marks = ", ".join(f":{k}" for k in _LINE_COLUMNS)
    conn.execute(
        text(
            f"INSERT OR REPLACE INTO core_txn_line ({cols}, source_file_id, source_line_no, "  # nosec B608
            f"loaded_run_id, loaded_at) VALUES ({marks}, :fid, :sln, :run, :now)"
        ),
        {
            **{k: row[k] for k in _LINE_COLUMNS},
            "fid": c["file"],
            "sln": row["source_line_no"],
            "run": run_id,
            "now": now,
        },
    )


def submit_release(
    engine: Engine, clock: Clock, *, case_id: int, action: str, actor: str, note: str
) -> int:
    """API side (role ``approver``): validate the request, write ``ops_command`` + the audit row, return its id.

    ``engine`` is the API-role engine: it can insert only ``ops_command`` and ``audit_user_action``.
    """
    note = _validate(action, note)
    now = to_db_ts(clock.now())
    payload = json.dumps({"case_id": case_id, "action": action, "note": note}, sort_keys=True)
    with transaction(engine) as conn:
        command_id = int(
            conn.execute(
                text(
                    "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) "
                    "VALUES ('RELEASE', :p, :by, :now) RETURNING command_id"
                ),
                {"p": payload, "by": actor, "now": now},
            ).scalar_one()
        )
        conn.execute(
            text(
                "INSERT INTO audit_user_action (actor, role, action, target, payload, at) "
                "VALUES (:actor, :role, :action, :target, :payload, :now)"
            ),
            {
                "actor": actor,
                "role": APPROVER_ROLE,
                "action": f"RELEASE_{action}",
                "target": f"case:{case_id}",
                "payload": json.dumps({"command_id": command_id, "note": note}, sort_keys=True),
                "now": now,
            },
        )
    return command_id


def release_in_transaction(
    conn: Connection,
    clock: Clock,
    *,
    case_id: int,
    action: str,
    actor: str,
    note: str,
    run_id: int,
    config: ReconConfig,
) -> EvaluationOutcome:
    """Execute one release inside the caller's transaction (all or nothing)."""
    note = _validate(action, note)
    store_id, business_date = _open_case(conn, case_id)
    conflicts = _open_conflicts(conn, store_id, business_date)
    if not conflicts:
        raise ReleaseError(f"case {case_id} has no open key conflicts; {action} does not apply")
    now = to_db_ts(clock.now())
    if action == "ACCEPT_INCOMING":
        if any(c["entity"] != "LINE" for c in conflicts):
            raise ReleaseError(
                "ACCEPT_INCOMING of PAYMENT / TRAILER conflicts is not supported yet"
            )
        keys = [(c["till"], c["key"]) for c in conflicts]
        if len(keys) != len(set(keys)):
            raise ReleaseError("ACCEPT_INCOMING is ambiguous: a key has several incoming versions")
        for c in conflicts:
            _accept_line(conn, c, case_id, now, run_id)
    resolution = "ACCEPTED_INCOMING" if action == "ACCEPT_INCOMING" else "KEPT_EXISTING"
    conn.execute(
        text(
            "UPDATE core_key_conflict SET resolution = :r, resolved_case_id = :c "
            "WHERE store_id = :s AND business_date = :d AND resolution = 'OPEN'"
        ),
        {"r": resolution, "c": case_id, "s": store_id, "d": business_date},
    )
    conn.execute(
        text(
            "UPDATE recon_quarantine_case SET status = 'RELEASED', resolution_action = :a, resolved_by = :by, "
            "resolved_at = :now, resolution_note = :note WHERE case_id = :c"
        ),
        {"a": action, "by": actor, "now": now, "note": note, "c": case_id},
    )
    return evaluate_in_transaction(
        conn, clock, store_id, business_date, run_id=run_id, config=config
    )


def execute_release(
    engine: Engine,
    clock: Clock,
    *,
    case_id: int,
    action: str,
    actor: str,
    note: str,
    code_version: str,
    config: ReconConfig | None = None,
) -> EvaluationOutcome:
    """One recorded RELEASE run: validate, apply, audit, re-evaluate; any error rolls everything back."""
    _validate(action, note)
    run_id = runs.start_run(
        engine, clock, mode="RELEASE", code_version=code_version,
        params={"case_id": case_id, "action": action},
    )  # fmt: skip
    try:
        with transaction(engine) as conn:
            outcome = release_in_transaction(
                conn, clock, case_id=case_id, action=action, actor=actor, note=note,
                run_id=run_id, config=config or ReconConfig(),
            )  # fmt: skip
    except BaseException as exc:
        runs.fail_run(engine, clock, run_id, f"{type(exc).__name__}: {exc}")
        raise
    runs.finish_run(
        engine, clock, run_id,
        {"store_days_evaluated": 1, "store_days_published": int(bool(outcome.publication and outcome.publication.published))},
    )  # fmt: skip
    alerts.flush_default()
    return outcome


def run_release_command(
    engine: Engine,
    clock: Clock,
    command_id: int,
    *,
    code_version: str,
    config: ReconConfig | None = None,
) -> bool:
    """Execute a PENDING ``ops_command`` RELEASE row; mark it DONE / FAILED. Returns True when DONE."""
    with transaction(engine) as conn:
        row = conn.execute(
            text(
                "SELECT payload, requested_by FROM ops_command "
                "WHERE command_id = :c AND command_type = 'RELEASE' AND status = 'PENDING'"
            ),
            {"c": command_id},
        ).first()
        if row is None:
            raise ReleaseError(f"command {command_id} is not a PENDING RELEASE command")
        conn.execute(
            text("UPDATE ops_command SET status = 'RUNNING' WHERE command_id = :c"),
            {"c": command_id},
        )
    payload = json.loads(row[0])
    error: str | None = None
    try:
        execute_release(
            engine, clock, case_id=int(payload["case_id"]), action=str(payload["action"]),
            actor=str(row[1]), note=str(payload.get("note", "")), code_version=code_version,
            config=config,
        )  # fmt: skip
    except (ReleaseError, KeyError, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"[:1000]
    with transaction(engine) as conn:
        conn.execute(
            text("UPDATE ops_command SET status = :st, error = :err WHERE command_id = :c"),
            {"st": "FAILED" if error else "DONE", "err": error, "c": command_id},
        )
    return error is None
