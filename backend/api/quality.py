"""Read-only quality and finance views (GET, viewer). Everything is derived at read time from existing tables:
no new tables, no writes. Rates are integer tenths of a percent (``pct10``); money is integer paise.

Score definitions: docs/adr/015-quality-score-definitions.md.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from flask import current_app, request
from pydantic import Field

from backend.api.db import one_of, rows_of
from backend.api.problems import Problem
from backend.api.routing import Param, Router
from backend.api.util import money
from posrecon.recon.codes import RULE_TITLES

router = Router("quality", "/api/v1", role="viewer")

Grain = Literal["day", "week", "month", "quarter", "year"]
DIMENSIONS = ("complete", "consistent", "valid", "timely", "unique", "integrity")
# Rule groups behind the Consistent and Integrity dimensions.
CONSISTENT = ("R02", "R03", "R04", "R05", "R06")
INTEGRITY = ("R01", "R07", "R08")
RULE_SEVERITY = {
    "R01": "MEDIUM",
    "R02": "HIGH",
    "R03": "MEDIUM",
    "R04": "MEDIUM",
    "R05": "HIGH",
    "R06": "HIGH",
    "R07": "HIGH",
    "R08": "HIGH",
}
ANOMALY_KIND = {
    "R01": "TRUNCATED",
    "R02": "FINANCIAL_MISMATCH",
    "R03": "COUNT_MISMATCH",
    "R04": "COUNT_MISMATCH",
    "R05": "FINANCIAL_MISMATCH",
    "R06": "FINANCIAL_MISMATCH",
    "R07": "FINANCIAL_MISMATCH",
    "R08": "DUPLICATE_CONFLICT",
}
KIND_ORDER = ("FINANCIAL_MISMATCH", "DUPLICATE_CONFLICT", "TRUNCATED", "COUNT_MISMATCH")
# A file is on time when it first arrives by D+1 02:00 IST = D 20:30 UTC.
LATE_SQL = "datetime(f.first_received_at) > datetime(f.business_date, '+20 hours', '+30 minutes')"


def pct10(num: int, den: int) -> int:
    """Percent in integer tenths (100.0% = 1000); 1000 when there is nothing to measure."""
    return 1000 if den <= 0 else (num * 1000) // den


def bucket_sql(column: str, grain: Grain) -> str:
    """SQLite expression bucketing an ISO date column: Monday weeks, calendar months, quarters and years."""
    if grain == "day":
        return column
    if grain == "week":
        return f"date({column}, '-' || ((CAST(strftime('%w', {column}) AS INTEGER) + 6) % 7) || ' days')"
    if grain == "month":
        return f"substr({column}, 1, 7) || '-01'"
    if grain == "quarter":
        return (
            f"substr({column}, 1, 4) || '-Q' || ((CAST(substr({column}, 6, 2) AS INTEGER) + 2) / 3)"
        )
    return f"substr({column}, 1, 4)"


def bucket_py(day: str, grain: Grain) -> str:
    """Python twin of ``bucket_sql`` (tested equal): Monday weeks, calendar months, quarters and years."""
    d = date.fromisoformat(day)
    if grain == "day":
        return day
    if grain == "week":
        return (d - timedelta(days=d.weekday())).isoformat()
    if grain == "month":
        return f"{day[:7]}-01"
    if grain == "quarter":
        return f"{day[:4]}-Q{(d.month + 2) // 3}"
    return day[:4]


class Scope:
    """The common filters: an inclusive date range limited to dates with data, and an optional store."""

    def __init__(self, a: str, b: str, store: str | None) -> None:
        self.a, self.b, self.store = a, b, store

    @property
    def params(self) -> dict[str, object]:
        return {"a": self.a, "b": self.b, "s": self.store}


SCOPE_PARAMS = {
    "from": Param(str | None, None),
    "to": Param(str | None, None),
    "store": Param(str | None, None),
}
GRAIN = Param(Grain, "day")


def scope_of(q: dict[str, Any]) -> Scope:
    from_, to, store = q["from"], q["to"], q["store"]
    bounds = one_of(
        request,
        "SELECT min(business_date) AS lo, max(business_date) AS hi FROM recon_store_day_state "
        "WHERE tills_received > 0",
    )
    lo = bounds["lo"] if bounds and bounds["lo"] else "1970-01-01"
    hi = bounds["hi"] if bounds and bounds["hi"] else "1970-01-01"
    a, b = from_ or lo, to or hi
    if b < a:
        raise Problem(
            422, "validation", "to is before from", [{"field": "to", "message": "before from"}]
        )
    return Scope(a, b, store)


_DAYS = "business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)"

# Latest result per (store, till, date, rule): results are only written when they change (ADR-013).
_LATEST_RULES = (
    "WITH latest AS (SELECT store_id, business_date, rule_code, passed, max(run_id) AS run_id "
    "FROM recon_check_result WHERE "
    + _DAYS
    + " GROUP BY store_id, till_id, business_date, rule_code) "
)

LatestRow = tuple[str, str, str, int, int, int]  # store, date, rule, passed, total, last run id


def _latest(sc: Scope) -> list[LatestRow]:
    """Latest result per (store, till, date, rule), summed per (store, date, rule). Results are written only when
    they change (ADR-013), so a new run id is the only thing that can change this: it keys the cache."""
    head = one_of(request, "SELECT COALESCE(max(run_id), 0) AS m FROM recon_check_result")
    key = (head["m"] if head else 0, sc.a, sc.b, sc.store)
    cache: dict[Any, list[LatestRow]] = current_app.extensions.setdefault("rule_cache", {})
    if key not in cache:
        rows = rows_of(
            request,
            _LATEST_RULES
            + "SELECT store_id, business_date, rule_code, sum(passed) AS p, count(*) AS n, max(run_id) AS r "
            "FROM latest GROUP BY store_id, business_date, rule_code",
            **sc.params,
        )
        if len(cache) >= 64:
            cache.clear()
        cache[key] = [
            (r["store_id"], r["business_date"], r["rule_code"], r["p"], r["n"], r["r"])
            for r in rows
        ]
    return cache[key]


def _rule_counts(sc: Scope) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for _store, _day, rule, passed, total, run in _latest(sc):
        c = out.setdefault(rule, {"passed": 0, "total": 0, "last_run": 0})
        c["passed"] += passed
        c["total"] += total
        c["last_run"] = max(c["last_run"], run)
    return out


def _dimension_inputs(sc: Scope) -> dict[str, dict[str, int]]:
    """Raw counters per store behind the six dimensions (so overall = sum of the stores)."""
    out: dict[str, dict[str, int]] = {}

    def slot(store: str) -> dict[str, int]:
        return out.setdefault(
            store,
            dict.fromkeys(
                (
                    "days",
                    "expected",
                    "received",
                    "overdue",
                    "conflict_days",
                    "records",
                    "rejected",
                    "cons_pass",
                    "cons_total",
                    "int_pass",
                    "int_total",
                ),
                0,
            ),
        )

    for r in rows_of(
        request,
        "SELECT store_id, count(*) AS days, sum(tills_expected) AS expected, sum(tills_received) AS received, "
        "sum(overdue) AS overdue FROM recon_store_day_state WHERE "
        + _DAYS
        + " AND tills_received > 0 "
        "GROUP BY store_id",
        **sc.params,
    ):
        s = slot(r["store_id"])
        s.update(
            days=r["days"], expected=r["expected"], received=r["received"], overdue=r["overdue"]
        )
    for r in rows_of(
        request,
        "SELECT store_id, count(DISTINCT business_date) AS n FROM core_key_conflict WHERE resolution = 'OPEN' "
        "AND " + _DAYS + " GROUP BY store_id",
        **sc.params,
    ):
        slot(r["store_id"])["conflict_days"] = r["n"]
    for r in rows_of(
        request,
        "SELECT f.store_id, COALESCE(sum(f.record_rows), 0) AS records, "
        "(SELECT count(*) FROM landing_rejected_row x JOIN landing_source_file g USING (file_id) "
        "WHERE g.store_id = f.store_id AND g.business_date BETWEEN :a AND :b) AS rejected "
        "FROM landing_source_file f WHERE f.store_id IS NOT NULL AND f.business_date BETWEEN :a AND :b "
        "AND (:s IS NULL OR f.store_id = :s) GROUP BY f.store_id",
        **sc.params,
    ):
        s = slot(r["store_id"])
        s["records"], s["rejected"] = r["records"], r["rejected"]
    for store, _day, rule, passed, total, _run in _latest(sc):
        s = slot(store)
        for group, key in ((CONSISTENT, "cons"), (INTEGRITY, "int")):
            if rule in group:
                s[f"{key}_pass"] += passed
                s[f"{key}_total"] += total
    return out


def _dimensions(c: dict[str, int]) -> dict[str, int]:
    dims = {
        "complete": pct10(c["received"], c["expected"]),
        "consistent": pct10(c["cons_pass"], c["cons_total"]),
        "valid": pct10(c["records"] - c["rejected"], c["records"]),
        "timely": pct10(c["days"] - c["overdue"], c["days"]),
        "unique": pct10(c["days"] - c["conflict_days"], c["days"]),
        "integrity": pct10(c["int_pass"], c["int_total"]),
    }
    dims["health"] = sum(dims[d] for d in DIMENSIONS) // len(DIMENSIONS)
    return dims


def _sum_inputs(per_store: dict[str, dict[str, int]]) -> dict[str, int]:
    total: dict[str, int] = {}
    for c in per_store.values():
        for k, v in c.items():
            total[k] = total.get(k, 0) + v
    return total or dict.fromkeys(
        (
            "days",
            "expected",
            "received",
            "overdue",
            "conflict_days",
            "records",
            "rejected",
            "cons_pass",
            "cons_total",
            "int_pass",
            "int_total",
        ),
        0,
    )


@router.get("/dates")
def dates() -> dict[str, Any]:
    """Business dates that have data: the only dates the UI offers."""
    rows = rows_of(
        request,
        "SELECT business_date AS date, count(*) AS store_days, "
        "sum(status IN ('PROVISIONAL', 'FINAL')) AS published, sum(status = 'QUARANTINED') AS quarantined, "
        "sum(status = 'AWAITING') AS awaiting FROM recon_store_day_state WHERE tills_received > 0 "
        "GROUP BY business_date ORDER BY business_date",
    )
    return {
        "min": rows[0]["date"] if rows else None,
        "max": rows[-1]["date"] if rows else None,
        "dates": rows,
    }


@router.get("/quality/overview", query=SCOPE_PARAMS)
def overview(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    states = {
        r["status"]: r["n"]
        for r in rows_of(
            request,
            "SELECT status, count(*) AS n FROM recon_store_day_state WHERE "
            + _DAYS
            + " AND tills_received > 0 "
            "GROUP BY status",
            **sc.params,
        )
    }
    inputs = _sum_inputs(_dimension_inputs(sc))
    dims = _dimensions(inputs)
    rules = _rule_counts(sc)
    open_cases = one_of(
        request,
        "SELECT count(*) AS n, COALESCE(sum(EXISTS (SELECT 1 FROM json_each(reason_codes) j WHERE j.value IN "
        "('R02','R05','R06','R07','R08'))), 0) AS high FROM recon_quarantine_case WHERE status = 'OPEN' AND "
        + _DAYS,
        **sc.params,
    )
    runs = one_of(
        request,
        "SELECT count(*) AS n, COALESCE(sum(status = 'SUCCEEDED'), 0) AS ok FROM ops_pipeline_run",
    )
    raw = one_of(
        request,
        "SELECT count(*) AS files, COALESCE(sum(record_rows), 0) AS records FROM landing_source_file f "
        "WHERE f.business_date BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s)",
        **sc.params,
    )
    total_days = sum(states.values())
    total_cases = (open_cases or {}).get("n", 0)
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "health_score_pct10": dims["health"],
        "dimensions_pct10": {d: dims[d] for d in DIMENSIONS},
        "store_days": {"total": total_days, **{k.lower(): v for k, v in states.items()}},
        "raw_files": (raw or {}).get("files", 0),
        "raw_records": (raw or {}).get("records", 0),
        "open_anomalies": total_cases,
        "critical_issues": (open_cases or {}).get("high", 0),
        "rule_coverage_pct10": pct10(len(rules), len(RULE_TITLES)),
        "active_rules": len(RULE_TITLES),
        "freshness_pct10": dims["timely"],
        "run_success_pct10": pct10((runs or {}).get("ok", 0), (runs or {}).get("n", 0)),
        "runs_total": (runs or {}).get("n", 0),
        "excluded_store_days": states.get("QUARANTINED", 0),
    }


@router.get("/quality/profile", query=SCOPE_PARAMS)
def profile(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    files = (
        one_of(
            request,
            "SELECT count(*) AS files, COALESCE(sum(status = 'PARSED'), 0) AS parsed, "
            "COALESCE(sum(status = 'PARSED_INCOMPLETE'), 0) AS truncated, COALESCE(sum(status = 'REJECTED'), 0) AS rejected, "
            "COALESCE(sum(record_rows), 0) AS records, COALESCE(sum(malformed_rows), 0) AS malformed, "
            "COALESCE(sum(" + LATE_SQL + "), 0) AS late FROM landing_source_file f "
            "WHERE f.business_date BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s)",
            **sc.params,
        )
        or {}
    )
    receipts = (
        one_of(
            request,
            "SELECT count(*) AS n, COALESCE(sum(r.is_replay), 0) AS replays FROM landing_file_receipt r "
            "JOIN landing_source_file f USING (file_id) WHERE f.business_date BETWEEN :a AND :b "
            "AND (:s IS NULL OR f.store_id = :s)",
            **sc.params,
        )
        or {}
    )
    reject_codes = rows_of(
        request,
        "SELECT x.error_code AS code, count(*) AS n FROM landing_rejected_row x JOIN landing_source_file f "
        "USING (file_id) WHERE f.business_date BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s) "
        "GROUP BY x.error_code ORDER BY n DESC",
        **sc.params,
    )
    trailers = (
        one_of(
            request,
            "SELECT count(*) AS n, COALESCE(min(net_sales_paise), 0) AS net_lo, "
            "COALESCE(max(net_sales_paise), 0) AS net_hi, COALESCE(sum(net_sales_paise), 0) AS net_total, "
            "COALESCE(min(txn_count), 0) AS txn_lo, COALESCE(max(txn_count), 0) AS txn_hi, "
            "COALESCE(sum(txn_count), 0) AS txn_total, COALESCE(min(line_count), 0) AS line_lo, "
            "COALESCE(max(line_count), 0) AS line_hi, COALESCE(sum(line_count), 0) AS line_total "
            "FROM core_till_trailer WHERE " + _DAYS,
            **sc.params,
        )
        or {}
    )
    published = (
        one_of(
            request,
            "SELECT COALESCE(sum(p.line_count), 0) AS lines, COALESCE(sum(p.net_sales_paise), 0) AS net "
            "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id AND "
            "s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') WHERE p.superseded_at IS NULL "
            "AND p.business_date BETWEEN :a AND :b AND (:s IS NULL OR p.store_id = :s)",
            **sc.params,
        )
        or {}
    )
    n_files, n_receipts = files.get("files", 0), receipts.get("n", 0)

    n_tills = trailers.get("n", 0)

    def stat(name: str, kind: str, key: str) -> dict[str, Any]:
        row = {
            "field": name,
            "type": kind,
            "count": n_tills,
            f"min{'_paise' if kind == 'money' else ''}": trailers.get(f"{key}_lo", 0),
            f"max{'_paise' if kind == 'money' else ''}": trailers.get(f"{key}_hi", 0),
            f"mean{'_paise' if kind == 'money' else ''}": trailers.get(f"{key}_total", 0) // n_tills
            if n_tills
            else 0,
        }
        return money(row)

    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "files": {
            **files,
            "late_pct10": pct10(files.get("late", 0), n_files),
            "truncated_pct10": pct10(files.get("truncated", 0), n_files),
        },
        "receipts": {**receipts, "replay_pct10": pct10(receipts.get("replays", 0), n_receipts)},
        "rows": {
            "records": files.get("records", 0),
            "malformed": files.get("malformed", 0),
            "rejected_by_code": reject_codes,
            "rejected_total": sum(r["n"] for r in reject_codes),
        },
        "completeness_pct10": pct10(
            files.get("records", 0) - sum(r["n"] for r in reject_codes), files.get("records", 0)
        ),
        "fields": [  # per till-day, from the Z trailers
            stat("net_sales", "money", "net"),
            stat("transactions", "count", "txn"),
            stat("lines", "count", "line"),
        ],
        "raw_vs_published": money(
            {
                "raw_files": n_files,
                "raw_records": files.get("records", 0),
                "till_reported_lines": trailers.get("line_total", 0),
                "published_lines": published.get("lines", 0),
                "published_net_paise": published.get("net", 0),
            }
        ),
    }


@router.get("/quality/scores", query=SCOPE_PARAMS)
def scores(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    per_store = _dimension_inputs(sc)
    names = {
        r["store_id"]: r["store_name"]
        for r in rows_of(request, "SELECT store_id, store_name FROM ref_store")
    }
    items = [
        {
            "store_id": s,
            "store_name": names.get(s, s),
            **{f"{k}_pct10": v for k, v in _dimensions(c).items()},
        }
        for s, c in sorted(per_store.items())
    ]
    overall = _dimensions(_sum_inputs(per_store))
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "items": items,
        "overall": {f"{k}_pct10": v for k, v in overall.items()},
    }


@router.get("/quality/rules", query=SCOPE_PARAMS)
def rules(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    counts = _rule_counts(sc)
    last_started = {
        r["run_id"]: r["started_at"]
        for r in rows_of(request, "SELECT run_id, started_at FROM ops_pipeline_run")
    }
    items = []
    for rule, title in RULE_TITLES.items():
        c = counts.get(rule.value, {})
        total, passed = c.get("total", 0), c.get("passed", 0)
        items.append(
            {
                "rule": rule.value,
                "title": title,
                "severity": RULE_SEVERITY[rule.value],
                "evaluated": total,
                "passed": passed,
                "violations": total - passed,
                "pass_rate_pct10": pct10(passed, total),
                "last_run_id": c.get("last_run"),
                "last_run_at": last_started.get(c.get("last_run")),
            }
        )
    return {"range": {"from": sc.a, "to": sc.b, "store": sc.store}, "items": items}


@router.get("/quality/trends", query={**SCOPE_PARAMS, "grain": GRAIN})
def trends(q: dict[str, Any]) -> dict[str, Any]:
    sc, grain = scope_of(q), q["grain"]
    day_b = bucket_sql("business_date", grain)
    series: dict[str, dict[str, Any]] = {}

    def at(bucket: str) -> dict[str, Any]:
        return series.setdefault(
            bucket,
            {
                "bucket": bucket,
                "store_days": 0,
                "published": 0,
                "quarantined": 0,
                "files": 0,
                "late_files": 0,
                "rules_passed": 0,
                "rules_total": 0,
                "net_sales_paise": 0,
            },
        )

    for r in rows_of(
        request,
        f"SELECT {day_b} AS b, count(*) AS n, sum(status IN ('PROVISIONAL', 'FINAL')) AS pub, "  # nosec B608
        f"sum(status = 'QUARANTINED') AS q FROM recon_store_day_state WHERE {_DAYS} AND tills_received > 0 GROUP BY b",
        **sc.params,
    ):
        row = at(r["b"])
        row["store_days"], row["published"], row["quarantined"] = r["n"], r["pub"], r["q"]
    for r in rows_of(
        request,
        f"SELECT {bucket_sql('f.business_date', grain)} AS b, count(*) AS n, COALESCE(sum({LATE_SQL}), 0) AS late "  # nosec B608
        "FROM landing_source_file f WHERE f.business_date BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s) GROUP BY b",
        **sc.params,
    ):
        at(r["b"])["files"], at(r["b"])["late_files"] = r["n"], r["late"]
    for _store, day, _rule, passed, total, _run in _latest(sc):
        row = at(bucket_py(day, grain))
        row["rules_passed"] += passed
        row["rules_total"] += total
    for r in rows_of(
        request,
        f"SELECT {bucket_sql('p.business_date', grain)} AS b, COALESCE(sum(p.net_sales_paise), 0) AS net "  # nosec B608
        "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id AND "
        "s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') WHERE p.superseded_at IS NULL "
        "AND p.business_date BETWEEN :a AND :b AND (:s IS NULL OR p.store_id = :s) GROUP BY b",
        **sc.params,
    ):
        at(r["b"])["net_sales_paise"] = r["net"]
    items = []
    for bucket in sorted(series):
        row = series[bucket]
        row["rule_pass_rate_pct10"] = pct10(row["rules_passed"], row["rules_total"])
        row["on_time_pct10"] = pct10(row["files"] - row["late_files"], row["files"])
        items.append(money(row))
    return {"range": {"from": sc.a, "to": sc.b, "store": sc.store}, "grain": grain, "items": items}


def _status_of(kind_status: str) -> str:
    return "OPEN" if kind_status == "OPEN" else "RESOLVED"


@router.get(
    "/quality/anomalies",
    query={
        **SCOPE_PARAMS,
        "status": Param(Literal["OPEN", "RESOLVED"] | None, None),
        "kind": Param(str | None, None),
        "limit": Param(Annotated[int, Field(ge=1, le=200)], 50),
        "offset": Param(Annotated[int, Field(ge=0)], 0),
    },
)
def anomalies(q: dict[str, Any]) -> dict[str, Any]:
    sc, status, kind, limit, offset = scope_of(q), q["status"], q["kind"], q["limit"], q["offset"]
    """Issues from existing records: quarantine cases, rejected files and overdue alerts (labels only)."""
    items: list[dict[str, Any]] = []
    for r in rows_of(
        request,
        "SELECT c.case_id, c.store_id, c.business_date, c.status, c.reason_codes, c.opened_at FROM recon_quarantine_case c "
        "WHERE c.business_date BETWEEN :a AND :b AND (:s IS NULL OR c.store_id = :s)",
        **sc.params,
    ):
        reasons = json.loads(r["reason_codes"])
        top = next(
            (x for x in KIND_ORDER if any(ANOMALY_KIND.get(c) == x for c in reasons)),
            "COUNT_MISMATCH",
        )
        high = any(RULE_SEVERITY.get(c) == "HIGH" for c in reasons)
        items.append(
            {
                "id": f"Q-{r['case_id']:05d}",
                "kind": top,
                "store_id": r["store_id"],
                "business_date": r["business_date"],
                "severity": "HIGH" if high else "MEDIUM",
                "status": _status_of(r["status"]),
                "reasons": reasons,
                "case_id": r["case_id"],
                "detected_at": r["opened_at"],
            }
        )
    for r in rows_of(
        request,
        "SELECT file_id, store_id, business_date, reject_code, first_received_at FROM landing_source_file f "
        "WHERE status = 'REJECTED' AND (business_date IS NULL OR business_date BETWEEN :a AND :b) "
        "AND (:s IS NULL OR store_id IS NULL OR store_id = :s)",
        **sc.params,
    ):
        items.append(
            {
                "id": f"F-{r['file_id']:05d}",
                "kind": "REJECTED_FILE",
                "store_id": r["store_id"],
                "business_date": r["business_date"],
                "severity": "LOW",
                "status": "RESOLVED",
                "reasons": [r["reject_code"]],
                "case_id": None,
                "detected_at": r["first_received_at"],
            }
        )
    for r in rows_of(
        request,
        "SELECT alert_id, code, severity, store_id, business_date, created_at, acknowledged_at FROM ops_alert "
        "WHERE code = 'TILL_OVERDUE' AND business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)",
        **sc.params,
    ):
        items.append(
            {
                "id": f"A-{r['alert_id']:05d}",
                "kind": "OVERDUE",
                "store_id": r["store_id"],
                "business_date": r["business_date"],
                "severity": "MEDIUM",
                "status": "RESOLVED" if r["acknowledged_at"] else "OPEN",
                "reasons": [r["code"]],
                "case_id": None,
                "detected_at": r["created_at"],
            }
        )
    if status:
        items = [i for i in items if i["status"] == status]
    if kind:
        items = [i for i in items if i["kind"] == kind]
    items.sort(key=lambda i: (i["business_date"] or "", i["id"]), reverse=True)
    counts = {
        "total": len(items),
        "open": sum(i["status"] == "OPEN" for i in items),
        "critical": sum(i["severity"] == "HIGH" and i["status"] == "OPEN" for i in items),
    }
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "counts": counts,
        "items": items[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(items) else None,
    }


@router.get("/pipeline/health", query=SCOPE_PARAMS)
def pipeline_health(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    runs = (
        one_of(
            request,
            "SELECT count(*) AS n, COALESCE(sum(status = 'SUCCEEDED'), 0) AS ok, COALESCE(sum(status = 'FAILED'), 0) AS failed, "
            "COALESCE(sum(files_seen), 0) AS files_seen, COALESCE(sum(files_new), 0) AS files_new, "
            "COALESCE(sum(files_replayed), 0) AS files_replayed, COALESCE(sum(files_rejected), 0) AS files_rejected "
            "FROM ops_pipeline_run",
        )
        or {}
    )
    by_mode = rows_of(
        request, "SELECT mode, count(*) AS n FROM ops_pipeline_run GROUP BY mode ORDER BY mode"
    )
    arrivals = (
        one_of(
            request,
            "SELECT count(*) AS n, COALESCE(sum("
            + LATE_SQL
            + "), 0) AS late FROM landing_source_file f "
            "WHERE f.business_date BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s)",
            **sc.params,
        )
        or {}
    )
    last = one_of(request, "SELECT max(first_received_at) AS at FROM landing_source_file")
    recent = rows_of(
        request,
        "SELECT run_id, mode, status, started_at, finished_at, files_seen, files_new, files_replayed, files_rejected, "
        "store_days_published, store_days_quarantined FROM ops_pipeline_run ORDER BY run_id DESC LIMIT 20",
    )
    n = arrivals.get("n", 0)
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "source": {
            "name": "POS till files",
            "files": n,
            "last_file_received_at": (last or {}).get("at"),
        },
        "runs": {
            **runs,
            "success_pct10": pct10(runs.get("ok", 0), runs.get("n", 0)),
            "by_mode": by_mode,
        },
        "arrivals": {
            "files": n,
            "late": arrivals.get("late", 0),
            "on_time": n - arrivals.get("late", 0),
            "on_time_pct10": pct10(n - arrivals.get("late", 0), n),
        },
        "recent_runs": recent,
    }


@router.get("/finance/overview", query={**SCOPE_PARAMS, "grain": GRAIN})
def finance_overview(q: dict[str, Any]) -> dict[str, Any]:
    sc, grain = scope_of(q), q["grain"]
    """Clean figures only: current published versions of PROVISIONAL or FINAL days. Quarantined days are excluded
    (they keep a last version, ADR-007, but are not clean) and listed so the totals can be reconciled."""
    clean = (
        "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id AND "
        "s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') WHERE p.superseded_at IS NULL "
        "AND p.business_date BETWEEN :a AND :b AND (:s IS NULL OR p.store_id = :s)"
    )
    totals = (
        one_of(
            request,
            "SELECT COALESCE(sum(sales_paise), 0) AS sales_paise, COALESCE(sum(returns_paise), 0) AS returns_paise, "
            "COALESCE(sum(net_sales_paise), 0) AS net_sales_paise, COALESCE(sum(cash_paise), 0) AS cash_paise, "
            "COALESCE(sum(card_paise), 0) AS card_paise, COALESCE(sum(upi_paise), 0) AS upi_paise, "
            "COALESCE(sum(p.status = 'PROVISIONAL'), 0) AS provisional_days, COALESCE(sum(p.status = 'FINAL'), 0) AS final_days "
            + clean,
            **sc.params,
        )
        or {}
    )
    trend = rows_of(
        request,
        f"SELECT {bucket_sql('p.business_date', grain)} AS bucket, sum(p.net_sales_paise) AS net_sales_paise, "  # nosec B608
        "sum(p.cash_paise) AS cash_paise, sum(p.card_paise) AS card_paise, sum(p.upi_paise) AS upi_paise "
        + clean
        + " GROUP BY bucket ORDER BY bucket",
        **sc.params,
    )
    ranking = rows_of(
        request,
        "SELECT p.store_id, r.store_name, sum(p.net_sales_paise) AS net_sales_paise "
        + clean.replace("WHERE", "JOIN ref_store r ON r.store_id = p.store_id WHERE")
        + " GROUP BY p.store_id ORDER BY net_sales_paise DESC, p.store_id",
        **sc.params,
    )
    excluded = rows_of(
        request,
        "SELECT s.store_id, s.business_date, s.under_review FROM recon_store_day_state s WHERE s.status = 'QUARANTINED' "
        "AND s.business_date BETWEEN :a AND :b AND (:s IS NULL OR s.store_id = :s) ORDER BY s.business_date DESC, s.store_id",
        **sc.params,
    )
    restated = one_of(
        request,
        "SELECT count(*) AS n FROM publish_restatement WHERE business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)",
        **sc.params,
    )
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "grain": grain,
        "totals": money(totals),
        "trend": [money(t) for t in trend],
        "ranking": [money(r) for r in ranking[:50]],
        "excluded": {"store_days": len(excluded), "items": excluded[:100]},
        "restatements": (restated or {}).get("n", 0),
    }
