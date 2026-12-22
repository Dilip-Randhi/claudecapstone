"""Read-only finance views for the Finance area of the UI (GET, viewer). Derived at read time from the published
and reconciled tables: no new tables, no writes. Money is integer paise (plus a formatted sibling); rates are
integer tenths of a percent (``*_pct10``) with a ready-made label, so the UI never does arithmetic.

Definitions (also shown in the UI tooltips):
- Clean figures: the current published version of a PROVISIONAL or FINAL store-day. QUARANTINED days are held
  back: they are never in a total, and their last published value is reported separately as value held back.
- Collected = cash + card + UPI = net sales (enforced by a CHECK on the published table).
- Average basket = net sales / transactions, rounded to the nearest paisa; null when there are no transactions.
- Period over period: the preceding period of equal length, ending the day before the range starts.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from flask import request

from backend.api.db import one_of, rows_of
from backend.api.problems import Problem
from backend.api.quality import SCOPE_PARAMS, Scope, bucket_sql, scope_of
from backend.api.routing import Param, Router
from backend.api.util import money as _money

router = Router("finance", "/api/v1", role="viewer")

FinGrain = Literal["day", "week"]
HEATMAP_MAX_DAYS = 62

_FILTER = "(:s IS NULL OR {t}.store_id = :s) AND (:g IS NULL OR r.region = :g)"
_CLEAN = (
    "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id "
    "AND s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') "
    "JOIN ref_store r ON r.store_id = p.store_id WHERE p.superseded_at IS NULL "
    "AND p.business_date BETWEEN :a AND :b AND " + _FILTER.format(t="p")
)
_AGG = (
    "COALESCE(sum(p.sales_paise), 0) AS sales_paise, COALESCE(sum(p.returns_paise), 0) AS returns_paise, "
    "COALESCE(sum(p.net_sales_paise), 0) AS net_sales_paise, COALESCE(sum(p.cash_paise), 0) AS cash_paise, "
    "COALESCE(sum(p.card_paise), 0) AS card_paise, COALESCE(sum(p.upi_paise), 0) AS upi_paise, "
    "COALESCE(sum(p.txn_count), 0) AS txn_count, count(*) AS store_days, "
    "COALESCE(sum(p.status = 'FINAL'), 0) AS final_days, COALESCE(sum(p.status = 'PROVISIONAL'), 0) AS provisional_days"
)


def ratio10(num: int, den: int) -> int | None:
    """num / den in integer tenths of a percent, rounded half away from zero; None when den <= 0."""
    if den <= 0:
        return None
    q = (abs(num) * 1000 + den // 2) // den
    return -q if num < 0 else q


def pct_label(p10: int | None, *, signed: bool = False) -> str | None:
    if p10 is None:
        return None
    sign = "+" if signed and p10 > 0 else ("-" if p10 < 0 else "")
    a = abs(p10)
    return f"{sign}{a // 10}.{a % 10}%"


def share(part: int, whole: int) -> dict[str, Any]:
    p = ratio10(part, whole)
    return {"pct10": p, "label": pct_label(p)}


def basket(net: int, txn: int) -> int | None:
    """Average basket value in paise: net / transactions, rounded half up; None without transactions."""
    return None if txn <= 0 else (net * 2 + txn) // (2 * txn)


def _pair(prev: int | None, d: int | None, paise: bool) -> dict[str, Any]:
    return {"prev_paise": prev, "delta_paise": d} if paise else {"prev": prev, "delta": d}


def _delta(
    cur: int | None, prev: int | None, *, up_is_good: bool | None = True, paise: bool = True
) -> dict[str, Any]:
    """Change vs the previous period: absolute, relative (tenths of a percent), direction and a plain label."""
    if cur is None or prev is None:
        return {
            **_pair(None, None, paise),
            "delta_pct10": None,
            "delta_label": None,
            "direction": None,
            "good": None,
        }
    d = cur - prev
    p10 = ratio10(d, prev)
    direction = "up" if d > 0 else ("down" if d < 0 else "flat")
    good = (
        None if (direction == "flat" or up_is_good is None) else ((direction == "up") == up_is_good)
    )
    return {
        **_pair(prev, d, paise),
        "delta_pct10": p10,
        "delta_label": pct_label(p10, signed=True) if p10 is not None else ("new" if d else "0.0%"),
        "direction": direction,
        "good": good,
    }


def money(row: dict[str, Any]) -> dict[str, Any]:
    """``util.money`` plus an explicit null sibling for a null ``x_paise`` so the response shape is stable."""
    out = _money(row)
    for key, value in row.items():
        if key.endswith("_paise") and value is None:
            out[key[: -len("_paise")]] = None
    return out


def _period(sc: Scope, region: str | None, a: str, b: str) -> dict[str, Any]:
    p = {"a": a, "b": b, "s": sc.store, "g": region}
    row = one_of(request, f"SELECT {_AGG} {_CLEAN}", **p) or {}  # nosec B608
    return row


def _prev_range(a: str, b: str) -> tuple[str, str]:
    da, db = date.fromisoformat(a), date.fromisoformat(b)
    n = (db - da).days + 1
    return (da - timedelta(days=n)).isoformat(), (da - timedelta(days=1)).isoformat()


def _series(sc: Scope, region: str | None, grain: FinGrain) -> list[dict[str, Any]]:
    rows = rows_of(
        request,
        f"SELECT {bucket_sql('p.business_date', grain)} AS bucket, {_AGG}, "  # nosec B608
        "COALESCE(sum(CASE WHEN p.status = 'FINAL' THEN p.net_sales_paise END), 0) AS final_paise, "
        "COALESCE(sum(CASE WHEN p.status = 'PROVISIONAL' THEN p.net_sales_paise END), 0) AS provisional_paise "
        + _CLEAN
        + " GROUP BY bucket ORDER BY bucket",
        **{**sc.params, "g": region},
    )
    out = []
    for r in rows:
        r["avg_basket_paise"] = basket(r["net_sales_paise"], r["txn_count"])
        r["return_rate_pct10"] = ratio10(r["returns_paise"], r["sales_paise"])
        out.append(money(r))
    return out


def _spark(series: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Points for a KPI sparkline: bucket, raw value and its display text (formatted money or a count)."""
    sibling = key[: -len("_paise")] if key.endswith("_paise") else None
    return [
        {
            "bucket": s["bucket"],
            "value": s[key],
            "text": None if s[key] is None else (s[sibling] if sibling else str(s[key])),
        }
        for s in series
    ]


def _trust(sc: Scope, region: str | None) -> dict[str, Any]:
    p = {**sc.params, "g": region}
    c = (
        one_of(
            request,
            "SELECT COALESCE(sum(s.status = 'FINAL'), 0) AS final_days, "
            "COALESCE(sum(s.status = 'PROVISIONAL'), 0) AS provisional_days, "
            "COALESCE(sum(s.status = 'QUARANTINED'), 0) AS held_back_days, "
            "COALESCE(sum(s.status = 'AWAITING'), 0) AS awaiting_days, count(*) AS total_days "
            "FROM recon_store_day_state s JOIN ref_store r ON r.store_id = s.store_id "
            "WHERE s.business_date BETWEEN :a AND :b AND " + _FILTER.format(t="s"),
            **p,
        )
        or {}
    )
    held = (
        one_of(
            request,
            "SELECT COALESCE(sum(p.net_sales_paise), 0) AS held_back_paise "
            "FROM recon_store_day_state s JOIN ref_store r ON r.store_id = s.store_id "
            "JOIN publish_store_day_sales p ON p.store_id = s.store_id AND p.business_date = s.business_date "
            "AND p.superseded_at IS NULL WHERE s.status = 'QUARANTINED' "
            "AND s.business_date BETWEEN :a AND :b AND " + _FILTER.format(t="s"),
            **p,
        )
        or {}
    )
    total = c.get("total_days", 0)
    out = {**c, "held_back_paise": held.get("held_back_paise", 0)}
    for k in ("final", "provisional", "held_back", "awaiting"):
        out[f"{k}_share"] = share(c.get(f"{k}_days", 0), total)
    return money(out)


def _restatement_summary(sc: Scope, region: str | None, a: str, b: str) -> dict[str, Any]:
    row = (
        one_of(
            request,
            "SELECT count(*) AS count, COALESCE(sum(x.delta_paise), 0) AS net_impact_paise, "
            "COALESCE(sum(x.delta_paise < 0), 0) AS decreases, COALESCE(sum(x.delta_paise > 0), 0) AS increases, "
            "COALESCE(sum(x.severity = 'HIGH'), 0) AS high_count, "
            "count(DISTINCT CASE WHEN x.was_final = 1 THEN x.store_id || x.business_date END) AS final_days_changed "
            "FROM publish_restatement x JOIN ref_store r ON r.store_id = x.store_id "
            "WHERE x.business_date BETWEEN :a AND :b AND " + _FILTER.format(t="x"),
            a=a,
            b=b,
            s=sc.store,
            g=region,
        )
        or {}
    )
    return money(row)


def _store_nets(sc: Scope, region: str | None, a: str, b: str) -> dict[str, dict[str, Any]]:
    rows = rows_of(
        request,
        "SELECT p.store_id, r.store_name, r.region, sum(p.net_sales_paise) AS net_sales_paise, "
        "sum(p.txn_count) AS txn_count, sum(p.cash_paise) AS cash_paise, sum(p.card_paise) AS card_paise, "
        "sum(p.upi_paise) AS upi_paise, count(*) AS store_days, "
        "COALESCE(sum(p.status = 'FINAL'), 0) AS final_days "
        + _CLEAN
        + " GROUP BY p.store_id ORDER BY net_sales_paise DESC, p.store_id",
        a=a,
        b=b,
        s=sc.store,
        g=region,
    )
    return {r["store_id"]: r for r in rows}


def _heatmap(sc: Scope, region: str | None) -> dict[str, Any]:
    p = {**sc.params, "g": region}
    days = [
        r["d"]
        for r in rows_of(
            request,
            "SELECT DISTINCT s.business_date AS d FROM recon_store_day_state s JOIN ref_store r ON r.store_id = s.store_id "
            "WHERE s.business_date BETWEEN :a AND :b AND "
            + _FILTER.format(t="s")
            + " ORDER BY d DESC LIMIT :n",
            **p,
            n=HEATMAP_MAX_DAYS,
        )
    ][::-1]
    stores = rows_of(
        request,
        "SELECT r.store_id, r.store_name, r.region FROM ref_store r WHERE (:s IS NULL OR r.store_id = :s) "
        "AND (:g IS NULL OR r.region = :g) ORDER BY r.region, r.store_id",
        s=sc.store,
        g=region,
    )
    cells: dict[tuple[str, str], dict[str, Any]] = {}
    if days:
        for r in rows_of(
            request,
            "SELECT s.store_id, s.business_date, s.status, s.under_review, p.net_sales_paise "
            "FROM recon_store_day_state s JOIN ref_store r ON r.store_id = s.store_id "
            "LEFT JOIN publish_store_day_sales p ON p.store_id = s.store_id AND p.business_date = s.business_date "
            "AND p.superseded_at IS NULL "
            "WHERE s.business_date BETWEEN :lo AND :hi AND " + _FILTER.format(t="s"),
            lo=days[0],
            hi=days[-1],
            s=sc.store,
            g=region,
        ):
            cells[(r["store_id"], r["business_date"])] = r
    out_stores = []
    for st in stores:
        row = []
        for d in days:
            c = cells.get((st["store_id"], d))
            row.append(
                money(
                    {
                        "date": d,
                        "status": c["status"] if c else "AWAITING",
                        "under_review": bool(c["under_review"]) if c else False,
                        "net_sales_paise": c["net_sales_paise"] if c else None,
                    }
                )
            )
        out_stores.append({**st, "cells": row})
    return {"dates": days, "stores": out_stores}


@router.get(
    "/finance/dashboard",
    query={**SCOPE_PARAMS, "region": Param(str | None, None), "grain": Param(FinGrain, "day")},
    summary="Finance overview dashboard: KPIs with period-over-period change, trends, rankings and trust",
)
def finance_dashboard(q: dict[str, Any]) -> dict[str, Any]:
    sc, grain, region = scope_of(q), q["grain"], q["region"]
    pa, pb = _prev_range(sc.a, sc.b)
    cur = _period(sc, region, sc.a, sc.b)
    prev = _period(sc, region, pa, pb)
    has_prev = prev.get("store_days", 0) > 0
    daily = _series(sc, region, "day")
    trend = daily if grain == "day" else _series(sc, region, grain)

    def pv(key: str) -> int | None:
        return prev[key] if has_prev else None

    net, gross, ret, txn = (
        cur[k] for k in ("net_sales_paise", "sales_paise", "returns_paise", "txn_count")
    )
    cur_basket = basket(net, txn)
    prev_basket = (
        basket(prev.get("net_sales_paise", 0), prev.get("txn_count", 0)) if has_prev else None
    )
    rate = ratio10(ret, gross)
    prev_rate = ratio10(prev["returns_paise"], prev["sales_paise"]) if has_prev else None
    collected = {
        "total_paise": cur["cash_paise"] + cur["card_paise"] + cur["upi_paise"],
        **{f"{t}_paise": cur[f"{t}_paise"] for t in ("cash", "card", "upi")},
        **{f"{t}_share": share(cur[f"{t}_paise"], net) for t in ("cash", "card", "upi")},
    }
    rest, rest_prev = (
        _restatement_summary(sc, region, sc.a, sc.b),
        _restatement_summary(sc, region, pa, pb),
    )

    nets, prev_nets = _store_nets(sc, region, sc.a, sc.b), _store_nets(sc, region, pa, pb)
    ranking = []
    for sid, r in nets.items():
        pn = prev_nets.get(sid)
        ranking.append(
            money(
                {
                    **r,
                    "share": share(r["net_sales_paise"], net),
                    "avg_basket_paise": basket(r["net_sales_paise"], r["txn_count"]),
                    **_delta(r["net_sales_paise"], pn["net_sales_paise"] if pn else None),
                }
            )
        )
    # Region comparison ignores the region cross-filter so the other regions stay visible next to the chosen one.
    all_nets = nets if region is None else _store_nets(sc, None, sc.a, sc.b)
    all_prev = prev_nets if region is None else _store_nets(sc, None, pa, pb)
    all_net_total = sum(r["net_sales_paise"] for r in all_nets.values())
    regions_map: dict[str, dict[str, Any]] = {}
    for r in all_nets.values():
        g = regions_map.setdefault(
            r["region"], {"region": r["region"], "net_sales_paise": 0, "txn_count": 0, "stores": 0}
        )
        g["net_sales_paise"] += r["net_sales_paise"]
        g["txn_count"] += r["txn_count"]
        g["stores"] += 1
    prev_regions: dict[str, int] = {}
    for r in all_prev.values():
        prev_regions[r["region"]] = prev_regions.get(r["region"], 0) + r["net_sales_paise"]
    regions = []
    for g in sorted(regions_map.values(), key=lambda x: (-x["net_sales_paise"], x["region"])):
        regions.append(
            money(
                {
                    **g,
                    "share": share(g["net_sales_paise"], all_net_total),
                    "avg_basket_paise": basket(g["net_sales_paise"], g["txn_count"]),
                    **_delta(
                        g["net_sales_paise"], prev_regions.get(g["region"]) if has_prev else None
                    ),
                }
            )
        )
    all_regions = [
        r["region"]
        for r in rows_of(request, "SELECT DISTINCT region FROM ref_store ORDER BY region")
    ]

    def kpi(
        value: int | None, key: str, *, prev_value: int | None, up_is_good: bool | None = True
    ) -> dict[str, Any]:
        return money({"value_paise": value, **_delta(value, prev_value, up_is_good=up_is_good)}) | {
            "spark": _spark(daily, key)
        }

    net_kpi = kpi(net, "net_sales_paise", prev_value=pv("net_sales_paise"))
    gross_kpi = kpi(gross, "sales_paise", prev_value=pv("sales_paise"))
    returns_kpi = kpi(ret, "returns_paise", prev_value=pv("returns_paise"), up_is_good=False)
    returns_kpi["rate"] = {
        "pct10": rate,
        "label": pct_label(rate),
        **_delta(rate, prev_rate, up_is_good=False, paise=False),
    }
    txn_kpi = {
        "value": txn,
        **_delta(txn, pv("txn_count"), paise=False),
        "spark": _spark(daily, "txn_count"),
    }
    basket_kpi = money({"value_paise": cur_basket, **_delta(cur_basket, prev_basket)}) | {
        "spark": _spark(daily, "avg_basket_paise")
    }
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store, "region": region},
        "previous": {"from": pa, "to": pb, "has_data": has_prev},
        "grain": grain,
        "regions_available": all_regions,
        "kpis": {
            "net_sales": net_kpi,
            "gross_sales": gross_kpi,
            "returns": returns_kpi,
            "transactions": txn_kpi,
            "avg_basket": basket_kpi,
            "collected": money(collected) | {"change": money(_delta(net, pv("net_sales_paise")))},
            "trust": _trust(sc, region),
            "restatements": {
                **rest,
                **_delta(
                    rest["count"],
                    rest_prev["count"] if has_prev else None,
                    up_is_good=False,
                    paise=False,
                ),
            },
        },
        "trend": trend,
        "daily": daily,
        "ranking": ranking,
        "regions": regions,
        "heatmap": _heatmap(sc, region),
    }


@router.get(
    "/finance/restatements",
    query={
        **SCOPE_PARAMS,
        "region": Param(str | None, None),
        "severity": Param(Literal["INFO", "HIGH"] | None, None),
    },
    summary="Restatements with summary figures, filterable by severity and store",
)
def finance_restatements(q: dict[str, Any]) -> dict[str, Any]:
    sc, region, sev = scope_of(q), q["region"], q["severity"]
    summary = _restatement_summary(sc, region, sc.a, sc.b)
    rows = rows_of(
        request,
        "SELECT x.*, r.store_name FROM publish_restatement x JOIN ref_store r ON r.store_id = x.store_id "
        "WHERE x.business_date BETWEEN :a AND :b AND "
        + _FILTER.format(t="x")
        + " AND (:v IS NULL OR x.severity = :v) "
        "ORDER BY x.restatement_id DESC LIMIT 200",
        **{**sc.params, "g": region},
        v=sev,
    )
    for r in rows:
        r["was_final"] = bool(r["was_final"])
    return {
        "range": {"from": sc.a, "to": sc.b, "store": sc.store, "region": region},
        "severity": sev,
        "summary": summary,
        "items": [money(r) for r in rows],
    }


_ASOF_DAYS = (
    "SELECT s.store_id, r.store_name, s.business_date, s.status AS now_status, "
    "COALESCE((SELECT t.to_status FROM recon_state_transition t WHERE t.store_id = s.store_id "
    "AND t.business_date = s.business_date AND t.at <= :asof ORDER BY t.transition_id DESC LIMIT 1), 'AWAITING') "
    "AS then_status, "
    "COALESCE((SELECT p.net_sales_paise FROM publish_store_day_sales p WHERE p.store_id = s.store_id "
    "AND p.business_date = s.business_date AND p.published_at <= :asof "
    "AND (p.superseded_at IS NULL OR p.superseded_at > :asof)), 0) AS then_net_paise, "
    "COALESCE((SELECT p.net_sales_paise FROM publish_store_day_sales p WHERE p.store_id = s.store_id "
    "AND p.business_date = s.business_date AND p.superseded_at IS NULL), 0) AS now_net_paise "
    "FROM recon_store_day_state s JOIN ref_store r ON r.store_id = s.store_id "
    "WHERE s.business_date BETWEEN :a AND :b AND " + _FILTER.format(t="s")
)


def _asof_totals(rows: list[dict[str, Any]], status_key: str, net_key: str) -> dict[str, Any]:
    t = {
        "final_paise": 0,
        "provisional_paise": 0,
        "final_days": 0,
        "provisional_days": 0,
        "held_back_days": 0,
    }
    for r in rows:
        st = r[status_key]
        if st == "FINAL":
            t["final_paise"] += r[net_key]
            t["final_days"] += 1
        elif st == "PROVISIONAL":
            t["provisional_paise"] += r[net_key]
            t["provisional_days"] += 1
        elif st == "QUARANTINED":
            t["held_back_days"] += 1
    t["net_published_paise"] = t["final_paise"] + t["provisional_paise"]
    return money(t)


@router.get(
    "/finance/as-of",
    query={**SCOPE_PARAMS, "region": Param(str | None, None), "as_of": Param(str)},
    summary="What the figures said at a past instant compared with now",
)
def finance_as_of(q: dict[str, Any]) -> dict[str, Any]:
    sc, region, as_of = scope_of(q), q["region"], q["as_of"]
    if not as_of or len(as_of) < 10:
        raise Problem(
            422, "validation", "invalid as_of", [{"field": "as_of", "message": "invalid"}]
        )
    rows = rows_of(request, _ASOF_DAYS, **{**sc.params, "g": region}, asof=as_of)
    then = _asof_totals(rows, "then_status", "then_net_paise")
    now = _asof_totals(rows, "now_status", "now_net_paise")
    changed = [
        money(r) | {"delta_paise": r["now_net_paise"] - r["then_net_paise"]}
        for r in rows
        if (r["then_status"], r["then_net_paise"]) != (r["now_status"], r["now_net_paise"])
    ]
    changed.sort(key=lambda r: (-abs(r["delta_paise"]), r["store_id"], r["business_date"]))
    diff = money(
        {
            "net_published_paise": now["net_published_paise"] - then["net_published_paise"],
            "final_days": now["final_days"] - then["final_days"],
            "provisional_days": now["provisional_days"] - then["provisional_days"],
            "held_back_days": now["held_back_days"] - then["held_back_days"],
        }
    )
    for r in changed:
        r["delta"] = money({"delta_paise": r["delta_paise"]})["delta"]
    return {
        "as_of": as_of,
        "range": {"from": sc.a, "to": sc.b, "store": sc.store, "region": region},
        "then": then,
        "now": now,
        "difference": diff,
        "store_days": len(rows),
        "changed_count": len(changed),
        "changed": changed[:50],
    }
