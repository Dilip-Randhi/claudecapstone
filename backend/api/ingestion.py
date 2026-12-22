"""Read-only data-engineering views (GET, viewer): ingestion (files, replays, rejects, row errors), the health
summary and the rule matrix. Derived at read time from existing tables; no writes, parameterised SQL only.
Rates are integer tenths of a percent (``pct10``); deltas against the previous period of the same length are
computed here so the UI never does arithmetic.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from flask import request
from pydantic import Field

from backend.api import quality
from backend.api.db import one_of, rows_of
from backend.api.quality import (
    DIMENSIONS,
    LATE_SQL,
    RULE_SEVERITY,
    SCOPE_PARAMS,
    Scope,
    pct10,
    scope_of,
)
from backend.api.routing import Param, Router
from posrecon.recon.codes import RULE_TITLES

router = Router("ingestion", "/api/v1", role="viewer")

FILE_REJECTS = {
    "F01": "Unreadable: not UTF-8, empty or binary",
    "F02": "First record is not a header",
    "F03": "Header invalid (fields or CRC)",
    "F04": "Unknown store or till",
    "F05": "Till inactive, or store closed, on that date",
    "F06": "File name does not match header",
    "F07": "Unsupported format version",
    "F08": "File larger than 50 MB",
    "F09": "Business date in the future or too old",
}
ROW_ERRORS = {
    "E01": "CRC mismatch (typical of a cut-off last row)",
    "E02": "Wrong field count for record type",
    "E03": "Bad value: type, enum or sign",
    "E04": "Line arithmetic wrong",
    "E05": "Transaction time outside the business day",
    "E06": "Record after the trailer",
    "E07": "Second header or second trailer",
}
FileStatus = Literal["RECEIVED", "PARSED", "PARSED_INCOMPLETE", "REJECTED"]
FileFlag = Literal["late", "replayed", "no_trailer"]

# A file belongs to the day in its header; a rejected file has none, so it counts on the day it arrived.
_DAY = "COALESCE(f.business_date, date(f.first_received_at))"
_IN_SCOPE = f"{_DAY} BETWEEN :a AND :b AND (:s IS NULL OR f.store_id = :s)"


def _previous(sc: Scope) -> Scope:
    a, b = date.fromisoformat(sc.a), date.fromisoformat(sc.b)
    n = (b - a).days + 1
    return Scope((a - timedelta(days=n)).isoformat(), (a - timedelta(days=1)).isoformat(), sc.store)


def _delta(value: int, previous: int, base: bool = True) -> dict[str, Any]:
    """The figure, the previous period's figure and the change (tenths of a percent; None without a base).

    ``base`` is False when the previous period holds no data at all: then there is nothing to compare with.
    """
    if not base:
        return {"value": value, "previous": None, "delta": None, "delta_pct10": None}
    return {
        "value": value,
        "previous": previous,
        "delta": value - previous,
        "delta_pct10": None if previous <= 0 else ((value - previous) * 1000) // previous,
    }


def _file_counts(sc: Scope) -> dict[str, int]:
    row = one_of(
        request,
        "SELECT count(*) AS files, COALESCE(sum(f.status = 'REJECTED'), 0) AS rejected, "
        "COALESCE(sum(f.status = 'PARSED_INCOMPLETE'), 0) AS truncated, "
        "COALESCE(sum(f.status = 'PARSED'), 0) AS parsed, "
        f"COALESCE(sum({LATE_SQL}), 0) AS late, COALESCE(sum(f.size_bytes), 0) AS bytes, "
        "COALESCE(sum((SELECT count(*) FROM landing_file_receipt r WHERE r.file_id = f.file_id "
        "AND r.is_replay = 1)), 0) AS replays, "
        "COALESCE(sum((SELECT count(*) FROM landing_rejected_row x WHERE x.file_id = f.file_id)), 0) AS row_errors "
        f"FROM landing_source_file f WHERE {_IN_SCOPE}",  # nosec B608
        **sc.params,
    )
    return {k: int(v) for k, v in (row or {}).items()}


@router.get("/ingestion/summary", query=SCOPE_PARAMS)
def ingestion_summary(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    cur, prev = _file_counts(sc), _file_counts(_previous(sc))
    clean = cur["parsed"]
    pb = prev["files"] > 0
    daily = rows_of(
        request,
        f"SELECT {_DAY} AS date, count(*) AS files, "  # nosec B608
        "COALESCE(sum(f.status = 'REJECTED'), 0) AS rejected, "
        "COALESCE(sum(f.status = 'PARSED_INCOMPLETE'), 0) AS truncated, "
        f"COALESCE(sum({LATE_SQL}), 0) AS late, "
        "COALESCE(sum((SELECT count(*) FROM landing_file_receipt r WHERE r.file_id = f.file_id "
        "AND r.is_replay = 1)), 0) AS replays "
        f"FROM landing_source_file f WHERE {_IN_SCOPE} GROUP BY date ORDER BY date",
        **sc.params,
    )
    for d in daily:
        d["accepted"] = d["files"] - d["rejected"] - d["truncated"]
    by_reject = {
        r["code"]: r["n"]
        for r in rows_of(
            request,
            "SELECT f.reject_code AS code, count(*) AS n FROM landing_source_file f "
            f"WHERE f.status = 'REJECTED' AND {_IN_SCOPE} GROUP BY f.reject_code",  # nosec B608
            **sc.params,
        )
    }
    by_error = {
        r["code"]: r["n"]
        for r in rows_of(
            request,
            "SELECT x.error_code AS code, count(*) AS n FROM landing_rejected_row x "
            "JOIN landing_source_file f ON f.file_id = x.file_id "
            f"WHERE {_IN_SCOPE} GROUP BY x.error_code",  # nosec B608
            **sc.params,
        )
    }
    last = one_of(request, "SELECT max(first_received_at) AS at FROM landing_source_file")
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "previous_range": {"from": _previous(sc).a, "to": _previous(sc).b},
        "kpis": {
            "files": _delta(cur["files"], prev["files"], pb),
            "accepted": _delta(cur["parsed"], prev["parsed"], pb),
            "replays": _delta(cur["replays"], prev["replays"], pb),
            "rejected": _delta(cur["rejected"], prev["rejected"], pb),
            "truncated": _delta(cur["truncated"], prev["truncated"], pb),
            "late": _delta(cur["late"], prev["late"], pb),
            "row_errors": _delta(cur["row_errors"], prev["row_errors"], pb),
        },
        "clean_pct10": pct10(clean, cur["files"]),
        "clean_previous_pct10": pct10(prev["parsed"], prev["files"]) if pb else None,
        "on_time_pct10": pct10(cur["files"] - cur["late"], cur["files"]),
        "bytes": cur["bytes"],
        "last_received_at": (last or {}).get("at"),
        "daily": daily,
        "rejects_by_reason": [
            {"code": c, "title": t, "count": by_reject.get(c, 0)} for c, t in FILE_REJECTS.items()
        ],
        "row_errors_by_code": [
            {"code": c, "title": t, "count": by_error.get(c, 0)} for c, t in ROW_ERRORS.items()
        ],
    }


@router.get(
    "/ingestion/files",
    query={
        **SCOPE_PARAMS,
        "status": Param(FileStatus | None, None),
        "reason": Param(str | None, None),
        "flag": Param(FileFlag | None, None),
        "limit": Param(Annotated[int, Field(ge=1, le=200)], 25),
        "offset": Param(Annotated[int, Field(ge=0)], 0),
    },
)
def ingestion_files(q: dict[str, Any]) -> dict[str, Any]:
    sc = scope_of(q)
    where = [_IN_SCOPE]
    params: dict[str, object] = {**sc.params, "limit": q["limit"], "offset": q["offset"]}
    if q["status"]:
        where.append("f.status = :status")
        params["status"] = q["status"]
    if q["reason"]:
        where.append("f.reject_code = :reason")
        params["reason"] = q["reason"]
    if q["flag"] == "late":
        where.append(LATE_SQL)
    elif q["flag"] == "replayed":
        where.append(
            "EXISTS (SELECT 1 FROM landing_file_receipt r WHERE r.file_id = f.file_id AND r.is_replay = 1)"
        )
    elif q["flag"] == "no_trailer":
        where.append("f.status != 'REJECTED' AND COALESCE(f.has_valid_trailer, 0) = 0")
    cond = " AND ".join(where)
    total = one_of(
        request,
        f"SELECT count(*) AS n FROM landing_source_file f WHERE {cond}",  # nosec B608
        **params,
    )
    items = rows_of(
        request,
        "SELECT f.file_id, f.original_name, f.store_id, f.till_id, f.business_date, f.status, f.reject_code, "
        "f.reject_detail, f.first_received_at AS received_at, f.size_bytes, f.record_rows, f.malformed_rows, "
        f"f.has_valid_trailer, {LATE_SQL} AS late, "
        "(SELECT count(*) FROM landing_file_receipt r WHERE r.file_id = f.file_id) AS receipts, "
        "(SELECT count(*) FROM landing_file_receipt r WHERE r.file_id = f.file_id AND r.is_replay = 1) AS replays, "
        "(SELECT count(*) FROM landing_rejected_row x WHERE x.file_id = f.file_id) AS row_errors "
        f"FROM landing_source_file f WHERE {cond} "  # nosec B608
        "ORDER BY f.first_received_at DESC, f.file_id DESC LIMIT :limit OFFSET :offset",
        **params,
    )
    for it in items:
        it["late"] = bool(it["late"])
        it["reject_title"] = FILE_REJECTS.get(it["reject_code"] or "")
    n = (total or {}).get("n", 0)
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "total": n,
        "items": items,
        "next_offset": q["offset"] + q["limit"] if q["offset"] + q["limit"] < n else None,
    }


@router.get(
    "/ingestion/rejects",
    query={
        **SCOPE_PARAMS,
        "code": Param(str | None, None),
        "limit": Param(Annotated[int, Field(ge=1, le=200)], 25),
        "offset": Param(Annotated[int, Field(ge=0)], 0),
    },
)
def ingestion_rejects(q: dict[str, Any]) -> dict[str, Any]:
    """Row-level errors (E01-E07) with the offending file and line, newest file first."""
    sc = scope_of(q)
    params: dict[str, object] = {
        **sc.params,
        "code": q["code"],
        "limit": q["limit"],
        "offset": q["offset"],
    }
    cond = f"{_IN_SCOPE} AND (:code IS NULL OR x.error_code = :code)"
    total = one_of(
        request,
        "SELECT count(*) AS n FROM landing_rejected_row x JOIN landing_source_file f ON f.file_id = x.file_id "
        f"WHERE {cond}",  # nosec B608
        **params,
    )
    items = rows_of(
        request,
        "SELECT x.file_id, x.source_line_no AS line_no, x.error_code AS code, x.raw_excerpt AS excerpt, "
        "f.original_name, f.store_id, f.till_id, f.business_date "
        "FROM landing_rejected_row x JOIN landing_source_file f ON f.file_id = x.file_id "
        f"WHERE {cond} ORDER BY f.first_received_at DESC, x.file_id DESC, x.source_line_no "  # nosec B608
        "LIMIT :limit OFFSET :offset",
        **params,
    )
    for it in items:
        it["title"] = ROW_ERRORS.get(it["code"])
    n = (total or {}).get("n", 0)
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "total": n,
        "items": items,
        "next_offset": q["offset"] + q["limit"] if q["offset"] + q["limit"] < n else None,
    }


def _health_of(sc: Scope) -> dict[str, Any]:
    inputs = quality._sum_inputs(quality._dimension_inputs(sc))
    dims = quality._dimensions(inputs)
    counts = quality._rule_counts(sc)
    passed = sum(c["passed"] for c in counts.values())
    total = sum(c["total"] for c in counts.values())
    return {
        "dims": dims,
        "counts": counts,
        "pass_pct10": pct10(passed, total),
        "has_data": inputs["days"] > 0,
    }


@router.get("/quality/summary", query=SCOPE_PARAMS)
def quality_summary(q: dict[str, Any]) -> dict[str, Any]:
    """Single-screen data health: score, open anomalies by severity, rule pass rate, freshness, last run."""
    sc = scope_of(q)
    cur, prev = _health_of(sc), _health_of(_previous(sc))
    pb = prev["has_data"]
    open_cases = rows_of(
        request,
        "SELECT case_id, store_id, business_date, reason_codes FROM recon_quarantine_case WHERE status = 'OPEN' "
        "AND business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)",
        **sc.params,
    )
    severity = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for c in open_cases:
        high = any(RULE_SEVERITY.get(r) == "HIGH" for r in json.loads(c["reason_codes"]))
        severity["HIGH" if high else "MEDIUM"] += 1
    overdue = one_of(
        request,
        "SELECT count(*) AS n FROM ops_alert WHERE code = 'TILL_OVERDUE' AND acknowledged_at IS NULL "
        "AND business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)",
        **sc.params,
    )
    severity["MEDIUM"] += (overdue or {}).get("n", 0)
    prev_open = one_of(
        request,
        "SELECT count(*) AS n FROM recon_quarantine_case WHERE status = 'OPEN' "
        "AND business_date BETWEEN :a AND :b AND (:s IS NULL OR store_id = :s)",
        **_previous(sc).params,
    )
    rules = []
    for rule, title in RULE_TITLES.items():
        c = cur["counts"].get(rule.value, {})
        total, passed = c.get("total", 0), c.get("passed", 0)
        rules.append(
            {
                "rule": rule.value,
                "title": title,
                "severity": RULE_SEVERITY[rule.value],
                "evaluated": total,
                "violations": total - passed,
                "pass_rate_pct10": pct10(passed, total),
            }
        )
    daily_rules: dict[str, list[int]] = {}
    for _store, day, _rule, passed, total, _run in quality._latest(sc):
        slot = daily_rules.setdefault(day, [0, 0])
        slot[0] += passed
        slot[1] += total
    last_run = one_of(
        request,
        "SELECT run_id, mode, status, started_at, finished_at, files_seen, files_new, files_replayed, "
        "files_rejected, store_days_published, store_days_quarantined FROM ops_pipeline_run "
        "ORDER BY run_id DESC LIMIT 1",
    )
    last_file = one_of(request, "SELECT max(first_received_at) AS at FROM landing_source_file")
    total_open = sum(severity.values())
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "health": _delta(cur["dims"]["health"], prev["dims"]["health"], pb),
        "rule_pass": _delta(cur["pass_pct10"], prev["pass_pct10"], pb),
        "freshness": _delta(cur["dims"]["timely"], prev["dims"]["timely"], pb),
        "dimensions": [
            {"key": d, **_delta(cur["dims"][d], prev["dims"][d], pb)} for d in DIMENSIONS
        ],
        "open_anomalies": {
            **_delta(total_open, (prev_open or {}).get("n", 0), pb),
            "by_severity": severity,
        },
        "rules": rules,
        "rule_pass_daily": [
            {"date": d, "pass_rate_pct10": pct10(v[0], v[1])}
            for d, v in sorted(daily_rules.items())
        ],
        "last_run": last_run,
        "last_file_received_at": (last_file or {}).get("at"),
    }


@router.get(
    "/quality/rules/matrix",
    query={**SCOPE_PARAMS, "by": Param(Literal["day", "store"], "day")},
)
def rules_matrix(q: dict[str, Any]) -> dict[str, Any]:
    """Violations of every rule per day (or per store): a heatmap of where the rules bite."""
    sc, by = scope_of(q), q["by"]
    cells: dict[str, dict[str, list[int]]] = {}
    for store, day, rule, passed, total, _run in quality._latest(sc):
        key = day if by == "day" else store
        c = cells.setdefault(key, {}).setdefault(rule, [0, 0])
        c[0] += passed
        c[1] += total
    names = {
        r["store_id"]: r["store_name"]
        for r in rows_of(request, "SELECT store_id, store_name FROM ref_store")
    }
    items = [
        {
            "key": key,
            "label": key if by == "day" else f"{key} {names.get(key, '')}".strip(),
            "cells": {
                rule: {"evaluated": v[1], "violations": v[1] - v[0]}
                for rule, v in sorted(rs.items())
            },
        }
        for key, rs in sorted(cells.items())
    ]
    if by == "day":
        items = items[-60:]
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store},
        "by": by,
        "rules": [{"rule": r.value, "title": t} for r, t in RULE_TITLES.items()],
        "items": items,
    }
