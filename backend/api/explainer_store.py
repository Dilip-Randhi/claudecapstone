"""SQL side of the explainer (T22b, ADR-010), in the API layer so the explainer package stays DB-free: evidence from the database, the ``ops_explainer_cache`` store and the
spend budget. The explainer itself still has no tools and no database access; only this adapter, running in the API
(role ``api``: SELECT plus INSERT on ``ops_explainer_cache``), touches SQL, and it never updates or deletes.

Budget: the ledger is the ``cost_micro_usd`` column of today's cache rows (IST day). Spend on responses that were
rejected (grounding / schema failure) is not cached, so it is NOT counted (known gap, docs/implementation-status.md).
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta

from sqlalchemy import Connection, Engine, text

from posrecon.clock import IST, Clock
from posrecon.db.timeutil import to_db_ts
from posrecon.explainer.client import Budget, CacheKey, CacheStore
from posrecon.explainer.evidence import build_evidence
from posrecon.explainer.schemas import Evidence, ExplainResult, Explanation, Source

_COLS = (
    "response, depth, model, input_tokens, output_tokens, cost_micro_usd, latency_ms, created_at"
)


def _result(row: tuple[object, ...]) -> ExplainResult:
    return ExplainResult(
        explanation=Explanation.model_validate(json.loads(str(row[0]))),
        source=Source(str(row[1])),
        model=str(row[2]),
        cached=False,
        input_tokens=int(row[3] or 0),  # type: ignore[call-overload]
        output_tokens=int(row[4] or 0),  # type: ignore[call-overload]
        cost_micro_usd=int(row[5] or 0),  # type: ignore[call-overload]
        latency_ms=int(row[6] or 0),  # type: ignore[call-overload]
    )


class SqlCacheStore(CacheStore):
    """Cache keyed by (case, evidence hash, prompt version, model) = the table's primary key."""

    def __init__(self, engine: Engine, clock: Clock) -> None:
        self._engine, self._clock = engine, clock

    def get(self, key: CacheKey) -> ExplainResult | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    f"SELECT {_COLS} FROM ops_explainer_cache WHERE case_id = :c AND evidence_hash = :h "  # nosec B608
                    "AND prompt_version = :p AND model = :m"
                ),
                {"c": key.case_id, "h": key.evidence_hash, "p": key.prompt_version, "m": key.model},
            ).first()
        return None if row is None else _result(tuple(row))

    def put(self, key: CacheKey, result: ExplainResult) -> None:
        with self._engine.begin() as conn:  # insert-only: the first writer wins, never an update
            conn.execute(
                text(
                    "INSERT INTO ops_explainer_cache (case_id, evidence_hash, prompt_version, model, depth, response, "
                    "input_tokens, output_tokens, cost_micro_usd, latency_ms, created_at) VALUES "
                    "(:c, :h, :p, :m, :d, :r, :i, :o, :cost, :lat, :now) ON CONFLICT DO NOTHING"
                ),
                {
                    "c": key.case_id, "h": key.evidence_hash, "p": key.prompt_version, "m": key.model,
                    "d": result.source.value, "r": result.explanation.model_dump_json(),
                    "i": result.input_tokens, "o": result.output_tokens, "cost": result.cost_micro_usd,
                    "lat": result.latency_ms, "now": to_db_ts(self._clock.now()),
                },
            )  # fmt: skip

    def created_at(self, key: CacheKey) -> str | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT created_at FROM ops_explainer_cache WHERE case_id = :c AND evidence_hash = :h "
                    "AND prompt_version = :p AND model = :m"
                ),
                {"c": key.case_id, "h": key.evidence_hash, "p": key.prompt_version, "m": key.model},
            ).first()
        return None if row is None else str(row[0])

    def latest(self, case_id: int) -> tuple[ExplainResult, str] | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    f"SELECT {_COLS} FROM ops_explainer_cache WHERE case_id = :c "  # nosec B608
                    "ORDER BY created_at DESC, model DESC LIMIT 1"
                ),
                {"c": case_id},
            ).first()
        return None if row is None else (_result(tuple(row)), str(row[7]))


class SqlBudget(Budget):
    """Daily limit; ``spent`` = persisted cost of today's (IST) cache rows. Rejected responses are not persisted."""

    def __init__(self, daily_limit_usd: int, engine: Engine) -> None:
        super().__init__(daily_limit_usd)
        self._engine = engine

    def spent(self, clock: Clock) -> int:
        day = clock.now().astimezone(IST).date()
        start = datetime.combine(day, time(0), tzinfo=IST)
        with self._engine.connect() as conn:
            persisted = conn.execute(
                text(
                    "SELECT COALESCE(sum(cost_micro_usd), 0) FROM ops_explainer_cache "
                    "WHERE created_at >= :a AND created_at < :b"
                ),
                {"a": to_db_ts(start), "b": to_db_ts(start + timedelta(days=1))},
            ).scalar_one()
        return int(persisted)


def load_evidence(conn: Connection, case_id: int) -> Evidence | None:
    """Evidence for an explainer call, built ONLY from structured columns (never free text from files)."""
    case = conn.execute(
        text(
            "SELECT store_id, business_date, reason_codes FROM recon_quarantine_case WHERE case_id = :c"
        ),
        {"c": case_id},
    ).first()
    if case is None:
        return None
    store, day = str(case[0]), str(case[1])
    p = {"s": store, "d": day}
    run = "(SELECT max(run_id) FROM recon_check_result WHERE store_id = :s AND business_date = :d)"
    failing = [
        {"till_id": r[0], "rule": r[1], "expected": int(r[2] or 0), "actual": int(r[3] or 0)}
        for r in conn.execute(
            text(
                "SELECT till_id, rule_code, expected_value, actual_value FROM recon_check_result "  # nosec B608
                f"WHERE store_id = :s AND business_date = :d AND passed = 0 AND run_id = {run} ORDER BY till_id, rule_code"
            ),
            p,
        )
    ]
    tills = []
    for (till,) in conn.execute(
        text(
            "SELECT DISTINCT till_id FROM landing_source_file WHERE store_id = :s AND business_date = :d AND till_id IS NOT NULL"
        ),
        p,
    ).all():
        lines = conn.execute(
            text(
                "SELECT count(*), count(DISTINCT txn_no) FROM core_txn_line WHERE store_id = :s AND business_date = :d AND till_id = :t"
            ),
            {**p, "t": till},
        ).one()
        bad = sorted({str(f["rule"]) for f in failing if f["till_id"] == till})
        tills.append({"till_id": till, "status": "FAILED" if bad else "PASSED", "line_count": int(lines[0]),
                      "txn_count": int(lines[1]), "failed_rules": bad})  # fmt: skip
    files = [
        {"file_id": str(r[0]), "arrived_at": str(r[1]), "status": str(r[2]), "reject_code": r[3]}
        for r in conn.execute(
            text(
                "SELECT file_id, first_received_at, status, reject_code FROM landing_source_file WHERE store_id = :s AND business_date = :d ORDER BY file_id"
            ),
            p,
        )
    ]
    rejected = sorted({
        str(r[0]) for r in conn.execute(
            text("SELECT DISTINCT r.error_code FROM landing_rejected_row r JOIN landing_source_file f USING (file_id) WHERE f.store_id = :s AND f.business_date = :d"),
            p,
        )
    })  # fmt: skip
    diffs = []
    for c in conn.execute(
        text(
            "SELECT till_id, natural_key, existing_hash, incoming_row FROM core_key_conflict WHERE store_id = :s AND business_date = :d AND resolution = 'OPEN' AND entity = 'LINE'"
        ),
        p,
    ).all():
        row = json.loads(c[3])
        old = conn.execute(
            text(
                "SELECT line_amount_paise FROM core_txn_line WHERE store_id = :s AND business_date = :d AND till_id = :t AND txn_no = :n AND line_no = :l"
            ),
            {**p, "t": c[0], "n": row["txn_no"], "l": row["line_no"]},
        ).scalar()
        diffs.append({"key": f"{c[0]}|{str(c[1]).replace('=', ':')}", "field": "line_amount_paise",
                      "old": None if old is None else int(old), "new": int(row["line_amount_paise"])})  # fmt: skip
    return build_evidence(
        case_id=case_id, store_id=store, business_date=day, reason_codes=json.loads(case[2]),
        failing_rules=failing, per_till_summary=tills, files=files, rejected_row_codes=rejected, conflict_diffs=diffs,
    )  # fmt: skip
