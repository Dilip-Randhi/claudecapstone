"""Flask app (T18): ``/api/v1`` per docs/api-contract.md. The API reads, and writes only ``ops_command`` and
``audit_user_action`` (role API); the pipeline executes the commands. Run: ``python -m backend.api``."""

from __future__ import annotations

import json
import os
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from flask import Flask, Response, current_app, request
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.api import finance, ingestion, problems, quality
from backend.api.db import engine_of, latest_date_of, one_of, reader_of, rows_of
from backend.api.explainer_store import SqlBudget, SqlCacheStore, load_evidence
from backend.api.openapi import build_openapi
from backend.api.problems import Problem
from backend.api.routing import Param, Router, int_arg
from backend.api.security import User, authenticate, issue_token
from backend.api.util import decode_cursor, money, page
from posrecon.clock import SystemClock
from posrecon.config import Settings, get_settings
from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts
from posrecon.explainer.client import PROMPT_VERSION, CacheKey, ExplainerClient, Transport
from posrecon.explainer.evidence import evidence_hash
from posrecon.explainer.schemas import ExplainResult, Source
from posrecon.ops.freshness import freshness_summary
from posrecon.recon.codes import RULE_TITLES, Rule
from posrecon.recon.release import ReleaseError, submit_release

API = "/api/v1"
LIMIT = Param(Annotated[int, Field(ge=1, le=200)], 50)
CURSOR = Param(str | None, None)
PAGING = {"cursor": CURSOR, "limit": LIMIT}


class LoginBody(BaseModel):
    username: str
    password: str


class ReleaseBody(BaseModel):
    action: Literal["ACCEPT_INCOMING", "KEEP_EXISTING", "OVERRIDE_PUBLISH"]
    note: str = Field(min_length=20)


class BackfillBody(BaseModel):
    from_date: Date
    to_date: Date
    store_ids: list[str] | None = None
    mode: Literal["REPUBLISH", "REINGEST"] = "REPUBLISH"


_engine, _reader, _rows, _one, _latest_date = engine_of, reader_of, rows_of, one_of, latest_date_of


public = Router("public")
viewer = Router("viewer", API, role="viewer")
approver = Router("approver", API, role="approver")
admin = Router("admin", API, role="admin")


@public.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@public.get("/readyz")
def readyz() -> dict[str, Any]:
    try:
        run = _one(request, "SELECT status FROM ops_pipeline_run ORDER BY run_id DESC LIMIT 1")
        head = _one(request, "SELECT count(*) AS n FROM sqlite_master WHERE name = 'ops_alert'")
    except Exception:
        raise Problem(503, "unavailable", "database not reachable") from None
    return {
        "status": "ready", "db": True, "migrations_at_head": bool(head and head["n"]),
        "last_run_status": run["status"] if run else None, "last_run_age_minutes": None,
    }  # fmt: skip


@public.post(f"{API}/auth/login", body=LoginBody)
def login(body: LoginBody) -> dict[str, Any]:
    settings: Settings = current_app.extensions["settings"]
    user = authenticate(settings, body.username, body.password)
    if user is None:
        raise Problem(401, "unauthorized", "bad credentials")
    token, ttl = issue_token(settings, user)
    return {
        "access_token": token, "token_type": "bearer", "expires_in": ttl,
        "user": {"username": user.username, "role": user.role},
    }  # fmt: skip


@viewer.get("/auth/me")
def me(user: User) -> dict[str, str]:
    return {"username": user.username, "role": user.role}


@viewer.get("/stores", query={"date": Param(str | None, None)})
def stores(q: dict[str, Any]) -> dict[str, Any]:
    day = q["date"] or _latest_date(request)
    rows = _rows(
        request,
        "SELECT r.store_id, r.store_name, r.city, r.region, r.latitude, r.longitude, "
        "COALESCE(s.status, 'AWAITING') AS status, COALESCE(s.overdue, 0) AS overdue, "
        "COALESCE(s.under_review, 0) AS under_review, p.is_override, p.net_sales_paise, "
        "p.cash_paise + p.card_paise + p.upi_paise AS collected_paise, p.cash_paise, p.card_paise, p.upi_paise, "
        "p.txn_count, p.version AS published_version, "
        "COALESCE(s.tills_expected, 0) AS tills_expected, COALESCE(p.tills_reported, 0) AS tills_reported, "
        "s.current_version, c.case_id AS open_case_id, c.reason_codes, "
        "EXISTS (SELECT 1 FROM publish_restatement x WHERE x.store_id = r.store_id AND x.business_date = :d "
        "AND x.severity = 'HIGH') AS restated_after_final "
        "FROM ref_store r LEFT JOIN recon_store_day_state s ON s.store_id = r.store_id AND s.business_date = :d "
        "LEFT JOIN publish_store_day_sales p ON p.store_id = r.store_id AND p.business_date = :d AND p.superseded_at IS NULL "
        "LEFT JOIN recon_quarantine_case c ON c.store_id = r.store_id AND c.business_date = :d AND c.status = 'OPEN' "
        "ORDER BY r.store_id",
        d=day,
    )
    items = []
    for r in rows:
        reasons = json.loads(r.pop("reason_codes")) if r["reason_codes"] else []
        r.update(
            reasons=reasons, overdue=bool(r["overdue"]), under_review=bool(r["under_review"]),
            is_override=bool(r["is_override"]), restated_after_final=bool(r["restated_after_final"]),
        )  # fmt: skip
        row = money(r)
        for k in (
            "net_sales",
            "collected",
            "cash",
            "card",
            "upi",
        ):  # null amounts keep a stable shape
            row.setdefault(k, None)
        items.append(row)
    return {"date": day, "items": items}


_VERSION_COLS = (
    "version, status, is_override, override_case_id, sales_paise, returns_paise, discount_paise, net_sales_paise, "
    "cash_paise, card_paise, upi_paise, txn_count, line_count, tills_expected, tills_reported, figures_hash, "
    "published_at, superseded_at, published_run_id"
)


def _version(row: dict[str, Any]) -> dict[str, Any]:
    row["is_override"] = bool(row["is_override"])
    return money(row)


@viewer.get("/store-days/{store}/{date}")
def store_day(store: str, date: str) -> dict[str, Any]:
    s = _one(
        request,
        "SELECT r.store_name, s.* FROM recon_store_day_state s JOIN ref_store r USING (store_id) "
        "WHERE s.store_id = :s AND s.business_date = :d",
        s=store, d=date,
    )  # fmt: skip
    if s is None:
        raise Problem(404, "not-found", f"no store-day {store} {date}")
    versions = [
        _version(v)
        for v in _rows(
            request,
            f"SELECT {_VERSION_COLS} FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d "  # nosec B608
            "ORDER BY version DESC",
            s=store,
            d=date,
        )
    ]
    case = _one(
        request,
        "SELECT case_id, store_id, business_date, status, reason_codes, opened_at FROM recon_quarantine_case "
        "WHERE store_id = :s AND business_date = :d AND status = 'OPEN'",
        s=store, d=date,
    )  # fmt: skip
    if case:
        case["reason_codes"] = json.loads(case["reason_codes"])
        case["store_name"] = s["store_name"]
    tills = _rows(
        request,
        "SELECT f.till_id, count(*) AS files, "
        "(SELECT count(*) FROM recon_check_result c WHERE c.store_id = :s AND c.business_date = :d "
        " AND c.till_id = f.till_id AND c.passed = 0 AND c.run_id = (SELECT max(run_id) FROM recon_check_result "
        "  WHERE store_id = :s AND business_date = :d)) AS failed, "
        "t.net_sales_paise AS trailer_net_sales_paise "
        "FROM landing_source_file f LEFT JOIN core_till_trailer t ON t.store_id = f.store_id AND t.till_id = f.till_id "
        "AND t.business_date = f.business_date WHERE f.store_id = :s AND f.business_date = :d AND f.status <> 'REJECTED' "
        "GROUP BY f.till_id ORDER BY f.till_id",
        s=store, d=date,
    )  # fmt: skip
    return {
        "store_id": store,
        "store_name": s["store_name"],
        "business_date": date,
        "status": s["status"],
        "overdue": bool(s["overdue"]),
        "under_review": bool(s["under_review"]),
        "tills_expected": s["tills_expected"],
        "tills_received": s["tills_received"],
        "tills_reconciled": s["tills_reconciled"],
        "finalise_after": s["finalise_after"],
        "current": next((v for v in versions if v["superseded_at"] is None), None),
        "tills": [
            money({**t, "received": True, "reconciled": t["failed"] == 0, "rules_failed": []})
            for t in tills
        ],
        "versions": versions,
        "restatements": [
            money(r)
            for r in _rows(
                request,
                "SELECT * FROM publish_restatement WHERE store_id = :s AND business_date = :d ORDER BY restatement_id DESC",
                s=store,
                d=date,
            )
        ],
        "open_case": case,
        "transitions": _rows(
            request,
            "SELECT from_status, to_status, actor, reason, at FROM recon_state_transition "
            "WHERE store_id = :s AND business_date = :d ORDER BY transition_id",
            s=store,
            d=date,
        ),
        "last_published_notice": (
            f"Last published version {versions[0]['version']} ({versions[0]['status']}) is under review"
            if s["under_review"] and versions
            else None
        ),
    }


MONEY_RULES = frozenset(
    {"R02", "R05", "R06", "R07"}
)  # expected / actual are paise; the others are counts


@viewer.get("/store-days/{store}/{date}/tills/{till}")
def till_detail(store: str, date: str, till: str) -> dict[str, Any]:
    files = _rows(
        request,
        "SELECT f.file_id, f.original_name, f.status, f.first_received_at, r.received_at, r.is_replay, f.file_seq, "
        "f.record_rows, f.malformed_rows, f.has_valid_trailer, f.reject_code, f.reject_detail "
        "FROM landing_source_file f JOIN landing_file_receipt r USING (file_id) "
        "WHERE f.store_id = :s AND f.till_id = :t AND f.business_date = :d ORDER BY r.receipt_id",
        s=store, t=till, d=date,
    )  # fmt: skip
    if not files:
        raise Problem(404, "not-found", f"no files for till {till} on {store} {date}")
    for f in files:
        f["is_replay"] = bool(f["is_replay"])
        if f["has_valid_trailer"] is not None:
            f["has_valid_trailer"] = bool(f["has_valid_trailer"])
    trailer = _one(
        request,
        "SELECT record_count, txn_count, line_count, sales_paise, returns_paise, discount_paise, net_sales_paise, "
        "cash_paise, card_paise, upi_paise, source_file_id, source_line_no FROM core_till_trailer "
        "WHERE store_id = :s AND till_id = :t AND business_date = :d",
        s=store, t=till, d=date,
    )  # fmt: skip
    loaded = _one(
        request,
        "SELECT (SELECT count(DISTINCT txn_no) FROM core_txn_line WHERE store_id = :s AND till_id = :t AND business_date = :d) AS txn_count, "
        "count(*) AS line_count, COALESCE(sum(CASE WHEN txn_type = 'SALE' THEN line_amount_paise END), 0) AS sales_paise, "
        "COALESCE(-sum(CASE WHEN txn_type = 'RETURN' THEN line_amount_paise END), 0) AS returns_paise, "
        "COALESCE(sum(line_amount_paise), 0) AS net_sales_paise FROM core_txn_line "
        "WHERE store_id = :s AND till_id = :t AND business_date = :d",
        s=store, t=till, d=date,
    )  # fmt: skip
    tenders = {
        r["tender_type"]: r["a"]
        for r in _rows(
            request,
            "SELECT tender_type, sum(amount_paise) AS a FROM core_txn_payment "
            "WHERE store_id = :s AND till_id = :t AND business_date = :d GROUP BY tender_type",
            s=store,
            t=till,
            d=date,
        )
    }
    loaded = {**(loaded or {}), "cash_paise": tenders.get("CASH", 0), "card_paise": tenders.get("CARD", 0),
              "upi_paise": tenders.get("UPI", 0)}  # fmt: skip
    rules = _rows(
        request,
        "SELECT rule_code, passed, expected_value, actual_value, detail FROM recon_check_result "
        "WHERE store_id = :s AND till_id = :t AND business_date = :d AND run_id = "
        "(SELECT max(run_id) FROM recon_check_result WHERE store_id = :s AND business_date = :d) ORDER BY rule_code",
        s=store, t=till, d=date,
    )  # fmt: skip
    return {
        "store_id": store, "till_id": till, "business_date": date, "files": files,
        "trailer": money(trailer) if trailer else None, "loaded": money(loaded),
        "rules": [
            {"rule_code": r["rule_code"], "name": RULE_TITLES[Rule(r["rule_code"])], "passed": bool(r["passed"]),
             "expected_value": r["expected_value"], "actual_value": r["actual_value"],
             "is_money": r["rule_code"] in MONEY_RULES, "detail": json.loads(r["detail"] or "{}")}
            for r in rules
        ],
        "rows_file_id": files[-1]["file_id"],
    }  # fmt: skip


@viewer.get("/files/{file_id}")
def file_detail(file_id: str) -> dict[str, Any]:
    file_id = int_arg("file_id", file_id)  # type: ignore[assignment]
    f = _one(request, "SELECT * FROM landing_source_file WHERE file_id = :f", f=file_id)
    if f is None:
        raise Problem(404, "not-found", f"no file {file_id}")
    f.pop("stored_path", None)
    f["has_valid_trailer"] = (
        None if f["has_valid_trailer"] is None else bool(f["has_valid_trailer"])
    )
    f["receipts"] = [
        {**r, "is_replay": bool(r["is_replay"])}
        for r in _rows(
            request,
            "SELECT received_name, received_at, is_replay FROM landing_file_receipt WHERE file_id = :f ORDER BY receipt_id",
            f=file_id,
        )
    ]
    f["rejected_rows"] = _rows(
        request,
        "SELECT source_line_no, error_code, substr(raw_excerpt, 1, 400) AS raw_excerpt FROM landing_rejected_row "
        "WHERE file_id = :f ORDER BY source_line_no",
        f=file_id,
    )
    return f


@viewer.get("/files/{file_id}/rows", query=PAGING)
def file_rows(file_id: str, q: dict[str, Any]) -> dict[str, Any]:
    file_id = int_arg("file_id", file_id)  # type: ignore[assignment]
    limit = q["limit"]
    after = decode_cursor(q["cursor"]) or 0
    rows = _rows(
        request,
        "SELECT source_line_no, 'L' AS record_type, txn_no, line_no, txn_ts, txn_type, sku, qty, unit_price_paise, "
        "discount_paise, line_amount_paise, NULL AS tender, NULL AS amount_paise FROM core_txn_line "
        "WHERE source_file_id = :f AND source_line_no > :a "
        "UNION ALL SELECT source_line_no, 'P', txn_no, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, tender_type, "
        "amount_paise FROM core_txn_payment WHERE source_file_id = :f AND source_line_no > :a "
        "ORDER BY source_line_no LIMIT :n",
        f=file_id, a=after, n=limit + 1,
    )  # fmt: skip
    return page([money(r) for r in rows], limit, "source_line_no")


@viewer.get("/lineage/{store}/{date}", query={"version": Param(int | None, None)})
def lineage(store: str, date: str, q: dict[str, Any]) -> dict[str, Any]:
    version = q["version"]
    cur = _one(
        request,
        f"SELECT {_VERSION_COLS} FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d "  # nosec B608
        "AND (version = :v OR (:v IS NULL AND superseded_at IS NULL))",
        s=store, d=date, v=version,
    )  # fmt: skip
    if cur is None:
        raise Problem(404, "not-found", "no such published version")
    files = _rows(
        request,
        "SELECT l.file_id, l.till_id, f.original_name, l.line_rows, l.payment_rows, l.net_paise "
        "FROM publish_figure_lineage l JOIN landing_source_file f USING (file_id) "
        "WHERE l.store_id = :s AND l.business_date = :d AND l.version = :v ORDER BY l.till_id, l.file_id",
        s=store, d=date, v=cur["version"],
    )  # fmt: skip
    avail = [
        int(r["version"])
        for r in _rows(
            request,
            "SELECT version FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d ORDER BY version DESC",
            s=store,
            d=date,
        )
    ]
    return money({
        "store_id": store, "business_date": date, "version": cur["version"], "status": cur["status"],
        "net_sales_paise": cur["net_sales_paise"], "figures_hash": cur["figures_hash"], "versions_available": avail,
        "files": [money(f) for f in files], "files_total_net_paise": sum(int(f["net_paise"]) for f in files),
    })  # fmt: skip


_LIVE_SALES = (
    "SELECT r.region, COALESCE(s.status, 'AWAITING') AS status, COALESCE(p.net_sales_paise, 0) AS net "
    "FROM ref_store r LEFT JOIN recon_store_day_state s ON s.store_id = r.store_id AND s.business_date = :d "
    "LEFT JOIN publish_store_day_sales p ON p.store_id = r.store_id AND p.business_date = :d "
    "AND p.superseded_at IS NULL WHERE (:g IS NULL OR r.region = :g)"
)
# as-of (FR17): the version that was current at that instant and the status the store-day had then
_ASOF_SALES = (
    "SELECT r.region, COALESCE((SELECT t.to_status FROM recon_state_transition t WHERE t.store_id = r.store_id "
    "AND t.business_date = :d AND t.at <= :asof ORDER BY t.transition_id DESC LIMIT 1), 'AWAITING') AS status, "
    "COALESCE((SELECT p.net_sales_paise FROM publish_store_day_sales p WHERE p.store_id = r.store_id "
    "AND p.business_date = :d AND p.published_at <= :asof AND (p.superseded_at IS NULL OR p.superseded_at > :asof) "
    "), 0) AS net FROM ref_store r WHERE (:g IS NULL OR r.region = :g)"
)


def _sales_rows(day: str, region: str | None, as_of: str | None) -> list[dict[str, Any]]:
    if as_of is None:
        return _rows(request, _LIVE_SALES, d=day, g=region)
    return _rows(request, _ASOF_SALES, d=day, g=region, asof=as_of)


@viewer.get(
    "/sales",
    query={
        "date": Param(str | None, None),
        "region": Param(str | None, None),
        "as_of": Param(str | None, None),
    },
)
def sales(q: dict[str, Any]) -> dict[str, Any]:
    day = q["date"] or _latest_date(request)
    region, as_of = q["region"], q["as_of"]
    rows = _sales_rows(day, region, as_of)
    regions: dict[str, dict[str, int]] = {}
    totals = {"provisional_paise": 0, "final_paise": 0, "held_back_store_days": 0, "stores_final": 0,
              "stores_provisional": 0, "stores_quarantined": 0, "stores_awaiting": 0}  # fmt: skip
    for r in rows:
        reg = regions.setdefault(
            r["region"], {"provisional_paise": 0, "final_paise": 0, "held_back_store_days": 0}
        )
        status = r["status"]
        key = {"PROVISIONAL": "provisional_paise", "FINAL": "final_paise"}.get(status)
        if key:
            reg[key] += r["net"]
            totals[key] += r["net"]
        else:
            reg["held_back_store_days"] += 1
            totals["held_back_store_days"] += 1
        totals[f"stores_{status.lower()}"] += 1
    totals["net_published_paise"] = totals["provisional_paise"] + totals["final_paise"]
    return {
        "date": day, "as_of": as_of, "region": region, "totals": money(totals),
        "regions": [money({"region": k, **v}) for k, v in sorted(regions.items())],
    }  # fmt: skip


@viewer.get(
    "/sales/daily",
    query={"from": Param(str), "to": Param(str), "grain": Param(quality.Grain, "day")},
)
def sales_daily(q: dict[str, Any]) -> dict[str, Any]:
    from_, to, grain = q["from"], q["to"], q["grain"]
    if to < from_:
        raise Problem(
            422, "validation", "to is before from", [{"field": "to", "message": "before from"}]
        )
    rows = _rows(
        request,
        f"SELECT {quality.bucket_sql('p.business_date', grain)} AS date, "  # nosec B608
        "COALESCE(sum(CASE WHEN p.status = 'FINAL' THEN p.net_sales_paise END), 0) AS final_paise, "
        "COALESCE(sum(CASE WHEN p.status = 'PROVISIONAL' THEN p.net_sales_paise END), 0) AS provisional_paise "
        "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id "
        "AND s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') "
        "WHERE p.superseded_at IS NULL AND p.business_date BETWEEN :a AND :b GROUP BY date "
        "ORDER BY date",
        a=from_, b=to,
    )  # fmt: skip
    return {"items": [money(r) for r in rows]}


@viewer.get(
    "/restatements",
    query={
        "since": Param(str | None, None),
        "severity": Param(Literal["INFO", "HIGH"] | None, None),
        **PAGING,
    },
)
def restatements(q: dict[str, Any]) -> dict[str, Any]:
    since, severity, limit = q["since"], q["severity"], q["limit"]
    before = decode_cursor(q["cursor"])
    rows = _rows(
        request,
        "SELECT * FROM publish_restatement WHERE (:since IS NULL OR at >= :since) AND (:sev IS NULL OR severity = :sev) "
        "AND (:b IS NULL OR restatement_id < :b) ORDER BY restatement_id DESC LIMIT :n",
        since=since, sev=severity, b=before, n=limit + 1,
    )  # fmt: skip
    for r in rows:
        r["was_final"] = bool(r["was_final"])
    return page([money(r) for r in rows], limit, "restatement_id")


@viewer.get("/metrics/summary", query={"date": Param(str | None, None)})
def metrics(q: dict[str, Any]) -> dict[str, Any]:
    day = q["date"] or _latest_date(request)
    counts = {
        r["status"]: r["n"]
        for r in _rows(
            request,
            "SELECT status, count(*) AS n FROM recon_store_day_state WHERE business_date = :d GROUP BY status",
            d=day,
        )
    }
    net = _one(
        request,
        "SELECT COALESCE(sum(net_sales_paise), 0) AS n FROM publish_store_day_sales WHERE business_date = :d AND superseded_at IS NULL",
        d=day,
    )
    cases = _one(request, "SELECT count(*) AS n FROM recon_quarantine_case WHERE status = 'OPEN'")
    since = to_db_ts(SystemClock().now() - timedelta(hours=24))
    restated = _one(
        request,
        "SELECT count(*) AS n, COALESCE(sum(severity = 'HIGH'), 0) AS f FROM publish_restatement WHERE at >= :t",
        t=since,
    )
    return money({
        "date": day, "chain_net_published_paise": net["n"] if net else 0,
        "store_days_final": counts.get("FINAL", 0), "store_days_provisional": counts.get("PROVISIONAL", 0),
        "store_days_quarantined": counts.get("QUARANTINED", 0), "store_days_awaiting": counts.get("AWAITING", 0),
        "held_back": counts.get("QUARANTINED", 0) + counts.get("AWAITING", 0),
        "open_cases": cases["n"] if cases else 0,
        "restatements_24h": restated["n"] if restated else 0,
        "restatements_final_24h": restated["f"] if restated else 0,
        "freshness": freshness_summary(_reader(request), SystemClock(), day),
    })  # fmt: skip


def _age_hours(opened_at: str) -> int:
    opened = datetime.fromisoformat(opened_at.replace("Z", "+00:00"))
    return max(0, int((SystemClock().now() - opened).total_seconds() // 3600))


def _case_row(r: dict[str, Any]) -> dict[str, Any]:
    r["reason_codes"] = json.loads(r["reason_codes"])
    r["age_hours"] = _age_hours(r["opened_at"])
    return r


@viewer.get(
    "/quarantine",
    query={
        "status": Param(Literal["OPEN", "AUTO_RESOLVED", "RELEASED"], "OPEN"),
        "store": Param(str | None, None),
        "reason": Param(Rule | None, None),
        "min_age_hours": Param(Annotated[int, Field(ge=0, le=87600)], 0),
        **PAGING,
    },
)
def quarantine(q: dict[str, Any]) -> dict[str, Any]:
    status, store, reason, min_age_hours, limit = (
        q["status"], q["store"], q["reason"], q["min_age_hours"], q["limit"],
    )  # fmt: skip
    before = decode_cursor(q["cursor"])
    rows = _rows(
        request,
        "SELECT c.case_id, c.store_id, r.store_name, c.business_date, c.status, c.reason_codes, c.opened_at "
        "FROM recon_quarantine_case c JOIN ref_store r USING (store_id) WHERE c.status = :st "
        "AND (:s IS NULL OR c.store_id = :s) AND (:b IS NULL OR c.case_id < :b) "
        "AND (:r IS NULL OR EXISTS (SELECT 1 FROM json_each(c.reason_codes) j WHERE j.value = :r)) "
        "AND c.opened_at <= :cut ORDER BY c.case_id DESC LIMIT :n",
        st=status, s=store, b=before, n=limit + 1, r=reason.value if reason else None,
        cut=to_db_ts(SystemClock().now() - timedelta(hours=min_age_hours)),
    )  # fmt: skip
    out = page([_case_row(r) for r in rows], limit, "case_id")
    open_count = _one(
        request, "SELECT count(*) AS n FROM recon_quarantine_case WHERE status = 'OPEN'"
    )
    out["open_count"] = open_count["n"] if open_count else 0
    return out


def _available_actions(case: dict[str, Any]) -> list[str]:
    if case["status"] != "OPEN":
        return []
    conflicts = _one(
        request,
        "SELECT count(*) AS n FROM core_key_conflict WHERE store_id = :s AND business_date = :d AND resolution = 'OPEN'",
        s=case["store_id"], d=case["business_date"],
    )  # fmt: skip
    actions: list[str] = []
    if conflicts and conflicts["n"]:
        actions += ["ACCEPT_INCOMING", "KEEP_EXISTING"]
    return actions


@viewer.get("/quarantine/{case_id}")
def quarantine_case(case_id: str | int) -> dict[str, Any]:
    case_id = int_arg("case_id", str(case_id))
    row = _one(
        request,
        "SELECT c.*, r.store_name FROM recon_quarantine_case c JOIN ref_store r USING (store_id) WHERE case_id = :c",
        c=case_id,
    )
    if row is None:
        raise Problem(404, "not-found", f"no case {case_id}")
    row = _case_row(row)
    row["evidence"] = json.loads(row["evidence"])
    row.pop("evidence_hash", None)
    row["available_actions"] = _available_actions(row)
    last = _one(
        request,
        f"SELECT {_VERSION_COLS} FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d "  # nosec B608
        "ORDER BY version DESC LIMIT 1",
        s=row["store_id"], d=row["business_date"],
    )  # fmt: skip
    row["last_published"] = _version(last) if last else None
    latest = SqlCacheStore(_reader(request), SystemClock()).latest(case_id)
    row["explanation"] = _explanation_body(case_id, *latest, cached=True) if latest else None
    return row


@viewer.get("/runs", query=PAGING)
def runs(q: dict[str, Any]) -> dict[str, Any]:
    limit = q["limit"]
    before = decode_cursor(q["cursor"])
    rows = _rows(
        request,
        "SELECT * FROM ops_pipeline_run WHERE (:b IS NULL OR run_id < :b) ORDER BY run_id DESC LIMIT :n",
        b=before,
        n=limit + 1,
    )
    return page(rows, limit, "run_id")


@viewer.get(
    "/alerts",
    query={"severity": Param(Literal["INFO", "WARN", "HIGH"] | None, None), **PAGING},
)
def alerts_feed(q: dict[str, Any]) -> dict[str, Any]:
    severity, limit = q["severity"], q["limit"]
    before = decode_cursor(q["cursor"])
    rows = _rows(
        request,
        "SELECT alert_id, severity, code, store_id, business_date, message, created_at, acknowledged_by, acknowledged_at "
        "FROM ops_alert WHERE (:s IS NULL OR severity = :s) AND (:b IS NULL OR alert_id < :b) ORDER BY alert_id DESC LIMIT :n",
        s=severity, b=before, n=limit + 1,
    )  # fmt: skip
    return page(rows, limit, "alert_id")


@viewer.get("/backfills", query=PAGING)
def backfills(q: dict[str, Any]) -> dict[str, Any]:
    limit = q["limit"]
    before = decode_cursor(q["cursor"])
    rows = _rows(
        request,
        "SELECT * FROM ops_backfill WHERE (:b IS NULL OR backfill_id < :b) ORDER BY backfill_id DESC LIMIT :n",
        b=before,
        n=limit + 1,
    )
    for r in rows:
        r["store_ids"] = json.loads(r["store_ids"]) if r["store_ids"] else None
    return page(rows, limit, "backfill_id")


@viewer.get("/backfills/{backfill_id}")
def backfill(backfill_id: str) -> dict[str, Any]:
    backfill_id = int_arg("backfill_id", backfill_id)  # type: ignore[assignment]
    row = _one(request, "SELECT * FROM ops_backfill WHERE backfill_id = :b", b=backfill_id)
    if row is None:
        raise Problem(404, "not-found", f"no backfill {backfill_id}")
    row["store_ids"] = json.loads(row["store_ids"]) if row["store_ids"] else None
    cps = _rows(
        request,
        "SELECT business_date, status, run_id, started_at, finished_at FROM ops_backfill_checkpoint "
        "WHERE backfill_id = :b ORDER BY business_date",
        b=backfill_id,
    )
    row["checkpoints"] = cps
    row["progress"] = {
        "done": sum(c["status"] == "DONE" for c in cps), "failed": sum(c["status"] == "FAILED" for c in cps),
        "total": len(cps),
    }  # fmt: skip
    return row


@viewer.get("/chaos/latest")
def chaos_latest() -> dict[str, Any]:
    results = Path(
        os.environ.get("CHAOS_RESULTS_DIR", str(Path(__file__).parents[2] / "eval" / "results"))
    )
    cards = (
        sorted(results.glob("chaos_seed*.json"), key=lambda p: p.stat().st_mtime)
        if results.is_dir()
        else []
    )
    if not cards:
        raise Problem(404, "not-found", "no chaos scorecard yet (run `make chaos SEED=42`)")
    card: dict[str, Any] = json.loads(cards[-1].read_text(encoding="utf-8"))
    return card


class ExplainBody(BaseModel):
    depth: Literal["quick", "deep"] = "quick"


def _explanation_body(
    case_id: int, result: ExplainResult, generated_at: str, *, cached: bool
) -> dict[str, Any]:
    e = result.explanation
    return {
        "case_id": case_id, "summary": e.summary, "likely_cause": e.likely_cause.value,
        "evidence_points": e.evidence_points, "recommended_action": e.recommended_action,
        "auto_resolves_if": e.auto_resolves_if, "confidence": e.confidence.value, "source": result.source.value,
        "model": None if result.source is Source.FALLBACK else result.model, "cached": cached,
        "generated_at": generated_at, "advisory": result.advisory_label,
    }  # fmt: skip


@viewer.post("/quarantine/{case_id}/explain", body=ExplainBody)
def explain(case_id: str, body: ExplainBody) -> dict[str, Any]:
    """Advisory text from structured evidence only; any LLM failure, missing key or exhausted budget gives the
    deterministic FALLBACK. Writes only ``ops_explainer_cache`` (insert)."""
    cid = int_arg("case_id", case_id)
    engine, settings, clock = _engine(request), current_app.extensions["settings"], SystemClock()
    with engine.connect() as conn:
        evidence = load_evidence(conn, cid)
    if evidence is None:
        raise Problem(404, "not-found", f"no case {cid}")
    cache = SqlCacheStore(engine, clock)
    client = ExplainerClient(settings, transport=current_app.extensions["explainer_transport"])
    depth = Source.DEEP if body.depth == "deep" else Source.QUICK
    result = client.explain(
        evidence, depth, cache, clock, SqlBudget(settings.explainer_daily_budget_usd, engine)
    )
    key = CacheKey(cid, evidence_hash(evidence), PROMPT_VERSION, client.model_for(depth))
    stamp = cache.created_at(key) or to_db_ts(clock.now())
    return _explanation_body(cid, result, stamp, cached=result.cached)


@approver.post("/quarantine/{case_id}/release", status=202, body=ReleaseBody)
def release(case_id: str, body: ReleaseBody, user: User) -> dict[str, Any]:
    case_no = int_arg("case_id", case_id)
    case = quarantine_case(case_no)
    if case["status"] != "OPEN":
        raise Problem(409, "conflict", f"case {case_no} is {case['status']}, not OPEN")
    if body.action not in case["available_actions"]:
        raise Problem(422, "validation", f"{body.action} is not available for this case",
                      [{"field": "action", "message": f"allowed: {case['available_actions']}"}])  # fmt: skip
    try:
        cid = submit_release(
            _engine(request),
            SystemClock(),
            case_id=case_no,
            action=body.action,
            actor=user.username,
            note=body.note,
        )
    except ReleaseError as exc:
        raise Problem(422, "validation", str(exc)) from None
    return {"command_id": cid, "case_id": case_id, "action": body.action, "status": "PENDING"}


@admin.post("/backfills", status=202, body=BackfillBody)
def request_backfill(body: BackfillBody, user: User) -> dict[str, Any]:
    if body.to_date < body.from_date:
        raise Problem(
            422,
            "validation",
            "to_date is before from_date",
            [{"field": "to_date", "message": "before from_date"}],
        )
    now = SystemClock().now()
    payload = json.dumps(
        {"from_date": body.from_date.isoformat(), "to_date": body.to_date.isoformat(),
         "store_ids": body.store_ids, "mode": body.mode}, sort_keys=True,
    )  # fmt: skip
    with transaction(_engine(request)) as conn:
        cid = int(
            conn.execute(
                text(
                    "INSERT INTO ops_command (command_type, payload, requested_by, requested_at) "
                    "VALUES ('BACKFILL', :p, :by, :now) RETURNING command_id"
                ),
                {"p": payload, "by": user.username, "now": to_db_ts(now)},
            ).scalar_one()
        )
        conn.execute(
            text(
                "INSERT INTO audit_user_action (actor, role, action, target, payload, at) "
                "VALUES (:a, :r, 'BACKFILL_REQUESTED', :t, :p, :now)"
            ),
            {
                "a": user.username,
                "r": user.role,
                "t": f"command:{cid}",
                "p": payload,
                "now": to_db_ts(now),
            },
        )
    # The API role may not insert ops_backfill: the pipeline creates it when it runs the command, so no
    # backfill_id exists yet (contract deviation, see docs/implementation-status.md).
    return {"backfill_id": None, "command_id": cid, "status": "PENDING", "mode": body.mode,
            "from_date": body.from_date.isoformat(), "to_date": body.to_date.isoformat(),
            "store_ids": body.store_ids, "requested_by": user.username}  # fmt: skip


def create_app(
    settings: Settings | None = None,
    explainer_transport: Transport | None = None,
    transport: Transport | None = None,
) -> Flask:
    """Build the Flask app. ``transport`` is an alias of ``explainer_transport`` (tests inject a fake)."""
    settings = settings or get_settings()
    app = Flask(__name__)
    app.json.sort_keys = False  # type: ignore[attr-defined]
    app.json.ensure_ascii = False  # type: ignore[attr-defined]
    app.url_map.strict_slashes = False
    app.extensions["settings"] = settings
    # None = real API if a key is set
    app.extensions["explainer_transport"] = explainer_transport or transport
    app.extensions["reader"] = None
    app.extensions["engine"] = None  # opened on first use so importing the module needs no database
    problems.install(app)
    for router in (
        public,
        viewer,
        approver,
        admin,
        quality.router,
        ingestion.router,
        finance.router,
        meta,
    ):
        app.register_blueprint(router.blueprint)
    origins = {o.strip() for o in settings.cors_origins.split(",") if o.strip()}

    @app.after_request
    def _cors(resp: Response) -> Response:
        origin = request.headers.get("Origin")
        if origin and origin in origins:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return resp

    return app


meta = Router("meta")


@meta.get("/openapi.json", documented=False)
def openapi_document() -> Any:
    return build_openapi()


app = create_app()
