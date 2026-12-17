"""Quarantine cases (plan 9.5, 10.3; ADR-003): open or update one case per store-day, auto-resolve on data.

At most one OPEN case per store-day (partial unique index). Evidence is built by our code from structured fields
only (rule results, file facts, conflict keys and hashes): never free text from files (explainer input, ADR-010).
Release actions (ACCEPT_INCOMING / KEEP_EXISTING / OVERRIDE_PUBLISH) are T15; this module only auto-resolves.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from posrecon.db.timeutil import to_db_ts
from posrecon.recon.codes import SYSTEM_ACTOR, CaseChange, Rule
from posrecon.recon.facts import TillFacts, query
from posrecon.recon.rules import RuleResult


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def evidence_hash(evidence: object) -> str:
    return hashlib.sha256(canonical_json(evidence).encode("utf-8")).hexdigest()


def build_evidence(
    conn: Connection,
    store_id: str,
    business_date: str,
    *,
    expected_tills: Sequence[str],
    facts: Sequence[TillFacts],
    results: Sequence[RuleResult],
) -> dict[str, Any]:
    """Deterministic evidence JSON for a quarantine case (no timestamps of the evaluation, no run ids)."""
    files = query(conn, "day_files", store_id, business_date)
    rejected = query(conn, "day_rejected_rows", store_id, business_date)
    conflicts = query(conn, "open_conflicts", store_id, business_date)
    tills = []
    for f in facts:
        mine = [r for r in results if r.till_id == f.till_id]
        tills.append(
            {
                "till_id": f.till_id,
                "passed": all(r.passed for r in mine),
                "failed_rules": [r.rule.value for r in mine if not r.passed],
                "lines": f.line_count,
                "transactions": f.txn_count,
                "net_paise": f.net_paise,
                "trailer_present": f.trailer is not None,
                "files": [
                    {k: x[k] for k in x if k != "till_id"}
                    for x in files
                    if x["till_id"] == f.till_id
                ],
                "rejected_rows": {
                    str(x["error_code"]): int(x["rows"])
                    for x in rejected
                    if x["till_id"] == f.till_id
                },
            }
        )
    failing = [
        {
            "till_id": r.till_id,
            "rule": r.rule.value,
            "expected": r.expected,
            "actual": r.actual,
            "detail": r.detail,
        }
        for r in results
        if not r.passed
    ]
    return {
        "store_id": store_id,
        "business_date": business_date,
        "expected_tills": list(expected_tills),
        "received_tills": [f.till_id for f in facts],
        "missing_tills": [t for t in expected_tills if t not in {f.till_id for f in facts}],
        "failing_rules": failing,
        "tills": tills,
        "open_conflicts": [dict(c) for c in conflicts],
    }


def open_case(conn: Connection, store_id: str, business_date: str) -> tuple[int, str] | None:
    """(case_id, evidence_hash) of the OPEN case of the store-day, if any."""
    row = conn.execute(
        text(
            "SELECT case_id, evidence_hash FROM recon_quarantine_case "
            "WHERE store_id = :s AND business_date = :d AND status = 'OPEN'"
        ),
        {"s": store_id, "d": business_date},
    ).first()
    return None if row is None else (int(row[0]), str(row[1]))


def sync_open_case(
    conn: Connection,
    store_id: str,
    business_date: str,
    *,
    reasons: Sequence[Rule],
    evidence: dict[str, Any],
    run_id: int,
    now: datetime,
) -> tuple[CaseChange, int]:
    """Open the case, or update it when the evidence changed; identical evidence writes nothing."""
    digest = evidence_hash(evidence)
    reason_json = canonical_json([r.value for r in reasons])
    existing = open_case(conn, store_id, business_date)
    params = {
        "s": store_id,
        "d": business_date,
        "reasons": reason_json,
        "ev": canonical_json(evidence),
        "h": digest,
    }
    if existing is None:
        case_id = conn.execute(
            text(
                "INSERT INTO recon_quarantine_case (store_id, business_date, reason_codes, evidence, "
                "evidence_hash, opened_run_id, opened_at) "
                "VALUES (:s, :d, :reasons, :ev, :h, :run, :now) RETURNING case_id"
            ),
            {**params, "run": run_id, "now": to_db_ts(now)},
        ).scalar_one()
        return CaseChange.OPENED, int(case_id)
    case_id, old_hash = existing
    if old_hash == digest:
        return CaseChange.UNCHANGED, case_id
    conn.execute(
        text(
            "UPDATE recon_quarantine_case SET reason_codes = :reasons, evidence = :ev, evidence_hash = :h "
            "WHERE case_id = :id"
        ),
        {**params, "id": case_id},
    )
    return CaseChange.UPDATED, case_id


def auto_resolve_case(
    conn: Connection, store_id: str, business_date: str, *, now: datetime
) -> int | None:
    """New data makes every rule pass: close the OPEN case as AUTO_RESOLVED / DATA_COMPLETED (S07)."""
    existing = open_case(conn, store_id, business_date)
    if existing is None:
        return None
    conn.execute(
        text(
            "UPDATE recon_quarantine_case SET status = 'AUTO_RESOLVED', "
            "resolution_action = 'DATA_COMPLETED', resolved_by = :by, resolved_at = :now "
            "WHERE case_id = :id AND status = 'OPEN'"
        ),
        {"by": SYSTEM_ACTOR, "now": to_db_ts(now), "id": existing[0]},
    )
    return existing[0]


def case_invariant_violations(conn: Connection) -> list[str]:
    """I4: every QUARANTINED store-day has exactly one OPEN case and no other store-day has one."""
    rows = conn.execute(
        text(
            "SELECT s.store_id, s.business_date, s.status, "
            "(SELECT count(*) FROM recon_quarantine_case c WHERE c.store_id = s.store_id "
            " AND c.business_date = s.business_date AND c.status = 'OPEN') AS open_cases "
            "FROM recon_store_day_state s "
            "WHERE (s.status = 'QUARANTINED') <> (open_cases = 1) OR open_cases > 1 "
            "UNION ALL "
            "SELECT c.store_id, c.business_date, 'NO_STATE_ROW', 1 FROM recon_quarantine_case c "
            "WHERE c.status = 'OPEN' AND NOT EXISTS (SELECT 1 FROM recon_store_day_state s "
            " WHERE s.store_id = c.store_id AND s.business_date = c.business_date)"
        )
    )
    return [f"{r[0]} {r[1]} status={r[2]} open_cases={r[3]}" for r in rows]
